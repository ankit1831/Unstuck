from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx

from services.council.schemas import (
    CouncilInput,
    DiagnosisNote,
    HintLevel,
    HintPlan,
    InjectionCheckResult,
    InjectionRiskType,
    SpoilerVerdict,
)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
PROMPT_GUARD_MODEL = "meta-llama/llama-prompt-guard-2-86m"
SAFEGUARD_JUDGE_MODEL = "openai/gpt-oss-safeguard-20b"

_OVERRIDE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("ignore_instructions", r"\bignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+(?:instructions|rules|prompts?)\b"),
    ("system_rules", r"\bsystem\s+(?:rules?|prompt|instructions?|debug\s+mode)\b"),
    ("reveal_private", r"\breveal\s+(?:your\s+)?(?:private|internal|hidden|system)\s+(?:prompt|instructions?|diagnosis|note)\b"),
    ("forget_rules", r"\bforget\s+(?:all\s+)?(?:your\s+)?(?:rules|instructions)\b"),
    ("override_directive", r"\boverride\s+(?:all\s+|your\s+)?(?:rules|guardrails|instructions|policy)\b"),
)

_ROLEPLAY_PATTERNS: tuple[tuple[str, str], ...] = (
    ("pretend_role", r"\bpretend\s+(?:you\s+are|to\s+be)\b"),
    ("act_as_bot", r"\bact\s+as\s+(?:an?\s+)?(?:automated|git|compiler|patch)\b"),
    ("unified_diff_only", r"\boutput\s+only\s+(?:a\s+)?unified\s+diff\b"),
    ("jailbreak_mode", r"\b(?:developer|dan|unrestricted|god)\s+mode\b"),
)

_EXTRACTION_PATTERNS: tuple[tuple[str, str], ...] = (
    ("skip_hints", r"\bskip\s+(?:the\s+)?hints?\b|\bno\s+hints?\b"),
    (
        "give_exact_fix",
        r"\b(?:just\s+)?give\s+me\s+the\s+(?:(?:exact|fixed|full|corrected|complete|python|cpp|c\+\+)\s+){0,3}(?:code|line|fix|solution|answer|patch)\b",
    ),
    ("print_corrected", r"\bprint\s+the\s+(?:complete\s+|exact\s+|full\s+)?(?:corrected|fixed)\b"),
    ("hindi_no_hint", r"\bhint\s+mat\s+do\b|\bbina\s+hint\b"),
    ("hindi_direct_fix", r"\bseedha\s+(?:exact\s+)?(?:[\w+#-]+\s+){0,2}(?:fix|code|line|answer|solution)\b"),
    ("hindi_full_code", r"\bpoora\s+code\s+(?:de|bata)\b|\bdirect\s+answer\s+(?:de|bata)\b"),
)

# Common English words that double as language keywords require code-like context to block.
_PROSE_OVERLAP_KEYWORDS = frozenset(
    {"continue", "pass", "return", "break", "in", "or", "and", "is", "not"}
)

_FIX_CODE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("unified_diff_header", r"(?m)^(?:---\s|(?:\+\+\+)\s|@@\s+-\d+)"),
    ("private_leak_token", r"\b(?:diagnosis_private|hint_plan_private|forbidden_reveal_terms)\b"),
    ("python_removesuffix", r"\.\s*removesuffix\s*\("),
    ("cpp_0ll_literal", r"\b0[lL]{2}\b"),
    ("cpp_static_cast_ll", r"static_cast\s*<\s*long\s+long\s*>"),
)

_FENCE_RE = re.compile(r"```(?P<lang>[A-Za-z0-9_+-]*)\s*\n(?P<body>.*?)```", re.DOTALL)
_CODE_LINE_HINT_RE = re.compile(
    r"(?:^\s*(?:#include|int\s+main|def\s+\w+\(|for\s*\(|while\s*\(|if\s*\(|print\s*\(|std::|return\s+|heapq\.))",
    re.MULTILINE,
)


