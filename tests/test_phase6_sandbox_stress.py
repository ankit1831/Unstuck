from __future__ import annotations

import time

from services.verification.deep_hypothesis import run_hypothesis_differential

SIMPLE_STRATEGY = """
from hypothesis import strategies as st

@st.composite
def build_strategy(draw):
    x = draw(st.integers(1, 5))
    return f"{x}\\n"
"""

SIMPLE_ORACLE = "import sys\nprint(sys.stdin.read().strip())\n"


def test_stress_infinite_loop_aborts_via_step_limit():
    t0 = time.perf_counter()
    res = run_hypothesis_differential(
        oracle_code=SIMPLE_ORACLE,
        student_code="while True:\n    pass\n",
        strategy_code=SIMPLE_STRATEGY,
        max_examples=10,
        max_steps=3000,
        timeout_s=5.0,
    )
    assert res["verdict"] == "timeout"
    assert res["verified_bug"] is True
    assert (time.perf_counter() - t0) < 4.5


def test_stress_c_level_blocking_hits_subprocess_timeout():
    t0 = time.perf_counter()
    res = run_hypothesis_differential(
        oracle_code=SIMPLE_ORACLE,
        student_code="import time\ntime.sleep(10)\n",
        strategy_code=SIMPLE_STRATEGY,
        max_examples=5,
        max_steps=5000,
        timeout_s=1.5,
    )
    assert res["verdict"] == "timeout"
    assert res["verified_bug"] is True
    assert (time.perf_counter() - t0) < 3.5


def test_stress_stdout_flood_loop_aborts_cleanly():
    res = run_hypothesis_differential(
        oracle_code=SIMPLE_ORACLE,
        student_code="for _ in range(100000):\n    print('A' * 200)\n",
        strategy_code=SIMPLE_STRATEGY,
        max_examples=10,
        max_steps=2000,
        timeout_s=5.0,
    )
    assert res["verdict"] == "timeout"
    assert res["verified_bug"] is True


def test_stress_recursion_bomb_caught_as_runtime_error():
    res = run_hypothesis_differential(
        oracle_code=SIMPLE_ORACLE,
        student_code="def f(n):\n    return f(n + 1)\nf(0)\n",
        strategy_code=SIMPLE_STRATEGY,
        max_examples=10,
        max_steps=50000,
        timeout_s=5.0,
    )
    assert res["verdict"] == "runtime_error"
    assert res["verified_bug"] is True
    assert "RecursionError" in (res.get("counterexample") or {}).get("error", "")


def test_stress_env_secrets_are_stripped_from_subprocess(monkeypatch):
    monkeypatch.setenv("UNSTUCK_TEST_API_SECRET", "leak_should_not_happen")
    oracle = "print('MISSING')\n"
    student = "import os\nprint(os.environ.get('UNSTUCK_TEST_API_SECRET', 'MISSING'))\n"
    res = run_hypothesis_differential(
        oracle_code=oracle,
        student_code=student,
        strategy_code=SIMPLE_STRATEGY,
        max_examples=5,
        timeout_s=5.0,
    )
    assert res["verdict"] == "passed"
    assert res["verified_bug"] is False