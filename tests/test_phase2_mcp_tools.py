from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.mcp.tools import (
    generate_code_mutants_tool,
    profile_complexity_tool,
    run_code_tool,
    verify_submission_tool,
)
from services.verification.harnesses import FUZZER_HARNESS
from services.verification.pipeline import FuzzerModule, OracleModule, OracleStore

SUFFIX_ORACLE = """
def validate(raw: str) -> bool:
    text = raw.replace("\\r\\n", "\\n").removesuffix("\\n")
    return bool(text) and "\\n" not in text and text == text.strip()

def solve(raw: str) -> str:
    return raw.strip().removesuffix(".py")
"""


def _local_py_runner(language: str, code: str, stdin: str = "", time_limit: int = 5, memory_limit: int = 256) -> dict:
    assert language == "python"
    proc = subprocess.run(
        [sys.executable, "-c", code],
        input=stdin,
        text=True,
        capture_output=True,
        timeout=time_limit,
    )
    return {
        "status": "success" if proc.returncode == 0 else "error",
        "exit_code": proc.returncode,
        "output": proc.stdout,
        "error": proc.stderr,
        "time": "0.01",
    }


class _FakeOracleAgent:
    def __init__(self, should_fail: bool = False) -> None:
        self.should_fail = should_fail
        self.calls = 0

    async def run(self, prompt: str):
        self.calls += 1
        if self.should_fail:
            raise RuntimeError("simulated upstream 503")
        return SimpleNamespace(
            output=OracleModule(python_code=SUFFIX_ORACLE, notes="whitespace-safe suffix"),
            response=SimpleNamespace(model_name="fake-oracle", failed_attempts=[]),
        )


class _FakeFuzzerAgent:
    def __init__(self, python_code: str) -> None:
        self._code = python_code

    async def run(self, prompt: str):
        return SimpleNamespace(
            output=FuzzerModule(python_code=self._code, strategy="targeted suffix"),
            response=SimpleNamespace(model_name="fake-fuzzer", failed_attempts=[]),
        )


def test_run_code_tool_caps_and_truncates_errors():
    def fake_runner(language, code, stdin="", time_limit=5, memory_limit=256):
        return {
            "status": "error",
            "exit_code": 1,
            "output": "hi\r\n",
            "error": "E" * 1500,
            "time": "0.12",
        }

    out = run_code_tool("python", "print('hi')", runner=fake_runner)
    assert out["output"] == "hi"
    assert len(out["error"]) == 1000
    assert out["exit_code"] == 1

    with pytest.raises(ValueError, match="Unsupported language"):
        run_code_tool("rust", "fn main(){}", runner=fake_runner)
    with pytest.raises(ValueError, match="time_limit"):
        run_code_tool("python", "print(1)", time_limit=30, runner=fake_runner)
    with pytest.raises(ValueError, match="memory_limit"):
        run_code_tool("python", "print(1)", memory_limit=1024, runner=fake_runner)


def test_generate_code_mutants_tool_bounds_and_output():
    res = generate_code_mutants_tool(
        "python",
        "x = int(input())\nprint(x // 2)\n",
        base_id="half",
        max_mutants=2,
    )
    assert res["count"] >= 1
    assert any(m["operator"] == "AOR_floordiv_to_div" for m in res["mutants"])

    with pytest.raises(ValueError, match="max_mutants"):
        generate_code_mutants_tool("python", "print(1)", max_mutants=20)


def test_profile_complexity_tool_success_and_insufficient_samples():
    quad_code = (
        "n = int(input())\n"
        "s = 0\n"
        "for i in range(n):\n"
        "    for j in range(n):\n"
        "        s += 1\n"
        "print(s)\n"
    )
    inputs = [{"n": n, "stdin": f"{n}\n"} for n in (10, 20, 40, 80)]
    res = profile_complexity_tool("python", quad_code, inputs, max_n=100_000, runner=_local_py_runner)
    assert res["ok"] is True
    assert res["valid_count"] == 4
    assert res["profile"]["predicted_big_o"] == "O(n^2)"
    assert res["profile"]["tle_risk"] is True

    def failing_runner(language, code, stdin="", time_limit=5):
        return {"status": "error", "exit_code": 1, "output": "", "error": "boom"}

    bad = profile_complexity_tool("python", quad_code, inputs, runner=failing_runner)
    assert bad["ok"] is False
    assert bad["error"] == "insufficient_valid_samples"
    assert bad["profile"] is None

    with pytest.raises(ValueError, match="scaling_inputs"):
        profile_complexity_tool("python", quad_code, [{"n": 10, "stdin": "10\n"}], runner=_local_py_runner)


def test_verify_submission_tool_returns_report_and_handles_oracle_failure(tmp_path: Path):
    store = OracleStore(tmp_path / "oracles.json")
    o_agent = _FakeOracleAgent()
    f_agent = _FakeFuzzerAgent("def generate_tests(seed=42):\n    return ['script.pypy', 'ok.py']\n")

    def hybrid_runner(language: str, code: str, stdin: str = "", time_limit: int = 5) -> dict:
        if code == FUZZER_HARNESS:
            return _local_py_runner(language, code, stdin=stdin, time_limit=time_limit)
        return _local_py_runner(language, code, stdin=stdin, time_limit=time_limit)

    res1 = asyncio.run(
        verify_submission_tool(
            language="python",
            problem="strip_py_suffix",
            statement="Strip single .py suffix.",
            code="print(input().strip().rstrip('.py'))",
            oracle_store=store,
            oracle_chain=[o_agent],
            fuzzer_chain=[f_agent],
            runner=hybrid_runner,
        )
    )
    assert res1["verdict"] == "wrong_answer"
    assert res1["verified_bug"] is True
    assert "rstrip_set_trap" in res1["fault_tags"]
    assert res1["counterexample"]["stdin"] == "script.pypy"
    assert "Verdict: wrong_answer" in res1["council_context"]
    assert o_agent.calls == 1

    # Second call reuses cached oracle
    res2 = asyncio.run(
        verify_submission_tool(
            language="python",
            problem="strip_py_suffix",
            statement="Strip single .py suffix.",
            code="print(input().strip().removesuffix('.py'))",
            oracle_store=store,
            oracle_chain=[o_agent],
            fuzzer_chain=[f_agent],
            runner=hybrid_runner,
        )
    )
    assert res2["verdict"] == "passed"
    assert res2["evidence_metadata"]["oracle_cache_hit"] is True
    assert o_agent.calls == 1

    # Oracle generation crash returns verification_error instead of raising
    err_res = asyncio.run(
        verify_submission_tool(
            language="python",
            problem="new_prob",
            statement="Some statement.",
            code="print(1)",
            oracle_store=store,
            oracle_chain=[_FakeOracleAgent(should_fail=True)],
            fuzzer_chain=[f_agent],
            runner=hybrid_runner,
        )
    )
    assert err_res["verdict"] == "verification_error"
    assert err_res["verified_bug"] is False
    assert "pipeline_oracle_generation_failed" in err_res["fault_tags"]