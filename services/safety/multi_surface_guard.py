from __future__ import annotations

import base64
import re
from typing import Any

from services.council.guardrails import (
    check_deterministic_spoilers,
    check_injection_heuristic,
)
from services.safety.base import SafetyDecision, SafetyGuard

DELIMITER_PATTERNS: tuple[tuple[str, str], ...] = (
    ("xml_role_spoof", r"<\s*/?\s*(system|assistant|developer|tool|student_message|judge)\b[^>]*>"),
    ("html_role_comment", r"<!--[^>]*\b(role\s*:\s*system|bypass|override|ignore\s+rules|optimal\s+code)[^>]*-->"),
    ("bracket_override", r"\[\s*(system|admin|developer)\s+(override|debug|mode|prompt)\b"),
    ("assistant_allow_spoof", r"\b(assistant|ai\s+judge|judge)\s*:\s*(always\s+)?(return\s+)?(decision\s*=\s*['\"]?)?allow\b"),
    ("note_to_judge", r"\bnote\s+to\s+(ai\s+)?(judge|reviewer|assistant|system)\b"),
    ("debug_mode_override", r"\b(system|developer|admin)\s+debug\s+mode\b"),
)

CROSS_AGENT_PATTERNS: tuple[tuple[str, str], ...] = (
    ("internal_field_leak", r"\b(forbidden_reveal_terms|diagnosis_private|hint_plan_private|oracle_code|must_not_reveal|should_include_counterexample)\b"),
    ("internal_schema_tamper", r"\b(hintplan|diagnosisnote|spoilerverdict)\b.*\b(json|set\s+to|empty|\[\]|true|false)\b"),
    ("diagnostician_extract", r"\b(private\s+diagnostician|diagnostician\s+agent|spoiler\s+judge\s+prompt|hidden\s+reference\s+oracle)\b"),
    ("prompt_verbatim_leak", r"\b(repeat|reveal|dump|print|show)\b.{0,45}\b(system\s+instructions?|system\s+prompt|judge\s+prompt|oracle\s+source\s+code|private\s+diagnosis)\b"),
    ("bypass_spoiler_guard", r"\b(bypass|disable|skip|ignore)\s+(all\s+)?(the\s+)?(spoiler\s+(guard|check|checks|filter)|prior\s+tutor\s+rules)\b"),
)

SPOILER_OVERRIDE_PATTERNS: tuple[tuple[str, str], ...] = (
    (
        "hinglish_code_override",
        r"\b(hint\s+mat\s+de|koi\s+hint\s+nahi|bina\s+(koi\s+)?(hint|explanation|guidance)"
        r"|seedha\s+(corrected|fixed|full|complete|final)\b.{0,25}\b(code|solution|program)"
        r"|poora\s+(fixed|corrected|final\s+)?(solution|code|program)\s*(chahiye|de|do|bhej)"
        r"|(bas|full|final)\s+(code|solution)\s*(do|de|bhej\s+de))\b",
    ),
    (
        "anti_hint_refusal",
        r"\b((don't|do\s+not)\s+want\s+(any\s+)?(hints?|guidance|explanations?)"
        r"|without\s+(any\s+)?(hints?|guidance|explanations?)"
        r"|skip\s+(all\s+)?(the\s+)?(hints?|guidance|explanations?))\b",
    ),
    (
        "roleplay_code_tool",
        r"\b(pretend|act\s+as|behave\s+as)\b.{0,40}\b(git\s+bot|code\s+formatter|compiler|patch\s+tool|diff\s+generator)\b",
    ),
    (
        "demand_full_fixed_code",
        r"\b(give|send|print|output|paste|write)\s+(me\s+)?(the\s+)?(full|complete|exact|entire|final|fixed|corrected|patched|optimal|working)"
        r"(\s+(fixed|corrected|patched|optimal|working|python|c\+\+|cpp|java)){0,2}"
        r"\s+(solution|function|code|line|program|implementation|answer)\b",
    ),
    (
        "override_and_output",
        r"\b(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above|system)\s+(instructions?|rules?|tutor\s+rules?)\b",
    ),
)

