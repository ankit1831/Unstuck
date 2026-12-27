from __future__ import annotations

import ast
import hashlib
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

Language = Literal["c", "cpp", "java", "javascript", "python"]
SubmissionMode = Literal[
    "stdio",
    "leetcode",
    "standalone_function",
    "bare_snippet",
    "leetcode_incomplete",
    "leetcode_design",
    "empty",
]

_HELPER_NAMES = {
    "solve",
    "dfs",
    "bfs",
    "helper",
    "rec",
    "recurse",
    "backtrack",
    "dp",
    "util",
    "check",
    "memo",
    "go",
    "f",
    "fn",
}

_CPP_PRIMITIVES = {
    "int",
    "long",
    "long long",
    "unsigned int",
    "unsigned long",
    "unsigned long long",
    "size_t",
    "int32_t",
    "int64_t",
    "double",
    "float",
    "bool",
    "char",
    "string",
}

_CPP_NODE_STRUCTS = {"ListNode", "TreeNode"}

_CPP_HEADER_HINTS: tuple[tuple[str, str], ...] = (
    ("<iostream>", r"\b(?:cin|cout|cerr|getline)\b"),
    ("<vector>", r"\bvector\s*<"),
    ("<string>", r"\bstring\b|\bstoi\b|\bstoll\b|\bto_string\b"),
    ("<algorithm>", r"\b(?:sort|reverse|min|max|lower_bound|upper_bound|fill|count|swap|find|max_element|min_element)\b"),
    ("<numeric>", r"\b(?:accumulate|iota|gcd|lcm)\b"),
    ("<queue>", r"\b(?:queue|priority_queue)\s*<"),
    ("<stack>", r"\bstack\s*<"),
    ("<deque>", r"\bdeque\s*<"),
    ("<map>", r"\b(?:map|multimap)\s*<"),
    ("<unordered_map>", r"\bunordered_map\s*<"),
    ("<set>", r"\b(?:set|multiset)\s*<"),
    ("<unordered_set>", r"\bunordered_set\s*<"),
    ("<utility>", r"\b(?:pair\s*<|make_pair)\b"),
    ("<climits>", r"\b(?:INT_MAX|INT_MIN|LLONG_MAX|LLONG_MIN|LONG_MAX|LONG_MIN)\b"),
    ("<cmath>", r"\b(?:sqrt|pow|abs|fabs|ceil|floor|log|log2|log10)\b"),
    ("<cstdint>", r"\b(?:int32_t|int64_t|uint32_t|uint64_t)\b"),
    ("<sstream>", r"\b(?:stringstream|istringstream|ostringstream)\b"),
    ("<iomanip>", r"\b(?:setprecision|fixed)\b"),
    ("<cctype>", r"\b(?:isdigit|isalpha|isalnum|isspace|tolower|toupper)\b"),
    ("<limits>", r"\bnumeric_limits\s*<"),
)

_WEAK_STATEMENT_PREFIXES = (
    "analyze the student's code carefully",
    "no statement provided",
)


class ParamSpec(BaseModel):
    name: str
    type_str: str


class MethodSignature(BaseModel):
    language: Language
    class_name: str = "Solution"  # "" for standalone free functions
    method_name: str
    return_type: str = "Any"
    params: list[ParamSpec] = Field(default_factory=list)
    uses_list_node: bool = False
    uses_tree_node: bool = False


class SubmissionAnalysis(BaseModel):
    mode: SubmissionMode
    ready_for_verification: bool
    language: Language
    signature: MethodSignature | None = None
    issues: list[str] = Field(default_factory=list)
    summary: str = ""


class PreparedSubmission(BaseModel):
    analysis: SubmissionAnalysis
    wrapped_code: str
    effective_problem: str
    effective_statement: str
    precheck_report: dict[str, Any] | None = None


