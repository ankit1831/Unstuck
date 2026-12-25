from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import httpx
import pytest

from services.api.app import create_app
from services.council.schemas import CouncilInput, CouncilResult
from services.verification.leetcode_adapter import (
    detect_submission_mode,
    prepare_submission_for_verification,
    wrap_leetcode_submission,
)

INCOMPLETE_ADDITIVE_CPP = """class Solution {
public:
    bool solve(int i, string num, int prev) {
        if (i == num.size()) {
            return true;
        }
        if (i > num.size()) {
            return false;
        }
        int curr = 0;
        for (int j = i; j < num.size(); j++) {
            curr = curr * 10 + num[j];
            if (prev + curr)
                solve(i + 1, num, )
        }
    }

    bool isAdditiveNumber(string num) {
"""

COMPLETE_ADDITIVE_CPP = """class Solution {
public:
    bool dfs(long long a, long long b, const string& s) {
        if (s.empty()) return true;
        if (a + b > 0 && s[0] == '0') return false;
        for (int i = 1; i <= min((int)s.size(), 18); ++i) {
            if (a + b == stoll(s.substr(0, i))) {
                if (dfs(b, a + b, s.substr(i))) return true;
            }
        }
        return false;
    }

    bool isAdditiveNumber(string num) {
        int n = num.size();
        for (int i = 1; i < min(n - 1, 18); ++i) {
            for (int j = i + 1; j < min(n, i + 18); ++j) {
                if (i > 1 && num[0] == '0') break;
                if (j - i > 1 && num[i] == '0') continue;
                if (dfs(stoll(num.substr(0, i)), stoll(num.substr(i, j - i)), num.substr(j)))
                    return true;
            }
        }
        return false;
    }
};
"""

