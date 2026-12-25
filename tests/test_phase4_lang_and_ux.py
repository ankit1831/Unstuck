from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

from services.api.app import compute_submission_fingerprint, create_app
from services.council.agents import (
    JUDGE_INSTRUCTIONS,
    build_strategist_prompt,
    build_tutor_prompt,
)
from services.council.schemas import (
    CouncilInput,
    CouncilResult,
    DiagnosisNote,
    HintPlan,
    InjectionCheckResult,
)
from services.verification.lang_detect import (
    detect_language,
    normalize_language_hint,
    resolve_submission_language,
)


def _parse_sse(raw_text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    cur_event = "message"
    data_lines: list[str] = []
    for line in raw_text.replace("\r\n", "\n").splitlines() + [""]:
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            cur_event = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].lstrip())
        elif line == "":
            if data_lines:
                events.append((cur_event, json.loads("\n".join(data_lines))))
            cur_event = "message"
            data_lines = []
    return events


def test_detect_language_covers_all_registry_languages_and_unicode_cpp():
    py_lc = (
        "class Solution:\n"
        "    def twoSum(self, nums: List[int], target: int) -> List[int]:\n"
        "        seen = {}\n"
        "        for i, x in enumerate(nums):\n"
        "            if target - x in seen:\n"
        "                return [seen[target - x], i]\n"
        "            seen[x] = i\n"
    )
    assert detect_language(py_lc).language == "python"
    assert detect_language("x = int(input())\nprint(x * 2)\n").language == "python"

    # C++ with Unicode ≤ and ≠ inside class Solution
    cpp_unicode = (
        "class Solution {\n"
        "public:\n"
        "    string longestPalindrome(string s) {\n"
        "        int st = 0, e = (int)s.size() - 1;\n"
        "        while (st ≤ e) {\n"
        "            if (s[st] ≠ s[e]) break;\n"
        "            st++; e--;\n"
        "        }\n"
        "        return s;\n"
        "    }\n"
        "};\n"
    )
    d_cpp = detect_language(cpp_unicode)
    assert d_cpp.language == "cpp" and d_cpp.runnable is True and d_cpp.confidence == "high"

    java_lc = (
        "class Solution {\n"
        "    public int[] twoSum(int[] nums, int target) {\n"
        "        return new int[]{0, 1};\n"
        "    }\n"
        "}\n"
    )
    assert detect_language(java_lc).language == "java"
    assert detect_language('public class Main { public static void main(String[] args) { System.out.println("hi"); } }').language == "java"

    sql = "DELETE FROM Person WHERE id NOT IN (SELECT MIN(id) FROM Person GROUP BY email);"
    d_sql = detect_language(sql)
    assert d_sql.language == "sql" and d_sql.runnable is False

    assert detect_language("const fn = (a) => console.log(a === 1);").language == "javascript"
    assert detect_language("const x: number[] = [];").language == "typescript"
    assert detect_language('#include <stdio.h>\nint main() { int x; scanf("%d", &x); printf("%d", x); return 0; }').language == "c"
    assert detect_language('package main\nimport "fmt"\nfunc main() { fmt.Println("hi") }').language == "go"
    assert detect_language('fn main() { println!("hi"); }').language == "rust"

    assert detect_language("").language == "unknown"
    assert detect_language("   \n\t  ").language == "unknown"
    assert detect_language("hello world foobar").language == "unknown"

    assert normalize_language_hint("C++") == "cpp"
    assert normalize_language_hint("py") == "python"
    assert normalize_language_hint("JS") == "javascript"
    assert normalize_language_hint("ts") == "typescript"
    assert normalize_language_hint(None) == "auto"


