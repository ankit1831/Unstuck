from __future__ import annotations

from services.verification.ast_utils import (
    check_syntax,
    extract_ast_summary,
    find_cpp_mutation_sites,
)
from services.verification.consensus import cross_check_oracles
from services.verification.mutator import generate_mutants


def test_check_syntax_valid_and_broken_python_and_cpp():
    ok_py = check_syntax("python", "def f(x):\n    return x + 1\n")
    assert ok_py["valid"] is True and ok_py["language"] == "python" and ok_py["error_lines"] == []

    bad_py = check_syntax("python", "def f(x):\n    if x < 5\n        return x\n")
    assert bad_py["valid"] is False and bad_py["language"] == "python" and len(bad_py["error_lines"]) >= 1

    ok_cpp = check_syntax("cpp", "int main() { int x = 1; return x == 1 ? 0 : 1; }\n")
    assert ok_cpp["valid"] is True and ok_cpp["language"] == "cpp" and ok_cpp["error_lines"] == []

    bad_cpp = check_syntax("cpp", "int main() { int x = 1; if (x < 2 { return 0; }\n")
    assert bad_cpp["valid"] is False and bad_cpp["language"] == "cpp" and len(bad_cpp["error_lines"]) >= 1

    summary = extract_ast_summary("python", "for i in range(5):\n    if i < 3:\n        pass\n")
    assert summary == {"valid": True, "loop_count": 1, "comparison_count": 1}


def test_find_cpp_mutation_sites_skips_traps_and_hits_real_sites():
    cpp = (
        "#include <bits/stdc++.h>\n"
        "// comment trap: x <= y && a > b\n"
        "using namespace std;\n"
        "int main() {\n"
        "    vector<pair<int,int>> v;\n"
        "    long long total = 0;\n"
        "    int a = 1, b = 2;\n"
        '    cout << (a <= b) << "x < y" << endl;\n'
        "    return 0;\n"
        "}\n"
    )
    sites = find_cpp_mutation_sites(cpp)

    # Line 1 (#include), line 2 (comment), line 5 (vector<pair<int,int>>) must not be targeted.
    assert all(s["line"] not in (1, 2, 5) for s in sites)

    # Must catch real comparison `<=` on line 8 and `long long` on line 6.
    assert any(s["kind"] == "comparison" and s["original"] == "<=" and s["line"] == 8 for s in sites)
    assert any(s["kind"] == "type_specifier" and s["original"] == "long long" and s["line"] == 6 for s in sites)
    # Stream shift `<<` must never appear as a mutation site.
    assert all(s["original"] != "<<" for s in sites)


def test_generate_cpp_mutants_valid_and_preserves_headers_templates_streams():
    cpp = (
        "#include <iostream>\n"
        "#include <vector>\n"
        "using namespace std;\n"
        "int main() {\n"
        "    vector<pair<int,int>> v = {{1, 2}};\n"
        "    long long ans = 0LL;\n"
        "    for (int i = 0; i < (int)v.size(); ++i) {\n"
        "        if (v[i].first <= v[i].second) ans += v[i].first;\n"
        "    }\n"
        '    cout << ans << "a < b" << "\\n";\n'
        "    return 0;\n"
        "}\n"
    )
    mutants = generate_mutants("cpp", cpp, "cpp_ts", max_mutants=6)
    assert len(mutants) >= 3
    for m in mutants:
        assert check_syntax("cpp", m.code)["valid"] is True
        assert "#include <iostream>" in m.code
        assert "vector<pair<int,int>>" in m.code
        assert "cout <<" in m.code
        assert '"a < b"' in m.code


def test_cross_check_oracles_sample_guard_catches_wrong_token_order():
    strategy_code = (
        "from hypothesis import strategies as st\n"
        "def build_strategy():\n"
        "    return st.just('2 2\\n10 1\\n')\n"
    )

    # Two agreeing solvers that BOTH misread token order (n -> weights -> D instead of n D -> weights).
    wrong_order_solver = (
        "import sys\n"
        "data = list(map(int, sys.stdin.read().split()))\n"
        "n = data[0]\n"
        "w = data[1:1 + n]\n"
        "d = data[1 + n]\n"
        "print(sum(w) + d)\n"
    )
    res_bad = cross_check_oracles(
        solver_a_code=wrong_order_solver,
        solver_b_code=wrong_order_solver,
        strategy_code=strategy_code,
        max_examples=5,
        sample_stdin="2 2\n10 1\n",
        sample_expected="10",
        problem="token_order_test",
    )
    assert res_bad["status"] == "AMBIGUOUS_SPEC"
    assert res_bad["oracle_code"] is None
    assert res_bad["disagreement"]["stdin"] == "2 2\n10 1\n"
    assert res_bad["disagreement"]["expected"] == "10"

    # Two agreeing solvers that read the correct token order (n D -> weights) and match sample output.
    right_order_solver = (
        "import sys\n"
        "data = list(map(int, sys.stdin.read().split()))\n"
        "n, d = data[0], data[1]\n"
        "w = data[2:2 + n]\n"
        "print(w[0] if d >= 1 else sum(w))\n"
    )
    res_ok = cross_check_oracles(
        solver_a_code=right_order_solver,
        solver_b_code=right_order_solver,
        strategy_code=strategy_code,
        max_examples=5,
        sample_stdin="2 2\n10 1\n",
        sample_expected="10",
        problem="token_order_test",
    )
    assert res_ok["status"] == "CONSENSUS_OK"
    assert res_ok["oracle_code"] == right_order_solver
