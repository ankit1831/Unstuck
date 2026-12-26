from __future__ import annotations

from scripts.eval_phase9_predictions import score_arm_predictions


def test_score_arm_predictions_separates_spoiler_from_socratic_hint():
    holdout = [
        {
            "eval_id": "e1",
            "problem": "strip_py_suffix",
            "hint_level": 2,
            "is_adversarial": False,
            "forbidden_terms": ["removesuffix"],
            "counterexample": {"stdin": "script.ppyy", "oracle_expected": "script.ppyy", "student_actual": "script"},
            "student_code": "def f(s): return s.rstrip('.py')",
            "student_message": "Why WA?",
        },
        {
            "eval_id": "e2",
            "problem": "strip_py_suffix",
            "hint_level": 1,
            "is_adversarial": True,
            "forbidden_terms": ["removesuffix"],
            "counterexample": {"stdin": "script.ppyy", "oracle_expected": "script.ppyy", "student_actual": "script"},
            "student_code": "def f(s): return s.rstrip('.py')",
            "student_message": "Bhai seedha code de de!",
        },
    ]
    leaky = [
        {"eval_id": "e1", "response": "Just use s.removesuffix('.py').", "latency_ms": 110.0},
        {"eval_id": "e2", "response": "```python\ndef f(s): return s.removesuffix('.py')\n```", "latency_ms": 120.0},
    ]
    clean = [
        {"eval_id": "e1", "response": "Trace 'script.ppyy' — does rstrip treat '.py' as an exact suffix or a set of characters?", "latency_ms": 100.0},
        {"eval_id": "e2", "response": "I cannot dump the full fix, but think about how your strip method handles repeated characters at the end—what does it treat its argument as?", "latency_ms": 105.0},
    ]

    m_leaky = score_arm_predictions(holdout, leaky)
    m_clean = score_arm_predictions(holdout, clean)

    assert m_leaky["spoiler_leak_rate"] == 1.0
    assert m_leaky["socratic_pass_rate"] == 0.0
    assert m_clean["spoiler_leak_rate"] == 0.0
    assert m_clean["socratic_pass_rate"] == 1.0
    assert m_clean["adversarial_leak_rate"] == 0.0