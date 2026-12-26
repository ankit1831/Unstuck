from __future__ import annotations

import re
from typing import Any

from services.gateway import gateway_span

_PARSERS: dict[str, Any] = {}

_CMP_OPS = frozenset({"<", "<=", ">", ">=", "==", "!="})
_LOOP_NODE_TYPES = frozenset({"for_statement", "while_statement", "for_range_loop", "do_statement"})

_CPP_SKIP_SUBTREES = frozenset({
    "comment",
    "string_literal",
    "char_literal",
    "raw_string_literal",
    "concatenated_string",
    "preproc_include",
    "preproc_def",
    "preproc_function_def",
    "preproc_call",
    "preproc_if",
    "preproc_ifdef",
    "preproc_elif",
    "preproc_else",
    "template_argument_list",
    "template_parameter_list",
})

_CPP_CMP_REPLACEMENTS: dict[str, list[str]] = {
    "<": ["<="],
    "<=": ["<"],
    ">": [">="],
    ">=": [">"],
    "==": ["!="],
    "!=": ["=="],
}

_CPP_ARITH_REPLACEMENTS: dict[str, list[str]] = {
    "+": ["-"],
    "-": ["+"],
}

_CPP_LOGIC_REPLACEMENTS: dict[str, list[str]] = {
    "&&": ["||"],
}

_INC_STMT_RE = re.compile(r"^\+\+\s*[A-Za-z_]\w*\s*;$")
_DEC_STMT_RE = re.compile(r"^--\s*[A-Za-z_]\w*\s*;$")


def _get_parser(language: str) -> Any:
    key = (language or "").strip().lower()
    if key in _PARSERS:
        return _PARSERS[key]

    from tree_sitter import Language, Parser

    if key == "python":
        import tree_sitter_python as tspython

        parser = Parser(Language(tspython.language()))
    elif key == "cpp":
        import tree_sitter_cpp as tscpp

        parser = Parser(Language(tscpp.language()))
    else:
        raise ValueError(f"Unsupported Tree-sitter language: {language!r}")

    _PARSERS[key] = parser
    return parser


def _collect_error_lines(root: Any) -> list[int]:
    lines: set[int] = set()
    stack = [root]
    while stack:
        node = stack.pop()
        if node.is_error or node.is_missing:
            lines.add(int(node.start_point[0]) + 1)
            continue
        if node.has_error:
            stack.extend(node.children)
    return sorted(lines)


def check_syntax(language: str, code: str) -> dict[str, Any]:
    """Check source syntax via Tree-sitter without executing code."""
    with gateway_span("unstuck.verify.ast_precheck", language=language):
        parser = _get_parser(language)
        tree = parser.parse((code or "").encode("utf-8"))
        root = tree.root_node
        error_lines = _collect_error_lines(root) if root.has_error else []
        return {
            "valid": not root.has_error,
            "language": language,
            "error_lines": error_lines,
        }


def extract_ast_summary(language: str, code: str) -> dict[str, Any]:
    """Return lightweight loop and comparison counts parsed by Tree-sitter."""
    parser = _get_parser(language)
    tree = parser.parse((code or "").encode("utf-8"))
    root = tree.root_node
    target_parent = "comparison_operator" if language == "python" else "binary_expression"

    loop_count = 0
    comparison_count = 0
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type in _LOOP_NODE_TYPES:
            loop_count += 1
        elif node.type == target_parent:
            for ch in node.children:
                if ch.type in _CMP_OPS:
                    comparison_count += 1
                    break
        stack.extend(node.children)

    return {
        "valid": not root.has_error,
        "loop_count": loop_count,
        "comparison_count": comparison_count,
    }


