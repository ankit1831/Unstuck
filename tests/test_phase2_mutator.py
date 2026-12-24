from __future__ import annotations

import ast

import pytest

from services.verification.mutator import (
    compute_mutation_metrics,
    generate_mutants,
)


def test_python_mutator_injects_diverse_valid_cp_mutants():
    dijkstra_snippet = (
        "import heapq\n"
        "def solve(pq, dist):\n"
        "    while pq:\n"
        "        d, u = heapq.heappop(pq)\n"
        "        if d > dist[u]:\n"
        "            continue\n"
        "        return d // 2 + 1\n"
        "    return 0\n"
    )
    mutants = generate_mutants("python", dijkstra_snippet, "py_dijkstra", max_mutants=4)
    assert len(mutants) >= 3
    categories = {m.category for m in mutants}
    assert {"decision", "value", "statement"} <= categories
    ops = {m.operator for m in mutants}
    assert "STMT_continue_to_pass" in ops
    assert "AOR_floordiv_to_div" in ops
    for m in mutants:
        ast.parse(m.code)  # no stillborn Python mutants
        assert m.code != dijkstra_snippet


def test_cpp_mutator_skips_includes_templates_and_streams_but_hits_cp_traps():
    cpp_code = (
        "#include <iostream>\n"
        "#include <vector>\n"
        "int main() {\n"
        "    std::vector<long long> a = {1, 2};\n"
        "    long long sum = 0LL;\n"
        "    for (int i = 0; i < 2; ++i) {\n"
        "        if (a[i] >= 1) sum += a[i];\n"
        "    }\n"
        '    std::cout << (sum == 3 ? "a < b" : "x") << "\\n";\n'
        "}\n"
    )
    mutants = generate_mutants("cpp", cpp_code, "cpp_acc", max_mutants=4)
    assert len(mutants) >= 2
    ops = {m.operator for m in mutants}
    assert "CP_0LL_to_0" in ops
    for m in mutants:
        assert "#include <iostream>" in m.code
        assert "std::vector<long long>" in m.code
        assert '"a < b"' in m.code  # string literals untouched


def test_cpp_mutator_hits_duplicate_shrink_guard():
    rotated = (
        "if (a[l] == a[m] && a[m] == a[r]) {\n"
        "    ++l; --r;\n"
        "}\n"
    )
    mutants = generate_mutants("cpp", rotated, "cpp_rot", max_mutants=3)
    assert any(m.operator == "CP_drop_dup_shrink" for m in mutants)


def test_compute_mutation_metrics_excludes_stillborn_and_equivalent():
    rows = [
        {"outcome": "killed"},
        {"outcome": "killed"},
        {"outcome": "killed"},
        {"outcome": "survived"},
        {"outcome": "stillborn"},
        {"outcome": "equivalent"},
    ]
    metrics = compute_mutation_metrics(rows)
    assert metrics == {
        "total": 6,
        "killed": 3,
        "survived": 1,
        "stillborn": 1,
        "equivalent": 1,
        "valid_non_equivalent": 4,
        "mutation_kill_rate": 0.75,
    }

    assert compute_mutation_metrics([])["mutation_kill_rate"] is None


def test_generate_mutants_rejects_unknown_language():
    with pytest.raises(ValueError, match="Unsupported language"):
        generate_mutants("java", "class A {}", "java_test")