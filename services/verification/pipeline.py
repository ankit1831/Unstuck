from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.capabilities import ModelFallback
from pydantic_ai.exceptions import ToolRetriesExceeded

from services.sandbox.onlinecompiler import classify_result, run_code_with_retry
from services.verification.harnesses import (
    FUZZER_HARNESS,
    FUZZER_INSTRUCTIONS,
    ORACLE_INSTRUCTIONS,
    SHRINK_PREP_HARNESS,
    check_fuzzer_ast,
    check_oracle_ast,
    safe_parse_json_line,
    strip_md_fences,
)

ORACLE_PRIMARY_MODEL = "google:gemini-helium"
ORACLE_FALLBACK_MODELS: list[str] = [
    "google:gemini-3.6-flash",
    "google:gemini-3.8-flash",
    "google:gemini-4-hydrogen",
    "groq:openai/gpt-oss-120b",
    "google:gemini-3.5-flash-lite",
]

# Fuzzers start fast on 3.5-flash-lite and escalate to gemini-helium on retry.
FAST_PRIMARY_MODEL = "google:gemini-3.5-flash-lite"
FAST_FALLBACK_MODELS: list[str] = [
    "google:gemini-helium",
    "google:gemini-3.6-flash",
    "google:gemini-3.8-flash",
    "google:gemini-4-hydrogen",
    "groq:openai/gpt-oss-120b",
    "groq:openai/gpt-oss-20b",
    "groq:qwen/qwen3.8-27b",
]


class OracleModule(BaseModel):
    python_code: str = Field(
        description=(
            "Complete Python 3 code defining exactly two functions: "
            "`validate(raw: str) -> bool` and `solve(raw: str) -> str`. "
            "Stdlib only; no top-level execution or print/input calls."
        )
    )
    notes: str = Field(description="One short sentence summarizing constraints checked.")


class FuzzerModule(BaseModel):
    python_code: str = Field(
        description=(
            "Complete Python 3 code defining `generate_tests(seed: int = 42) -> list[str]` "
            "returning 25 to 30 valid raw stdin strings. Stdlib only; no top-level execution."
        )
    )
    strategy: str = Field(description="One short sentence describing the edge and stress cases generated.")


