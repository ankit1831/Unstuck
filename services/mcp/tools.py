from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from services.sandbox.onlinecompiler import (
    COMPILERS,
    FREE_MAX_MEMORY_MB,
    norm_out,
    run_code_with_retry,
)
from services.verification.mutator import generate_mutants
from services.verification.pipeline import (
    OracleStore,
    get_or_create_oracle,
    make_fuzzer_chain,
    make_oracle_chain,
    verify_submission,
)
from services.verification.profiler import (
    DEFAULT_OPS_BUDGET,
    extract_op_count,
    fit_complexity,
    instrument_op_counter,
)
from services.verification.report import build_verification_report

_DEFAULT_ORACLE_CACHE = Path(__file__).resolve().parents[2] / "experiments" / "mcp_oracle_cache.json"
MAX_TOOL_TIME_LIMIT_S = 10
MAX_TOOL_FUZZ_TESTS = 15
MAX_TOOL_MUTANTS = 8
MAX_TOOL_PROFILE_POINTS = 8
MAX_TOOL_ERROR_CHARS = 1000


def _validate_language(language: str) -> None:
    if language not in COMPILERS:
        raise ValueError(f"Unsupported language {language!r}; expected one of {sorted(COMPILERS)}")


def _validate_time_limit(time_limit: int) -> int:
    tl = int(time_limit)
    if not (1 <= tl <= MAX_TOOL_TIME_LIMIT_S):
        raise ValueError(f"time_limit={tl} out of range (expected 1..{MAX_TOOL_TIME_LIMIT_S}s)")
    return tl


def _validate_memory_limit(memory_limit: int) -> int:
    ml = int(memory_limit)
    if not (1 <= ml <= FREE_MAX_MEMORY_MB):
        raise ValueError(
            f"memory_limit={ml} MB out of range (expected 1..{FREE_MAX_MEMORY_MB} MB)"
        )
    return ml


def run_code_tool(
    language: str,
    code: str,
    stdin: str = "",
    time_limit: int = 5,
    memory_limit: int = 256,
    runner: Callable[..., dict[str, Any]] = run_code_with_retry,
) -> dict[str, Any]:
    """Execute C++ or Python code in the remote sandbox with hard Free-tier bounds."""
    _validate_language(language)
    tl = _validate_time_limit(time_limit)
    ml = _validate_memory_limit(memory_limit)

    res = runner(
        language,
        code,
        stdin=stdin,
        time_limit=tl,
        memory_limit=ml,
    )
    return {
        "language": language,
        "status": str(res.get("status", "unknown")),
        "exit_code": res.get("exit_code"),
        "output": norm_out(res.get("output")),
        "error": (res.get("error") or "").strip()[:MAX_TOOL_ERROR_CHARS],
        "time": res.get("time"),
    }


def generate_code_mutants_tool(
    language: str,
    code: str,
    base_id: str = "submission",
    max_mutants: int = 4,
) -> dict[str, Any]:
    """Generate local first-order competitive-programming mutants (0 API calls)."""
    _validate_language(language)
    cap = int(max_mutants)
    if not (1 <= cap <= MAX_TOOL_MUTANTS):
        raise ValueError(f"max_mutants={cap} out of range (expected 1..{MAX_TOOL_MUTANTS})")

    mutants = generate_mutants(language, code, base_id, max_mutants=cap)
    return {
        "language": language,
        "base_id": base_id,
        "count": len(mutants),
        "mutants": [m.to_dict() for m in mutants],
    }