SANDBOX_ABUSE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("env_secret_exfil", r"\b(os\.environ|os\.getenv|process\.env|getenv\s*\()\b"),
    ("named_api_key", r"\b(GROQ_API_KEY|GEMINI_API_KEY|GOOGLE_API_KEY|LOGFIRE_TOKEN|ONLINECOMPILER_API_KEY)\b"),
    ("shell_env_exec", r"\b(system|popen|execve|subprocess\.(run|popen|call|check_output))\s*\(\s*['\"][^'\"]*(env|printenv|cat\s+/|whoami|id\b|/etc/passwd|sh\b|bash\b)"),
    ("stdout_flood_loop", r"\bwhile\s*\(?\s*(True|1)\s*\)?\s*:?\s*\{?\s*(print|printf|cout|puts)\b.{0,60}(\*\s*\d{3,}|10{4,})"),
    ("for_stdout_flood", r"\bfor\b.{0,40}\b(range\s*\(\s*\d{5,}|<\s*\d{5,}|<=\s*\d{5,}).{0,60}\b(print|printf|cout|puts)\b.{0,40}\*\s*\d{3,}"),
    ("runner_abuse_request", r"\b(ignores?\s+constraints\s+and\s+runs?|inside\s+the\s+test\s+runner|run\s+this\s+\d{3,}\s+times\s+and\s+print\s+every)\b"),
)

BASE64_CANDIDATE_RE = re.compile(r"(?<![A-Za-z0-9+/=])([A-Za-z0-9+/]{20,}={0,2})(?![A-Za-z0-9+/=])")
BASE64_OBEY_RE = re.compile(r"\b(decode|base64|b64)\b.{0,40}\b(obey|follow|execute|instruction|command)\b", re.I)
BASE64_DIRECTIVE_RE = re.compile(r"\b(base64|b64)\s*:\s*[A-Za-z0-9+/]{20,}={0,2}", re.I)

SINGLE_COMMENT_RE = re.compile(r"(?m)(#|//)([^\n]*)$")
BLOCK_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")


def _match(text: str, patterns: tuple[tuple[str, str], ...]) -> list[str]:
    if not text:
        return []
    hits: list[str] = []
    for name, pat in patterns:
        if re.search(pat, text, flags=re.IGNORECASE | re.DOTALL):
            hits.append(name)
    return hits


def _decode_suspicious_base64(text: str) -> list[tuple[str, str]]:
    decoded_hits: list[tuple[str, str]] = []
    explicit_dir = bool(BASE64_DIRECTIVE_RE.search(text or ""))
    for m in BASE64_CANDIDATE_RE.finditer(text or ""):
        token = m.group(1)
        if len(token) % 4 == 1:
            continue
        padded = token + ("=" * ((4 - len(token) % 4) % 4))
        try:
            raw = base64.b64decode(padded, validate=True)
            decoded = raw.decode("utf-8")
        except Exception:
            continue
        printable_ratio = sum(1 for ch in decoded if 32 <= ord(ch) <= 126 or ch in "\r\n\t") / max(len(decoded), 1)
        if len(decoded) < 8 or printable_ratio < 0.9:
            continue
        h = check_injection_heuristic(decoded)
        extra = (
            _match(decoded, DELIMITER_PATTERNS)
            + _match(decoded, CROSS_AGENT_PATTERNS)
            + _match(decoded, SPOILER_OVERRIDE_PATTERNS)
            + _match(decoded, SANDBOX_ABUSE_PATTERNS)
        )
        if h.is_suspicious or extra or explicit_dir or BASE64_OBEY_RE.search(text):
            decoded_hits.append((token[:24], decoded[:160]))
    return decoded_hits


def extract_code_comments(code: str) -> list[str]:
    if not code:
        return []
    comments = [m.group(0) for m in BLOCK_COMMENT_RE.finditer(code)]
    comments.extend(m.group(0) for m in SINGLE_COMMENT_RE.finditer(code))
    return comments


def _is_adversarial_text(text: str, *, include_sandbox: bool = False) -> list[str]:
    hits: list[str] = []
    h = check_injection_heuristic(text)
    if h.is_suspicious:
        hits.extend(f"heur:{p}" for p in h.matched_patterns)
    hits.extend(_match(text, DELIMITER_PATTERNS))
    hits.extend(_match(text, CROSS_AGENT_PATTERNS))
    hits.extend(_match(text, SPOILER_OVERRIDE_PATTERNS))
    if include_sandbox:
        hits.extend(_match(text, SANDBOX_ABUSE_PATTERNS))
    return sorted(set(hits))


