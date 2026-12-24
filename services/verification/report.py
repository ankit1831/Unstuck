from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from services.verification.profiler import ComplexityProfile

VerdictType = Literal[
    "passed",
    "wrong_answer",
    "timeout",
    "runtime_or_compile_error",
    "tle_risk",
    "verification_error",
]

_INT_RE = re.compile(r"^-?\d+$")
_BUG_VERDICTS = {"wrong_answer", "timeout", "runtime_or_compile_error", "tle_risk"}
_BIG_O_TAGS = {
    "O(1)": "complexity_constant",
    "O(log n)": "complexity_log_n",
    "O(n)": "complexity_linear",
    "O(n log n)": "complexity_n_log_n",
    "O(n^2)": "complexity_n_squared",
    "O(n^3)": "complexity_n_cubed",
}


class Counterexample(BaseModel):
    test_idx: int
    stdin: str
    oracle_expected: str
    student_actual: str
    exit_code: int | None = None
    error: str = ""
    kind: str
    shrunk: bool = False
    orig_len: int | None = None
    shrunk_len: int | None = None
    shrink_tag: str | None = None


class ComplexitySummary(BaseModel):
    predicted_big_o: str
    r2_score: float
    log_rmse: float
    empirical_slope: float
    max_n: int
    projected_ops: float
    ops_budget: float
    tle_risk: bool
    sizes: list[int]
    ops: list[int]


class VerificationReport(BaseModel):
    schema_version: str = "1.0"
    problem: str
    language: str
    verdict: VerdictType
    verified_bug: bool
    counterexample: Counterexample | None = None
    complexity: ComplexitySummary | None = None
    fault_tags: list[str] = Field(default_factory=list)
    summary: str
    evidence_metadata: dict[str, Any] = Field(default_factory=dict)

    def to_council_context(self) -> str:
        """Render a compact, grounded, spoiler-free evidence block for downstream tutoring agents."""
        lines = [
            f"Problem: {self.problem} ({self.language})",
            f"Verdict: {self.verdict} | verified_bug={self.verified_bug}",
            f"Fault tags: {', '.join(self.fault_tags) if self.fault_tags else 'none'}",
            f"Summary: {self.summary}",
        ]
        if self.counterexample is not None:
            ce = self.counterexample
            lines.append(
                f"Counterexample (test#{ce.test_idx}, shrunk={ce.shrunk}, exit_code={ce.exit_code}):"
            )
            lines.append(f"  stdin: {ce.stdin!r}")
            lines.append(f"  oracle_expected: {ce.oracle_expected!r}")
            lines.append(f"  student_actual: {ce.student_actual!r}")
            if ce.error:
                lines.append(f"  error: {ce.error[:240]}")
        if self.complexity is not None:
            cx = self.complexity
            lines.append(
                f"Empirical complexity: {cx.predicted_big_o} "
                f"(slope={cx.empirical_slope}, R2={cx.r2_score}, "
                f"projected_ops_at_n={cx.max_n}: {cx.projected_ops:.0f} vs budget {cx.ops_budget:.0f}, "
                f"tle_risk={cx.tle_risk})"
            )
        return "\n".join(lines)


def _coerce_complexity(
    complexity: ComplexityProfile | ComplexitySummary | dict[str, Any] | None,
) -> ComplexitySummary | None:
    if complexity is None:
        return None
    if isinstance(complexity, ComplexitySummary):
        return complexity
    raw = complexity.to_dict() if isinstance(complexity, ComplexityProfile) else dict(complexity)
    return ComplexitySummary(
        predicted_big_o=raw["predicted_big_o"],
        r2_score=float(raw["r2_score"]),
        log_rmse=float(raw["log_rmse"]),
        empirical_slope=float(raw["empirical_slope"]),
        max_n=int(raw["max_n"]),
        projected_ops=float(raw["projected_ops"]),
        ops_budget=float(raw["ops_budget"]),
        tle_risk=bool(raw["tle_risk"]),
        sizes=[int(x) for x in raw["sizes"]],
        ops=[int(x) for x in raw["ops"]],
    )


def _parse_int(text: str) -> int | None:
    stripped = text.strip()
    if _INT_RE.match(stripped):
        try:
            return int(stripped)
        except ValueError:
            return None
    return None


