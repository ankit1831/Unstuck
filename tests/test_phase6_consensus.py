from services.verification.consensus import cross_check_oracles, validate_oracle_ast

ARR_STRATEGY = """
from hypothesis import strategies as st

@st.composite
def build_strategy(draw):
    xs = draw(st.lists(st.integers(-5, 5), min_size=1, max_size=6))
    return f"{len(xs)}\\n" + " ".join(map(str, xs)) + "\\n"
"""

GOOD_SUM = "import sys\na=list(map(int,sys.stdin.read().split()))[1:]\nprint(sum(a))\n"
ALT_SUM = "import sys\nvals=sys.stdin.read().split()[1:]\ns=0\nfor v in vals: s+=int(v)\nprint(s)\n"
BUGGY_SUM = "import sys\na=list(map(int,sys.stdin.read().split()))[1:]\nprint(sum(x for x in a if x > 0))\n"


def test_validate_oracle_ast_blocks_unsafe_imports():
    assert validate_oracle_ast(GOOD_SUM) == []
    assert validate_oracle_ast("import os\nprint(1)")
    assert validate_oracle_ast("print(eval('1+1'))")


def test_cross_check_oracles_agrees_on_equivalent_solvers():
    res = cross_check_oracles(
        solver_a_code=GOOD_SUM,
        solver_b_code=ALT_SUM,
        strategy_code=ARR_STRATEGY,
        max_examples=40,
        problem="sum_array",
    )
    assert res["status"] == "CONSENSUS_OK"
    assert res["oracle_code"] == GOOD_SUM


def test_cross_check_oracles_flags_ambiguous_spec_when_solvers_disagree():
    res = cross_check_oracles(
        solver_a_code=GOOD_SUM,
        solver_b_code=BUGGY_SUM,
        strategy_code=ARR_STRATEGY,
        max_examples=40,
        problem="sum_array",
    )
    assert res["status"] == "AMBIGUOUS_SPEC"
    assert res["oracle_code"] is None
    assert "-" in res["disagreement"]["stdin"]