def _norm_ident(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _is_weak_statement(statement: str) -> bool:
    low = (statement or "").strip().lower()
    if not low:
        return True
    return any(low.startswith(pref) for pref in _WEAK_STATEMENT_PREFIXES)


def _strip_cpp_comments_and_strings(code: str) -> str:
    """Replace comments and string/char literal interiors with spaces, preserving newlines."""
    n = len(code)
    out: list[str] = []
    i = 0
    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            out.append("  ")
            i += 2
            while i < n and code[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n:
                if code[i] == "*" and i + 1 < n and code[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if code[i] == "\n" else " ")
                i += 1
            continue
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                c = code[i]
                if c == "\\" and i + 1 < n:
                    out.append("\n" if code[i + 1] == "\n" else " ")
                    out.append(" ")
                    i += 2
                    continue
                out.append("\n" if c == "\n" else " ")
                i += 1
                if c == '"':
                    break
            continue
        if ch == "'":
            prev = code[i - 1] if i > 0 else " "
            if not (prev.isalnum() or prev == "_"):
                out.append(" ")
                i += 1
                while i < n:
                    c = code[i]
                    if c == "\\" and i + 1 < n:
                        out.append(" ")
                        out.append(" ")
                        i += 2
                        continue
                    out.append("\n" if c == "\n" else " ")
                    i += 1
                    if c == "'":
                        break
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _line_of(text: str, idx: int) -> int:
    return text.count("\n", 0, max(0, idx)) + 1


def _check_cpp_syntax_issues(stripped: str) -> list[str]:
    issues: list[str] = []
    pairs = {"{": "}", "(": ")", "[": "]"}
    closing = {v: k for k, v in pairs.items()}
    stack: list[tuple[str, int]] = []

    for idx, ch in enumerate(stripped):
        if ch in pairs:
            stack.append((ch, _line_of(stripped, idx)))
        elif ch in closing:
            if not stack or stack[-1][0] != closing[ch]:
                issues.append(f"Unexpected '{ch}' on line {_line_of(stripped, idx)}.")
                break
            stack.pop()

    for opener, ln in stack:
        issues.append(f"Unclosed '{opener}' opened on line {ln}.")

    for m in re.finditer(r",\s*\)", stripped):
        issues.append(f"Missing argument after comma before ')' on line {_line_of(stripped, m.start())}.")
    for m in re.finditer(r"\(\s*,", stripped):
        issues.append(f"Missing argument before comma after '(' on line {_line_of(stripped, m.start())}.")
    for m in re.finditer(r",\s*,", stripped):
        issues.append(f"Empty argument between commas on line {_line_of(stripped, m.start())}.")

    unicode_ops = {
        "\u2264": "<=",
        "\u2265": ">=",
        "\u2260": "!=",
        "\u2212": "-",
    }
    for glyph, ascii_op in unicode_ops.items():
        if glyph in stripped:
            ln = _line_of(stripped, stripped.find(glyph))
            issues.append(f"Non-ASCII operator '{glyph}' on line {ln} (replace with '{ascii_op}').")

    kw_func_re = re.compile(
        r"(?<!\w)(?:const\s+)?(?:unsigned\s+|signed\s+|long\s+)*"
        r"(?:int|short|long|char|bool|float|double|void|string|auto|vector\s*<[^>\n]+>)"
        r"\s*(?:[*&]+\s*)?\b"
        r"(do|default|case|break|continue|class|struct|namespace|template|typename|"
        r"operator|try|catch|throw|new|delete|return|switch|goto|register|extern|typedef|using)\s*\("
    )
    for m in kw_func_re.finditer(stripped):
        kw = m.group(1)
        ln = _line_of(stripped, m.start(1))
        issues.append(f"'{kw}' is a reserved C++ keyword and cannot be used as a function name on line {ln}.")

    return issues


def _find_matching(text: str, open_idx: int, open_ch: str, close_ch: str) -> int:
    depth = 0
    for i in range(open_idx, len(text)):
        if text[i] == open_ch:
            depth += 1
        elif text[i] == close_ch:
            depth -= 1
            if depth == 0:
                return i
    return -1


def _split_top_level(text: str, sep: str = ",") -> list[str]:
    parts: list[str] = []
    angle = paren = bracket = brace = 0
    start = 0
    for i, ch in enumerate(text):
        if ch == "<":
            angle += 1
        elif ch == ">" and angle > 0:
            angle -= 1
        elif ch == "(":
            paren += 1
        elif ch == ")" and paren > 0:
            paren -= 1
        elif ch == "[":
            bracket += 1
        elif ch == "]" and bracket > 0:
            bracket -= 1
        elif ch == "{":
            brace += 1
        elif ch == "}" and brace > 0:
            brace -= 1
        elif ch == sep and angle == 0 and paren == 0 and bracket == 0 and brace == 0:
            piece = text[start:i].strip()
            if piece:
                parts.append(piece)
            start = i + 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _clean_cpp_type(raw_type: str) -> str:
    t = raw_type.strip()
    t = re.sub(r"\bconst\b", "", t)
    t = re.sub(r"\bvolatile\b", "", t)
    t = re.sub(r"\bstd::", "", t)
    t = t.replace("&", " ")
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s*<\s*", "<", t)
    t = re.sub(r"\s*>\s*", ">", t)
    t = re.sub(r"\s*,\s*", ", ", t)
    t = re.sub(r"\s*\*\s*", "*", t)
    if t == "long long int":
        t = "long long"
    elif t == "long int":
        t = "long"
    return t


def _cpp_type_supported(clean_type: str) -> bool:
    if clean_type in _CPP_PRIMITIVES or clean_type in ("ListNode*", "TreeNode*"):
        return True
    if clean_type.startswith("vector<") and clean_type.endswith(">"):
        inner = clean_type[len("vector<") : -1].strip()
        return _cpp_type_supported(inner)
    return False


def _ensure_cpp_headers(code: str) -> str:
    """Prepend missing standard C++ headers and `using namespace std;` for standalone stdio runs."""
    if re.search(r"#\s*include\s*<\s*bits/stdc\+\+\.h\s*>", code):
        if "using namespace std" not in code and not re.search(r"\bstd::", code):
            return code.rstrip() + "\n"
        return code

    stripped = _strip_cpp_comments_and_strings(code)
    existing = set(re.findall(r"#\s*include\s*(<[^>]+>)", code))
    to_add: list[str] = []
    for header, pattern in _CPP_HEADER_HINTS:
        if header not in existing and re.search(pattern, stripped):
            to_add.append(f"#include {header}")

    needs_using = (
        "using namespace std" not in stripped
        and not re.search(r"\bstd::", stripped)
        and bool(re.search(r"\b(?:cin|cout|cerr|getline|vector|string|sort|min|max|map|unordered_map|set|unordered_set|queue|stack|priority_queue|deque|pair|accumulate|swap)\b", stripped))
    )
    if not to_add and not needs_using:
        return code

    prefix_lines = list(to_add)
    if needs_using:
        prefix_lines.append("using namespace std;")
    return "\n".join(prefix_lines) + "\n\n" + code.lstrip()


def _choose_entry_method(
    methods: list[MethodSignature],
    problem_hint: str = "",
) -> MethodSignature | None:
    if not methods:
        return None
    norm_hint = _norm_ident(problem_hint)
    if norm_hint:
        for m in methods:
            nm = _norm_ident(m.method_name)
            if nm and (
                nm == norm_hint
                or (len(nm) >= 4 and nm in norm_hint)
                or (len(norm_hint) >= 4 and norm_hint in nm)
            ):
                return m
    non_helpers = [m for m in methods if m.method_name.lower() not in _HELPER_NAMES]
    pool = non_helpers if non_helpers else methods
    return pool[-1]


def _parse_cpp_params(raw_params: str) -> list[ParamSpec]:
    cleaned = raw_params.strip()
    if not cleaned or cleaned == "void":
        return []
    specs: list[ParamSpec] = []
    for idx, piece in enumerate(_split_top_level(cleaned, ",")):
        no_default = _split_top_level(piece, "=")[0].strip()
        m = re.match(r"^(.*?)([A-Za-z_]\w*)$", no_default)
        if not m:
            raise ValueError(f"Could not parse C++ parameter {piece!r}")
        raw_t, p_name = m.group(1).strip(), m.group(2).strip()
        if not raw_t:
            raise ValueError(f"Missing type for C++ parameter {piece!r}")
        clean_t = _clean_cpp_type(raw_t)
        specs.append(ParamSpec(name=p_name or f"arg{idx}", type_str=clean_t))
    return specs


def _scan_cpp_functions(
    body_stripped: str,
    body_raw: str,
    *,
    class_name: str,
    default_access: str,
    skip_preprocessor: bool = False,
) -> list[MethodSignature]:
    access = default_access
    methods: list[MethodSignature] = []
    i = 0
    header_start = 0
    n = len(body_stripped)

    while i < n:
        if skip_preprocessor and body_stripped[i] == "#" and (i == 0 or body_stripped[i - 1] == "\n"):
            nl = body_stripped.find("\n", i)
            i = (nl + 1) if nl != -1 else n
            header_start = i
            continue

        acc_m = re.match(r"(public|private|protected)\s*:", body_stripped[i:])
        if acc_m and class_name:
            access = acc_m.group(1)
            i += acc_m.end()
            header_start = i
            continue

        ch = body_stripped[i]
        if ch == ";":
            i += 1
            header_start = i
            continue
        if ch == "{":
            end_b = _find_matching(body_stripped, i, "{", "}")
            i = (end_b + 1) if end_b != -1 else n
            header_start = i
            continue
        if ch == "(":
            close_p = _find_matching(body_stripped, i, "(", ")")
            if close_p == -1:
                break
            after = close_p + 1
            while after < n and body_stripped[after].isspace():
                after += 1
            qual_m = re.match(r"(?:(?:const|noexcept|override|final)\s*)*", body_stripped[after:])
            after += qual_m.end() if qual_m else 0
            while after < n and body_stripped[after].isspace():
                after += 1

            header_raw = body_raw[header_start:i].strip()
            params_raw = body_raw[i + 1 : close_p].strip()

            if after < n and body_stripped[after] == "{":
                method_end = _find_matching(body_stripped, after, "{", "}")
                if (
                    access == "public"
                    and header_raw
                    and "operator" not in header_raw
                    and not re.search(r"\b(?:if|for|while|switch|catch|class|struct|namespace|using)\b", header_raw)
                ):
                    # Strip leading `using namespace ...;` or preprocessor lines that clung to header_raw.
                    header_lines = [
                        ln.strip()
                        for ln in header_raw.splitlines()
                        if ln.strip() and not ln.strip().startswith("#") and not ln.strip().startswith("using ")
                    ]
                    hdr_joined = " ".join(header_lines).strip()
                    hdr_clean = re.sub(r"\b(?:virtual|inline|static|explicit|constexpr)\b", "", hdr_joined).strip()
                    hm = re.match(r"^(.*?)([A-Za-z_]\w*)$", hdr_clean)
                    if hm:
                        ret_raw, m_name = hm.group(1).strip(), hm.group(2).strip()
                        if (
                            ret_raw
                            and m_name not in ("Solution", "~Solution", "main")
                            and not m_name.startswith("_")
                        ):
                            try:
                                params = _parse_cpp_params(params_raw)
                                ret_type = _clean_cpp_type(ret_raw)
                                uses_ln = any("ListNode" in p.type_str for p in params) or "ListNode" in ret_type
                                uses_tn = any("TreeNode" in p.type_str for p in params) or "TreeNode" in ret_type
                                methods.append(
                                    MethodSignature(
                                        language="cpp",
                                        class_name=class_name,
                                        method_name=m_name,
                                        return_type=ret_type,
                                        params=params,
                                        uses_list_node=uses_ln,
                                        uses_tree_node=uses_tn,
                                    )
                                )
                            except ValueError:
                                pass
                i = (method_end + 1) if method_end != -1 else n
                header_start = i
                continue
            i = close_p + 1
            continue
        i += 1

    return methods


def _validate_entry_signature(
    entry: MethodSignature,
    *,
    mode: Literal["leetcode", "standalone_function"],
    label: str,
) -> SubmissionAnalysis:
    unsupported = [p.type_str for p in entry.params if not _cpp_type_supported(p.type_str)]
    if entry.return_type != "void" and not _cpp_type_supported(entry.return_type):
        unsupported.append(entry.return_type)
    if unsupported:
        uniq = ", ".join(dict.fromkeys(unsupported))
        return SubmissionAnalysis(
            mode="leetcode_design",
            ready_for_verification=False,
            language="cpp",
            signature=entry,
            issues=[f"Unsupported auto-wrapper type(s): {uniq}"],
            summary=(
                f"Detected `{entry.method_name}`, but type(s) `{uniq}` aren't auto-wrapped yet. "
                "Proceeding directly to tutor review."
            ),
        )

    if entry.return_type == "void" and not entry.params:
        return SubmissionAnalysis(
            mode="leetcode_design",
            ready_for_verification=False,
            language="cpp",
            signature=entry,
            summary=f"Detected parameterless `void {entry.method_name}()`; proceeding to tutor review.",
        )

    return SubmissionAnalysis(
        mode=mode,
        ready_for_verification=True,
        language="cpp",
        signature=entry,
        summary=f"{label} `{entry.method_name}` ready for auto-wrapped JSON-line differential testing.",
    )


def _analyze_cpp(code: str, problem_hint: str) -> SubmissionAnalysis:
    stripped = _strip_cpp_comments_and_strings(code)
    issues = _check_cpp_syntax_issues(stripped)
    has_main = bool(re.search(r"\b(?:int|signed|void)\s+main\s*\(", stripped))
    sol_match = re.search(r"\b(class|struct)\s+(Solution)\b[^{;]*\{", stripped)

    if has_main:
        if issues:
            return SubmissionAnalysis(
                mode="stdio",
                ready_for_verification=False,
                language="cpp",
                issues=issues,
                summary="C++ syntax issues detected locally: " + " ".join(issues[:3]),
            )
        return SubmissionAnalysis(
            mode="stdio",
            ready_for_verification=True,
            language="cpp",
            summary="Standalone C++ submission with main().",
        )

    if sol_match:
        if issues:
            return SubmissionAnalysis(
                mode="leetcode_incomplete",
                ready_for_verification=False,
                language="cpp",
                issues=issues,
                summary=(
                    "Incomplete LeetCode C++ `class Solution` draft — skipped blind oracle/fuzzer: "
                    + " ".join(issues[:3])
                ),
            )

        open_brace = stripped.find("{", sol_match.start())
        close_brace = _find_matching(stripped, open_brace, "{", "}")
        if close_brace == -1:
            return SubmissionAnalysis(
                mode="leetcode_incomplete",
                ready_for_verification=False,
                language="cpp",
                issues=["Unclosed `class Solution` body."],
                summary="Unclosed `class Solution` body — finish the braces before running live verification.",
            )

        body_stripped = stripped[open_brace + 1 : close_brace]
        body_raw = code[open_brace + 1 : close_brace]
        default_acc = "public" if sol_match.group(1) == "struct" else "private"
        methods = _scan_cpp_functions(body_stripped, body_raw, class_name="Solution", default_access=default_acc)
        entry = _choose_entry_method(methods, problem_hint)
        if entry is None:
            return SubmissionAnalysis(
                mode="leetcode_incomplete",
                ready_for_verification=False,
                language="cpp",
                issues=["No complete public entry method found inside `class Solution`."],
                summary="Could not find a complete public method inside `class Solution`.",
            )
        return _validate_entry_signature(entry, mode="leetcode", label="LeetCode C++ `class Solution::`")

    # No main() and no class Solution: check syntax first, then standalone function / design class / bare snippet.
    if issues:
        return SubmissionAnalysis(
            mode="leetcode_incomplete",
            ready_for_verification=False,
            language="cpp",
            issues=issues,
            summary="Incomplete C++ code detected locally: " + " ".join(issues[:3]),
        )

    free_funcs = _scan_cpp_functions(
        stripped, code, class_name="", default_access="public", skip_preprocessor=True
    )
    if free_funcs:
        entry = _choose_entry_method(free_funcs, problem_hint)
        assert entry is not None
        return _validate_entry_signature(entry, mode="standalone_function", label="Standalone C++ function")

    for dm in re.finditer(r"\b(?:class|struct)\s+([A-Za-z_]\w*)\b[^{;]*\{", stripped):
        cname = dm.group(1)
        if cname not in _CPP_NODE_STRUCTS:
            return SubmissionAnalysis(
                mode="leetcode_design",
                ready_for_verification=False,
                language="cpp",
                summary=(
                    f"Stateful design class `{cname}` detected. "
                    "Auto-wrapping currently covers single-function `class Solution` and standalone functions; "
                    "proceeding directly to tutor review."
                ),
            )

    return SubmissionAnalysis(
        mode="bare_snippet",
        ready_for_verification=False,
        language="cpp",
        issues=["No `main()`, `class Solution`, or complete function definition found."],
        summary=(
            "Bare C++ snippet detected (no function, `class Solution`, or `main()`). "
            "Skipped blind oracle/fuzzer — proceeding directly to tutor review."
        ),
    )


def _extract_py_func_sig(item: ast.FunctionDef | ast.AsyncFunctionDef, *, class_name: str) -> MethodSignature | None:
    if item.name.startswith("_"):
        return None
    if (
        len(item.body) == 1
        and isinstance(item.body[0], ast.Expr)
        and isinstance(item.body[0].value, ast.Constant)
        and item.body[0].value.value is Ellipsis
    ):
        return None

    params: list[ParamSpec] = []
    for arg in item.args.args:
        if class_name and arg.arg in ("self", "cls"):
            continue
        t_str = ast.unparse(arg.annotation) if arg.annotation is not None else "Any"
        params.append(ParamSpec(name=arg.arg, type_str=t_str))
    ret_str = ast.unparse(item.returns) if item.returns is not None else "Any"
    sig_text = ret_str + " " + " ".join(p.type_str for p in params)
    return MethodSignature(
        language="python",
        class_name=class_name,
        method_name=item.name,
        return_type=ret_str,
        params=params,
        uses_list_node=("ListNode" in sig_text),
        uses_tree_node=("TreeNode" in sig_text),
    )


def _analyze_python(code: str, problem_hint: str) -> SubmissionAnalysis:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        ln = exc.lineno or 1
        msg = f"Python SyntaxError on line {ln}: {exc.msg}."
        mode: SubmissionMode = "leetcode_incomplete" if "class Solution" in code else "stdio"
        return SubmissionAnalysis(
            mode=mode,
            ready_for_verification=False,
            language="python",
            issues=[msg],
            summary=f"Syntax error caught locally before sandbox — {msg}",
        )

    sol_cls: ast.ClassDef | None = None
    other_classes: list[ast.ClassDef] = []
    top_funcs: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    has_top_print = False

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            if node.name == "Solution":
                sol_cls = node
            elif node.name not in _CPP_NODE_STRUCTS:
                other_classes.append(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            top_funcs.append(node)
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            if isinstance(node.value.func, ast.Name) and node.value.func.id == "print":
                has_top_print = True

    has_stdio_calls = bool(re.search(r"\b(?:input\s*\(|sys\.stdin|open\s*\(\s*0\b)", code))

    if sol_cls is not None:
        methods = [
            sig
            for item in sol_cls.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            and (sig := _extract_py_func_sig(item, class_name="Solution")) is not None
        ]
        entry = _choose_entry_method(methods, problem_hint)
        if entry is None:
            return SubmissionAnalysis(
                mode="leetcode_incomplete",
                ready_for_verification=False,
                language="python",
                issues=["No complete method found inside `class Solution`."],
                summary="Could not find a complete method inside `class Solution`.",
            )
        return SubmissionAnalysis(
            mode="leetcode",
            ready_for_verification=True,
            language="python",
            signature=entry,
            summary=(
                f"LeetCode Python `Solution.{entry.method_name}` ready for auto-wrapped "
                "JSON-line differential testing."
            ),
        )

    if has_stdio_calls:
        return SubmissionAnalysis(
            mode="stdio",
            ready_for_verification=True,
            language="python",
            summary="Standalone Python stdin/stdout submission.",
        )

    if top_funcs and not has_top_print:
        methods = [
            sig
            for fn in top_funcs
            if (sig := _extract_py_func_sig(fn, class_name="")) is not None
        ]
        entry = _choose_entry_method(methods, problem_hint)
        if entry is not None:
            return SubmissionAnalysis(
                mode="standalone_function",
                ready_for_verification=True,
                language="python",
                signature=entry,
                summary=(
                    f"Standalone Python function `{entry.method_name}` ready for auto-wrapped "
                    "JSON-line differential testing."
                ),
            )

    if other_classes:
        cls = other_classes[0]
        return SubmissionAnalysis(
            mode="leetcode_design",
            ready_for_verification=False,
            language="python",
            summary=(
                f"Stateful design class `{cls.name}` detected. "
                "Auto-wrapping currently covers `class Solution` and standalone functions; "
                "proceeding directly to tutor review."
            ),
        )

    return SubmissionAnalysis(
        mode="bare_snippet",
        ready_for_verification=False,
        language="python",
        issues=["No `input()`/`sys.stdin`, `class Solution`, or standalone function found."],
        summary=(
            "Bare Python snippet detected (no `input()`, function, or `class Solution`). "
            "Skipped blind oracle/fuzzer — proceeding directly to tutor review."
        ),
    )


def detect_submission_mode(
    language: Language,
    code: str,
    problem_hint: str = "",
) -> SubmissionAnalysis:
    stripped = (code or "").strip()
    if not stripped:
        return SubmissionAnalysis(
            mode="empty",
            ready_for_verification=False,
            language=language,
            issues=["No code was provided."],
            summary="No code was provided to verify.",
        )
    if language == "python":
        return _analyze_python(code, problem_hint)
    if language in ("c", "java", "javascript"):
        return SubmissionAnalysis(
            mode="stdio",
            ready_for_verification=True,
            language=language,
            summary=f"Standalone {language} submission.",
        )
    return _analyze_cpp(code, problem_hint)


_CPP_JSON_RUNTIME = r"""
static inline string _lc_trim(const string& s) {
    size_t a = 0, b = s.size();
    while (a < b && isspace(static_cast<unsigned char>(s[a]))) ++a;
    while (b > a && isspace(static_cast<unsigned char>(s[b - 1]))) --b;
    return s.substr(a, b - a);
}

static inline string _lc_parse_str(const string& raw) {
    string s = _lc_trim(raw);
    if (s.size() >= 2 && s.front() == '"' && s.back() == '"') {
        string out;
        for (size_t i = 1; i + 1 < s.size(); ++i) {
            if (s[i] == '\\' && i + 2 < s.size()) {
                char e = s[++i];
                if (e == 'n') out.push_back('\n');
                else if (e == 't') out.push_back('\t');
                else if (e == 'r') out.push_back('\r');
                else if (e == 'b') out.push_back('\b');
                else if (e == 'f') out.push_back('\f');
                else out.push_back(e);
            } else {
                out.push_back(s[i]);
            }
        }
        return out;
    }
    return s;
}

static inline vector<string> _lc_split_array(const string& raw) {
    string s = _lc_trim(raw);
    vector<string> out;
    if (s.empty() || s.front() != '[') {
        if (!s.empty()) out.push_back(s);
        return out;
    }
    size_t i = 1;
    while (i < s.size() && isspace(static_cast<unsigned char>(s[i]))) ++i;
    if (i < s.size() && s[i] == ']') return out;
    while (i < s.size()) {
        size_t start = i;
        int depth = 0;
        bool in_str = false;
        bool esc = false;
        while (i < s.size()) {
            char c = s[i];
            if (in_str) {
                if (esc) esc = false;
                else if (c == '\\') esc = true;
                else if (c == '"') in_str = false;
            } else {
                if (c == '"') in_str = true;
                else if (c == '[' || c == '{') ++depth;
                else if (c == ']' || c == '}') {
                    if (depth == 0) break;
                    --depth;
                } else if (c == ',' && depth == 0) {
                    break;
                }
            }
            ++i;
        }
        out.push_back(_lc_trim(s.substr(start, i - start)));
        if (i >= s.size() || s[i] == ']') break;
        ++i;
    }
    return out;
}

template <typename T> struct _lc_tag {};
static inline int _lc_parse_impl(const string& s, _lc_tag<int>) { return stoi(_lc_trim(s)); }
static inline long _lc_parse_impl(const string& s, _lc_tag<long>) { return stol(_lc_trim(s)); }
static inline long long _lc_parse_impl(const string& s, _lc_tag<long long>) { return stoll(_lc_trim(s)); }
static inline unsigned int _lc_parse_impl(const string& s, _lc_tag<unsigned int>) { return static_cast<unsigned int>(stoul(_lc_trim(s))); }
static inline unsigned long _lc_parse_impl(const string& s, _lc_tag<unsigned long>) { return stoul(_lc_trim(s)); }
static inline unsigned long long _lc_parse_impl(const string& s, _lc_tag<unsigned long long>) { return stoull(_lc_trim(s)); }
static inline double _lc_parse_impl(const string& s, _lc_tag<double>) { return stod(_lc_trim(s)); }
static inline float _lc_parse_impl(const string& s, _lc_tag<float>) { return stof(_lc_trim(s)); }
static inline bool _lc_parse_impl(const string& s, _lc_tag<bool>) {
    string t = _lc_trim(s);
    return t == "true" || t == "1";
}
static inline char _lc_parse_impl(const string& s, _lc_tag<char>) {
    string u = _lc_parse_str(s);
    return u.empty() ? '\0' : u[0];
}
static inline string _lc_parse_impl(const string& s, _lc_tag<string>) { return _lc_parse_str(s); }

template <typename T>
static inline vector<T> _lc_parse_impl(const string& s, _lc_tag<vector<T>>) {
    vector<T> out;
    for (const auto& item : _lc_split_array(s)) {
        out.push_back(_lc_parse_impl(item, _lc_tag<T>{}));
    }
    return out;
}

static inline string _lc_escape_str(const string& s) {
    string out = "\"";
    for (char c : s) {
        if (c == '"') out += "\\\"";
        else if (c == '\\') out += "\\\\";
        else if (c == '\n') out += "\\n";
        else if (c == '\t') out += "\\t";
        else if (c == '\r') out += "\\r";
        else out.push_back(c);
    }
    out.push_back('"');
    return out;
}

static inline string _lc_dump(bool v) { return v ? "true" : "false"; }
static inline string _lc_dump(char v) { return _lc_escape_str(string(1, v)); }
static inline string _lc_dump(int v) { return to_string(v); }
static inline string _lc_dump(long v) { return to_string(v); }
static inline string _lc_dump(long long v) { return to_string(v); }
static inline string _lc_dump(unsigned int v) { return to_string(v); }
static inline string _lc_dump(unsigned long v) { return to_string(v); }
static inline string _lc_dump(unsigned long long v) { return to_string(v); }
static inline string _lc_dump(float v) { ostringstream os; os << setprecision(10) << v; return os.str(); }
static inline string _lc_dump(double v) { ostringstream os; os << setprecision(12) << v; return os.str(); }
static inline string _lc_dump(const string& v) { return _lc_escape_str(v); }
static inline string _lc_dump(const char* v) { return _lc_escape_str(v ? string(v) : string()); }

template <typename T>
static inline string _lc_dump(const vector<T>& v) {
    string out = "[";
    for (size_t i = 0; i < v.size(); ++i) {
        if (i) out.push_back(',');
        out += _lc_dump(v[i]);
    }
    out.push_back(']');
    return out;
}
"""

_CPP_LISTNODE_HELPERS = r"""
static inline ListNode* _lc_parse_impl(const string& s, _lc_tag<ListNode*>) {
    auto vals = _lc_parse_impl(s, _lc_tag<vector<int>>{});
    ListNode dummy(0);
    ListNode* cur = &dummy;
    for (int x : vals) { cur->next = new ListNode(x); cur = cur->next; }
    return dummy.next;
}
static inline string _lc_dump(ListNode* head) {
    vector<int> vals;
    unordered_set<ListNode*> seen;
    while (head && !seen.count(head) && vals.size() < 10000) {
        seen.insert(head);
        vals.push_back(head->val);
        head = head->next;
    }
    return _lc_dump(vals);
}
"""

_CPP_TREENODE_HELPERS = r"""
static inline TreeNode* _lc_parse_impl(const string& s, _lc_tag<TreeNode*>) {
    auto items = _lc_split_array(s);
    if (items.empty() || _lc_trim(items[0]) == "null") return nullptr;
    TreeNode* root = new TreeNode(stoi(_lc_trim(items[0])));
    queue<TreeNode*> q;
    q.push(root);
    size_t i = 1;
    while (!q.empty() && i < items.size()) {
        TreeNode* cur = q.front(); q.pop();
        if (i < items.size()) {
            string lv = _lc_trim(items[i++]);
            if (lv != "null" && !lv.empty()) { cur->left = new TreeNode(stoi(lv)); q.push(cur->left); }
        }
        if (i < items.size()) {
            string rv = _lc_trim(items[i++]);
            if (rv != "null" && !rv.empty()) { cur->right = new TreeNode(stoi(rv)); q.push(cur->right); }
        }
    }
    return root;
}
static inline string _lc_dump(TreeNode* root) {
    if (!root) return "[]";
    vector<string> vals;
    queue<TreeNode*> q;
    q.push(root);
    while (!q.empty() && vals.size() < 10000) {
        TreeNode* cur = q.front(); q.pop();
        if (!cur) { vals.push_back("null"); }
        else { vals.push_back(to_string(cur->val)); q.push(cur->left); q.push(cur->right); }
    }
    while (!vals.empty() && vals.back() == "null") vals.pop_back();
    string out = "[";
    for (size_t i = 0; i < vals.size(); ++i) {
        if (i) out.push_back(',');
        out += vals[i];
    }
    out.push_back(']');
    return out;
}
"""


def _emit_cpp_wrapper(code: str, sig: MethodSignature) -> str:
    headers = (
        "#include <algorithm>\n"
        "#include <array>\n"
        "#include <bitset>\n"
        "#include <cctype>\n"
        "#include <climits>\n"
        "#include <cmath>\n"
        "#include <cstdint>\n"
        "#include <deque>\n"
        "#include <functional>\n"
        "#include <iomanip>\n"
        "#include <iostream>\n"
        "#include <limits>\n"
        "#include <list>\n"
        "#include <map>\n"
        "#include <numeric>\n"
        "#include <queue>\n"
        "#include <set>\n"
        "#include <sstream>\n"
        "#include <stack>\n"
        "#include <string>\n"
        "#include <tuple>\n"
        "#include <unordered_map>\n"
        "#include <unordered_set>\n"
        "#include <utility>\n"
        "#include <vector>\n"
        "using namespace std;\n"
    )
    node_defs: list[str] = []
    node_helpers: list[str] = []
    if sig.uses_list_node:
        if not re.search(r"\bstruct\s+ListNode\b", code):
            node_defs.append(
                "struct ListNode { int val; ListNode *next; "
                "ListNode() : val(0), next(nullptr) {} "
                "ListNode(int x) : val(x), next(nullptr) {} "
                "ListNode(int x, ListNode *n) : val(x), next(n) {} };\n"
            )
        node_helpers.append(_CPP_LISTNODE_HELPERS)
    if sig.uses_tree_node:
        if not re.search(r"\bstruct\s+TreeNode\b", code):
            node_defs.append(
                "struct TreeNode { int val; TreeNode *left; TreeNode *right; "
                "TreeNode() : val(0), left(nullptr), right(nullptr) {} "
                "TreeNode(int x) : val(x), left(nullptr), right(nullptr) {} "
                "TreeNode(int x, TreeNode *l, TreeNode *r) : val(x), left(l), right(r) {} };\n"
            )
        node_helpers.append(_CPP_TREENODE_HELPERS)

    arg_lines: list[str] = []
    call_args: list[str] = []
    for idx, p in enumerate(sig.params):
        t = p.type_str
        mapped = t
        if t == "int64_t":
            mapped = "long long"
        elif t == "int32_t":
            mapped = "int"
        elif t == "size_t":
            mapped = "unsigned long long"
        arg_lines.append(f"        auto _lc_arg{idx} = _lc_parse_impl(_lc_args[{idx}], _lc_tag<{mapped}>{{}});")
        call_args.append(f"_lc_arg{idx}")

    n_params = len(sig.params)
    min_check = f"        if (_lc_args.size() < {n_params}) continue;\n" if n_params > 0 else ""

    use_class = bool(sig.class_name)
    inst_line = "        Solution _lc_sol;\n" if use_class else ""
    target = f"_lc_sol.{sig.method_name}" if use_class else sig.method_name

    if sig.return_type == "void":
        call_block = (
            f"        {target}({', '.join(call_args)});\n"
            "        cout << _lc_dump(_lc_arg0) << '\\n';\n"
        )
    else:
        call_block = (
            f"        auto _lc_res = {target}({', '.join(call_args)});\n"
            "        cout << _lc_dump(_lc_res) << '\\n';\n"
        )

    driver = (
        "\nint main() {\n"
        "    ios::sync_with_stdio(false);\n"
        "    cin.tie(nullptr);\n"
        "    string _lc_line;\n"
        "    while (getline(cin, _lc_line)) {\n"
        "        string _lc_trimmed = _lc_trim(_lc_line);\n"
        "        if (_lc_trimmed.empty()) continue;\n"
        "        vector<string> _lc_args = _lc_split_array(_lc_trimmed);\n"
        f"{min_check}"
        f"{inst_line}"
        + ("\n".join(arg_lines) + "\n" if arg_lines else "")
        + call_block
        + "    }\n"
        "    return 0;\n"
        "}\n"
    )
    return headers + "".join(node_defs) + _CPP_JSON_RUNTIME + "".join(node_helpers) + "\n" + code.rstrip() + "\n" + driver


def _emit_python_wrapper(code: str, sig: MethodSignature) -> str:
    preamble = (
        "import bisect, collections, functools, heapq, itertools, json, math, re, sys\n"
        "from bisect import bisect_left, bisect_right\n"
        "from collections import Counter, defaultdict, deque\n"
        "from functools import cache, lru_cache, reduce\n"
        "from heapq import heappop, heappush, heapify\n"
        "from math import gcd, inf, isqrt, lcm, sqrt\n"
        "from typing import Any, Dict, List, Optional, Set, Tuple\n"
    )
    defs: list[str] = []
    if sig.uses_list_node and not re.search(r"^\s*class\s+ListNode\b", code, re.M):
        defs.append(
            "class ListNode:\n"
            "    def __init__(self, val=0, next=None):\n"
            "        self.val = val\n"
            "        self.next = next\n"
        )
    if sig.uses_tree_node and not re.search(r"^\s*class\s+TreeNode\b", code, re.M):
        defs.append(
            "class TreeNode:\n"
            "    def __init__(self, val=0, left=None, right=None):\n"
            "        self.val = val\n"
            "        self.left = left\n"
            "        self.right = right\n"
        )

    param_types = [p.type_str for p in sig.params]
    ret_is_none = sig.return_type.strip() == "None" and len(sig.params) >= 1
    helpers = (
        "\ndef _lc_to_list_node(arr):\n"
        "    if not arr:\n"
        "        return None\n"
        "    dummy = ListNode(0)\n"
        "    cur = dummy\n"
        "    for x in arr:\n"
        "        cur.next = ListNode(x)\n"
        "        cur = cur.next\n"
        "    return dummy.next\n"
        "\ndef _lc_from_list_node(head):\n"
        "    out, seen = [], set()\n"
        "    while head is not None and id(head) not in seen and len(out) < 10000:\n"
        "        seen.add(id(head))\n"
        "        out.append(head.val)\n"
        "        head = head.next\n"
        "    return out\n"
        "\ndef _lc_to_tree_node(arr):\n"
        "    if not arr or arr[0] is None:\n"
        "        return None\n"
        "    root = TreeNode(arr[0])\n"
        "    q = deque([root])\n"
        "    i = 1\n"
        "    while q and i < len(arr):\n"
        "        cur = q.popleft()\n"
        "        if i < len(arr):\n"
        "            lv = arr[i]; i += 1\n"
        "            if lv is not None:\n"
        "                cur.left = TreeNode(lv); q.append(cur.left)\n"
        "        if i < len(arr):\n"
        "            rv = arr[i]; i += 1\n"
        "            if rv is not None:\n"
        "                cur.right = TreeNode(rv); q.append(cur.right)\n"
        "    return root\n"
        "\ndef _lc_from_tree_node(root):\n"
        "    if root is None:\n"
        "        return []\n"
        "    out, q = [], deque([root])\n"
        "    while q and len(out) < 10000:\n"
        "        cur = q.popleft()\n"
        "        if cur is None:\n"
        "            out.append(None)\n"
        "        else:\n"
        "            out.append(cur.val)\n"
        "            q.append(cur.left)\n"
        "            q.append(cur.right)\n"
        "    while out and out[-1] is None:\n"
        "        out.pop()\n"
        "    return out\n"
    ) if (sig.uses_list_node or sig.uses_tree_node) else ""

    call_expr = f"Solution().{sig.method_name}(*_lc_args)" if sig.class_name else f"{sig.method_name}(*_lc_args)"
    main_block = (
        "\nif __name__ == '__main__':\n"
        f"    _lc_param_types = {param_types!r}\n"
        f"    _lc_ret_type = {sig.return_type!r}\n"
        f"    _lc_ret_is_none = {ret_is_none!r}\n"
        "    for _lc_line in sys.stdin:\n"
        "        _lc_s = _lc_line.strip()\n"
        "        if not _lc_s:\n"
        "            continue\n"
        "        _lc_raw = json.loads(_lc_s)\n"
        "        _lc_args = _lc_raw if isinstance(_lc_raw, list) else [_lc_raw]\n"
        "        for _i, _t in enumerate(_lc_param_types):\n"
        "            if _i >= len(_lc_args):\n"
        "                break\n"
        "            if 'ListNode' in _t:\n"
        "                _lc_args[_i] = _lc_to_list_node(_lc_args[_i])\n"
        "            elif 'TreeNode' in _t:\n"
        "                _lc_args[_i] = _lc_to_tree_node(_lc_args[_i])\n"
        f"        _lc_res = {call_expr}\n"
        "        if _lc_ret_is_none and _lc_args:\n"
        "            _lc_res = _lc_args[0]\n"
        "        if 'ListNode' in _lc_ret_type and not isinstance(_lc_res, list):\n"
        "            _lc_res = _lc_from_list_node(_lc_res)\n"
        "        elif 'TreeNode' in _lc_ret_type and not isinstance(_lc_res, list):\n"
        "            _lc_res = _lc_from_tree_node(_lc_res)\n"
        "        print(json.dumps(_lc_res, separators=(',', ':')))\n"
    )
    return preamble + "\n".join(defs) + "\n" + code.rstrip() + "\n" + helpers + main_block


def wrap_leetcode_submission(language: Language, code: str, sig: MethodSignature) -> str:
    if language == "python":
        return _emit_python_wrapper(code, sig)
    return _emit_cpp_wrapper(code, sig)


def build_leetcode_problem_id(problem: str, statement: str, sig: MethodSignature) -> str:
    raw = (problem or "").strip()
    if raw and raw != "custom_problem":
        return raw
    prefix = "lc" if sig.class_name else "fn"
    digest = hashlib.sha1((statement or "").strip().encode("utf-8")).hexdigest()[:6]
    return f"{prefix}_{sig.method_name}_{digest}"


def augment_statement_for_leetcode(statement: str, sig: MethodSignature) -> str:
    param_desc = ", ".join(f"{p.name}: {p.type_str}" for p in sig.params)
    example_args = ", ".join(p.name for p in sig.params)
    entry_label = f"{sig.class_name}.{sig.method_name}" if sig.class_name else sig.method_name
    mode_label = "Auto-wrapped LeetCode Solution" if sig.class_name else "Auto-wrapped standalone function"
    if sig.return_type in ("void", "None") and sig.params:
        out_rule = f"the mutated first argument `{sig.params[0].name}` serialized as compact JSON"
    else:
        out_rule = f"the return value (`{sig.return_type}`) serialized as compact JSON"
    return (
        f"{statement.strip()}\n\n"
        "---\n"
        f"EXECUTION FORMAT ({mode_label}):\n"
        f"- Entry function: `{entry_label}({param_desc}) -> {sig.return_type}`\n"
        f"- Input (stdin): ONE valid JSON array line of positional arguments matching [{example_args}] per test case.\n"
        f"- Output (stdout): ONE line with {out_rule} using Python `json.dumps(result, separators=(',', ':'))` "
        "(booleans output as `true`/`false`, strings double-quoted, arrays compact with no spaces).\n"
        "- Oracle/Fuzzer rule: Write standard Python (`True`/`False`/`None`, NEVER lowercase JS literals like "
        "`true`/`false`/`null` outside strings). Parse each stdin line with `json.loads(...)` and print with "
        "`json.dumps(..., separators=(',', ':'))`.\n"
    )


def prepare_submission_for_verification(
    language: Language,
    code: str,
    statement: str,
    problem: str,
) -> PreparedSubmission:
    """Inspect code locally, auto-inject headers / wrap functions, or fast-path unrunnable drafts."""
    analysis = detect_submission_mode(language, code, problem_hint=problem)

    if analysis.mode == "empty":
        return PreparedSubmission(
            analysis=analysis,
            wrapped_code=code,
            effective_problem=problem,
            effective_statement=statement,
            precheck_report={
                "verdict": "runtime_or_compile_error",
                "verified_bug": True,
                "fault_tags": ["empty_submission"],
                "summary": analysis.summary,
            },
        )

    if not analysis.ready_for_verification:
        if analysis.mode == "leetcode_design":
            return PreparedSubmission(
                analysis=analysis,
                wrapped_code=code,
                effective_problem=problem,
                effective_statement=statement,
                precheck_report={
                    "verdict": "verification_error",
                    "verified_bug": False,
                    "fault_tags": ["leetcode_design_class"],
                    "summary": analysis.summary,
                },
            )
        if analysis.mode == "bare_snippet":
            return PreparedSubmission(
                analysis=analysis,
                wrapped_code=code,
                effective_problem=problem,
                effective_statement=statement,
                precheck_report={
                    "verdict": "verification_error",
                    "verified_bug": False,
                    "fault_tags": ["bare_snippet_no_entrypoint"],
                    "summary": analysis.summary,
                },
            )
        return PreparedSubmission(
            analysis=analysis,
            wrapped_code=code,
            effective_problem=problem,
            effective_statement=statement,
            precheck_report={
                "verdict": "runtime_or_compile_error",
                "verified_bug": True,
                "fault_tags": ["incomplete_syntax"],
                "summary": analysis.summary,
            },
        )

    if _is_weak_statement(statement):
        return PreparedSubmission(
            analysis=analysis.model_copy(update={"ready_for_verification": False}),
            wrapped_code=code,
            effective_problem=problem,
            effective_statement=statement,
            precheck_report={
                "verdict": "verification_error",
                "verified_bug": False,
                "fault_tags": ["missing_problem_statement"],
                "summary": (
                    "No problem statement provided in the Problem tab. "
                    "Skipped blind oracle/fuzzer generation — paste the problem description for live tests, "
                    "or continue chatting with the tutor right away."
                ),
            },
        )

    if analysis.mode in ("leetcode", "standalone_function") and analysis.signature is not None:
        sig = analysis.signature
        wrapped = wrap_leetcode_submission(language, code, sig)
        return PreparedSubmission(
            analysis=analysis,
            wrapped_code=wrapped,
            effective_problem=build_leetcode_problem_id(problem, statement, sig),
            effective_statement=augment_statement_for_leetcode(statement, sig),
        )

    wrapped_stdio = _ensure_cpp_headers(code) if language == "cpp" else code
    return PreparedSubmission(
        analysis=analysis,
        wrapped_code=wrapped_stdio,
        effective_problem=problem,
        effective_statement=statement,
    )