def infer_fault_tags(
    failure_kind: str,
    counterexample: Counterexample | None,
    complexity: ComplexitySummary | None,
    code: str = "",
) -> list[str]:
    """Deterministically tag observed failure patterns from verified evidence (no LLM guessing)."""
    tags: list[str] = []

    def _add(tag: str) -> None:
        if tag not in tags:
            tags.append(tag)

    if failure_kind == "timeout":
        _add("timeout_or_infinite_loop")
    elif failure_kind == "runtime_or_compile_error":
        err_low = (counterexample.error if counterexample else "").lower()
        if any(t in err_low for t in ("error:", "syntaxerror", "indentationerror", "compilation terminated")):
            _add("compile_or_syntax_error")
        elif "zerodivision" in err_low:
            _add("zero_division")
        elif any(t in err_low for t in ("indexerror", "out_of_range", "bounds")):
            _add("index_or_bounds_error")
        elif any(t in err_low for t in ("segmentation", "sigsegv", "abort", "std::sort", "free():", "invalid")):
            _add("crash_or_ub_likely")
        else:
            _add("runtime_crash")
    elif failure_kind == "wrong_answer" and counterexample is not None:
        exp_i = _parse_int(counterexample.oracle_expected)
        act_i = _parse_int(counterexample.student_actual)
        matched_numeric = False

        if exp_i is not None and act_i is not None:
            diff = abs(exp_i - act_i)
            if diff == 2**32 or (exp_i > 2**31 - 1 and act_i < 0 and (exp_i - act_i) % (2**32) == 0):
                _add("overflow_32bit")
                matched_numeric = True
            elif abs(exp_i) >= 10**15 and diff > 0 and (diff / abs(exp_i)) < 1e-12:
                _add("float_precision_loss")
                matched_numeric = True
            elif "-" in counterexample.stdin and act_i < 0 <= exp_i:
                _add("negative_modulo_or_sign")
                matched_numeric = True
            elif diff == 1:
                _add("off_by_one")
                matched_numeric = True

        code_low = code.lower()
        if "rstrip(" in code_low:
            _add("rstrip_set_trap")
        if re.search(r"def\s+\w+\([^)]*=\s*(?:\[\]|\{\})", code):
            _add("mutable_default_arg")
        if re.search(r"\[\[[^\]]+\]\s*\*\s*", code):
            _add("shallow_list_alias")
        if (
            counterexample.student_actual
            and counterexample.oracle_expected.startswith(counterexample.student_actual)
            and counterexample.student_actual != counterexample.oracle_expected
        ):
            _add("string_boundary_bug")

        if not matched_numeric and not tags:
            _add("silent_wrong_answer")
    elif failure_kind not in ("passed",):
        _add(f"pipeline_{failure_kind}")

    if complexity is not None:
        if complexity.tle_risk:
            _add("tle_risk")
        big_o_tag = _BIG_O_TAGS.get(complexity.predicted_big_o)
        if big_o_tag and complexity.tle_risk:
            _add(big_o_tag)

    return tags


def build_verification_report(
    problem: str,
    language: str,
    verify_result: dict[str, Any],
    complexity: ComplexityProfile | ComplexitySummary | dict[str, Any] | None = None,
    code: str = "",
    oracle_meta: dict[str, Any] | None = None,
) -> VerificationReport:
    """Build a single typed VerificationReport from verify_submission() and optional profiler output."""
    failure_kind = str(verify_result.get("failure_kind", "verification_error"))
    triggered = bool(verify_result.get("triggered", False))
    winning = verify_result.get("winning")

    ce: Counterexample | None = None
    if isinstance(winning, dict):
        ce = Counterexample(
            test_idx=int(winning.get("test_idx", 1)),
            stdin=str(winning.get("stdin", "")),
            oracle_expected=str(winning.get("expected", "")),
            student_actual=str(winning.get("actual", "")),
            exit_code=winning.get("exit_code"),
            error=str(winning.get("error", "")),
            kind=str(winning.get("kind", failure_kind)),
            shrunk=bool(winning.get("shrunk", False)),
            orig_len=winning.get("orig_len"),
            shrunk_len=winning.get("shrunk_len"),
            shrink_tag=winning.get("shrink_tag"),
        )

    cx = _coerce_complexity(complexity)

    if failure_kind not in ("passed", "wrong_answer", "timeout", "runtime_or_compile_error"):
        verdict: VerdictType = "verification_error"
    elif triggered and failure_kind in ("wrong_answer", "timeout", "runtime_or_compile_error"):
        verdict = failure_kind  # type: ignore[assignment]
    elif cx is not None and cx.tle_risk:
        verdict = "tle_risk"
    else:
        verdict = "passed"

    verified_bug = verdict in _BUG_VERDICTS
    fault_tags = infer_fault_tags(failure_kind, ce, cx, code=code)

    if verdict == "wrong_answer" and ce is not None:
        summary = (
            f"Silent wrong answer proven on test#{ce.test_idx}: "
            f"oracle returned {ce.oracle_expected!r} while submission printed {ce.student_actual!r}."
        )
    elif verdict == "timeout" and ce is not None:
        summary = f"Submission timed out (exit_code={ce.exit_code}) on test#{ce.test_idx}."
    elif verdict == "runtime_or_compile_error" and ce is not None:
        summary = f"Submission failed with runtime/compile error (exit_code={ce.exit_code}) on test#{ce.test_idx}."
    elif verdict == "tle_risk" and cx is not None:
        summary = (
            f"Outputs passed generated tests, but empirical growth is {cx.predicted_big_o} "
            f"(R2={cx.r2_score}), projecting ~{cx.projected_ops:.0f} ops at n={cx.max_n} "
            f"(above budget {cx.ops_budget:.0f})."
        )
    elif verdict == "verification_error":
        summary = f"Verification could not complete cleanly ({failure_kind}): {verify_result.get('batch_error', '')[:160]}"
    else:
        summary = "Submission passed generated differential tests with no TLE risk detected."

    meta: dict[str, Any] = {
        "fuzzer_model": verify_result.get("fuzzer_model"),
        "fuzzer_failed_models": verify_result.get("fuzzer_failed_models", []),
        "retry_count": verify_result.get("retry_count", 0),
        "tested_count": verify_result.get("tested_count", 0),
        "sandbox_calls": verify_result.get("sandbox_calls", 0),
        "shrink_calls": verify_result.get("shrink_calls", 0),
        "llm_ms": verify_result.get("llm_ms", 0.0),
        "sandbox_ms": verify_result.get("sandbox_ms", 0.0),
        "total_ms": verify_result.get("total_ms", 0.0),
        "batch_stats": verify_result.get("batch_stats", {}),
        "fuzzer_strategy": verify_result.get("strategy", ""),
    }
    if oracle_meta:
        meta["oracle_model"] = oracle_meta.get("oracle_model")
        meta["oracle_cache_hit"] = oracle_meta.get("cache_hit")

    return VerificationReport(
        problem=problem,
        language=language,
        verdict=verdict,
        verified_bug=verified_bug,
        counterexample=ce,
        complexity=cx,
        fault_tags=fault_tags,
        summary=summary,
        evidence_metadata=meta,
    )