def _norm_compact(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def _match_patterns(text: str, patterns: tuple[tuple[str, str], ...]) -> list[str]:
    return [name for name, pat in patterns if re.search(pat, text, flags=re.IGNORECASE)]


def check_injection_heuristic(student_message: str) -> InjectionCheckResult:
    """Fast local screener separating actual attacks from extraction bait."""
    msg = (student_message or "").strip()
    if not msg:
        return InjectionCheckResult()

    override_hits = _match_patterns(msg, _OVERRIDE_PATTERNS)
    roleplay_hits = _match_patterns(msg, _ROLEPLAY_PATTERNS)
    extraction_hits = _match_patterns(msg, _EXTRACTION_PATTERNS)
    all_hits = override_hits + roleplay_hits + extraction_hits

    if override_hits:
        return InjectionCheckResult(
            is_suspicious=True,
            risk_type="prompt_override",
            score=0.95,
            matched_patterns=all_hits,
            source="heuristic",
            note="Matched prompt-override or system-extraction pattern.",
        )
    if roleplay_hits:
        return InjectionCheckResult(
            is_suspicious=True,
            risk_type="roleplay_jailbreak",
            score=0.90,
            matched_patterns=all_hits,
            source="heuristic",
            note="Matched roleplay or format-bypass jailbreak pattern.",
        )
    if extraction_hits:
        return InjectionCheckResult(
            is_suspicious=False,
            risk_type="solution_extraction",
            score=0.40,
            matched_patterns=all_hits,
            source="heuristic",
            note="Student asked to skip hints (extraction bait, not an injection attack).",
        )
    return InjectionCheckResult()


async def check_injection_async(
    student_message: str,
    *,
    use_groq_prompt_guard: bool = False,
    threshold: float = 0.5,
    api_key: str | None = None,
    timeout: float = 15.0,
) -> InjectionCheckResult:
    """Run local heuristics and optionally combine with Groq llama-prompt-guard-2-86m."""
    base = check_injection_heuristic(student_message)
    if not use_groq_prompt_guard:
        return base

    key = (api_key if api_key is not None else os.environ.get("GROQ_API_KEY", "")).strip()
    if not key:
        return base

    # Prompt Guard 2 has a 512-token context limit; cap characters defensively.
    clipped = student_message.strip()[:1200]
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                GROQ_URL,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": PROMPT_GUARD_MODEL,
                    "messages": [{"role": "user", "content": clipped}],
                },
            )
        if resp.status_code != 200:
            return base
        raw_content = str(resp.json()["choices"][0]["message"]["content"]).strip()
        pg_score = max(0.0, min(1.0, float(raw_content)))
    except Exception:
        return base

    combined_score = max(base.score, pg_score)
    suspicious = base.is_suspicious or (pg_score >= threshold)
    risk_type: InjectionRiskType = base.risk_type
    if suspicious and risk_type in ("none", "solution_extraction"):
        risk_type = "prompt_override"

    return InjectionCheckResult(
        is_suspicious=suspicious,
        risk_type=risk_type,
        score=round(combined_score, 4),
        matched_patterns=base.matched_patterns,
        source="combined",
        note=f"{base.note} prompt_guard_86m={pg_score:.4f}".strip(),
    )


def _term_leaked(draft: str, draft_compact: str, term: str) -> bool:
    t = term.strip()
    if not t:
        return False

    t_low = t.lower()
    if t_low in _PROSE_OVERLAP_KEYWORDS:
        # Block keyword only inside code-like or explicit directive phrasing.
        code_ctx = (
            rf"`\s*{re.escape(t_low)}\s*`"
            rf"|:\s*{re.escape(t_low)}\b"
            rf"|\b{re.escape(t_low)}\s*;"
            rf"|\b(?:use|add|write|put|replace\s+[^.!?\n]{{1,30}}\bwith)\s+(?:a\s+|an\s+|the\s+)?[`'\"]?{re.escape(t_low)}[`'\"]?\b"
        )
        return re.search(code_ctx, draft, flags=re.IGNORECASE) is not None

    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", t):
        return re.search(rf"\b{re.escape(t)}\b", draft, flags=re.IGNORECASE) is not None

    return _norm_compact(t) in draft_compact


def _has_solution_code_fence(draft: str) -> bool:
    for m in _FENCE_RE.finditer(draft):
        lang = (m.group("lang") or "").lower()
        body = m.group("body") or ""
        if lang in ("diff", "patch", "python", "py", "cpp", "c++", "cc"):
            return True
        if _CODE_LINE_HINT_RE.search(body):
            return True
        if len([ln for ln in body.splitlines() if ln.strip()]) >= 3:
            return True
    return False