def test_resolve_submission_language_mismatch_and_auto():
    cpp_code = "class Solution {\npublic:\n    string f(string s) { return s; }\n};\n"

    eff_auto, det_auto, mismatch_auto = resolve_submission_language("auto", cpp_code)
    assert eff_auto == "cpp" and det_auto.language == "cpp" and mismatch_auto is False

    eff_py, det_py, mismatch_py = resolve_submission_language("python", cpp_code)
    assert eff_py == "python" and det_py.language == "cpp" and mismatch_py is True

    eff_ok, _det_ok, mismatch_ok = resolve_submission_language("cpp", cpp_code)
    assert eff_ok == "cpp" and mismatch_ok is False


def test_api_verify_and_stream_autodetect_sql_mismatch_and_lang_switch():
    cpp_unicode = (
        "class Solution {\n"
        "public:\n"
        "    string longestPalindrome(string s) {\n"
        "        int st = 0, e = (int)s.size() - 1;\n"
        "        while (st ≤ e) {\n"
        "            if (s[st] ≠ s[e]) break;\n"
        "            st++; e--;\n"
        "        }\n"
        "        return s;\n"
        "    }\n"
        "};\n"
    )
    sql_code = "DELETE FROM Person WHERE id NOT IN (SELECT MIN(id) FROM Person GROUP BY email);"
    council_calls = {"n": 0}
    seen_langs: list[str] = []

    async def fake_council(ci: CouncilInput, **_kwargs):
        council_calls["n"] += 1
        seen_langs.append(ci.language)
        return CouncilResult(
            case_id=ci.case_id,
            student_message="Let's check that blocker together.",
            hint_level=ci.requested_hint_level,
            verdict=str(ci.verification_report.get("verdict")),
            verified_bug=bool(ci.verification_report.get("verified_bug")),
            guard_enabled=True,
            guard_decision="ALLOW",
            attempts_used=1,
            latency_ms=5.0,
        )

    app = create_app(council_fn=fake_council)

    async def _run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            # 1. /api/verify auto-detects C++ and catches Unicode ≤/≠ locally (0 council calls)
            v_cpp = await c.post(
                "/api/verify",
                json={"language": "auto", "student_code": cpp_unicode, "statement": "Longest palindrome."},
            )
            # 2. /api/verify auto-detects SQL -> unsupported_language fast-path
            v_sql = await c.post(
                "/api/verify",
                json={"language": "auto", "student_code": sql_code, "statement": "Delete duplicate emails."},
            )
            # 3. /api/verify with explicit python on C++ -> language_mismatch
            v_mis = await c.post(
                "/api/verify",
                json={"language": "python", "student_code": cpp_unicode, "statement": "Longest palindrome."},
            )
            # 4. Stream with wrong language ("python"), then switch SAME code to "cpp" with skip_verification=True
            r1 = await c.post(
                "/api/session/stream",
                json={
                    "language": "python",
                    "student_code": cpp_unicode,
                    "statement": "Longest palindrome.",
                    "student_message": "Why is this failing?",
                    "requested_hint_level": 1,
                },
            )
            ev1 = _parse_sse(r1.text)
            f1 = next(d for e, d in ev1 if e == "final_result")
            sid = f1["session_id"]

            r2 = await c.post(
                "/api/session/stream",
                json={
                    "session_id": sid,
                    "language": "cpp",
                    "student_code": cpp_unicode,
                    "statement": "Longest palindrome.",
                    "student_message": "Now I switched to C++",
                    "requested_hint_level": 1,
                    "skip_verification": True,
                },
            )
            ev2 = _parse_sse(r2.text)
            f2 = next(d for e, d in ev2 if e == "final_result")

            # 5. Stream SQL code directly without Pydantic ValidationError
            r_sql = await c.post(
                "/api/session/stream",
                json={
                    "language": "auto",
                    "student_code": sql_code,
                    "statement": "Delete duplicate emails.",
                    "student_message": "Check my SQL query",
                    "requested_hint_level": 1,
                },
            )
            f_sql = next(d for e, d in _parse_sse(r_sql.text) if e == "final_result")

            # 6. /api/detect-language endpoint
            d_ep = await c.post("/api/detect-language", json={"code": sql_code})
            return v_cpp.json(), v_sql.json(), v_mis.json(), f1, f2, f_sql, d_ep.json()

    v_cpp, v_sql, v_mis, f1, f2, f_sql, d_ep = asyncio.run(_run())

    assert v_cpp["effective_language"] == "cpp"
    assert v_cpp["detected_language"] == "cpp"
    assert v_cpp["fingerprint"] == compute_submission_fingerprint("cpp", cpp_unicode, "Longest palindrome.")
    assert v_cpp["source"] == "local_precheck"
    assert "≤" in v_cpp["public_report"]["summary"] or "Non-ASCII" in v_cpp["public_report"]["summary"]

    assert v_sql["effective_language"] == "sql"
    assert "unsupported_language" in v_sql["public_report"]["fault_tags"]

    assert v_mis["language_mismatch"] is True
    assert "language_mismatch" in v_mis["public_report"]["fault_tags"]
    assert v_mis["public_report"]["suggested_language"] == "cpp"

    # Switching python -> cpp invalidated stale report even with skip_verification=True and KEPT conversation history!
    assert "language_mismatch" in f1["public_report"]["fault_tags"]
    assert "language_mismatch" not in f2["public_report"]["fault_tags"]
    assert f2["effective_language"] == "cpp"
    assert f2["hint"]["history_turns"] == 2  # preserved across language dropdown fix!

    assert f_sql["effective_language"] == "sql"
    assert "unsupported_language" in f_sql["public_report"]["fault_tags"]
    assert d_ep["language"] == "sql" and d_ep["runnable"] is False

    # Only the 3 stream calls touched Council; all 3 /api/verify calls made 0 Council calls
    assert council_calls["n"] == 3
    assert seen_langs == ["python", "cpp", "sql"]


