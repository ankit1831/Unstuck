from __future__ import annotations

import subprocess
import sys

from services.verification.leetcode_adapter import (
    detect_submission_mode,
    prepare_submission_for_verification,
    wrap_leetcode_submission,
)


def test_standalone_python_function_auto_wraps_and_runs():
    code = (
        "def is_even(x):\n"
        "    return x % 2 == 0\n\n"
        "def count_evens(nums):\n"
        "    return sum(1 for x in nums if is_even(x))\n"
    )
    analysis = detect_submission_mode("python", code)
    assert analysis.mode == "standalone_function"
    assert analysis.signature is not None
    assert analysis.signature.class_name == ""
    assert analysis.signature.method_name == "count_evens"

    wrapped = wrap_leetcode_submission("python", code, analysis.signature)
    assert "Solution()" not in wrapped
    run = subprocess.run(
        [sys.executable, "-c", wrapped],
        input="[[1, 2, 3, 4, 6]]\n[[1, 3, 5]]\n",
        check=True,
        capture_output=True,
        text=True,
    )
    assert run.stdout.strip().splitlines() == ["3", "0"]


def test_standalone_cpp_function_without_headers_or_class_wraps_cleanly():
    code = (
        "int helper(int x) { return x * 2; }\n"
        "int doubleSum(vector<int>& nums) {\n"
        "    int total = 0;\n"
        "    for (int x : nums) total += helper(x);\n"
        "    return total;\n"
        "}\n"
    )
    prep = prepare_submission_for_verification(
        "cpp",
        code,
        "Given an array of ints, return twice the sum of its elements.",
        "custom_problem",
    )
    assert prep.precheck_report is None
    assert prep.analysis.mode == "standalone_function"
    assert prep.analysis.signature is not None
    assert prep.analysis.signature.method_name == "doubleSum"
    assert prep.effective_problem.startswith("fn_doubleSum_")
    assert "#include <vector>" in prep.wrapped_code
    assert "Solution _lc_sol;" not in prep.wrapped_code
    assert "doubleSum(_lc_arg0)" in prep.wrapped_code


def test_stdio_cpp_auto_injects_missing_headers_and_namespace():
    code = (
        "int main() {\n"
        "    int n; cin >> n;\n"
        "    vector<int> a(n);\n"
        "    for (int i = 0; i < n; i++) cin >> a[i];\n"
        "    sort(a.begin(), a.end());\n"
        "    cout << a[0];\n"
        "}\n"
    )
    prep = prepare_submission_for_verification(
        "cpp", code, "Print the minimum element in the array.", "min_elem"
    )
    assert prep.analysis.mode == "stdio"
    assert prep.precheck_report is None
    assert "#include <iostream>" in prep.wrapped_code
    assert "#include <vector>" in prep.wrapped_code
    assert "#include <algorithm>" in prep.wrapped_code
    assert "using namespace std;" in prep.wrapped_code


def test_bare_snippets_python_and_cpp_fast_path_to_tutor():
    py_bare = "total = 0\nfor x in arr:\n    total += x\n"
    prep_py = prepare_submission_for_verification("python", py_bare, "Sum an array.", "sum_arr")
    assert prep_py.analysis.mode == "bare_snippet"
    assert prep_py.precheck_report is not None
    assert "bare_snippet_no_entrypoint" in prep_py.precheck_report["fault_tags"]

    cpp_bare = "for (int i = 0; i < n; i++) {\n    ans += a[i];\n}\n"
    prep_cpp = prepare_submission_for_verification("cpp", cpp_bare, "Sum an array.", "sum_arr")
    assert prep_cpp.analysis.mode == "bare_snippet"
    assert prep_cpp.precheck_report is not None
    assert "bare_snippet_no_entrypoint" in prep_cpp.precheck_report["fault_tags"]