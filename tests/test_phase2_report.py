from __future__ import annotations

from services.verification.profiler import fit_complexity
from services.verification.report import (
    VerificationReport,
    build_verification_report,
)


def test_report_distinguishes_32bit_overflow_from_float_precision():
    overflow_res = {
        "triggered": True,
        "failure_kind": "wrong_answer",
        "winning": {
            "test_idx": 1,
            "stdin": "3\n1000000000 1000000000 1000000000\n",
            "expected": "3000000000",
            "actual": "-1294967296",
            "exit_code": 0,
            "error": "",
            "kind": "wrong_answer",
            "shrunk": False,
        },
        "fuzzer_model": "gemini-3.5-flash-lite",
        "tested_count": 1,
        "sandbox_calls": 2,
    }
    r1 = build_verification_report(
        problem="sum_array",
        language="cpp",
        verify_result=overflow_res,
        oracle_meta={"oracle_model": "gemini-helium", "cache_hit": True},
    )
    assert r1.verdict == "wrong_answer"
    assert r1.verified_bug is True
    assert "overflow_32bit" in r1.fault_tags
    assert "negative_modulo_or_sign" not in r1.fault_tags
    assert r1.evidence_metadata["oracle_model"] == "gemini-helium"

    float_res = {
        "triggered": True,
        "failure_kind": "wrong_answer",
        "winning": {
            "test_idx": 1,
            "stdin": "999999999999999999\n",
            "expected": "499999999999999999",
            "actual": "500000000000000000",
            "exit_code": 0,
            "error": "",
            "kind": "wrong_answer",
        },
    }
    r2 = build_verification_report("half_floor", "python", float_res)
    assert "float_precision_loss" in r2.fault_tags
    assert "off_by_one" not in r2.fault_tags


def test_report_upgrades_passed_dijkstra_mutant_to_tle_risk():
    prof = fit_complexity(
        [10, 16, 24, 36],
        [231, 833, 2625, 8473],
        max_n=1_000,
        ops_budget=10_000_000.0,
    )
    passed_res = {
        "triggered": False,
        "failure_kind": "passed",
        "winning": None,
        "tested_count": 10,
        "sandbox_calls": 11,
        "fuzzer_model": "gemini-3.5-flash-lite",
    }
    rep = build_verification_report(
        problem="shortest_path",
        language="python",
        verify_result=passed_res,
        complexity=prof,
    )
    assert rep.verdict == "tle_risk"
    assert rep.verified_bug is True
    assert rep.counterexample is None
    assert "tle_risk" in rep.fault_tags
    assert "complexity_n_cubed" in rep.fault_tags
    ctx = rep.to_council_context()
    assert "O(n^3)" in ctx and "tle_risk=True" in ctx


def test_report_tags_negative_mod_rstrip_and_roundtrips_json():
    mod_res = {
        "triggered": True,
        "failure_kind": "wrong_answer",
        "winning": {
            "test_idx": 1,
            "stdin": "-1 3",
            "expected": "2",
            "actual": "-1",
            "exit_code": 0,
            "error": "",
            "kind": "wrong_answer",
        },
    }
    r_mod = build_verification_report("mod_pos", "cpp", mod_res)
    assert "negative_modulo_or_sign" in r_mod.fault_tags

    rstrip_res = {
        "triggered": True,
        "failure_kind": "wrong_answer",
        "winning": {
            "test_idx": 1,
            "stdin": "script.pypy",
            "expected": "script.pypy",
            "actual": "script",
            "exit_code": 0,
            "error": "",
            "kind": "wrong_answer",
        },
    }
    r_strip = build_verification_report(
        "strip_py_suffix",
        "python",
        rstrip_res,
        code="print(input().strip().rstrip('.py'))",
    )
    assert "rstrip_set_trap" in r_strip.fault_tags
    assert "string_boundary_bug" in r_strip.fault_tags

    # Full Pydantic v2 JSON round-trip
    restored = VerificationReport.model_validate_json(r_strip.model_dump_json())
    assert restored == r_strip


def test_report_handles_verification_error_without_flagging_student_bug():
    err_res = {
        "triggered": False,
        "failure_kind": "oracle_runtime_error",
        "batch_error": "NameError in validate(): name 'false' is not defined",
        "winning": None,
        "sandbox_calls": 1,
    }
    rep = build_verification_report("strip_py_suffix", "python", err_res)
    assert rep.verdict == "verification_error"
    assert rep.verified_bug is False
    assert "pipeline_oracle_runtime_error" in rep.fault_tags


def test_report_keeps_clean_pass_with_safe_complexity():
    prof = fit_complexity(
        [10, 16, 24, 36],
        [147, 378, 854, 1928],
        max_n=1_000,
        ops_budget=10_000_000.0,
    )
    rep = build_verification_report(
        problem="shortest_path",
        language="python",
        verify_result={"triggered": False, "failure_kind": "passed", "winning": None},
        complexity=prof,
    )
    assert rep.verdict == "passed"
    assert rep.verified_bug is False
    assert rep.fault_tags == []