ADDITIVE_STATEMENT = (
    "An additive number is a string whose digits can form an additive sequence with at least "
    "three numbers where each subsequent number is the sum of the preceding two. "
    "Example 1: '112358' -> true. Example 2: '199100199' -> true. Constraints: 1 <= num.length <= 35."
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


def test_incomplete_cpp_leetcode_draft_fast_paths_locally():
    analysis = detect_submission_mode("cpp", INCOMPLETE_ADDITIVE_CPP)
    assert analysis.mode == "leetcode_incomplete"
    assert analysis.ready_for_verification is False
    assert any("comma" in issue.lower() for issue in analysis.issues)
    assert any("unclosed" in issue.lower() for issue in analysis.issues)

    prep = prepare_submission_for_verification("cpp", INCOMPLETE_ADDITIVE_CPP, ADDITIVE_STATEMENT, "custom_problem")
    assert prep.precheck_report is not None
    assert prep.precheck_report["verdict"] == "runtime_or_compile_error"
    assert "incomplete_syntax" in prep.precheck_report["fault_tags"]


def test_complete_cpp_leetcode_picks_entry_method_and_wraps_cleanly():
    prep = prepare_submission_for_verification("cpp", COMPLETE_ADDITIVE_CPP, ADDITIVE_STATEMENT, "custom_problem")
    assert prep.precheck_report is None
    assert prep.analysis.mode == "leetcode"
    assert prep.analysis.signature is not None
    assert prep.analysis.signature.method_name == "isAdditiveNumber"
    assert prep.analysis.signature.return_type == "bool"
    assert prep.effective_problem.startswith("lc_isAdditiveNumber_")
    assert "int main()" in prep.wrapped_code
    assert "_lc_sol.isAdditiveNumber(_lc_arg0)" in prep.wrapped_code
    assert "json.dumps" in prep.effective_statement


@pytest.mark.skipif(shutil.which("g++") is None, reason="g++ not installed locally")
def test_wrapped_cpp_additive_number_compiles_and_executes_locally():
    analysis = detect_submission_mode("cpp", COMPLETE_ADDITIVE_CPP)
    assert analysis.signature is not None
    wrapped = wrap_leetcode_submission("cpp", COMPLETE_ADDITIVE_CPP, analysis.signature)
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "sol.cpp"
        exe = Path(td) / "sol.exe"
        src.write_text(wrapped, encoding="utf-8")
        subprocess.run(["g++", "-std=c++17", str(src), "-o", str(exe)], check=True, capture_output=True, text=True)
        run = subprocess.run(
            [str(exe)],
            input='["112358"]\n["199100199"]\n["1023"]\n',
            check=True,
            capture_output=True,
            text=True,
        )
        assert run.stdout.strip().splitlines() == ["true", "true", "false"]


def test_wrapped_python_leetcode_twosum_executes_json_lines():
    py_code = (
        "class Solution:\n"
        "    def _helper(self, x):\n"
        "        return x\n"
        "    def twoSum(self, nums: List[int], target: int) -> List[int]:\n"
        "        seen = {}\n"
        "        for i, x in enumerate(nums):\n"
        "            need = target - x\n"
        "            if need in seen:\n"
        "                return [seen[need], i]\n"
        "            seen[x] = i\n"
        "        return []\n"
    )
    analysis = detect_submission_mode("python", py_code)
    assert analysis.mode == "leetcode"
    assert analysis.signature is not None
    assert analysis.signature.method_name == "twoSum"
    wrapped = wrap_leetcode_submission("python", py_code, analysis.signature)

    run = subprocess.run(
        [sys.executable, "-c", wrapped],
        input='[[2, 7, 11, 15], 9]\n[[3, 2, 4], 6]\n',
        check=True,
        capture_output=True,
        text=True,
    )
    assert run.stdout.strip().splitlines() == ["[0,1]", "[1,2]"]


def test_design_class_and_missing_statement_route_safely():
    design_py = (
        "class LRUCache:\n"
        "    def __init__(self, cap: int):\n"
        "        self.cap = cap\n"
        "    def get(self, key: int) -> int:\n"
        "        return -1\n"
    )
    a_design = detect_submission_mode("python", design_py)
    assert a_design.mode == "leetcode_design"
    assert a_design.ready_for_verification is False

    prep_no_stmt = prepare_submission_for_verification(
        "cpp",
        COMPLETE_ADDITIVE_CPP,
        "Analyze the student's code carefully against standard competitive programming correctness.",
        "custom_problem",
    )
    assert prep_no_stmt.precheck_report is not None
    assert "missing_problem_statement" in prep_no_stmt.precheck_report["fault_tags"]


def test_stream_session_routes_incomplete_and_complete_leetcode_properly():
    seen_verify: list[dict[str, Any]] = []
    seen_council_code: list[str] = []

    async def fake_verify(**kwargs):
        seen_verify.append(kwargs)
        return {
            "verdict": "wrong_answer",
            "verified_bug": True,
            "fault_tags": ["logic_bug"],
            "summary": "Failed on additive test case.",
            "counterexample": {
                "stdin": '["199100199"]',
                "oracle_expected": "true",
                "student_actual": "false",
                "exit_code": 0,
            },
        }

    async def fake_council(ci: CouncilInput, **_kwargs):
        seen_council_code.append(ci.student_code)
        return CouncilResult(
            case_id=ci.case_id,
            student_message="Check your base case and function arguments.",
            hint_level=ci.requested_hint_level,
            verdict=str(ci.verification_report.get("verdict")),
            verified_bug=bool(ci.verification_report.get("verified_bug")),
            guard_enabled=True,
            guard_decision="ALLOW",
            attempts_used=1,
            latency_ms=10.0,
        )

    app = create_app(verify_fn=fake_verify, council_fn=fake_council)

    async def _run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            r_inc = await c.post(
                "/api/session/stream",
                json={
                    "language": "cpp",
                    "problem": "custom_problem",
                    "statement": ADDITIVE_STATEMENT,
                    "student_code": INCOMPLETE_ADDITIVE_CPP,
                    "student_message": "Why won't this run?",
                    "requested_hint_level": 1,
                },
            )
            f_inc = next(d for e, d in _parse_sse(r_inc.text) if e == "final_result")

            r_ok = await c.post(
                "/api/session/stream",
                json={
                    "language": "cpp",
                    "problem": "custom_problem",
                    "statement": ADDITIVE_STATEMENT,
                    "student_code": COMPLETE_ADDITIVE_CPP,
                    "student_message": "Check my solution.",
                    "requested_hint_level": 2,
                },
            )
            f_ok = next(d for e, d in _parse_sse(r_ok.text) if e == "final_result")
            return f_inc, f_ok

    f_inc, f_ok = asyncio.run(_run())
    assert f_inc["verify_source"] == "local_precheck"
    assert "incomplete_syntax" in f_inc["public_report"]["fault_tags"]

    assert f_ok["verify_source"] == "live_sandbox"
    assert f_ok["public_report"]["submission_mode"] == "leetcode"
    assert f_ok["public_report"]["entry_method"] == "isAdditiveNumber(num)"
    assert len(seen_verify) == 1
    assert "int main()" in seen_verify[0]["code"]
    assert seen_verify[0]["problem"].startswith("lc_isAdditiveNumber_")
    # Tutor MUST receive the original unwrapped class Solution (no generated JSON driver).
    assert "_lc_split_array" not in seen_council_code[1]
    assert "class Solution" in seen_council_code[1]


def test_stream_session_timeout_returns_fallback_instead_of_hanging(monkeypatch):
    import services.api.app as app_mod

    monkeypatch.setattr(app_mod, "VERIFY_TIMEOUT_S", 0.05)

    async def slow_verify(**_kwargs):
        await asyncio.sleep(1.0)
        return {"verdict": "passed", "verified_bug": False}

    async def fake_council(ci: CouncilInput, **_kwargs):
        return CouncilResult(
            case_id=ci.case_id,
            student_message="Verification timed out — let's inspect your logic manually.",
            hint_level=ci.requested_hint_level,
            verdict=str(ci.verification_report.get("verdict")),
            verified_bug=False,
            guard_enabled=True,
            guard_decision="ALLOW",
            attempts_used=1,
            latency_ms=5.0,
        )

    app = create_app(verify_fn=slow_verify, council_fn=fake_council)

    async def _run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            r = await c.post(
                "/api/session/stream",
                json={
                    "language": "python",
                    "problem": "slow_test",
                    "statement": "Read an int and print it.",
                    "student_code": "print(input())\n",
                    "student_message": "Check this",
                    "requested_hint_level": 1,
                },
            )
            return next(d for e, d in _parse_sse(r.text) if e == "final_result")

    fin = asyncio.run(_run())
    assert fin["verify_source"] == "timeout_fallback"
    assert "verification_timeout" in fin["public_report"]["fault_tags"]