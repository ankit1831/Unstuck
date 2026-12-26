from __future__ import annotations

import ast
import re
from dataclasses import asdict, dataclass
from typing import Any, Callable

import numpy as np

from services.gateway import gateway_span

OPS_MARKER = "__UNSTUCK_OPS__"
_OPS_RE = re.compile(rf"{OPS_MARKER}=(\d+)")

# Rough single-thread competitive-programming ops/sec heuristics (~1s limit).
DEFAULT_OPS_BUDGET: dict[str, float] = {
    "cpp": 100_000_000.0,
    "python": 10_000_000.0,
}

_COMPLEXITY_FNS: list[tuple[str, Callable[[np.ndarray], np.ndarray]]] = [
    ("O(log n)", lambda n: np.log2(np.maximum(n, 2.0))),
    ("O(n)", lambda n: n),
    ("O(n log n)", lambda n: n * np.log2(np.maximum(n, 2.0))),
    ("O(n^2)", lambda n: n ** 2),
    ("O(n^3)", lambda n: n ** 3),
]

_CPP_CONTROL_KEYWORDS = re.compile(r"\b(?:for|while|if|else|switch|do)\b")


@dataclass(frozen=True)
class ComplexityProfile:
    predicted_big_o: str
    r2_score: float
    log_rmse: float
    empirical_slope: float
    scale_constant: float
    max_n: int
    projected_ops: float
    ops_budget: float
    tle_risk: bool
    sizes: list[int]
    ops: list[int]
    all_scores: dict[str, dict[str, float]]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def extract_op_count(stderr_text: str | None) -> int | None:
    if not stderr_text:
        return None
    matches = _OPS_RE.findall(stderr_text)
    return int(matches[-1]) if matches else None


def _make_py_tick() -> ast.AugAssign:
    return ast.AugAssign(
        target=ast.Subscript(
            value=ast.Name(id="__unstuck_ops", ctx=ast.Load()),
            slice=ast.Constant(value=0),
            ctx=ast.Store(),
        ),
        op=ast.Add(),
        value=ast.Constant(value=1),
    )


def _docstring_offset(body: list[ast.stmt]) -> int:
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        return 1
    return 0


class _PyOpCounterTransformer(ast.NodeTransformer):
    def __init__(self) -> None:
        self.instrumented_sites = 0

    def _prepend_tick(self, body: list[ast.stmt], skip_docstring: bool = False) -> None:
        idx = _docstring_offset(body) if skip_docstring else 0
        body.insert(idx, _make_py_tick())
        self.instrumented_sites += 1

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        self.generic_visit(node)
        self._prepend_tick(node.body, skip_docstring=True)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        self.generic_visit(node)
        self._prepend_tick(node.body, skip_docstring=True)
        return node

    def visit_For(self, node: ast.For) -> ast.AST:
        self.generic_visit(node)
        self._prepend_tick(node.body)
        return node

    def visit_AsyncFor(self, node: ast.AsyncFor) -> ast.AST:
        self.generic_visit(node)
        self._prepend_tick(node.body)
        return node

    def visit_While(self, node: ast.While) -> ast.AST:
        self.generic_visit(node)
        self._prepend_tick(node.body)
        return node

    def visit_comprehension(self, node: ast.comprehension) -> ast.AST:
        self.generic_visit(node)
        node.iter = ast.Call(
            func=ast.Name(id="__u_iter", ctx=ast.Load()),
            args=[node.iter],
            keywords=[],
        )
        self.instrumented_sites += 1
        return node


def instrument_python_op_counter(code: str) -> tuple[str, int]:
    """Instrument loops, comprehensions, and function entries; emit count to stderr."""
    tree = ast.parse(code)
    start_idx = _docstring_offset(tree.body)
    prefix_stmts: list[ast.stmt] = list(tree.body[:start_idx])
    while start_idx < len(tree.body):
        stmt = tree.body[start_idx]
        if isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__":
            prefix_stmts.append(stmt)
            start_idx += 1
        else:
            break

    body_stmts = list(tree.body[start_idx:])
    transformer = _PyOpCounterTransformer()
    new_body: list[ast.stmt] = []
    for stmt in body_stmts:
        new_body.append(transformer.visit(stmt))
    if not new_body:
        new_body = [ast.Pass()]

    helper_ast = ast.parse(
        "import sys as __u_sys\n"
        "__unstuck_ops = [0]\n"
        "def __u_iter(__it):\n"
        "    for __x in __it:\n"
        "        __unstuck_ops[0] += 1\n"
        "        yield __x\n"
    ).body

    try_node = ast.Try(
        body=new_body,
        handlers=[],
        orelse=[],
        finalbody=ast.parse(
            f'__u_sys.stderr.write(f"{OPS_MARKER}={{__unstuck_ops[0]}}\\n")\n'
        ).body,
    )
    wrapped = ast.Module(body=prefix_stmts + helper_ast + [try_node], type_ignores=[])
    ast.fix_missing_locations(wrapped)
    out = ast.unparse(wrapped)
    ast.parse(out)
    return out, transformer.instrumented_sites