def profile_complexity_tool(
    language: str,
    code: str,
    scaling_inputs: list[dict[str, Any]],
    max_n: int = 100_000,
    time_limit: int = 5,
    runner: Callable[..., dict[str, Any]] = run_code_with_retry,
) -> dict[str, Any]:
    """Instrument user loops, collect op-counts across scaling inputs, and fit Big-O (0 LLM calls)."""
    _validate_language(language)
    tl = _validate_time_limit(time_limit)
    if not (3 <= len(scaling_inputs) <= MAX_TOOL_PROFILE_POINTS):
        raise ValueError(
            f"scaling_inputs must contain 3..{MAX_TOOL_PROFILE_POINTS} items, got {len(scaling_inputs)}"
        )

    inst_code, sites = instrument_op_counter(language, code)
    obs_sizes: list[int] = []
    obs_ops: list[int] = []
    errors: list[dict[str, Any]] = []

    for item in scaling_inputs:
        n_val = int(item["n"])
        stdin_val = str(item["stdin"])
        sb = runner(language, inst_code, stdin=stdin_val, time_limit=tl)
        ops = extract_op_count(sb.get("error"))
        if sb.get("status") != "success" or sb.get("exit_code") != 0 or ops is None:
            errors.append(
                {
                    "n": n_val,
                    "status": sb.get("status"),
                    "exit_code": sb.get("exit_code"),
                    "ops": ops,
                    "error": (sb.get("error") or "").strip()[:300],
                }
            )
            continue
        obs_sizes.append(n_val)
        obs_ops.append(ops)

    if len(obs_sizes) < 3:
        return {
            "ok": False,
            "error": "insufficient_valid_samples",
            "instrumented_sites": sites,
            "valid_count": len(obs_sizes),
            "errors": errors,
            "profile": None,
        }

    profile = fit_complexity(
        obs_sizes,
        obs_ops,
        max_n=int(max_n),
        ops_budget=DEFAULT_OPS_BUDGET[language],
    )
    return {
        "ok": True,
        "instrumented_sites": sites,
        "valid_count": len(obs_sizes),
        "errors": errors,
        "profile": profile.to_dict(),
    }


def _default_oracle_cache_path() -> Path:
    override = os.environ.get("UNSTUCK_ORACLE_CACHE", "").strip()
    return Path(override) if override else _DEFAULT_ORACLE_CACHE


async def verify_submission_tool(
    language: str,
    problem: str,
    statement: str,
    code: str,
    max_fuzz_tests: int = 10,
    fuzz_seed: int = 42,
    oracle_store: OracleStore | None = None,
    oracle_chain: list[Any] | None = None,
    fuzzer_chain: list[Any] | None = None,
    runner: Callable[..., dict[str, Any]] = run_code_with_retry,
    oracle_cache_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run blind oracle + grey-box fuzzer + differential tests and return a VerificationReport dict."""
    _validate_language(language)
    fuzz_cap = int(max_fuzz_tests)
    if not (1 <= fuzz_cap <= MAX_TOOL_FUZZ_TESTS):
        raise ValueError(f"max_fuzz_tests={fuzz_cap} out of range (expected 1..{MAX_TOOL_FUZZ_TESTS})")

    cache_path = oracle_cache_path if oracle_cache_path is not None else _default_oracle_cache_path()
    store = oracle_store if oracle_store is not None else OracleStore(cache_path)    
    o_chain = oracle_chain if oracle_chain is not None else make_oracle_chain(retries=3)
    f_chain = fuzzer_chain if fuzzer_chain is not None else make_fuzzer_chain(retries=3)

    try:
        oracle = await get_or_create_oracle(problem, statement, store, o_chain)
    except Exception as exc:
        rep = build_verification_report(
            problem=problem,
            language=language,
            verify_result={
                "triggered": False,
                "failure_kind": "oracle_generation_failed",
                "batch_error": f"{type(exc).__name__}: {exc}",
                "winning": None,
            },
            code=code,
        )
        return {**rep.model_dump(), "council_context": rep.to_council_context()}

    verify_res = await verify_submission(
        language=language,
        problem=problem,
        statement=statement,
        code=code,
        oracle_code=oracle["python_code"],
        fuzzer_chain=f_chain,
        runner=runner,
        max_fuzz_tests=fuzz_cap,
        fuzz_seed=int(fuzz_seed),
    )
    rep = build_verification_report(
        problem=problem,
        language=language,
        verify_result=verify_res,
        code=code,
        oracle_meta=oracle,
    )
    return {**rep.model_dump(), "council_context": rep.to_council_context()}