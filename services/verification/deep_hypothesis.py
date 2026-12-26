from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from services.gateway import (
    create_routed_agent,
    extract_fallback_meta,
    gateway_span,
    get_default_cache,
)

ALLOWED_IMPORTS = frozenset({"hypothesis", "hypothesis.strategies", "math", "string", "itertools"})
BANNED_CALLS = frozenset({"eval", "exec", "compile", "open", "__import__", "input", "breakpoint"})
BANNED_ATTRS = frozenset({"system", "popen", "remove", "unlink", "rmdir", "environ"})


class HypothesisStrategyModule(BaseModel):
    strategy_code: str


HYPOTHESIS_GEN_INSTRUCTIONS = (
    "You write minimal, deterministic Python Hypothesis strategies for competitive programming stdin.\n"
    "Output ONLY raw Python code (no prose, no JSON) defining `build_strategy()` which returns a "
    "Hypothesis SearchStrategy[str] producing valid stdin strings matching ALL problem constraints.\n"
    "Rules:\n"
    "- Import only from `hypothesis.strategies as st` (optional: `math`, `string`, `itertools`).\n"
    "- Keep sizes small (e.g. n in 0..8 or 1..8 per constraints) and include boundary cases (0, 1, empty, duplicates, negatives when allowed).\n"
    "- NEVER pass a possibly empty list to `st.sampled_from(...)` (e.g. when n <= 1 or m == 0, return `[]` before calling `sampled_from`).\n"
    "- For string problems, use `st.one_of(st.text(alphabet='abcd', max_size=10), st.text(max_size=10))` so repeated characters occur often alongside general/Unicode text.\n"
    "- Never use `random`, `os`, `sys`, `open`, `eval`, `exec`, or heavy `.filter()` loops.\n"
    "- Every generated string must end with a newline and strictly obey the exact input format."
)


def strip_code_fences(text: str) -> str:
    raw = (text or "").strip()
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", raw, flags=re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else raw


