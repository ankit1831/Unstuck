from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest

from services.verification.profiler import (
    extract_op_count,
    fit_complexity,
    instrument_cpp_op_counter,
    instrument_op_counter,
    instrument_python_op_counter,
)


def _run_py_instrumented(code: str, stdin: str = "") -> tuple[str, int]:
    inst, sites = instrument_python_op_counter(code)
    assert sites >= 1
    proc = subprocess.run(
        [sys.executable, "-c", inst],
        input=stdin,
        text=True,
        capture_output=True,
        timeout=5,
    )
    assert proc.returncode == 0, proc.stderr
    ops = extract_op_count(proc.stderr)
    assert ops is not None
    return proc.stdout.strip(), ops


def test_python_op_counter_preserves_stdout_and_scales_quadratically():
    code = (
        "n = int(input())\n"
        "s = 0\n"
        "for i in range(n):\n"
        "    for j in range(n):\n"
        "        s += 1\n"
        "print(s)\n"
    )
    sizes = [10, 20, 40, 80]
    ops = []
    for n in sizes:
        out, count = _run_py_instrumented(code, f"{n}\n")
        assert out == str(n * n)  # stdout untouched
        ops.append(count)
    profile = fit_complexity(sizes, ops, max_n=100_000, ops_budget=10_000_000.0)
    assert profile.predicted_big_o == "O(n^2)"
    assert profile.r2_score > 0.99
    assert profile.tle_risk is True


def test_python_op_counter_tracks_comprehensions_and_sys_exit():
    code = (
        "import sys\n"
        "n = int(input())\n"
        "xs = [i for i in range(n)]\n"
        "print(sum(xs))\n"
        "sys.exit(0)\n"
    )
    out, ops = _run_py_instrumented(code, "25\n")
    assert out == "300"
    assert ops >= 25


def test_cpp_op_counter_instruments_brace_and_simple_loops_safely():
    cpp = (
        "#include <iostream>\n"
        "#include <vector>\n"
        "int main() {\n"
        "    int n; std::cin >> n;\n"
        "    std::vector<int> a(n);\n"
        "    for (int i = 0; i < n; ++i) std::cin >> a[i];\n"
        '    const char* msg = "for (int x = 0; x < 1; ++x) {}";\n'
        "    for (int i = 0; i < n; ++i)\n"
        "        for (int j = 0; j < n; ++j) {\n"
        "            a[i] += 1;\n"
        "        }\n"
        "    std::cout << msg << a[0];\n"
        "}\n"
    )
    inst, count = instrument_cpp_op_counter(cpp)
    assert count == 2  # input single-stmt loop + inner brace loop (outer nested skipped)
    assert "__UnstuckOpsGuard" in inst
    assert 'const char* msg = "for (int x = 0; x < 1; ++x) {}";' in inst  # string literal untouched


def test_fit_complexity_distinguishes_all_core_classes():
    sizes = [16, 32, 64, 128, 256, 512]
    n = np.array(sizes, dtype=float)

    p_const = fit_complexity(sizes, [42] * len(sizes), max_n=100_000)
    assert p_const.predicted_big_o == "O(1)"
    assert p_const.tle_risk is False

    p_log = fit_complexity(sizes, [int(round(3 * np.log2(x))) for x in n], max_n=100_000)
    assert p_log.predicted_big_o == "O(log n)"

    p_lin = fit_complexity(sizes, [int(round(5 * x)) for x in n], max_n=100_000, ops_budget=100_000_000.0)
    assert p_lin.predicted_big_o == "O(n)"
    assert p_lin.tle_risk is False

    p_nlogn = fit_complexity(sizes, [int(round(2 * x * np.log2(x))) for x in n], max_n=100_000)
    assert p_nlogn.predicted_big_o == "O(n log n)"

    p_quad = fit_complexity(sizes, [int(round(x * x)) for x in n], max_n=10_000, ops_budget=10_000_000.0)
    assert p_quad.predicted_big_o == "O(n^2)"
    assert p_quad.tle_risk is True

    p_cubic = fit_complexity([8, 16, 24, 32, 48], [x**3 for x in [8, 16, 24, 32, 48]], max_n=500)
    assert p_cubic.predicted_big_o == "O(n^3)"


def test_fit_complexity_and_instrument_validation_errors():
    with pytest.raises(ValueError, match="Unsupported language"):
        instrument_op_counter("go", "package main")
    with pytest.raises(ValueError, match="at least 3"):
        fit_complexity([10, 20], [10, 20])