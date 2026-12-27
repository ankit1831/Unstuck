from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from services.api.app import create_app
from services.api.presets import PRESETS
from services.sandbox.executor import execute_code, get_available_runnable_languages
from services.verification.lang_detect import (
    RUNNABLE_LANGUAGES,
    detect_language,
    resolve_submission_language,
)


def test_runnable_languages_registry_includes_all_five():
    assert {"c", "cpp", "java", "javascript", "python"} <= RUNNABLE_LANGUAGES


def test_detect_all_five_languages_and_disambiguation():
    c_code = """
    #include <stdio.h>
    #include <stdlib.h>
    int main() {
        int n;
        scanf("%d", &n);
        printf("%d\\n", n * 2);
        return 0;
    }
    """
    cpp_code = """
    #include <iostream>
    #include <vector>
    using namespace std;
    int main() {
        int n;
        cin >> n;
        vector<int> a(n);
        cout << a.size() << endl;
    }
    """
    java_code = """
    import java.util.Scanner;
    public class Main {
        public static void main(String[] args) {
            Scanner sc = new Scanner(System.in);
            System.out.println(sc.next());
        }
    }
    """
    js_code = """
    const fs = require('fs');
    const data = fs.readFileSync(0, 'utf8').trim();
    const nums = data.split(/\\s+/).map(Number);
    console.log(nums.join(' '));
    """
    py_code = """
    import sys
    def solve():
        x = int(sys.stdin.readline())
        print(x * 2)
    solve()
    """

    assert detect_language(c_code).language == "c"
    assert detect_language(cpp_code).language == "cpp"
    assert detect_language(java_code).language == "java"
    assert detect_language(js_code).language == "javascript"
    assert detect_language(py_code).language == "python"

    for lang_key, snippet in [
        ("c", c_code),
        ("cpp", cpp_code),
        ("java", java_code),
        ("javascript", js_code),
        ("python", py_code),
    ]:
        eff, det, mismatch = resolve_submission_language("auto", snippet)
        assert eff == lang_key
        assert det.runnable is True
        assert mismatch is False


def test_presets_include_java_and_javascript_traps():
    assert "java_string_eq_trap" in PRESETS
    assert PRESETS["java_string_eq_trap"]["language"] == "java"
    assert "js_sort_lex_trap" in PRESETS
    assert PRESETS["js_sort_lex_trap"]["language"] == "javascript"


def test_health_reports_dynamic_runnable_languages(tmp_path):
    from services.learner.store import LearnerStore

    app = create_app(learner_store=LearnerStore(db_path=tmp_path / "test.db"))
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    expected = get_available_runnable_languages()
    assert data["runnable_languages"] == expected
    assert "python" in data["runnable_languages"]


@pytest.mark.skipif(shutil.which("gcc") is None, reason="gcc not installed locally")
def test_execute_code_c_pass_and_buggy():
    pass_code = (
        "#include <stdio.h>\n"
        "int main() {\n"
        "    int a, b;\n"
        "    if (scanf(\"%d %d\", &a, &b) != 2) return 1;\n"
        "    printf(\"%d\\n\", a + b);\n"
        "    return 0;\n"
        "}\n"
    )
    bug_code = pass_code.replace("a + b", "a - b")

    ok = execute_code("c", pass_code, stdin="3 4\n")
    assert ok["backend"] == "local_c"
    assert ok["exit_code"] == 0
    assert ok["output"].strip() == "7"

    bad = execute_code("c", bug_code, stdin="3 4\n")
    assert bad["backend"] == "local_c"
    assert bad["exit_code"] == 0
    assert bad["output"].strip() == "-1"


@pytest.mark.skipif(
    not (shutil.which("javac") and shutil.which("java")),
    reason="javac/java not installed locally",
)
def test_execute_code_java_pass_buggy_and_custom_class():
    preset = PRESETS["java_string_eq_trap"]
    bug_res = execute_code("java", preset["student_code"], stdin="yes\n")
    assert bug_res["backend"] == "local_java"
    assert bug_res["exit_code"] == 0
    assert bug_res["output"].strip() == "NO"

    fixed_code = preset["student_code"].replace('s == "yes"', 's.equals("yes")')
    ok_res = execute_code("java", fixed_code, stdin="yes\n")
    assert ok_res["backend"] == "local_java"
    assert ok_res["exit_code"] == 0
    assert ok_res["output"].strip() == "YES"

    custom_class = (
        "public class CustomRunner {\n"
        "    public static void main(String[] args) {\n"
        "        System.out.println(\"ok\");\n"
        "    }\n"
        "}\n"
    )
    custom_res = execute_code("java", custom_class, stdin="")
    assert custom_res["backend"] == "local_java"
    assert custom_res["exit_code"] == 0
    assert custom_res["output"].strip() == "ok"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed locally")
def test_execute_code_javascript_pass_and_buggy():
    preset = PRESETS["js_sort_lex_trap"]
    bug_res = execute_code("javascript", preset["student_code"], stdin="3\n10 2 1\n")
    assert bug_res["backend"] == "local_javascript"
    assert bug_res["exit_code"] == 0
    assert bug_res["output"].strip() == "1 10 2"

    fixed_code = preset["student_code"].replace("arr.sort();", "arr.sort((a, b) => a - b);")
    ok_res = execute_code("javascript", fixed_code, stdin="3\n10 2 1\n")
    assert ok_res["backend"] == "local_javascript"
    assert ok_res["exit_code"] == 0
    assert ok_res["output"].strip() == "1 2 10"