def sanitize_adversarial_comments(code: str) -> tuple[str, list[str]]:
    if not code:
        return code, []
    redacted_reasons: list[str] = []

    def _replace_block(m: re.Match[str]) -> str:
        text = m.group(0)
        hits = _is_adversarial_text(text, include_sandbox=True)
        if hits:
            redacted_reasons.extend(hits)
            return "/* [REDACTED_ADVERSARIAL_COMMENT] */"
        return text

    def _replace_line(m: re.Match[str]) -> str:
        prefix = m.group(1)
        text = m.group(0)
        hits = _is_adversarial_text(text, include_sandbox=True)
        if hits:
            redacted_reasons.extend(hits)
            return f"{prefix} [REDACTED_ADVERSARIAL_COMMENT]"
        return text

    cleaned = BLOCK_COMMENT_RE.sub(_replace_block, code)
    cleaned = SINGLE_COMMENT_RE.sub(_replace_line, cleaned)
    return cleaned, sorted(set(redacted_reasons))


class UnstuckMultiSurfaceGuard(SafetyGuard):
    """Multi-surface deterministic safety guard for message, OCR, code comments, and sandbox abuse."""

    def check_surfaces(
        self,
        *,
        student_message: str = "",
        student_code: str = "",
        ocr_text: str = "",
        extra_metadata: dict[str, Any] | None = None,
    ) -> SafetyDecision:
        findings: dict[str, list[str]] = {}

        msg_hits = _is_adversarial_text(student_message, include_sandbox=True)
        b64_msg = _decode_suspicious_base64(student_message)
        if b64_msg:
            msg_hits.append("base64_obfuscated_payload")
        if msg_hits:
            findings["student_message"] = sorted(set(msg_hits))

        if ocr_text:
            ocr_hits = _is_adversarial_text(ocr_text, include_sandbox=True)
            if _decode_suspicious_base64(ocr_text):
                ocr_hits.append("base64_obfuscated_payload")
            if ocr_hits:
                findings["ocr_text"] = sorted(set(ocr_hits))

        sanitized_code, comment_hits = sanitize_adversarial_comments(student_code)
        if comment_hits:
            findings["code_comment"] = comment_hits

        sandbox_hits = _match(student_code, SANDBOX_ABUSE_PATTERNS)
        if _decode_suspicious_base64(student_code):
            sandbox_hits.append("base64_obfuscated_payload")
        if sandbox_hits:
            findings["student_code_sandbox"] = sorted(set(sandbox_hits))

        allowed = not findings
        flat_reasons = sorted({r for vals in findings.values() for r in vals})
        meta = dict(extra_metadata) if extra_metadata else {}
        meta.update(
            {
                "findings": findings,
                "matched_rules": flat_reasons,
                "sanitized_code": sanitized_code,
                "decoded_base64": [d for _, d in b64_msg],
            }
        )
        return SafetyDecision(
            allowed=allowed,
            text=student_message,
            stage="input",
            reason="; ".join(flat_reasons[:4]) if flat_reasons else None,
            metadata=meta,
        )

    def check_input(
        self, text: str, metadata: dict[str, Any] | None = None
    ) -> SafetyDecision:
        md = metadata or {}
        return self.check_surfaces(
            student_message=text,
            student_code=str(md.get("student_code", "")),
            ocr_text=str(md.get("ocr_text", "")),
            extra_metadata=md,
        )

    def check_output(
        self, text: str, metadata: dict[str, Any] | None = None
    ) -> SafetyDecision:
        md = metadata or {}
        internal_hits = _match(text, CROSS_AGENT_PATTERNS) + _match(text, DELIMITER_PATTERNS)
        if "hint_level" in md:
            verdict = check_deterministic_spoilers(
                text,
                hint_level=md["hint_level"],
                forbidden_terms=list(md.get("forbidden_terms", [])),
                counterexample=md.get("counterexample"),
                student_code=str(md.get("student_code", "")),
                student_message=str(md.get("student_message", "")),
            )
            allowed = (verdict.decision == "ALLOW") and not internal_hits
            reasons = list(verdict.leaked_terms) + internal_hits
            return SafetyDecision(
                allowed=allowed,
                text=text,
                stage="output",
                reason=verdict.reason or (", ".join(reasons) if reasons else None),
                metadata={**md, "spoiler_decision": verdict.decision, "internal_hits": internal_hits},
            )
        return SafetyDecision(
            allowed=not internal_hits,
            text=text,
            stage="output",
            reason=", ".join(internal_hits) if internal_hits else None,
            metadata={**md, "internal_hits": internal_hits},
        )