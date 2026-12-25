from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

from services.api.app import create_app
from services.council.schemas import CouncilInput, CouncilResult
from services.verification.leetcode_adapter import detect_submission_mode
from services.vision.ocr import strip_code_fences

UNICODE_PALINDROME_CPP = """class Solution {
public:
    string longestPalindrome(string s) {
        int st = 0, e = s.size() - 1;
        while (st ≤ e) {
            if (s[st] ≠ s[e]) break;
            st++; e--;
        }
        return s;
    }
};
"""

CLEAN_PALINDROME_CPP = UNICODE_PALINDROME_CPP.replace("≤", "<=").replace("≠", "!=")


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


def test_strip_code_fences_normalizes_unicode_operators():
    raw = "```cpp\nwhile (st ≤ e && a ≠ b && x ≥ y) { z = x − 1; }\n```"
    assert strip_code_fences(raw) == "while (st <= e && a != b && x >= y) { z = x - 1; }"


def test_unicode_operators_caught_locally_in_cpp():
    analysis = detect_submission_mode("cpp", UNICODE_PALINDROME_CPP)
    assert analysis.mode == "leetcode_incomplete"
    assert analysis.ready_for_verification is False
    assert any("≤" in issue and "<=" in issue for issue in analysis.issues)
    assert any("≠" in issue and "!=" in issue for issue in analysis.issues)


def test_stream_infers_problem_only_when_statement_blank():
    infer_calls = {"n": 0}
    seen_statements: list[str] = []

    async def fake_infer(lang: str, code: str, method_name: str) -> dict[str, Any]:
        infer_calls["n"] += 1
        assert lang == "cpp" and method_name == "longestPalindrome"
        return {
            "confident": True,
            "problem_id": "lc_longest_palindrome",
            "title": "Longest Palindromic Substring",
            "statement": "Given a string s, return the longest palindromic substring in s.",
        }

    async def fake_verify(**kwargs):
        seen_statements.append(kwargs["statement"])
        return {"verdict": "wrong_answer", "verified_bug": True, "summary": "Failed test."}

    async def fake_council(ci: CouncilInput, **_kwargs):
        return CouncilResult(
            case_id=ci.case_id,
            student_message="Look at how you check palindromes.",
            hint_level=ci.requested_hint_level,
            verdict=str(ci.verification_report.get("verdict")),
            verified_bug=True,
            guard_enabled=True,
            guard_decision="ALLOW",
            attempts_used=1,
            latency_ms=5.0,
        )

    app = create_app(infer_fn=fake_infer, verify_fn=fake_verify, council_fn=fake_council)

    async def _run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            r1 = await c.post(
                "/api/session/stream",
                json={
                    "language": "cpp",
                    "problem": "custom_problem",
                    "statement": "",
                    "student_code": CLEAN_PALINDROME_CPP,
                    "student_message": "Check my code",
                    "requested_hint_level": 1,
                },
            )
            ev1 = _parse_sse(r1.text)
            inferred_ev = next((d for e, d in ev1 if e == "problem_inferred"), None)

            r2 = await c.post(
                "/api/session/stream",
                json={
                    "language": "cpp",
                    "problem": "lc_longest_palindrome",
                    "statement": "Given a string s, return the longest palindromic substring in s.",
                    "student_code": CLEAN_PALINDROME_CPP,
                    "student_message": "Updated my code",
                    "requested_hint_level": 1,
                },
            )
            ev2 = _parse_sse(r2.text)
            inferred_ev2 = next((d for e, d in ev2 if e == "problem_inferred"), None)
            return inferred_ev, inferred_ev2

    ev1, ev2 = asyncio.run(_run())
    assert ev1 is not None and ev1["title"] == "Longest Palindromic Substring"
    assert ev2 is None
    assert infer_calls["n"] == 1
    assert "longest palindromic substring" in seen_statements[0].lower()