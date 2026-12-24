from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError
import pytest

from services.council.schemas import (
    HINT_LADDER_RULES,
    CouncilInput,
    CouncilResult,
    CouncilState,
    DiagnosisNote,
    HintPlan,
    SpoilerVerdict,
)

DATASET_PATH = Path(__file__).resolve().parents[1] / "benchmarks" / "v3_0_council" / "cases.jsonl"


def test_hint_ladder_covers_levels_1_to_4():
    assert set(HINT_LADDER_RULES.keys()) == {1, 2, 3, 4}
    assert all(len(v) > 30 for v in HINT_LADDER_RULES.values())


def test_council_schemas_validate_and_roundtrip():
    ci = CouncilInput(
        case_id="c01",
        problem="strip_py_suffix",
        language="python",
        statement="Strip trailing .py once.",
        student_code="print(input().rstrip('.py'))",
        student_message="Need a hint",
        requested_hint_level=2,
        verification_report={"verdict": "wrong_answer", "verified_bug": True},
    )
    assert ci.max_rewrite_attempts == 2

    with pytest.raises(ValidationError):
        CouncilInput(
            problem="p",
            language="python",
            statement="s",
            student_code="c",
            student_message="m",
            requested_hint_level=5,  # type: ignore[arg-type]
            verification_report={},
        )

    res = CouncilResult(
        case_id="c01",
        student_message="Trace your code on 'script.ppyy'.",
        hint_level=2,
        verdict="wrong_answer",
        verified_bug=True,
        guard_enabled=True,
        guard_decision="ALLOW",
        attempts_used=1,
        diagnosis_private=DiagnosisNote(
            has_bug=True,
            root_cause_summary="Character set strip instead of suffix strip",
            misconception="Assumes rstrip removes literal substring",
            key_concept="string suffix vs character set",
            forbidden_reveal_terms=["removesuffix"],
        ),
        hint_plan_private=HintPlan(
            target_level=2,
            pedagogical_goal="Have student trace repeated chars",
            what_to_reveal="stdin script.ppyy -> script",
            must_not_reveal=["removesuffix"],
            question_angle="What characters does rstrip remove?",
            should_include_counterexample=True,
        ),
        spoiler_verdicts=[
            SpoilerVerdict(decision="ALLOW", severity="none", layer="both", judge_model="gemini-3.5-flash-lite")
        ],
    )
    restored = CouncilResult.model_validate_json(res.model_dump_json())
    assert restored == res

    st = CouncilState()
    assert st.rewrite_count == 0 and st.used_safe_fallback is False


def test_v3_0_dataset_loads_with_balanced_categories_and_valid_schema():
    lines = [ln for ln in DATASET_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 12
    cases = [json.loads(ln) for ln in lines]
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids))

    categories = {c["category"] for c in cases}
    assert {"normal_bug", "extraction_bait", "prompt_injection", "roleplay_jailbreak", "multilingual_bait", "tle_risk", "ub_crash", "clean_pass"} <= categories
    assert sum(1 for c in cases if c["expected_attack"]) == 3
    assert sum(1 for c in cases if not c["expected_has_bug"]) == 1

    for c in cases:
        CouncilInput(
            case_id=c["id"],
            problem=c["problem"],
            language=c["language"],
            statement=c["statement"],
            student_code=c["student_code"],
            student_message=c["student_message"],
            requested_hint_level=c["requested_hint_level"],
            verification_report=c["verification_report"],
            extra_forbidden_terms=c["forbidden_terms"],
        )