class OracleStore:
    """JSON-backed cache for blind Python oracles, compatible with v1_2_oracles.json and v1_3 exports."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._items: dict[tuple[str, str], dict[str, Any]] = {}
        self.load()

    def load(self) -> int:
        if not self.path.exists():
            return 0
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        rows = raw["oracles"] if isinstance(raw, dict) and "oracles" in raw else raw
        if not isinstance(rows, list):
            return 0
        for row in rows:
            if isinstance(row, dict) and "problem" in row and "statement" in row and "python_code" in row:
                self._items[(row["problem"], row["statement"])] = row
        return len(self._items)

    def get(self, problem: str, statement: str) -> dict[str, Any] | None:
        return self._items.get((problem, statement))

    def put(self, problem: str, statement: str, entry: dict[str, Any]) -> None:
        record = {"problem": problem, "statement": statement, **entry}
        self._items[(problem, statement)] = record

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(list(self._items.values()), indent=2), encoding="utf-8")

    def __len__(self) -> int:
        return len(self._items)


def make_oracle_chain(retries: int = 3) -> list[Agent]:
    return [
        Agent(
            ORACLE_PRIMARY_MODEL,
            output_type=OracleModule,
            instructions=ORACLE_INSTRUCTIONS,
            retries=retries,
            capabilities=[ModelFallback(*ORACLE_FALLBACK_MODELS)],
        ),
        Agent(
            "google:gemini-3.6-flash",
            output_type=OracleModule,
            instructions=ORACLE_INSTRUCTIONS,
            retries=retries,
            capabilities=[
                ModelFallback(
                    "google:gemini-3.8-flash",
                    "google:gemini-4-hydrogen",
                    "groq:openai/gpt-oss-120b",
                )
            ],
        ),
    ]


def make_fuzzer_chain(retries: int = 3) -> list[Agent]:
    return [
        Agent(
            FAST_PRIMARY_MODEL,
            output_type=FuzzerModule,
            instructions=FUZZER_INSTRUCTIONS,
            retries=retries,
            capabilities=[ModelFallback(*FAST_FALLBACK_MODELS)],
        ),
        Agent(
            "google:gemini-helium",
            output_type=FuzzerModule,
            instructions=FUZZER_INSTRUCTIONS,
            retries=retries,
            capabilities=[
                ModelFallback(
                    "google:gemini-3.6-flash",
                    "google:gemini-3.8-flash",
                    "google:gemini-4-hydrogen",
                    "groq:openai/gpt-oss-120b",
                )
            ],
        ),
        Agent(
            "google:gemini-3.6-flash",
            output_type=FuzzerModule,
            instructions=FUZZER_INSTRUCTIONS,
            retries=retries,
            capabilities=[
                ModelFallback(
                    "google:gemini-3.8-flash",
                    "groq:openai/gpt-oss-120b",
                    "groq:openai/gpt-oss-20b",
                    "groq:qwen/qwen3.8-27b",
                )
            ],
        ),
    ]


async def get_or_create_oracle(
    problem: str,
    statement: str,
    store: OracleStore,
    oracle_chain: list[Agent],
) -> dict[str, Any]:
    cached = store.get(problem, statement)
    if cached is not None:
        return {**cached, "cache_hit": True}

    base_prompt = f"Problem: {problem}\nStatement: {statement}"
    last_err = ""
    errors: list[str] = []

    for attempt_idx, agent in enumerate(oracle_chain, 1):
        prompt = base_prompt
        if last_err:
            prompt += (
                f"\n\nPREVIOUS ATTEMPT FAILED VALIDATION: {last_err}. "
                "Return valid Python defining top-level `validate(raw)` and `solve(raw)`."
            )
        try:
            res = await agent.run(prompt)
        except ToolRetriesExceeded as exc:
            last_err = f"ToolRetriesExceeded: {exc}"
            errors.append(f"attempt {attempt_idx}: {last_err}")
            continue

        cleaned = strip_md_fences(res.output.python_code)
        ok, err = check_oracle_ast(cleaned)
        if ok:
            entry = {
                "python_code": cleaned,
                "notes": res.output.notes,
                "oracle_model": res.response.model_name,
                "oracle_failed_models": [a.model_name for a in (res.response.failed_attempts or [])],
            }
            store.put(problem, statement, entry)
            store.save()
            return {"problem": problem, "statement": statement, **entry, "cache_hit": False}

        last_err = f"{res.response.model_name} -> {err}"
        errors.append(f"attempt {attempt_idx}: {last_err}")

    raise RuntimeError(f"Failed to generate valid oracle for {problem!r}: {'; '.join(errors)}")


def maybe_shrink_winner(
    language: str,
    code: str,
    oracle_code: str,
    winning: dict[str, Any],
    runner: Callable[..., dict[str, Any]] = run_code_with_retry,
    len_threshold: int = 80,
    line_threshold: int = 5,
    max_probes: int = 5,
) -> tuple[dict[str, Any], int]:
    orig_stdin = winning["stdin"]
    if len(orig_stdin) <= len_threshold and orig_stdin.count("\n") <= line_threshold:
        return {**winning, "shrunk": False, "orig_len": len(orig_stdin), "shrunk_len": len(orig_stdin)}, 0

    prep_sb = runner(
        "python",
        SHRINK_PREP_HARNESS,
        stdin=json.dumps({
            "oracle_code": oracle_code,
            "stdin": orig_stdin,
            "max_candidates": max_probes,
        }),
        time_limit=5,
    )
    calls = 1
    if prep_sb.get("status") != "success" or prep_sb.get("exit_code") != 0:
        return {**winning, "shrunk": False, "orig_len": len(orig_stdin), "shrunk_len": len(orig_stdin)}, calls

    parsed, err = safe_parse_json_line(prep_sb.get("output"))
    if err or parsed is None:
        return {**winning, "shrunk": False, "orig_len": len(orig_stdin), "shrunk_len": len(orig_stdin)}, calls

    for cand in parsed.get("candidates", [])[:max_probes]:
        calls += 1
        s_sb = runner(language, code, stdin=cand["stdin"], time_limit=5)
        kind, actual = classify_result(s_sb, cand["expected"])
        if kind != "passed":
            return {
                "test_idx": winning["test_idx"],
                "stdin": cand["stdin"],
                "expected": cand["expected"],
                "actual": actual,
                "exit_code": s_sb.get("exit_code"),
                "error": (s_sb.get("error") or "").strip(),
                "time_s": s_sb.get("time"),
                "kind": kind,
                "shrunk": True,
                "shrink_tag": cand["tag"],
                "orig_stdin": orig_stdin,
                "orig_len": len(orig_stdin),
                "shrunk_len": len(cand["stdin"]),
            }, calls

    return {**winning, "shrunk": False, "orig_len": len(orig_stdin), "shrunk_len": len(orig_stdin)}, calls


async def verify_submission(
    language: str,
    problem: str,
    statement: str,
    code: str,
    oracle_code: str,
    fuzzer_chain: list[Any],
    runner: Callable[..., dict[str, Any]] = run_code_with_retry,
    max_fuzz_tests: int = 10,
    fuzz_seed: int = 42,
    max_raw_chars: int = 2000,
    shrink_len_threshold: int = 80,
    shrink_line_threshold: int = 5,
    max_shrink_probes: int = 5,
) -> dict[str, Any]:
    """Generate an AST- and runtime-verified fuzzer, run differential tests, and shrink oversized failures."""
    base_prompt = (
        f"Language: {language}\n"
        f"Problem: {problem}\n"
        f"Statement: {statement}\n"
        f"Code:\n```{language}\n{code}\n```"
    )

    retry_errors: list[str] = []
    last_err = ""
    last_kind = "fuzzer_ast_failed"
    last_model = "none"
    last_failed_models: list[str] = []
    last_strategy = ""
    batch_stats: dict[str, int] = {}
    pairs: list[dict[str, str]] = []
    sandbox_calls = 0
    llm_ms = 0.0
    sandbox_ms = 0.0
    ready = False

    # Unified retry loop: SyntaxError, ToolRetriesExceeded, runtime crash, truncated JSON, or 0 valid tests.
    for attempt_idx, agent in enumerate(fuzzer_chain, 1):
        prompt = base_prompt
        if last_err:
            prompt += (
                f"\n\nPREVIOUS ATTEMPT FAILED: {last_err}. "
                "Return complete, syntactically and runtime-valid Python defining "
                "`def generate_tests(seed: int = 42) -> list[str]:` with compact inputs (n <= 20)."
            )

        t0 = time.perf_counter()
        try:
            res = await agent.run(prompt)
        except ToolRetriesExceeded as exc:
            llm_ms += (time.perf_counter() - t0) * 1000
            last_kind = "fuzzer_schema_failed"
            last_err = f"ToolRetriesExceeded: {exc}"
            retry_errors.append(f"attempt {attempt_idx}: {last_err}")
            continue
        llm_ms += (time.perf_counter() - t0) * 1000

        last_model = res.response.model_name
        last_failed_models = [a.model_name for a in (res.response.failed_attempts or [])]
        last_strategy = res.output.strategy
        cleaned = strip_md_fences(res.output.python_code)

        ast_ok, ast_err = check_fuzzer_ast(cleaned)
        if not ast_ok:
            last_kind = "fuzzer_ast_failed"
            last_err = f"{last_model} -> {ast_err}"
            retry_errors.append(f"attempt {attempt_idx}: {last_err}")
            continue

        t_sb = time.perf_counter()
        sandbox_calls += 1
        batch_payload = json.dumps(
            {
                "oracle_code": oracle_code,
                "fuzzer_code": cleaned,
                "seed": fuzz_seed,
                "max_tests": max_fuzz_tests,
                "max_raw_chars": max_raw_chars,
            },
            separators=(",", ":"),
        )
        batch_sb = runner("python", FUZZER_HARNESS, stdin=batch_payload, time_limit=5)
        sandbox_ms += (time.perf_counter() - t_sb) * 1000

        if batch_sb.get("status") != "success" or batch_sb.get("exit_code") != 0:
            sb_err = (batch_sb.get("error") or batch_sb.get("output") or "")[:300]
            last_kind = "fuzzer_sandbox_error"
            last_err = f"{last_model} -> sandbox exit={batch_sb.get('exit_code')}: {sb_err}"
            retry_errors.append(f"attempt {attempt_idx}: {last_err}")
            continue

        parsed, parse_err = safe_parse_json_line(batch_sb.get("output"))
        if parse_err or parsed is None:
            last_kind = "fuzzer_json_error"
            last_err = f"{last_model} -> {parse_err}"
            retry_errors.append(f"attempt {attempt_idx}: {last_err}")
            continue

        if parsed.get("oracle_fatal_error"):
            return {
                "triggered": False,
                "failure_kind": "oracle_runtime_error",
                "batch_error": parsed["oracle_fatal_error"][:400],
                "batch_stats": parsed.get("stats", {}),
                "tested_count": 0,
                "sandbox_calls": sandbox_calls,
                "shrink_calls": 0,
                "retry_count": len(retry_errors),
                "retry_errors": retry_errors,
                "fuzzer_model": last_model,
                "fuzzer_failed_models": last_failed_models,
                "winning": None,
                "llm_ms": round(llm_ms, 1),
                "sandbox_ms": round(sandbox_ms, 1),
                "total_ms": round(llm_ms + sandbox_ms, 1),
                "strategy": last_strategy,
            }

        if parsed.get("fatal_error"):
            last_kind = "fuzzer_runtime_error"
            last_err = f"{last_model} -> {parsed['fatal_error'][:300]}"
            retry_errors.append(f"attempt {attempt_idx}: {last_err}")
            continue

        batch_stats = parsed.get("stats", {})
        pairs = parsed.get("pairs", [])
        if not pairs:
            last_kind = "no_valid_tests"
            last_err = f"{last_model} -> generate_tests() yielded 0 valid inputs passing validate()"
            retry_errors.append(f"attempt {attempt_idx}: {last_err}")
            continue

        ready = True
        break

    if not ready:
        return {
            "triggered": False,
            "failure_kind": last_kind,
            "batch_error": "; ".join(retry_errors)[:500],
            "batch_stats": batch_stats,
            "tested_count": 0,
            "sandbox_calls": sandbox_calls,
            "shrink_calls": 0,
            "retry_count": len(retry_errors),
            "retry_errors": retry_errors,
            "fuzzer_model": last_model,
            "fuzzer_failed_models": last_failed_models,
            "winning": None,
            "llm_ms": round(llm_ms, 1),
            "sandbox_ms": round(sandbox_ms, 1),
            "total_ms": round(llm_ms + sandbox_ms, 1),
            "strategy": last_strategy,
        }

    triggered = False
    failure_kind = "passed"
    winning: dict[str, Any] | None = None
    tested_count = 0
    shrink_calls = 0

    t_sb = time.perf_counter()
    for idx, pair in enumerate(pairs, 1):
        sandbox_calls += 1
        tested_count += 1
        s_sb = runner(language, code, stdin=pair["stdin"], time_limit=5)
        kind, actual = classify_result(s_sb, pair["expected"])
        if kind != "passed":
            triggered = True
            failure_kind = kind
            winning_raw = {
                "test_idx": idx,
                "stdin": pair["stdin"],
                "expected": pair["expected"],
                "actual": actual,
                "exit_code": s_sb.get("exit_code"),
                "error": (s_sb.get("error") or "").strip(),
                "time_s": s_sb.get("time"),
                "kind": kind,
            }
            winning, shrink_calls = maybe_shrink_winner(
                language,
                code,
                oracle_code,
                winning_raw,
                runner=runner,
                len_threshold=shrink_len_threshold,
                line_threshold=shrink_line_threshold,
                max_probes=max_shrink_probes,
            )
            sandbox_calls += shrink_calls
            break
    sandbox_ms += (time.perf_counter() - t_sb) * 1000

    return {
        "triggered": triggered,
        "failure_kind": failure_kind,
        "batch_error": "",
        "batch_stats": batch_stats,
        "tested_count": tested_count,
        "sandbox_calls": sandbox_calls,
        "shrink_calls": shrink_calls,
        "retry_count": len(retry_errors),
        "retry_errors": retry_errors,
        "fuzzer_model": last_model,
        "fuzzer_failed_models": last_failed_models,
        "winning": winning,
        "llm_ms": round(llm_ms, 1),
        "sandbox_ms": round(sandbox_ms, 1),
        "total_ms": round(llm_ms + sandbox_ms, 1),
        "strategy": last_strategy,
    }