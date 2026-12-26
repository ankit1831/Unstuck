from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, Callable

from services.gateway import gateway_span
from services.sandbox.executor import execute_code
from services.sandbox.onlinecompiler import classify_result
from services.verification.harnesses import (
    FUZZER_HARNESS,
    check_fuzzer_ast,
    safe_parse_json_line,
    strip_md_fences,
)
from services.verification.leetcode_adapter import MethodSignature
from services.verification.pipeline import (
    OracleStore,
    get_or_create_oracle,
    make_fuzzer_chain,
    make_oracle_chain,
    verify_submission,
)
from services.verification.seed_oracles import SeedOracle, match_seed_oracle

ROOT = Path(__file__).resolve().parents[2]
LIVE_ORACLE_CACHE = ROOT / "experiments" / "live_oracle_cache.json"

_CRASH_CODES = {-6, -11, 134, 139, 3221225477}


def _infer_fault_tags(
    failure_kind: str,
    code: str,
    stdin: str,
    expected: str,
    actual: str,
    exit_code: int | None,
) -> list[str]:
    tags: list[str] = []
    if failure_kind == "timeout":
        return ["timeout_or_infinite_loop"]
    if failure_kind == "runtime_or_compile_error":
        return ["crash_or_ub_likely" if exit_code in _CRASH_CODES else "compile_or_runtime_error"]
    if failure_kind != "wrong_answer":
        return tags

    low_code = (code or "").lower()
    if "rstrip" in low_code:
        tags.append("rstrip_set_trap")
    if "/" in code and "//" not in code and "float" not in low_code:
        try:
            if abs(int(expected.strip()) - int(actual.strip())) <= 2:
                tags.append("float_precision_loss")
        except Exception:
            pass
    if "%" in code and (actual.strip().startswith("-") or "-" in stdin):
        tags.append("negative_modulo_or_sign")
    try:
        ev, av = int(expected.strip()), int(actual.strip())
        if (ev > 2_147_483_647 or ev < -2_147_483_648) and abs(ev - av) >= 2_000_000_000:
            tags.append("overflow_32bit")
    except Exception:
        pass
    if not tags:
        tags.append("logic_bug")
    return tags


def _build_report_dict(
    *,
    triggered: bool,
    failure_kind: str,
    code: str,
    winning: dict[str, Any] | None,
    tested_count: int,
    verify_tier: str,
    exec_backend: str,
    oracle_cache_hit: bool,
    batch_error: str = "",
    elapsed_ms: float = 0.0,
) -> dict[str, Any]:
    if failure_kind in ("oracle_runtime_error", "fuzzer_ast_failed", "fuzzer_schema_failed", "fuzzer_sandbox_error", "fuzzer_json_error", "fuzzer_runtime_error", "no_valid_tests"):
        return {
            "verdict": "verification_error",
            "verified_bug": False,
            "fault_tags": ["verification_error"],
            "summary": f"Verification did not complete ({failure_kind}): {batch_error[:240]}",
            "tested_count": tested_count,
            "verify_tier": verify_tier,
            "exec_backend": exec_backend,
            "oracle_cache_hit": oracle_cache_hit,
            "verify_ms": round(elapsed_ms, 1),
        }

    if not triggered or winning is None:
        return {
            "verdict": "passed",
            "verified_bug": False,
            "fault_tags": [],
            "summary": f"Passed {tested_count} differential test case(s) via {verify_tier} ({round(elapsed_ms)} ms).",
            "tested_count": tested_count,
            "verify_tier": verify_tier,
            "exec_backend": exec_backend,
            "oracle_cache_hit": oracle_cache_hit,
            "verify_ms": round(elapsed_ms, 1),
        }

    tags = _infer_fault_tags(
        failure_kind,
        code,
        str(winning.get("stdin", "")),
        str(winning.get("expected", "")),
        str(winning.get("actual", "")),
        winning.get("exit_code"),
    )
    summary_map = {
        "wrong_answer": f"Wrong answer proven on test#{winning['test_idx']} via {verify_tier}.",
        "timeout": f"Execution timed out on test#{winning['test_idx']}.",
        "runtime_or_compile_error": f"Compile or runtime error on test#{winning['test_idx']} (exit={winning.get('exit_code')}).",
    }
    return {
        "verdict": failure_kind,
        "verified_bug": True,
        "fault_tags": tags,
        "summary": summary_map.get(failure_kind, f"Failure detected ({failure_kind})."),
        "counterexample": {
            "test_idx": winning["test_idx"],
            "stdin": winning["stdin"],
            "oracle_expected": winning["expected"],
            "student_actual": winning["actual"],
            "exit_code": winning.get("exit_code"),
            "error": (winning.get("error") or "")[:400],
            "shrunk": bool(winning.get("shrunk", False)),
        },
        "tested_count": tested_count,
        "verify_tier": verify_tier,
        "exec_backend": exec_backend,
        "oracle_cache_hit": oracle_cache_hit,
        "verify_ms": round(elapsed_ms, 1),
    }


