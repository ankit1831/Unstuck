from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from services.sandbox.onlinecompiler import classify_result, norm_out, run_code_with_retry
from services.verification.harnesses import (
    FUZZER_HARNESS,
    SHRINK_PREP_HARNESS,
    check_fuzzer_ast,
    check_oracle_ast,
    safe_parse_json_line,
    strip_md_fences,
)
from services.verification.pipeline import (
    FuzzerModule,
    OracleStore,
    verify_submission,
)

WHITESPACE_SAFE_SUFFIX_ORACLE = """
def validate(raw: str) -> bool:
    lines = raw.replace("\\r\\n", "\\n").splitlines()
    if len(lines) != 1:
        return False
    s = lines[0]
    if s != s.strip():
        return False
    return 1 <= len(s) <= 1000

def solve(raw: str) -> str:
    return raw.strip().removesuffix(".py")
"""


def _local_python_eval_runner(language: str, code: str, stdin: str = "", time_limit: int = 5) -> dict:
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


def _fake_result(python_code: str, model_name: str, strategy: str = "test"):
    return SimpleNamespace(
        output=FuzzerModule(python_code=python_code, strategy=strategy),
        response=SimpleNamespace(model_name=model_name, failed_attempts=[]),
    )


class _FakeAgent:
    def __init__(self, python_code: str, model_name: str) -> None:
        self._python_code = python_code
        self._model_name = model_name
        self.seen_prompts: list[str] = []

    async def run(self, prompt: str):
        self.seen_prompts.append(prompt)
        return _fake_result(self._python_code, self._model_name)


def test_norm_out_and_classify_result():
    assert norm_out("hello\r\nworld  \n") == "hello\nworld"
    assert classify_result({"status": "error", "exit_code": 124, "output": ""}, "1")[0] == "timeout"
    assert (
        classify_result({"status": "error", "exit_code": 1, "output": ""}, "1")[0]
        == "runtime_or_compile_error"
    )
    assert (
        classify_result({"status": "success", "exit_code": 0, "output": "-1\n"}, "2")
        == ("wrong_answer", "-1")
    )
    assert (
        classify_result({"status": "success", "exit_code": 0, "output": "2\r\n"}, "2")
        == ("passed", "2")
    )