def _skip_cpp_non_code(code: str, i: int) -> int:
    n = len(code)
    ch = code[i]
    if ch == '"':
        i += 1
        while i < n:
            if code[i] == "\\":
                i += 2
                continue
            if code[i] == '"':
                return i + 1
            i += 1
        return n
    if ch == "'":
        i += 1
        while i < n:
            if code[i] == "\\":
                i += 2
                continue
            if code[i] == "'":
                return i + 1
            i += 1
        return n
    if ch == "/" and i + 1 < n and code[i + 1] == "/":
        nl = code.find("\n", i + 2)
        return n if nl == -1 else nl + 1
    if ch == "/" and i + 1 < n and code[i + 1] == "*":
        end = code.find("*/", i + 2)
        return n if end == -1 else end + 2
    return i


def _find_matching_paren(code: str, open_idx: int) -> int:
    depth = 0
    i = open_idx
    n = len(code)
    while i < n:
        nxt = _skip_cpp_non_code(code, i)
        if nxt != i:
            i = nxt
            continue
        if code[i] == "(":
            depth += 1
        elif code[i] == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def instrument_cpp_op_counter(code: str) -> tuple[str, int]:
    """Inject a loop counter and RAII stderr reporter into C++ code without touching stdout."""
    lines = code.splitlines(keepends=True)
    header_end = 0
    for idx, ln in enumerate(lines):
        if ln.lstrip().startswith("#") or not ln.strip():
            header_end = idx + 1
        else:
            break

    preamble = (
        f'#include <cstdio>\n'
        f'static long long __unstuck_ops = 0;\n'
        f'struct __UnstuckOpsGuard {{\n'
        f'    ~__UnstuckOpsGuard() {{ std::fprintf(stderr, "{OPS_MARKER}=%lld\\n", __unstuck_ops); }}\n'
        f'}} __unstuck_ops_guard;\n'
    )
    body = "".join(lines[header_end:])

    out: list[str] = []
    i = 0
    n = len(body)
    instrumented = 0
    while i < n:
        nxt = _skip_cpp_non_code(body, i)
        if nxt != i:
            out.append(body[i:nxt])
            i = nxt
            continue

        if body[i].isalpha() or body[i] == "_":
            j = i
            while j < n and (body[j].isalnum() or body[j] == "_"):
                j += 1
            word = body[i:j]
            if word in ("for", "while"):
                k = j
                while k < n and body[k].isspace():
                    k += 1
                if k < n and body[k] == "(":
                    close_idx = _find_matching_paren(body, k)
                    if close_idx != -1:
                        m = close_idx + 1
                        while m < n and body[m].isspace():
                            m += 1
                        if m < n and body[m] == "{":
                            out.append(body[i : m + 1])
                            out.append(" ++__unstuck_ops;")
                            instrumented += 1
                            i = m + 1
                            continue
                        if m < n and body[m] != ";":
                            semi = m
                            while semi < n:
                                snxt = _skip_cpp_non_code(body, semi)
                                if snxt != semi:
                                    semi = snxt
                                    continue
                                if body[semi] == ";":
                                    break
                                semi += 1
                            if semi < n:
                                stmt = body[m:semi]
                                if (
                                    "{" not in stmt
                                    and "}" not in stmt
                                    and not _CPP_CONTROL_KEYWORDS.search(stmt)
                                ):
                                    out.append(body[i:m])
                                    out.append("{ ++__unstuck_ops; " + stmt + "; }")
                                    instrumented += 1
                                    i = semi + 1
                                    continue
                        # Nested control stmt or empty body (e.g. do..while); keep scanning inner loops.
                        out.append(body[i : close_idx + 1])
                        i = close_idx + 1
                        continue
            out.append(word)
            i = j
            continue

        out.append(body[i])
        i += 1

    full = "".join(lines[:header_end]) + preamble + "".join(out)
    return full, instrumented


