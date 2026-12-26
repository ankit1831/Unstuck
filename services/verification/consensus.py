from __future__ import annotations

import ast
import asyncio
import time
from typing import Any

from services.gateway import (
    create_routed_agent,
    extract_fallback_meta,
    gateway_span,
    get_default_cache,
)
from services.verification.deep_hypothesis import (
    run_hypothesis_differential,
    run_python_sample_check,
    strip_code_fences,
)

SAFE_STDLIB = frozenset({
    "sys", "math", "collections", "heapq", "bisect", "itertools",
    "functools", "re", "string", "typing", "unicodedata", "decimal",
    "fractions", "array", "copy", "operator", "statistics", "queue",
})
BANNED_CALLS = frozenset({"eval", "exec", "compile", "open", "__import__", "breakpoint"})

ORACLE_STDIO_INSTRUCTIONS = (
    "You are an expert competitive programmer writing a 100% correct reference oracle in Python 3.\n"
    "Output ONLY raw Python 3 code (no prose, no markdown explanation).\n"
    "Rules:\n"
    "- Read input strictly from `sys.stdin` and write the exact answer to `sys.stdout`.\n"
    "- Handle all boundary cases cleanly (empty input, 0, 1, duplicates, negatives, Unicode if applicable).\n"
    "- Prefer clean, obviously correct logic over tricky micro-optimizations.\n"
    "- Use only standard library modules."
)


def validate_oracle_ast(code: str) -> list[str]:
    errors: list[str] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"SyntaxError: {exc.msg} (line {exc.lineno})"]

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod not in SAFE_STDLIB:
                    errors.append(f"Disallowed import: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            root_mod = (node.module or "").split(".")[0]
            if root_mod not in SAFE_STDLIB:
                errors.append(f"Disallowed import-from: {node.module}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in BANNED_CALLS:
                errors.append(f"Disallowed call: {node.func.id}")
    return errors


async def _generate_single_oracle(
    role: str,
    problem: str,
    statement: str,
    *,
    sample_stdin: str = "",
    sample_expected: str = "",
    custom_checker: str | None = None,
    use_cache: bool = True,
    max_attempts: int = 2,
) -> dict[str, Any]:
    cache = get_default_cache()
    ns = f"consensus_{role}"
    key_parts = [problem.strip().lower(), statement.strip()]
    if sample_stdin.strip():
        key_parts.append(sample_stdin.strip())
    key = "\n".join(key_parts)
    check_sample = bool(sample_stdin.strip() and sample_expected.strip())
    if use_cache:
        hit = cache.get(ns, key)
        if hit is not None and not validate_oracle_ast(hit.get("code", "")):
            sample_ok = True
            if check_sample:
                sample_ok, _ = run_python_sample_check(
                    hit["code"],
                    sample_stdin,
                    sample_expected,
                    custom_checker=custom_checker,
                )
            if sample_ok:
                with gateway_span(f"unstuck.gateway.{role}", role=role, problem=problem, cache_hit=True):
                    return {**hit, "cache_hit": True}

    agent = create_routed_agent(
        role,
        output_type=str,
        instructions=ORACLE_STDIO_INSTRUCTIONS,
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
            prompt += f"\nPrevious attempt failed validation: {last_err}\nFix it.\n"
        with gateway_span(
            f"unstuck.gateway.{role}",
            role=role,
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
        errs = validate_oracle_ast(code)
        if errs:
            last_err = "; ".join(errs)
            continue
        if check_sample:
            ok, reason = run_python_sample_check(
                code,
                sample_stdin,
                sample_expected,
                custom_checker=custom_checker,
            )
            if not ok:
                last_err = f"Sample check failed: {reason}"
                continue
        meta = extract_fallback_meta(res.response, getattr(res, "usage", None))
        payload = {"code": code, "model_used": meta["model_name"]}
        if use_cache:
            cache.set(ns, key, payload, model_used=meta["model_name"])
        return {**payload, "cache_hit": False}

    return {"code": "", "model_used": "", "error": last_err, "cache_hit": False}


def cross_check_oracles(
    *,
    solver_a_code: str,
    solver_b_code: str,
    strategy_code: str,
    max_examples: int = 60,
    timeout_s: float = 8.0,
    custom_checker: str | None = None,
    sample_stdin: str = "",
    sample_expected: str = "",
    problem: str = "",
) -> dict[str, Any]:
    with gateway_span("unstuck.verify.consensus_check", problem=problem, max_examples=max_examples):
        diff = run_hypothesis_differential(
            oracle_code=solver_a_code,
            student_code=solver_b_code,
            strategy_code=strategy_code,
            max_examples=max_examples,
            timeout_s=timeout_s,
            custom_checker=custom_checker,
            problem=problem,
        )

    if diff.get("verdict") == "strategy_error":
        return {"status": "STRATEGY_ERROR", "oracle_code": None, "diff": diff}

    if diff.get("oracle_errors", 0) > 0 or diff.get("hidden_tests_count", 0) == 0:
        return {"status": "ORACLE_ERROR", "oracle_code": None, "diff": diff}

    if diff.get("verdict") == "passed" and not diff.get("verified_bug"):
        if sample_stdin.strip() and sample_expected.strip():
            ok, reason = run_python_sample_check(
                solver_a_code,
                sample_stdin,
                sample_expected,
                custom_checker=custom_checker,
            )
            if not ok:
                return {
                    "status": "AMBIGUOUS_SPEC",
                    "oracle_code": None,
                    "error": reason,
                    "disagreement": {
                        "stdin": sample_stdin,
                        "expected": sample_expected,
                        "actual": reason,
                    },
                    "diff": diff,
                }
        return {"status": "CONSENSUS_OK", "oracle_code": solver_a_code, "diff": diff}

    return {
        "status": "AMBIGUOUS_SPEC",
        "oracle_code": None,
        "disagreement": diff.get("counterexample"),
        "diff": diff,
    }


async def build_consensus_oracle(
    *,
    problem: str,
    statement: str,
    strategy_code: str,
    max_examples: int = 60,
    custom_checker: str | None = None,
    sample_stdin: str = "",
    sample_expected: str = "",
    use_cache: bool = True,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    with gateway_span("unstuck.verify.consensus", problem=problem):
        sol_a, sol_b = await asyncio.gather(
            _generate_single_oracle(
                "oracle_solver_a",
                problem,
                statement,
                sample_stdin=sample_stdin,
                sample_expected=sample_expected,
                custom_checker=custom_checker,
                use_cache=use_cache,
            ),
            _generate_single_oracle(
                "oracle_solver_b",
                problem,
                statement,
                sample_stdin=sample_stdin,
                sample_expected=sample_expected,
                custom_checker=custom_checker,
                use_cache=use_cache,
            ),
        )
        if not sol_a.get("code") or not sol_b.get("code"):
            return {
                "status": "ORACLE_ERROR",
                "oracle_code": None,
                "solver_a_model": sol_a.get("model_used", ""),
                "solver_b_model": sol_b.get("model_used", ""),
                "error": sol_a.get("error") or sol_b.get("error") or "Missing oracle code",
                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
            }

        check = cross_check_oracles(
            solver_a_code=sol_a["code"],
            solver_b_code=sol_b["code"],
            strategy_code=strategy_code,
            max_examples=max_examples,
            custom_checker=custom_checker,
            sample_stdin=sample_stdin,
            sample_expected=sample_expected,
            problem=problem,
        )
        return {
            **check,
            "solver_a_model": sol_a.get("model_used", ""),
            "solver_b_model": sol_b.get("model_used", ""),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        }