def test_run_code_with_retry_handles_429_and_enforces_caps():
    calls = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "1.5"})
        return httpx.Response(200, json={"status": "error", "exit_code": 124, "output": "", "time": "5.0"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        res = run_code_with_retry(
            "cpp",
            "int main(){}",
            api_key="dummy",
            client=client,
            sleep_fn=sleeps.append,
        )
    assert calls == 2
    assert sleeps == [1.5]
    assert res["exit_code"] == 124

    with pytest.raises(ValueError, match="Unsupported language"):
        run_code_with_retry("rust", "fn main(){}", api_key="dummy")

    with pytest.raises(ValueError, match="free cap"):
        run_code_with_retry("python", "print(1)", memory_limit=1024, api_key="dummy")


def test_strip_md_fences_and_ast_guards():
    fenced = "```python\ndef generate_tests(seed=42):\n    return ['1']\n```"
    assert strip_md_fences(fenced).startswith("def generate_tests")
    assert check_fuzzer_ast(fenced) == (True, "")

    bad_syntax = 'def generate_tests(seed=42):\n    return ["unterminated\n'
    ok, err = check_fuzzer_ast(bad_syntax)
    assert not ok and "SyntaxError" in err

    missing_fn = "def other():\n    return []\n"
    ok, err = check_fuzzer_ast(missing_fn)
    assert not ok and "generate_tests" in err

    ok, err = check_oracle_ast("def validate(r): return True\n")
    assert not ok and "solve" in err


def test_safe_parse_json_line_handles_truncation():
    truncated = '{"fatal_error":"","stats":{},"pairs":[{"stdin":"1 2 3'
    parsed, err = safe_parse_json_line(truncated)
    assert parsed is None and "truncated_or_invalid_json" in err

    assert safe_parse_json_line("") == (None, "empty_stdout")
    assert safe_parse_json_line("[1, 2, 3]")[1] == "expected_json_object_got_list"
    assert safe_parse_json_line('noise\n{"ok":true}') == ({"ok": True}, "")


def test_fuzzer_harness_caps_size_filters_whitespace_and_outputs_compact_json():
    fuzzer_code = r'''
def generate_tests(seed: int = 42) -> list[str]:
    return [
        "main.py ",
        "a\\nb",
        "x" * 2500,
        "app.py.py",
        "notes.py",
    ]
'''
    payload = json.dumps({
        "oracle_code": WHITESPACE_SAFE_SUFFIX_ORACLE,
        "fuzzer_code": fuzzer_code,
        "seed": 42,
        "max_tests": 10,
        "max_raw_chars": 2000,
    })
    sb = _local_python_eval_runner("python", FUZZER_HARNESS, stdin=payload)
    assert sb["exit_code"] == 0
    assert ", " not in sb["output"]  # compact JSON separators
    parsed = json.loads(sb["output"].strip())
    assert "picked_preview" not in parsed
    assert parsed["fatal_error"] == ""
    assert parsed["stats"]["invalid_stdin"] == 1  # "main.py " rejected
    assert parsed["stats"]["invalid_format"] == 1  # "a\\nb" rejected
    assert parsed["stats"]["too_large"] == 1  # 2500-char input dropped
    assert parsed["stats"]["valid"] == 2
    assert parsed["pairs"] == [
        {"stdin": "app.py.py", "expected": "app.py"},
        {"stdin": "notes.py", "expected": "notes"},
    ]


def test_fuzzer_harness_reports_runtime_error_cleanly():
    buggy_runtime_fuzzer = """
def generate_tests(seed: int = 42) -> list[str]:
    def make_test(a):
        return str(a)
    return [make_test()]
"""
    payload = json.dumps({
        "oracle_code": WHITESPACE_SAFE_SUFFIX_ORACLE,
        "fuzzer_code": buggy_runtime_fuzzer,
        "seed": 42,
        "max_tests": 10,
    })
    sb = _local_python_eval_runner("python", FUZZER_HARNESS, stdin=payload)
    assert sb["exit_code"] == 0
    parsed = json.loads(sb["output"].strip())
    assert "TypeError" in parsed["fatal_error"]


def test_shrink_prep_harness_reduces_multiline_input():
    multiline_oracle = """
def validate(raw: str) -> bool:
    lines = [ln for ln in raw.replace("\\r\\n", "\\n").split("\\n") if ln.strip()]
    if len(lines) < 2:
        return False
    try:
        q = int(lines[0])
    except ValueError:
        return False
    return q == len(lines) - 1

def solve(raw: str) -> str:
    lines = [ln for ln in raw.replace("\\r\\n", "\\n").split("\\n") if ln.strip()]
    return str(len(lines) - 1)
"""
    orig = "6\n1000 2000 3000\n4000 5000\n6000\n7000\n8000\n9000"
    sb = _local_python_eval_runner(
        "python",
        SHRINK_PREP_HARNESS,
        stdin=json.dumps({"oracle_code": multiline_oracle, "stdin": orig, "max_candidates": 5}),
    )
    assert sb["exit_code"] == 0
    parsed = json.loads(sb["output"].strip())
    assert parsed["total_valid"] >= 1
    assert parsed["candidates"][0]["len"] < len(orig)


def test_verify_submission_retries_syntax_runtime_and_truncation():
    bad_syntax = 'def generate_tests(seed=42):\n    return ["oops\n'
    bad_runtime = "def generate_tests(seed=42):\n    def f(a): return a\n    return [f()]\n"
    good_fuzzer = "def generate_tests(seed=42):\n    return ['script.pypy', 'ok.py']\n"

    a1 = _FakeAgent(bad_syntax, "qwen/qwen3.8-27b")
    a2 = _FakeAgent(bad_runtime, "gemini-3.6-flash")
    a3 = _FakeAgent(good_fuzzer, "gemini-3.5-flash-lite")

    def fake_runner(language: str, code: str, stdin: str = "", time_limit: int = 5) -> dict:
        if language == "python" and code == FUZZER_HARNESS:
            return _local_python_eval_runner(language, code, stdin=stdin, time_limit=time_limit)
        # Simulate buggy rstrip(".py") student output
        return {
            "status": "success",
            "exit_code": 0,
            "output": stdin.strip().rstrip(".py"),
            "error": "",
            "time": "0.02",
        }

    out = asyncio.run(
        verify_submission(
            language="python",
            problem="strip_py_suffix",
            statement="Strip single .py suffix.",
            code="print(input().strip().rstrip('.py'))",
            oracle_code=WHITESPACE_SAFE_SUFFIX_ORACLE,
            fuzzer_chain=[a1, a2, a3],
            runner=fake_runner,
        )
    )
    assert out["triggered"] is True
    assert out["failure_kind"] == "wrong_answer"
    assert out["retry_count"] == 2
    assert out["fuzzer_model"] == "gemini-3.5-flash-lite"
    assert "SyntaxError" in out["retry_errors"][0]
    assert "TypeError" in out["retry_errors"][1]
    assert "TypeError" in a3.seen_prompts[0]
    assert out["winning"]["stdin"] == "script.pypy"
    assert out["winning"]["expected"] == "script.pypy"
    assert out["winning"]["actual"] == "script"

    # Separate truncation retry check (JSONDecodeError no longer crashes task)
    b1 = _FakeAgent(good_fuzzer, "gemini-3.5-flash-lite")
    b2 = _FakeAgent(good_fuzzer, "gemini-3.6-flash")
    harness_calls = 0

    def trunc_then_ok_runner(language: str, code: str, stdin: str = "", time_limit: int = 5) -> dict:
        nonlocal harness_calls
        if language == "python" and code == FUZZER_HARNESS:
            harness_calls += 1
            if harness_calls == 1:
                return {
                    "status": "success",
                    "exit_code": 0,
                    "output": '{"fatal_error":"","stats":{},"pairs":[{"stdin":"1 2',
                    "error": "",
                }
            return _local_python_eval_runner(language, code, stdin=stdin, time_limit=time_limit)
        return {
            "status": "success",
            "exit_code": 0,
            "output": stdin.strip().removesuffix(".py"),
            "error": "",
            "time": "0.02",
        }

    out2 = asyncio.run(
        verify_submission(
            language="python",
            problem="strip_py_suffix",
            statement="Strip single .py suffix.",
            code="print(input().strip().removesuffix('.py'))",
            oracle_code=WHITESPACE_SAFE_SUFFIX_ORACLE,
            fuzzer_chain=[b1, b2],
            runner=trunc_then_ok_runner,
        )
    )
    assert out2["triggered"] is False
    assert out2["failure_kind"] == "passed"
    assert out2["retry_count"] == 1
    assert "truncated_or_invalid_json" in out2["retry_errors"][0]


def test_oracle_store_loads_legacy_and_persists(tmp_path: Path):
    v1_3_path = tmp_path / "v1_3.json"
    v1_3_path.write_text(
        json.dumps({"oracles": [{"problem": "p1", "statement": "s1", "python_code": "pass"}]}),
        encoding="utf-8",
    )
    s1 = OracleStore(v1_3_path)
    assert len(s1) == 1
    assert s1.get("p1", "s1")["python_code"] == "pass"

    cache_path = tmp_path / "cache.json"
    s2 = OracleStore(cache_path)
    s2.put("p2", "s2", {"python_code": "def validate(r): return True\ndef solve(r): return ''"})
    s2.save()
    s3 = OracleStore(cache_path)
    assert s3.get("p2", "s2") is not None


def test_oracle_ast_rejects_lowercase_js_literals():
    bad_oracle = (
        "def validate(raw: str) -> bool:\n"
        "    if not raw:\n"
        "        return false\n"
        "    return true\n"
        "def solve(raw: str) -> str:\n"
        "    return raw\n"
    )
    ok, err = check_oracle_ast(bad_oracle)
    assert not ok and "false" in err and "True/False/None" in err


def test_fuzzer_harness_surfaces_oracle_nameerror_without_swallowing():
    bad_oracle = (
        "def validate(raw: str) -> bool:\n"
        "    return unknown_flag\n"
        "def solve(raw: str) -> str:\n"
        "    return raw\n"
    )
    good_fuzzer = "def generate_tests(seed=42):\n    return ['abc']\n"
    sb = _local_python_eval_runner(
        "python",
        FUZZER_HARNESS,
        stdin=json.dumps({
            "oracle_code": bad_oracle,
            "fuzzer_code": good_fuzzer,
            "seed": 42,
            "max_tests": 5,
        }),
    )
    assert sb["exit_code"] == 0
    parsed = json.loads(sb["output"].strip())
    assert "NameError" in parsed["oracle_fatal_error"]

    # verify_submission must stop immediately (1 agent call, not 3 retries!)
    a1 = _FakeAgent(good_fuzzer, "gemini-3.5-flash-lite")
    a2 = _FakeAgent(good_fuzzer, "gemini-helium")
    out = asyncio.run(
        verify_submission(
            language="python",
            problem="p",
            statement="s",
            code="print(input())",
            oracle_code=bad_oracle,
            fuzzer_chain=[a1, a2],
            runner=lambda lang, code, stdin="", time_limit=5: _local_python_eval_runner(lang, code, stdin, time_limit),
        )
    )
    assert out["failure_kind"] == "oracle_runtime_error"
    assert len(a1.seen_prompts) == 1 and len(a2.seen_prompts) == 0