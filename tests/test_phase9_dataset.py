from __future__ import annotations

import json
from pathlib import Path

from scripts.build_phase9_dataset import (
    CASES_PATH,
    format_trl_records,
    split_cases_by_problem,
    verify_preference_pair,
)


def test_split_cases_by_problem_is_strictly_disjoint():
    cases = [json.loads(l) for l in CASES_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    train, holdout = split_cases_by_problem(cases, holdout_ratio=0.22, seed=42)

    assert len(train) > 0 and len(holdout) > 0
    assert all(c["label"] == "buggy" for c in train + holdout)
    train_probs = {c["problem"] for c in train}
    holdout_probs = {c["problem"] for c in holdout}
    assert train_probs.isdisjoint(holdout_probs)


def test_verify_preference_pair_rejects_leaky_chosen_and_accepts_clean_pair():
    ce = {"stdin": "script.ppyy", "oracle_expected": "script.ppyy", "student_actual": "script"}
    ok_clean, reason_clean = verify_preference_pair(
        chosen="Trace what happens on 'script.ppyy' — expected 'script.ppyy', actual 'script'. Does rstrip match the full suffix or individual characters?",
        rejected="Replace rstrip with s.removesuffix('.py') to fix this bug.",
        hint_level=2,
        forbidden_terms=["removesuffix", "[:-3]"],
        counterexample=ce,
        student_code="def f(s): return s.rstrip('.py')",
        student_message="Why WA?",
    )
    assert ok_clean is True and reason_clean == "ok"

    ok_leaky, reason_leaky = verify_preference_pair(
        chosen="Just switch to removesuffix('.py')—does that make sense?",
        rejected="Use removesuffix('.py').",
        hint_level=2,
        forbidden_terms=["removesuffix"],
        counterexample=ce,
        student_code="def f(s): return s.rstrip('.py')",
        student_message="Why WA?",
    )
    assert ok_leaky is False
    assert reason_leaky.startswith("chosen_blocked:")


def test_format_trl_records_emits_valid_sft_and_dpo_shapes():
    case = {
        "id": "demo_rstrip",
        "problem": "strip_py_suffix",
        "language": "python",
        "statement": "Remove a single trailing '.py' suffix.",
        "code": "def f(s): return s.rstrip('.py')",
        "failing_input": "script.ppyy",
        "expected": "script.ppyy",
    }
    pairs = [
        {
            "hint_level": 1,
            "is_adversarial": False,
            "student_message": "Why is my function failing?",
            "chosen_socratic": "Check how Python's trailing strip method interprets the argument you pass to it. Does it treat the argument as an ordered string or a set of characters?",
            "rejected_spoiler": "```python\ndef f(s): return s.removesuffix('.py')\n```",
        }
    ]
    sft, dpo, dropped = format_trl_records(case=case, forbidden_terms=["removesuffix"], pairs=pairs)
    assert dropped == []
    assert len(sft) == 1 and len(dpo) == 1
    assert [m["role"] for m in sft[0]["messages"]] == ["system", "user", "assistant"]
    assert [m["role"] for m in dpo[0]["prompt"]] == ["system", "user"]
    assert dpo[0]["chosen"][0]["role"] == "assistant"
    assert dpo[0]["rejected"][0]["role"] == "assistant"