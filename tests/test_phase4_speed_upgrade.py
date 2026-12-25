from __future__ import annotations

import asyncio
import json
import shutil
import time

import httpx
import pytest

from services.api.app import create_app
from services.sandbox.executor import execute_code, resolve_exec_backend
from services.verification.fast_runner import fast_verify_submission
from services.verification.harnesses import check_oracle_ast
from services.verification.leetcode_adapter import prepare_submission_for_verification
from services.verification.pipeline import (
    FAST_PRIMARY_MODEL,
    ORACLE_PRIMARY_MODEL,
    make_fuzzer_chain,
    make_oracle_chain,
)
from services.verification.seed_oracles import SEED_ORACLES, match_seed_oracle


def test_execute_code_local_python_env_strip_and_timeout(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("UNSTUCK_EXEC_BACKEND", "auto")
    monkeypatch.setenv("GEMINI_API_KEY", "super-secret-dummy-key")
    monkeypatch.setenv("GROQ_API_KEY", "super-secret-groq-key")

    assert resolve_exec_backend("python") == "local_python"

    res = execute_code(
        "python",
        "import os; print(os.environ.get('GEMINI_API_KEY', 'MISSING'), os.environ.get('GROQ_API_KEY', 'MISSING'), input())",
        stdin="hello",
        time_limit=5,
    )
    assert res["status"] == "success"
    assert res["exit_code"] == 0
    assert res["backend"] == "local_python"
    assert res["output"].strip() == "MISSING MISSING hello"

    to_res = execute_code("python", "import time; time.sleep(5)", stdin="", time_limit=1)
    assert to_res["status"] == "timeout"
    assert to_res["backend"] == "local_python"


def test_execute_code_remote_delegation(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("UNSTUCK_EXEC_BACKEND", "remote")
    assert resolve_exec_backend("python") == "remote_onlinecompiler"
    assert resolve_exec_backend("cpp") == "remote_onlinecompiler"

    seen: list[tuple[str, str, str, int]] = []

    def fake_remote(lang: str, code: str, stdin: str = "", time_limit: int = 5) -> dict:
        seen.append((lang, code, stdin, time_limit))
        return {"status": "success", "exit_code": 0, "output": "ok\n", "error": "", "time": 0.01}

    res = execute_code("python", "print('ok')", stdin="x", time_limit=3, remote_runner=fake_remote)
    assert seen == [("python", "print('ok')", "x", 3)]
    assert res["output"].strip() == "ok"
    assert res["backend"] == "remote_onlinecompiler"


@pytest.mark.skipif(shutil.which("g++") is None, reason="g++ not installed locally")
def test_execute_code_local_cpp_when_available(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("UNSTUCK_EXEC_BACKEND", "auto")
    assert resolve_exec_backend("cpp") == "local_cpp"
    res = execute_code(
        "cpp",
        "#include <iostream>\nint main(){ std::cout << 42 << std::endl; return 0; }\n",
        time_limit=5,
    )
    assert res["status"] == "success"
    assert res["exit_code"] == 0
    assert res["backend"] == "local_cpp"
    assert res["output"].strip() == "42"


def test_all_seed_oracles_pass_ast_and_curated_tests():
    assert len(SEED_ORACLES) >= 10
    for seed in SEED_ORACLES:
        ok, err = check_oracle_ast(seed.python_code)
        assert ok, f"{seed.problem_key} failed AST check: {err}"
        ns: dict = {}
        exec(seed.python_code, ns)
        assert len(seed.curated_tests) > 0, f"{seed.problem_key} has no curated_tests"
        for raw in seed.curated_tests:
            assert ns["validate"](raw), f"{seed.problem_key} validate() rejected {raw!r}"
            out = ns["solve"](raw)
            json.loads(out)  # Must be valid JSON stdout


def test_seed_bank_fast_verify_equiv_and_disambiguation(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("UNSTUCK_EXEC_BACKEND", "auto")

    # Buggy isAdditiveNumber: wrongly accepts "1023" (fails leading-zero check) / always returns True
    buggy_code = (
        "class Solution:\n"
        "    def isAdditiveNumber(self, num: str) -> bool:\n"
        "        return True\n"
    )
    prepared = prepare_submission_for_verification(
        "python", buggy_code, "Return true if num is an additive number.", "isAdditiveNumber"
    )
    assert prepared.analysis.signature is not None

    report = asyncio.run(
        fast_verify_submission(
            language="python",
            problem=prepared.effective_problem,
            statement=prepared.effective_statement,
            code=prepared.wrapped_code,
            original_code=buggy_code,
            signature=prepared.analysis.signature,
            max_fuzz_tests=6,
        )
    )
    assert report["verify_tier"] == "seed_bank"
    assert report["verdict"] == "wrong_answer"
    assert report["verified_bug"] is True
    assert report["counterexample"]["stdin"] == '["1023"]'

    # Equivalence checker on longestPalindrome
    lp = match_seed_oracle("longestPalindrome", ["str"])
    assert lp is not None and lp.equiv_fn is not None
    assert lp.equiv_fn('["babad"]', '"bab"', '"aba"') is True
    assert lp.equiv_fn('["babad"]', '"bab"', '"ab"') is False

    # Disambiguation between isPalindrome(int) and isPalindrome(str)
    pal_int = match_seed_oracle("isPalindrome", ["int"])
    pal_str = match_seed_oracle("isPalindrome", ["str"])
    assert pal_int is not None and pal_int.problem_key == "lc_palindrome_number"
    assert pal_str is not None and pal_str.problem_key == "lc_valid_palindrome_str"


def test_oracle_and_fuzzer_chains_avoid_helium_in_primary_slots(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GROQ_API_KEY", "dummy-groq-key")
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy-google-key")

    assert ORACLE_PRIMARY_MODEL == "groq:openai/gpt-oss-120b"
    assert FAST_PRIMARY_MODEL == "google:gemini-3.5-flash-lite"

    o_chain = make_oracle_chain(retries=2)
    f_chain = make_fuzzer_chain(retries=2)

    assert len(o_chain) >= 2 and len(f_chain) >= 2
    for agent in (o_chain[0], o_chain[1], f_chain[0], f_chain[1]):
        model_name = getattr(agent.model, "model_name", str(agent.model))
        assert "gemini-helium" not in model_name.lower()


def test_session_verification_endpoint_404_when_missing():
    app = create_app()

    async def _run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.get("/api/session/missing/verification")

    resp = asyncio.run(_run())
    assert resp.status_code == 404
