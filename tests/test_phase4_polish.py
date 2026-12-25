from __future__ import annotations

from services.council.agents import build_tutor_prompt
from services.council.guardrails import check_injection_heuristic
from services.council.schemas import ChatTurn, CouncilInput, HintPlan
from services.verification.leetcode_adapter import detect_submission_mode


def test_missing_statement_blocker_stops_nagging_after_turn_1():
    base = {
        "case_id": "polish_stmt",
        "problem": "custom_problem",
        "language": "cpp",
        "statement": "No problem statement provided.",
        "student_code": "class Solution { public: string longestPalindrome(string s) { return s; } };",
        "requested_hint_level": 2,
        "verification_report": {
            "verdict": "verification_error",
            "verified_bug": False,
            "fault_tags": ["missing_problem_statement"],
            "summary": "No problem statement provided in the Problem tab.",
        },
    }
    plan = HintPlan(
        target_level=2,
        pedagogical_goal="Guide student forward",
        what_to_reveal="Ask about next step",
        question_angle="What edge case happens for a 2-char string?",
    )

    ci_t1 = CouncilInput(**base, student_message="Help me debug this", chat_history=[])
    p1 = build_tutor_prompt(ci_t1, plan, [], check_injection_heuristic(ci_t1.student_message))
    assert "SETUP/SYNTAX BLOCKER" in p1
    assert "missing_problem_statement" in p1

    ci_t2 = CouncilInput(
        **base,
        student_message="it is longest palindrome",
        chat_history=[
            ChatTurn(role="user", content="Help me debug this", hint_level=1),
            ChatTurn(role="assistant", content="Please share the problem statement.", hint_level=1),
        ],
    )
    p2 = build_tutor_prompt(ci_t2, plan, [], check_injection_heuristic(ci_t2.student_message))
    assert "SETUP/SYNTAX BLOCKER" not in p2
    assert "Do NOT ask again for a formal problem statement" in p2


def test_cpp_reserved_keyword_function_name_caught_locally():
    bad = (
        "class Solution {\n"
        "public:\n"
        "    string do(string s) {\n"
        "        return s;\n"
        "    }\n"
        "};\n"
    )
    a_bad = detect_submission_mode("cpp", bad)
    assert a_bad.mode == "leetcode_incomplete"
    assert a_bad.ready_for_verification is False
    assert any("reserved C++ keyword" in msg and "'do'" in msg for msg in a_bad.issues)

    good = bad.replace("string do(", "string longestPalindrome(")
    a_good = detect_submission_mode("cpp", good)
    assert a_good.mode == "leetcode"
    assert a_good.ready_for_verification is True