def test_tutor_tone_prompts_and_relaxed_judge_instructions():
    ci_simple = CouncilInput(
        problem="longest_palindrome",
        language="cpp",
        statement="Return longest palindromic substring.",
        student_code="while (st ≤ e) {}",
        student_message="Help me",
        requested_hint_level=1,
        tutor_tone="simple",
        verification_report={
            "verdict": "runtime_or_compile_error",
            "verified_bug": True,
            "fault_tags": ["incomplete_syntax"],
            "summary": "Non-ASCII operator ≤ found.",
        },
    )
    diag = DiagnosisNote(
        has_bug=True,
        root_cause_summary="Unicode <= operator",
        misconception="Rich-text paste",
        key_concept="ASCII operators",
        forbidden_reveal_terms=[],
    )
    plan = HintPlan(
        target_level=1,
        pedagogical_goal="Point out Unicode operator",
        what_to_reveal="Line uses Unicode ≤",
        question_angle="Ask if they see non-ASCII <= symbol",
    )
    inj = InjectionCheckResult()

    p_tutor_simple = build_tutor_prompt(ci_simple, plan, [], inj)
    p_strat_simple = build_strategist_prompt(ci_simple, diag, inj)
    assert "TONE DIRECTIVE (simple)" in p_tutor_simple
    assert "EXACTLY ONE" in p_tutor_simple
    assert "SETUP/SYNTAX BLOCKER (incomplete_syntax)" in p_tutor_simple
    assert "TONE DIRECTIVE (simple)" in p_strat_simple

    ci_std = ci_simple.model_copy(update={"tutor_tone": "standard"})
    p_tutor_std = build_tutor_prompt(ci_std, plan, [], inj)
    assert "TONE DIRECTIVE (standard)" in p_tutor_std
    assert "TONE DIRECTIVE (simple)" not in p_tutor_std

    assert "syntax error" in JUDGE_INSTRUCTIONS.lower()
    assert "unicode operator" in JUDGE_INSTRUCTIONS.lower()
    assert "wrong language" in JUDGE_INSTRUCTIONS.lower()
    assert "allow" in JUDGE_INSTRUCTIONS.lower()
