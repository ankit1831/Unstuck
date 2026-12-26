import json
import re
import time
from pathlib import Path

import tree_sitter_cpp as tscpp
import tree_sitter_python as tspython
from tree_sitter import Language, Parser

ROOT = Path(__file__).resolve().parents[1]
CASES_PATH = ROOT / "benchmarks" / "v5_0_golden" / "cases.jsonl"

PY_PARSER = Parser(Language(tspython.language()))
CPP_PARSER = Parser(Language(tscpp.language()))

CMP_OPS = {"<", "<=", ">", ">=", "==", "!="}
LOOP_NODES = {"for_statement", "while_statement", "for_range_loop", "do_statement"}


def walk(node):
    yield node
    for child in node.children:
        yield from walk(child)


def inspect_code(label: str, lang: str, code: str) -> None:
    parser = PY_PARSER if lang == "python" else CPP_PARSER
    t0 = time.perf_counter()
    tree = parser.parse(code.encode("utf-8"))
    ms = round((time.perf_counter() - t0) * 1000, 3)

    loops = []
    comparisons = []
    target_parent = "comparison_operator" if lang == "python" else "binary_expression"

    for node in walk(tree.root_node):
        if node.type in LOOP_NODES:
            loops.append((node.start_point[0] + 1, node.type))
        elif node.type == target_parent:
            for ch in node.children:
                if ch.type in CMP_OPS:
                    line = ch.start_point[0] + 1
                    expr = node.text.decode("utf-8", errors="replace").replace("\n", " ")
                    comparisons.append((line, ch.type, expr[:60]))

    regex_hits = re.findall(r"<=|>=|==|!=|<|>", code)
    print(f"=== {label} ({lang}) ===")
    print(f"Parse time: {ms} ms | Syntax error: {tree.root_node.has_error}")
    print(f"Loops ({len(loops)}): {loops}")
    print(f"Regex op hits: {len(regex_hits)} | Tree-sitter real comparisons: {len(comparisons)}")
    for line, op, expr in comparisons:
        print(f"  L{line:02d} [{op:<2}] {expr}")
    print()


def main() -> None:
    rows = [json.loads(l) for l in CASES_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    py_case = next(r for r in rows if r["id"] == "v5_count_connected_components_buggy")
    cpp_case = next(r for r in rows if r["language"] == "cpp" and r["label"] == "buggy")

    trap_cpp = (
        "#include <bits/stdc++.h>\n"
        "// comment trap: x <= y && a > b\n"
        "using namespace std;\n"
        "int main() {\n"
        "    vector<pair<int,int>> v;\n"
        "    int a = 1, b = 2;\n"
        "    cout << (a <= b) << endl;\n"
        "    return 0;\n"
        "}\n"
    )

    inspect_code(py_case["id"], "python", py_case["code"])
    inspect_code(cpp_case["id"], "cpp", cpp_case["code"])
    inspect_code("cpp_regex_trap", "cpp", trap_cpp)


if __name__ == "__main__":
    main()