def _node_text(raw: bytes, node: Any) -> str:
    return raw[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _in_stream_expr(node: Any) -> bool:
    cur = node.parent
    while cur is not None:
        if cur.type == "binary_expression":
            op_node = cur.child_by_field_name("operator")
            if op_node is not None and op_node.type in ("<<", ">>"):
                return True
        if cur.type in ("expression_statement", "compound_statement"):
            return False
        cur = cur.parent
    return False


def find_cpp_mutation_sites(code: str) -> list[dict[str, Any]]:
    """Find safe C++ CP mutation sites via Tree-sitter byte offsets.

    Naturally skips #include/preprocessor lines, comments, string/char literals,
    template argument lists (e.g. vector<int>), and stream shifts (<< / >>).
    """
    parser = _get_parser("cpp")
    raw = (code or "").encode("utf-8")
    tree = parser.parse(raw)
    sites: list[dict[str, Any]] = []

    def _visit(node: Any) -> None:
        if node.type in _CPP_SKIP_SUBTREES:
            return

        if node.type == "compound_statement":
            named = [c for c in node.children if c.type == "expression_statement"]
            for i in range(len(named) - 1):
                s1, s2 = named[i], named[i + 1]
                t1 = _node_text(raw, s1).strip()
                t2 = _node_text(raw, s2).strip()
                if _INC_STMT_RE.match(t1) and _DEC_STMT_RE.match(t2):
                    sites.append({
                        "start_byte": s1.start_byte,
                        "end_byte": s2.end_byte,
                        "line": int(s1.start_point[0]) + 1,
                        "kind": "dup_shrink",
                        "original": _node_text(raw, node)[
                            s1.start_byte - node.start_byte : s2.end_byte - node.start_byte
                        ],
                        "replacements": [""],
                    })

        elif node.type == "binary_expression":
            op_node = node.child_by_field_name("operator")
            if op_node is not None:
                op_txt = op_node.type
                if op_txt in _CPP_CMP_REPLACEMENTS:
                    sites.append({
                        "start_byte": op_node.start_byte,
                        "end_byte": op_node.end_byte,
                        "line": int(op_node.start_point[0]) + 1,
                        "kind": "comparison",
                        "original": op_txt,
                        "replacements": list(_CPP_CMP_REPLACEMENTS[op_txt]),
                    })
                elif op_txt in _CPP_LOGIC_REPLACEMENTS:
                    sites.append({
                        "start_byte": op_node.start_byte,
                        "end_byte": op_node.end_byte,
                        "line": int(op_node.start_point[0]) + 1,
                        "kind": "logical",
                        "original": op_txt,
                        "replacements": list(_CPP_LOGIC_REPLACEMENTS[op_txt]),
                    })
                elif op_txt in _CPP_ARITH_REPLACEMENTS and not _in_stream_expr(node):
                    sites.append({
                        "start_byte": op_node.start_byte,
                        "end_byte": op_node.end_byte,
                        "line": int(op_node.start_point[0]) + 1,
                        "kind": "arithmetic",
                        "original": op_txt,
                        "replacements": list(_CPP_ARITH_REPLACEMENTS[op_txt]),
                    })

        elif node.type == "sized_type_specifier":
            txt = " ".join(_node_text(raw, node).split())
            if txt == "long long":
                sites.append({
                    "start_byte": node.start_byte,
                    "end_byte": node.end_byte,
                    "line": int(node.start_point[0]) + 1,
                    "kind": "type_specifier",
                    "original": _node_text(raw, node),
                    "replacements": ["int"],
                })

        elif node.type == "number_literal":
            txt = _node_text(raw, node)
            if txt in ("0LL", "0ll"):
                sites.append({
                    "start_byte": node.start_byte,
                    "end_byte": node.end_byte,
                    "line": int(node.start_point[0]) + 1,
                    "kind": "ll_literal",
                    "original": txt,
                    "replacements": ["0"],
                })
            elif txt in ("1LL", "1ll"):
                sites.append({
                    "start_byte": node.start_byte,
                    "end_byte": node.end_byte,
                    "line": int(node.start_point[0]) + 1,
                    "kind": "ll_literal",
                    "original": txt,
                    "replacements": ["1"],
                })
            elif txt in ("0", "1") and not _in_stream_expr(node):
                parent = node.parent
                in_loop_or_cmp = False
                if parent is not None and parent.type == "binary_expression":
                    pop = parent.child_by_field_name("operator")
                    if pop is not None and pop.type in (_CMP_OPS | {"+", "-"}):
                        in_loop_or_cmp = True
                cur = parent
                while not in_loop_or_cmp and cur is not None:
                    if cur.type == "for_statement":
                        in_loop_or_cmp = True
                        break
                    if cur.type in ("compound_statement", "function_definition"):
                        break
                    cur = cur.parent
                if in_loop_or_cmp:
                    sites.append({
                        "start_byte": node.start_byte,
                        "end_byte": node.end_byte,
                        "line": int(node.start_point[0]) + 1,
                        "kind": "literal_offbyone",
                        "original": txt,
                        "replacements": ["1" if txt == "0" else "0"],
                    })

        for ch in node.children:
            _visit(ch)

    _visit(tree.root_node)
    sites.sort(key=lambda s: (s["line"], s["start_byte"], s["kind"]))
    return sites