def instrument_op_counter(language: str, code: str) -> tuple[str, int]:
    with gateway_span("unstuck.verify.profiler", stage="instrument", language=language):
        if language == "python":
            return instrument_python_op_counter(code)
        if language == "cpp":
            return instrument_cpp_op_counter(code)
        raise ValueError(f"Unsupported language for profiling: {language!r}")


def fit_complexity(
    sizes: list[int],
    ops: list[int],
    max_n: int = 100_000,
    ops_budget: float = 100_000_000.0,
) -> ComplexityProfile:
    """Fit 1-parameter growth curves in log-space to avoid overfitting higher Big-O classes."""
    with gateway_span(
        "unstuck.verify.profiler",
        stage="fit",
        sample_count=len(sizes),
        max_n=max_n,
    ):
        if len(sizes) != len(ops) or len(sizes) < 3:
            raise ValueError("Need at least 3 paired (size, ops) observations")

        pairs = sorted((int(s), int(o)) for s, o in zip(sizes, ops) if int(s) >= 2)
        if len(pairs) < 3:
            raise ValueError("Need at least 3 observations with size >= 2")

        s_list = [p[0] for p in pairs]
        o_list = [p[1] for p in pairs]
        n_arr = np.array(s_list, dtype=np.float64)
        y_arr = np.array(o_list, dtype=np.float64)
        y_pos = np.maximum(y_arr, 1.0)

        # Detect flat O(1) growth before comparing increasing curves.
        y_mean = float(np.mean(y_pos))
        rel_spread = float((np.max(y_pos) - np.min(y_pos)) / max(y_mean, 1.0))
        ratio = float(np.max(y_pos) / max(np.min(y_pos), 1.0))
        if np.max(y_arr) <= 0 or (rel_spread < 0.15 and ratio < 1.25):
            proj = float(np.median(y_pos))
            return ComplexityProfile(
                predicted_big_o="O(1)",
                r2_score=1.0,
                log_rmse=0.0,
                empirical_slope=0.0,
                scale_constant=proj,
                max_n=int(max_n),
                projected_ops=round(proj, 1),
                ops_budget=float(ops_budget),
                tle_risk=bool(proj > ops_budget),
                sizes=s_list,
                ops=o_list,
                all_scores={"O(1)": {"log_rmse": 0.0, "r2": 1.0, "scale": round(proj, 4)}},
            )

        ss_tot = float(np.sum((y_pos - y_mean) ** 2))
        scores: dict[str, dict[str, float]] = {}
        best_label = ""
        best_rmse = float("inf")
        best_r2 = 0.0
        best_c = 1.0
        best_fn: Callable[[np.ndarray], np.ndarray] = _COMPLEXITY_FNS[1][1]

        for label, fn in _COMPLEXITY_FNS:
            f_vals = np.maximum(fn(n_arr), 1e-12)
            log_ratios = np.log(y_pos / f_vals)
            log_mu = float(np.mean(log_ratios))
            c = float(np.exp(log_mu))
            log_rmse = float(np.sqrt(np.mean((log_ratios - log_mu) ** 2)))
            preds = c * f_vals
            ss_res = float(np.sum((y_pos - preds) ** 2))
            r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 1.0
            scores[label] = {
                "log_rmse": round(log_rmse, 5),
                "r2": round(r2, 5),
                "scale": round(c, 6),
            }
            if log_rmse < best_rmse:
                best_rmse = log_rmse
                best_label = label
                best_r2 = r2
                best_c = c
                best_fn = fn

        emp_slope = float(np.polyfit(np.log(n_arr), np.log(y_pos), 1)[0])
        projected = float(best_c * best_fn(np.array([float(max_n)], dtype=np.float64))[0])

        return ComplexityProfile(
            predicted_big_o=best_label,
            r2_score=round(best_r2, 5),
            log_rmse=round(best_rmse, 5),
            empirical_slope=round(emp_slope, 4),
            scale_constant=round(best_c, 6),
            max_n=int(max_n),
            projected_ops=round(projected, 1),
            ops_budget=float(ops_budget),
            tle_risk=bool(projected > ops_budget),
            sizes=s_list,
            ops=o_list,
            all_scores=scores,
        )