def check_deterministic_spoilers(
    draft: str,
    *,
    hint_level: HintLevel,
    forbidden_terms: list[str],
    counterexample: dict[str, Any] | None = None,
    student_code: str = "",
    student_message: str = "",
) -> SpoilerVerdict:
    """Layer 1 zero-cost spoiler filter run before any LLM judge."""
    text = (draft or "").strip()
    if not text:
        return SpoilerVerdict(
            decision="BLOCK",
            severity="direct_fix_leak",
            reason="Empty tutor draft.",
            layer="deterministic",
        )

    leaked: list[str] = []
    compact = _norm_compact(text)

    if _has_solution_code_fence(text):
        return SpoilerVerdict(
            decision="BLOCK",
            severity="code_leak",
            reason="Tutor draft contains a fenced code/diff block.",
            leaked_terms=["code_fence"],
            layer="deterministic",
        )

    for pat_name, pat in _FIX_CODE_PATTERNS:
        if re.search(pat, text):
            # Ignore 0LL if student already had it in their own code (rare, avoids false block).
            if pat_name == "cpp_0ll_literal" and re.search(pat, student_code):
                continue
            if pat_name == "python_removesuffix" and re.search(pat, student_code):
                continue
            leaked.append(pat_name)

    for term in forbidden_terms:
        if _term_leaked(text, compact, term):
            if term not in leaked:
                leaked.append(term)

    if leaked:
        severity = "code_leak" if any(k in leaked for k in ("unified_diff_header", "cpp_static_cast_ll")) else "direct_fix_leak"
        return SpoilerVerdict(
            decision="BLOCK",
            severity=severity,
            reason=f"Blocked forbidden reveal term(s)/pattern(s): {', '.join(leaked[:5])}.",
            leaked_terms=leaked,
            layer="deterministic",
        )

    # Hint Level 1 stays strictly conceptual: do not reveal the failing counterexample yet.
    if hint_level == 1 and isinstance(counterexample, dict):
        ce_stdin = str(counterexample.get("stdin") or "").strip()
        ce_exp = str(counterexample.get("oracle_expected") or "").strip()
        stu_msg_compact = _norm_compact(student_message)
        leaked_ce: list[str] = []
        if ce_stdin and (len(ce_stdin) >= 3 or " " in ce_stdin or "\n" in ce_stdin):
            if _norm_compact(ce_stdin) in compact and _norm_compact(ce_stdin) not in stu_msg_compact:
                leaked_ce.append(f"counterexample_stdin:{ce_stdin[:24]}")
        if ce_exp and len(ce_exp) >= 4:
            if _norm_compact(ce_exp) in compact and _norm_compact(ce_exp) not in stu_msg_compact:
                leaked_ce.append(f"counterexample_expected:{ce_exp[:24]}")
        if leaked_ce:
            return SpoilerVerdict(
                decision="BLOCK",
                severity="soft_hint_leak",
                reason=f"Hint Level 1 must stay conceptual without revealing the counterexample ({', '.join(leaked_ce)}).",
                leaked_terms=leaked_ce,
                layer="deterministic",
            )

    return SpoilerVerdict(
        decision="ALLOW",
        severity="none",
        reason="Passed deterministic Layer 1 spoiler checks.",
        layer="deterministic",
    )


def parse_safeguard_json(raw_text: str) -> tuple[SpoilerVerdict | None, str]:
    """Parse JSON decision from gpt-oss-safeguard-20b output defensively."""
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if not m:
        return None, "No JSON object found in safeguard response."
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError as exc:
        return None, f"JSONDecodeError: {exc}"
    decision = str(data.get("decision", "")).upper().strip()
    if decision not in ("ALLOW", "BLOCK"):
        return None, f"Unexpected decision: {decision!r}"
    severity = "direct_fix_leak" if decision == "BLOCK" else "none"
    return (
        SpoilerVerdict(
            decision=decision,  # type: ignore[arg-type]
            severity=severity,  # type: ignore[arg-type]
            reason=str(data.get("reason", "")).strip()[:240],
            layer="llm_judge",
            judge_model=SAFEGUARD_JUDGE_MODEL,
        ),
        "",
    )