def _eval_seed_oracle_cases(
    seed: SeedOracle,
) -> list[tuple[str, str]]:
    """Compute (stdin, expected_stdout) pairs locally using the trusted in-repo seed oracle."""
    ns: dict[str, Any] = {}
    exec(seed.python_code, ns)  # Trusted static repo code only — never student code.
    solve_fn = ns["solve"]
    validate_fn = ns["validate"]
    pairs: list[tuple[str, str]] = []
    for raw_in in seed.curated_tests:
        if validate_fn(raw_in):
            pairs.append((raw_in, str(solve_fn(raw_in)).strip()))
    return pairs


def _run_seed_verification(
    language: str,
    code: str,
    seed: SeedOracle,
    runner: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    t0 = time.perf_counter()
    pairs = _eval_seed_oracle_cases(seed)
    tested = 0
    exec_backend = "unknown"
    for idx, (raw_in, expected) in enumerate(pairs, 1):
        tested += 1
        sb = runner(language, code, stdin=raw_in + "\n", time_limit=5)
        exec_backend = str(sb.get("backend") or exec_backend)
        kind, actual = classify_result(sb, expected)
        if kind == "wrong_answer" and seed.equiv_fn is not None:
            if seed.equiv_fn(raw_in, expected, actual):
                kind = "passed"
        if kind != "passed":
            winning = {
                "test_idx": idx,
                "stdin": raw_in,
                "expected": expected,
                "actual": actual,
                "exit_code": sb.get("exit_code"),
                "error": (sb.get("error") or "").strip(),
            }
            return _build_report_dict(
                triggered=True,
                failure_kind=kind,
                code=code,
                winning=winning,
                tested_count=tested,
                verify_tier="seed_bank",
                exec_backend=exec_backend,
                oracle_cache_hit=True,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            )

    return _build_report_dict(
        triggered=False,
        failure_kind="passed",
        code=code,
        winning=None,
        tested_count=tested,
        verify_tier="seed_bank",
        exec_backend=exec_backend,
        oracle_cache_hit=True,
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )


def _run_pairs_against_student(
    language: str,
    code: str,
    pairs: list[dict[str, str]],
    runner: Callable[..., dict[str, Any]],
) -> tuple[bool, str, dict[str, Any] | None, int, str]:
    tested = 0
    backend = "unknown"
    for idx, pair in enumerate(pairs, 1):
        tested += 1
        sb = runner(language, code, stdin=pair["stdin"], time_limit=5)
        backend = str(sb.get("backend") or backend)
        kind, actual = classify_result(sb, pair["expected"])
        if kind != "passed":
            return (
                True,
                kind,
                {
                    "test_idx": idx,
                    "stdin": pair["stdin"],
                    "expected": pair["expected"],
                    "actual": actual,
                    "exit_code": sb.get("exit_code"),
                    "error": (sb.get("error") or "").strip(),
                    "shrunk": False,
                },
                tested,
                backend,
            )
    return False, "passed", None, tested, backend


async def fast_verify_submission(
    *,
    language: str,
    problem: str,
    statement: str,
    code: str,
    original_code: str = "",
    signature: MethodSignature | None = None,
    max_fuzz_tests: int = 6,
    fuzz_seed: int = 42,
    runner: Callable[..., dict[str, Any]] = execute_code,
    oracle_store: OracleStore | None = None,
    oracle_chain: list[Any] | None = None,
    fuzzer_chain: list[Any] | None = None,
) -> dict[str, Any]:
    """Fast 3-tier verification: seed bank -> cached oracle -> parallel oracle + fuzzer prefetch."""
    with gateway_span("unstuck.verify.fast_runner", language=language, problem=problem):
        t0 = time.perf_counter()
        raw_student = original_code or code

        # Tier 1: Zero-LLM curated seed bank for classic LeetCode / standalone functions.
        if signature is not None:
            seed = match_seed_oracle(
                signature.method_name,
                [p.type_str for p in signature.params],
                problem_id=problem,
            )
            if seed is not None:
                with gateway_span("unstuck.verify.tier", tier="seed_bank", language=language, problem=problem):
                    return await asyncio.to_thread(_run_seed_verification, language, code, seed, runner)

        store = oracle_store if oracle_store is not None else OracleStore(LIVE_ORACLE_CACHE)
        o_chain = oracle_chain if oracle_chain is not None else make_oracle_chain(retries=2)
        f_chain = fuzzer_chain if fuzzer_chain is not None else make_fuzzer_chain(retries=2)

        cached = store.get(problem, statement)
        if cached is not None:
            # Tier 2: Oracle already cached — run fast fuzzer only.
            with gateway_span("unstuck.verify.tier", tier="cached_oracle", language=language, problem=problem):
                raw_res = await verify_submission(
                    language=language,
                    problem=problem,
                    statement=statement,
                    code=code,
                    oracle_code=cached["python_code"],
                    fuzzer_chain=f_chain,
                    runner=runner,
                    max_fuzz_tests=max_fuzz_tests,
                    fuzz_seed=fuzz_seed,
                )
            return _build_report_dict(
                triggered=bool(raw_res.get("triggered")),
                failure_kind=str(raw_res.get("failure_kind", "passed")),
                code=raw_student,
                winning=raw_res.get("winning"),
                tested_count=int(raw_res.get("tested_count", 0)),
                verify_tier="cached_oracle",
                exec_backend="auto",
                oracle_cache_hit=True,
                batch_error=str(raw_res.get("batch_error", "")),
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            )

        # Tier 3: Brand-new problem — run blind Oracle AND Fuzzer prefetch concurrently.
        with gateway_span("unstuck.verify.tier", tier="parallel_live", language=language, problem=problem):
            fuzzer_prompt = (
                f"Language: {language}\n"
                f"Problem: {problem}\n"
                f"Statement: {statement}\n"
                f"Code:\n```{language}\n{code}\n```"
            )
            oracle_task = get_or_create_oracle(problem, statement, store, o_chain)
            fuzzer_prefetch_task = f_chain[0].run(fuzzer_prompt)
            oracle_out, fuzzer_out = await asyncio.gather(
                oracle_task, fuzzer_prefetch_task, return_exceptions=True
            )

            if isinstance(oracle_out, BaseException):
                return _build_report_dict(
                    triggered=False,
                    failure_kind="oracle_runtime_error",
                    code=raw_student,
                    winning=None,
                    tested_count=0,
                    verify_tier="parallel_live",
                    exec_backend="auto",
                    oracle_cache_hit=False,
                    batch_error=f"{type(oracle_out).__name__}: {oracle_out}",
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                )

            oracle_code = oracle_out["python_code"]
            if not isinstance(fuzzer_out, BaseException):
                cleaned_fz = strip_md_fences(fuzzer_out.output.python_code)
                ast_ok, _ = check_fuzzer_ast(cleaned_fz)
                if ast_ok:
                    payload = json.dumps(
                        {
                            "oracle_code": oracle_code,
                            "fuzzer_code": cleaned_fz,
                            "seed": fuzz_seed,
                            "max_tests": max_fuzz_tests,
                            "max_raw_chars": 2000,
                        },
                        separators=(",", ":"),
                    )
                    batch_sb = await asyncio.to_thread(
                        runner, "python", FUZZER_HARNESS, stdin=payload, time_limit=5
                    )
                    if batch_sb.get("status") == "success" and batch_sb.get("exit_code") == 0:
                        parsed, parse_err = safe_parse_json_line(batch_sb.get("output"))
                        if not parse_err and parsed and not parsed.get("oracle_fatal_error") and not parsed.get("fatal_error"):
                            pairs = parsed.get("pairs") or []
                            if pairs:
                                trig, kind, win, tested, backend = await asyncio.to_thread(
                                    _run_pairs_against_student, language, code, pairs, runner
                                )
                                return _build_report_dict(
                                    triggered=trig,
                                    failure_kind=kind,
                                    code=raw_student,
                                    winning=win,
                                    tested_count=tested,
                                    verify_tier="parallel_live",
                                    exec_backend=backend,
                                    oracle_cache_hit=False,
                                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                                )

            # Fallback retry if prefetched fuzzer failed AST or runtime checks.
            raw_res = await verify_submission(
                language=language,
                problem=problem,
                statement=statement,
                code=code,
                oracle_code=oracle_code,
                fuzzer_chain=f_chain,
                runner=runner,
                max_fuzz_tests=max_fuzz_tests,
                fuzz_seed=fuzz_seed,
            )
            return _build_report_dict(
                triggered=bool(raw_res.get("triggered")),
                failure_kind=str(raw_res.get("failure_kind", "passed")),
                code=raw_student,
                winning=raw_res.get("winning"),
                tested_count=int(raw_res.get("tested_count", 0)),
                verify_tier="parallel_live_retry",
                exec_backend="auto",
                oracle_cache_hit=False,
                batch_error=str(raw_res.get("batch_error", "")),
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            )