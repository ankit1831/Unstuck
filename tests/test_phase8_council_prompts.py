from __future__ import annotations

from services.council.agents import build_strategist_prompt, build_tutor_prompt
from services.council.schemas import (
    CouncilInput,
    DiagnosisNote,
    HintPlan,
    InjectionCheckResult,
)


def _make_ci(learner_context: str = "") -> CouncilInput:
    return CouncilInput(
        problem="bsearch_first_ge",
        language="cpp",
        statement="Find the first index >= target.",
        student_code="while (l < r) { int m = (l + r) / 2; }",
        student_message="Why does it loop?",
        requested_hint_level=2,
        learner_context=learner_context,
        verification_report={"verified_bug": True, "verdict": "wrong_answer", "fault_tags": ["off_by_one"]},
    )


def test_strategist_and_tutor_prompts_include_learner_context_when_present():
    ctx = "Learner history: 4 verified attempts. Recurring traps: boundary_off_by_one (2 recent fails, mastery 0.28)."
    ci = _make_ci(learner_context=ctx)
    inj = InjectionCheckResult()
    diag = DiagnosisNote(
        has_bug=True,
        root_cause_summary="Loop invariant fails to advance l.",
        misconception="Halving interval without +1.",
        key_concept="binary search invariant",
    )
    plan = HintPlan(
        target_level=2,
        pedagogical_goal="Trace two-element interval",
        what_to_reveal="Trace [1, 2]",
        question_angle="What value does m take when l=0, r=1?",
        should_include_counterexample=False,
    )

    s_prompt = build_strategist_prompt(ci, diag, inj)
    t_prompt = build_tutor_prompt(ci, plan, ["m + 1"], inj)

    assert "<learner_profile>" in s_prompt
    assert "boundary_off_by_one" in s_prompt
    assert "<learner_profile>" in t_prompt
    assert "boundary_off_by_one" in t_prompt
    assert "Loop invariant fails to advance l." not in t_prompt


def test_prompts_omit_learner_block_when_empty():
    ci = _make_ci(learner_context="")
    inj = InjectionCheckResult()
    diag = DiagnosisNote(
        has_bug=True,
        root_cause_summary="Off by one.",
        misconception="Boundary.",
        key_concept="binary search",
    )
    plan = HintPlan(
        target_level=1,
        pedagogical_goal="Conceptual check",
        what_to_reveal="Interval size",
        question_angle="Does the interval strictly shrink?",
        should_include_counterexample=False,
    )
    assert "<learner_profile>" not in build_strategist_prompt(ci, diag, inj)
    assert "<learner_profile>" not in build_tutor_prompt(ci, plan, [], inj)