def validate_strategy_ast(code: str) -> list[str]:
    errors: list[str] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"SyntaxError: {exc.msg} (line {exc.lineno})"]

    has_build = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "build_strategy":
            has_build = True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in ALLOWED_IMPORTS:
                    errors.append(f"Disallowed import: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod not in ALLOWED_IMPORTS:
                errors.append(f"Disallowed import-from: {mod}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in BANNED_CALLS:
                errors.append(f"Disallowed call: {node.func.id}")
            elif isinstance(node.func, ast.Attribute) and node.func.attr in BANNED_ATTRS:
                errors.append(f"Disallowed attribute call: {node.func.attr}")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            errors.append(f"Disallowed dunder attribute: {node.attr}")

    if not has_build:
        errors.append("Missing required function: build_strategy()")
    return errors
_DRY_RUN_HARNESS = r"""
import json, sys
from hypothesis import given, settings

code = sys.stdin.read()
ns = {}
exec(compile(code, "<strategy>", "exec"), ns)
strat = ns["build_strategy"]()

@given(s=strat)
@settings(max_examples=12, database=None, derandomize=True, deadline=None)
def _check(s):
    assert isinstance(s, str), f"Expected str, got {type(s).__name__}"
    assert len(s) <= 20000, "Generated input too large"

_check()
print("OK")
"""


def _dry_run_strategy(strategy_code: str, timeout_s: float = 4.0) -> str | None:
    try:
        proc = subprocess.run(
            [sys.executable, "-c", _DRY_RUN_HARNESS],
            input=strategy_code,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=timeout_s,
            env=_safe_subprocess_env(),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return f"Dry-run timed out after {timeout_s}s"
    if proc.returncode == 0 and proc.stdout.strip().endswith("OK"):
        return None
    err = (proc.stderr or proc.stdout or f"exit={proc.returncode}").strip()
    return err.splitlines()[-1][:250] if err else "Unknown dry-run error"

_SAMPLE_CHECK_HARNESS = r"""
import ast
import contextlib
import io
import json
import sys

payload = json.loads(sys.stdin.read())
code = payload["code"]
stdin_text = payload["stdin"]
expected = payload["expected"]
custom_checker = payload.get("custom_checker")

def _has_one_arg_solve(src):
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return False
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "solve":
            return len(node.args.args) == 1
    return False

def _check_peak_index(inp, actual):
    parts = list(map(int, inp.split()))
    n = parts[0]
    a = parts[1:1 + n]
    try:
        idx = int(actual.strip())
    except Exception:
        return False
    if not (0 <= idx < n):
        return False
    left_ok = idx == 0 or a[idx] > a[idx - 1]
    right_ok = idx == n - 1 or a[idx] > a[idx + 1]
    return left_ok and right_ok

try:
    compiled = compile(code, "<sample_check>", "exec")
    if _has_one_arg_solve(code):
        ns = {}
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compiled, ns)
        actual = str(ns["solve"](stdin_text)).strip()
    else:
        old_stdin = sys.stdin
        buf = io.StringIO()
        sys.stdin = io.StringIO(stdin_text)
        try:
            with contextlib.redirect_stdout(buf):
                exec(compiled, {"__name__": "__main__"})
        except SystemExit as se:
            if se.code not in (None, 0):
                raise RuntimeError(f"SystemExit({se.code})")
        finally:
            sys.stdin = old_stdin
        actual = buf.getvalue().strip()
except Exception as exc:
    print(json.dumps({"ok": False, "reason": f"{type(exc).__name__}: {exc}"}))
    sys.exit(0)

if custom_checker == "peak_index":
    ok = _check_peak_index(stdin_text, actual)
    reason = "" if ok else f"peak_index check failed for output={actual!r}"
else:
    exp = expected.strip()
    ok = actual == exp
    reason = "" if ok else f"expected={exp!r}, got={actual!r}"

print(json.dumps({"ok": ok, "reason": reason}))
"""


def run_python_sample_check(
    code: str,
    sample_stdin: str,
    sample_expected: str,
    custom_checker: str | None = None,
    timeout_s: float = 3.0,
) -> tuple[bool, str]:
    """Run Python oracle/code against one sample I/O pair in an isolated subprocess."""
    req = json.dumps(
        {
            "code": code,
            "stdin": sample_stdin,
            "expected": sample_expected,
            "custom_checker": custom_checker,
        }
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-c", _SAMPLE_CHECK_HARNESS],
            input=req,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=timeout_s,
            env=_safe_subprocess_env(),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"Sample check timed out after {timeout_s}s"
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if proc.returncode != 0 or not lines:
        err = (proc.stderr or proc.stdout or f"exit={proc.returncode}").strip()
        return False, (err.splitlines()[-1][:240] if err else "Unknown sample check error")
    try:
        data = json.loads(lines[-1])
        return bool(data.get("ok")), str(data.get("reason") or "")[:240]
    except Exception as exc:
        return False, f"Invalid sample check response: {exc}"


async def get_or_create_strategy(
    problem: str,
    statement: str,
    *,
    sample_stdin: str = "",
    sample_expected: str = "",
    use_cache: bool = True,
    max_attempts: int = 3,
) -> dict[str, Any]:
    cache = get_default_cache()
    key_parts = [problem.strip().lower(), statement.strip()]
    if sample_stdin.strip():
        key_parts.append(sample_stdin.strip())
    cache_key = "\n".join(key_parts)
    if use_cache:
        hit = cache.get("hypothesis_strategy", cache_key)
        if hit is not None:
            cached_code = hit.get("strategy_code", "")
            if not validate_strategy_ast(cached_code) and _dry_run_strategy(cached_code) is None:
                with gateway_span(
                    "unstuck.gateway.hypothesis_gen",
                    role="hypothesis_gen",
                    problem=problem,
                    cache_hit=True,
                ):
                    return {**hit, "cache_hit": True}

    agent = create_routed_agent(
        "hypothesis_gen",
        output_type=str,
        instructions=HYPOTHESIS_GEN_INSTRUCTIONS,
        retries=2,
    )
    sample_block = ""
    if sample_stdin.strip():
        sample_block = (
            f"\nSample stdin (match this exact line layout and token order):\n{sample_stdin}\n"
        )
        if sample_expected.strip():
            sample_block += f"Sample expected output:\n{sample_expected}\n"
    last_err = ""
    for attempt in range(1, max_attempts + 1):
        prompt = f"Problem: {problem}\nStatement:\n{statement}\n{sample_block}"
        if last_err:
            prompt += f"\nPrevious attempt failed validation/dry-run: {last_err}\nFix it strictly.\n"
        with gateway_span(
            "unstuck.gateway.hypothesis_gen",
            role="hypothesis_gen",
            problem=problem,
            cache_hit=False,
            attempt=attempt,
        ):
            try:
                res = await agent.run(prompt)
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                continue
        code = strip_code_fences(res.output)
        errs = validate_strategy_ast(code)
        if errs:
            last_err = "; ".join(errs)
            continue
        dry_err = _dry_run_strategy(code)
        if dry_err:
            last_err = f"Runtime dry-run failed: {dry_err}"
            continue

        meta = extract_fallback_meta(res.response, getattr(res, "usage", None))
        payload = {
            "strategy_code": code,
            "model_used": meta["model_name"],
            "fallback_count": meta["fallback_count"],
        }
        if use_cache:
            cache.set("hypothesis_strategy", cache_key, payload, model_used=meta["model_name"])
        return {**payload, "cache_hit": False}

    raise ValueError(f"Failed to generate valid Hypothesis strategy for {problem}: {last_err}")

_SUBPROCESS_HARNESS = r"""
import contextlib
import io
import json
import sys
import ast
import traceback
from hypothesis import find, settings
from hypothesis.errors import NoSuchExample, Unsatisfiable

payload = json.loads(sys.stdin.read())
oracle_code = payload["oracle_code"]
student_code = payload["student_code"]
strategy_code = payload["strategy_code"]
max_examples = int(payload["max_examples"])
max_steps = int(payload["max_steps"])
custom_checker = payload.get("custom_checker")

strat_ns = {}
exec(compile(strategy_code, "<strategy>", "exec"), strat_ns)
strategy = strat_ns["build_strategy"]()

oracle_compiled = compile(oracle_code, "<oracle>", "exec")
student_compiled = compile(student_code, "<student>", "exec")
def _has_one_arg_solve(src):
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return False
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "solve":
            return len(node.args.args) == 1
    return False


oracle_has_solve = _has_one_arg_solve(oracle_code)
oracle_ns_base = {}
if oracle_has_solve:
    exec(oracle_compiled, oracle_ns_base)


def run_code(compiled, stdin_text, trace_filename=None):
    old_stdin = sys.stdin
    buf = io.StringIO()
    sys.stdin = io.StringIO(stdin_text)
    steps = [0]

    def tracer(frame, event, arg):
        if frame.f_code.co_filename != trace_filename:
            return None
        if event == "line":
            steps[0] += 1
            if steps[0] > max_steps:
                raise TimeoutError("step_limit_exceeded")
        return tracer

    try:
        if trace_filename:
            sys.settrace(tracer)
        with contextlib.redirect_stdout(buf):
            exec(compiled, {"__name__": "__main__"})
    except SystemExit as se:
        if se.code not in (None, 0):
            raise RuntimeError(f"SystemExit({se.code})")
    finally:
        if trace_filename:
            sys.settrace(None)
        sys.stdin = old_stdin
    return buf.getvalue().strip()


def run_oracle(stdin_text):
    if oracle_has_solve and callable(oracle_ns_base.get("solve")):
        return str(oracle_ns_base["solve"](stdin_text)).strip()
    return run_code(oracle_compiled, stdin_text, trace_filename=None)


def check_custom(checker, stdin_text, actual):
    if checker == "peak_index":
        parts = list(map(int, stdin_text.split()))
        n = parts[0]
        a = parts[1:1 + n]
        try:
            idx = int(actual.strip())
        except Exception:
            return False
        if not (0 <= idx < n):
            return False
        left_ok = idx == 0 or a[idx] > a[idx - 1]
        right_ok = idx == n - 1 or a[idx] > a[idx + 1]
        return left_ok and right_ok
    return None


state = {
    "checks": 0,
    "oracle_errors": 0,
    "first_failure": None,
    "last_failure": None,
    "oracle_error_sample": None
}


def breaks_student(stdin_text):
    if not isinstance(stdin_text, str):
        return False
    state["checks"] += 1
    try:
        expected = run_oracle(stdin_text)
    except Exception as exc:
        state["oracle_errors"] += 1
        if state["oracle_error_sample"] is None:
            state["oracle_error_sample"] = f"{type(exc).__name__}: {exc} | stdin={stdin_text!r}"
        return False

    try:
        actual = run_code(student_compiled, stdin_text, trace_filename="<student>")
    except TimeoutError as exc:
        info = {"stdin": stdin_text, "expected": expected, "actual": "", "kind": "timeout", "error": str(exc)}
        if state["first_failure"] is None:
            state["first_failure"] = info
        state["last_failure"] = info
        return True
    except Exception as exc:
        info = {"stdin": stdin_text, "expected": expected, "actual": "", "kind": "runtime_error", "error": f"{type(exc).__name__}: {exc}"}
        if state["first_failure"] is None:
            state["first_failure"] = info
        state["last_failure"] = info
        return True

    if custom_checker:
        ok = check_custom(custom_checker, stdin_text, actual)
        if ok is not None:
            if not ok:
                info = {"stdin": stdin_text, "expected": expected, "actual": actual, "kind": "wrong_answer", "error": ""}
                if state["first_failure"] is None:
                    state["first_failure"] = info
                state["last_failure"] = info
                return True
            return False

    if actual != expected:
        info = {"stdin": stdin_text, "expected": expected, "actual": actual, "kind": "wrong_answer", "error": ""}
        if state["first_failure"] is None:
            state["first_failure"] = info
        state["last_failure"] = info
        return True
    return False


try:
    shrunk = find(
        strategy,
        breaks_student,
        settings=settings(max_examples=max_examples, database=None, derandomize=True, deadline=None),
    )
    shrunk_expected = run_oracle(shrunk)
    try:
        shrunk_actual = run_code(student_compiled, shrunk, trace_filename="<student>")
        shrunk_kind = "wrong_answer"
        shrunk_err = ""
    except TimeoutError as exc:
        shrunk_actual = ""
        shrunk_kind = "timeout"
        shrunk_err = str(exc)
    except Exception as exc:
        shrunk_actual = ""
        shrunk_kind = "runtime_error"
        shrunk_err = f"{type(exc).__name__}: {exc}"

    out = {
        "verdict": shrunk_kind,
        "verified_bug": True,
        "hidden_tests_count": state["checks"],
        "oracle_errors": state["oracle_errors"],
        "first_failure": state["first_failure"],
        "counterexample": {
            "stdin": shrunk,
            "expected": shrunk_expected,
            "actual": shrunk_actual,
            "error": shrunk_err,
        },
    }
except NoSuchExample:
    out = {
        "verdict": "passed",
        "verified_bug": False,
        "hidden_tests_count": state["checks"],
        "oracle_errors": state["oracle_errors"],
        "first_failure": None,
        "counterexample": None,
    }
except Unsatisfiable as exc:
    out = {
        "verdict": "strategy_error",
        "verified_bug": False,
        "hidden_tests_count": state["checks"],
        "oracle_errors": state["oracle_errors"],
        "error": f"Unsatisfiable: {exc}",
        "counterexample": None,
    }
except Exception as exc:
    out = {
        "verdict": "strategy_error",
        "verified_bug": False,
        "hidden_tests_count": state["checks"],
        "oracle_errors": state["oracle_errors"],
        "error": f"{type(exc).__name__}: {exc}",
        "trace": traceback.format_exc()[-500:],
        "counterexample": None,
    }

print(json.dumps(out))
"""


def _safe_subprocess_env() -> dict[str, str]:
    keep = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PYTHONHOME", "VIRTUAL_ENV")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def run_hypothesis_differential(
    *,
    oracle_code: str,
    student_code: str,
    strategy_code: str,
    max_examples: int = 80,
    max_steps: int = 50_000,
    timeout_s: float = 8.0,
    custom_checker: str | None = None,
    problem: str = "",
) -> dict[str, Any]:
    errs = validate_strategy_ast(strategy_code)
    if errs:
        return {
            "verdict": "strategy_error",
            "verified_bug": False,
            "error": "; ".join(errs),
            "hidden_tests_count": 0,
            "counterexample": None,
        }

    t0 = time.perf_counter()
    req_json = json.dumps(
        {
            "oracle_code": oracle_code,
            "student_code": student_code,
            "strategy_code": strategy_code,
            "max_examples": max_examples,
            "max_steps": max_steps,
            "custom_checker": custom_checker,
        }
    )

    with gateway_span(
        "unstuck.sandbox.hypothesis_exec",
        language="python",
        problem=problem,
        max_examples=max_examples,
    ):
        try:
            proc = subprocess.run(
                [sys.executable, "-c", _SUBPROCESS_HARNESS],
                input=req_json,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                timeout=timeout_s,
                env=_safe_subprocess_env(),
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {
                "verdict": "timeout",
                "verified_bug": True,
                "error": f"Subprocess timed out after {timeout_s}s",
                "hidden_tests_count": 0,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
                "counterexample": None,
            }

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if proc.returncode != 0 or not lines:
        return {
            "verdict": "strategy_error",
            "verified_bug": False,
            "error": (proc.stderr or proc.stdout or f"exit={proc.returncode}").strip()[-400:],
            "hidden_tests_count": 0,
            "elapsed_ms": elapsed_ms,
            "counterexample": None,
        }

    result = json.loads(lines[-1])
    result["elapsed_ms"] = elapsed_ms
    if result.get("first_failure") and result.get("counterexample"):
        result["first_failure_len"] = len(result["first_failure"]["stdin"])
        result["shrunk_len"] = len(result["counterexample"]["stdin"])
    return result


async def deep_verify_python(
    *,
    problem: str,
    statement: str,
    oracle_code: str,
    student_code: str,
    max_examples: int = 80,
    timeout_s: float = 8.0,
    custom_checker: str | None = None,
    sample_stdin: str = "",
    sample_expected: str = "",
    use_cache: bool = True,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    with gateway_span("unstuck.verify.deep_hypothesis", problem=problem, max_examples=max_examples):
        strat = await get_or_create_strategy(
            problem,
            statement,
            sample_stdin=sample_stdin,
            sample_expected=sample_expected,
            use_cache=use_cache,
        )
        res = run_hypothesis_differential(
            oracle_code=oracle_code,
            student_code=student_code,
            strategy_code=strat["strategy_code"],
            max_examples=max_examples,
            timeout_s=timeout_s,
            custom_checker=custom_checker,
            problem=problem,
        )
        res["verify_tier"] = "deep_hypothesis"
        res["strategy_cache_hit"] = bool(strat.get("cache_hit", False))
        res["strategy_model"] = strat.get("model_used", "")
        res["total_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return res