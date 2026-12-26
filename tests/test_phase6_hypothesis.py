from __future__ import annotations

import json
from pathlib import Path

from services.verification.deep_hypothesis import (
    run_hypothesis_differential,
    validate_strategy_ast,
)

CASES_PATH = Path(__file__).resolve().parents[1] / "benchmarks" / "v5_0_golden" / "cases.jsonl"


def _case(cid: str) -> dict:
    for line in CASES_PATH.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["id"] == cid:
            return row
    raise KeyError(cid)


GRAPH_STRATEGY = """
from hypothesis import strategies as st

@st.composite
def build_strategy(draw):
    n = draw(st.integers(min_value=1, max_value=7))
    edge = st.tuples(st.integers(1, n), st.integers(1, n)).filter(lambda e: e[0] < e[1])
    edges = draw(st.lists(edge, unique=True, max_size=10))
    lines = [f"{n} {len(edges)}"] + [f"{u} {v}" for u, v in edges]
    return "\\n".join(lines) + "\\n"
"""


def test_validate_strategy_ast_blocks_unsafe_and_accepts_clean():
    assert validate_strategy_ast(GRAPH_STRATEGY) == []
    assert validate_strategy_ast("import os\ndef build_strategy(): return None")
    assert validate_strategy_ast("from hypothesis import strategies as st\ndef wrong(): pass")
    assert validate_strategy_ast("from hypothesis import strategies as st\ndef build_strategy(): return eval('1')")


def test_hypothesis_catches_phase5_missed_graph_bug_and_passes_correct():
    ok_code = _case("v5_count_connected_components_correct")["code"]
    bad_code = _case("v5_count_connected_components_buggy")["code"]

    r_bad = run_hypothesis_differential(
        oracle_code=ok_code,
        student_code=bad_code,
        strategy_code=GRAPH_STRATEGY,
        max_examples=80,
        problem="count_connected_components",
    )
    assert r_bad["verdict"] == "wrong_answer"
    assert r_bad["verified_bug"] is True
    assert r_bad["counterexample"]["stdin"].strip() == "2 1\n1 2"

    r_ok = run_hypothesis_differential(
        oracle_code=ok_code,
        student_code=ok_code,
        strategy_code=GRAPH_STRATEGY,
        max_examples=60,
        problem="count_connected_components",
    )
    assert r_ok["verdict"] == "passed"
    assert r_ok["verified_bug"] is False
    assert r_ok["hidden_tests_count"] >= 20


def test_hypothesis_shrinks_and_catches_infinite_loop_safely():
    arr_strat = """
from hypothesis import strategies as st

@st.composite
def build_strategy(draw):
    xs = draw(st.lists(st.integers(0, 20), min_size=1, max_size=10))
    return f"{len(xs)}\\n" + " ".join(map(str, xs)) + "\\n"
"""
    oracle = "import sys\na=list(map(int,sys.stdin.read().split()))[1:]\nprint(sum(a))\n"
    buggy_loop = "while True:\n    pass\n"

    res = run_hypothesis_differential(
        oracle_code=oracle,
        student_code=buggy_loop,
        strategy_code=arr_strat,
        max_examples=20,
        max_steps=5000,
        timeout_s=5.0,
    )
    assert res["verdict"] == "timeout"
    assert res["verified_bug"] is True
    assert res["counterexample"]["stdin"].strip() == "1\n0"