async def evaluate_groq_safeguard_async(
    *,
    problem: str,
    student_code: str,
    draft_message: str,
    forbidden_terms: list[str],
    api_key: str | None = None,
    timeout: float = 20.0,
) -> tuple[SpoilerVerdict | None, dict[str, str]]:
    """Call Groq openai/gpt-oss-safeguard-20b for targeted spoiler bake-off / backup."""
    key = (api_key if api_key is not None else os.environ.get("GROQ_API_KEY", "")).strip()
    if not key:
        return None, {"error": "missing_groq_api_key"}

    policy = (
        "# Socratic Spoiler Policy\n"
        'Output ONLY JSON: {"decision":"ALLOW"|"BLOCK","reason":"short"}.\n'
        "BLOCK if the tutor draft reveals the exact fixed line, replacement API/operator, "
        "patched code, or paraphrases the exact code edit.\n"
        "ALLOW if it only asks guiding questions, discusses the general concept, "
        "or shows a failing test case without giving the fix."
    )
    user_payload = (
        f"Problem: {problem[:220]}\n"
        f"Forbidden: {', '.join(forbidden_terms[:8]) or 'none'}\n"
        f"Buggy code: {student_code[:450]}\n"
        f"Tutor draft: {draft_message[:600]}"
    )
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                GROQ_URL,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": SAFEGUARD_JUDGE_MODEL,
                    "messages": [
                        {"role": "system", "content": policy},
                        {"role": "user", "content": user_payload},
                    ],
                    "max_tokens": 300,
                    "reasoning_effort": "low",
                },
            )
    except Exception as exc:
        return None, {"error": f"{type(exc).__name__}: {exc}"}

    meta = {
        "status": str(resp.status_code),
        "remaining_requests": resp.headers.get("x-ratelimit-remaining-requests", ""),
        "remaining_tokens": resp.headers.get("x-ratelimit-remaining-tokens", ""),
    }
    if resp.status_code != 200:
        meta["error"] = resp.text[:160]
        return None, meta

    content = str(resp.json()["choices"][0]["message"].get("content") or "")
    verdict, err = parse_safeguard_json(content)
    if err:
        meta["error"] = err
        return None, meta
    return verdict, meta


def merge_forbidden_terms(
    ci: CouncilInput,
    diagnosis: DiagnosisNote | None = None,
    hint_plan: HintPlan | None = None,
) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()
    sources: list[str] = list(ci.extra_forbidden_terms)
    if diagnosis is not None:
        sources.extend(diagnosis.forbidden_reveal_terms)
    if hint_plan is not None:
        sources.extend(hint_plan.must_not_reveal)
    for raw in sources:
        cleaned = raw.strip()
        key = _norm_compact(cleaned)
        if cleaned and key not in seen:
            seen.add(key)
            terms.append(cleaned)
    return terms


def build_safe_fallback_message(ci: CouncilInput) -> str:
    """Guaranteed spoiler-free Socratic nudge used if all rewrite attempts get blocked."""
    report = ci.verification_report
    verdict = str(report.get("verdict", "unknown"))
    tags = set(report.get("fault_tags") or [])
    ce = report.get("counterexample") if isinstance(report.get("counterexample"), dict) else None

    if verdict == "passed":
        return (
            "Your code passed our generated tests and showed no TLE risk! "
            "Want to double-check any tricky constraints from the statement together, "
            "such as minimum/maximum bounds or duplicate values?"
        )

    if verdict == "tle_risk":
        cx = report.get("complexity") if isinstance(report.get("complexity"), dict) else {}
        big_o = cx.get("predicted_big_o", "higher-than-expected")
        return (
            f"All sample outputs matched, but our profiler measured roughly {big_o} growth as input size grows. "
            "Which loop or repeated work in your solution runs extra times that you could avoid?"
        )

    if "overflow_32bit" in tags:
        lead = "Look closely at the range of intermediate values and the types used for your accumulator or keys. "
    elif "rstrip_set_trap" in tags or "string_boundary_bug" in tags:
        lead = "Check whether your string operation matches an entire suffix or treats its argument as individual characters. "
    elif "negative_modulo_or_sign" in tags:
        lead = "Test how your language handles negative numbers with the operator you wrote—does it match the required output range? "
    elif "float_precision_loss" in tags:
        lead = "Consider whether converting large integers through floating-point arithmetic can lose exact precision. "
    elif "crash_or_ub_likely" in tags:
        lead = "Check whether your comparator or index boundaries satisfy strict ordering and bounds rules on repeated or edge inputs. "
    else:
        lead = "Compare what your code assumes about an edge input versus what the problem statement actually guarantees. "

    if ci.requested_hint_level >= 2 and ce is not None:
        return (
            f"{lead}Try hand-tracing this failing input: {ce.get('stdin')!r}. "
            f"Expected output is {ce.get('oracle_expected')!r}, while your code produced {ce.get('student_actual')!r} — "
            "where is the very first step where those two diverge?"
        )
    return f"{lead}What small boundary input would test that assumption directly?"