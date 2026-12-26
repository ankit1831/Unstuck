from __future__ import annotations

import ast
import copy
from dataclasses import asdict, dataclass
from typing import Any

from services.gateway import gateway_span
from services.verification.ast_utils import check_syntax, find_cpp_mutation_sites


@dataclass(frozen=True)
class Mutant:
    mutant_id: str
    language: str
    operator: str
    category: str  # "decision" | "value" | "statement"
    line: int
    before: str
    after: str
    code: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _py_cmp_replacements(op: ast.cmpop) -> list[tuple[str, ast.cmpop]]:
    if isinstance(op, ast.Lt):
        return [("lt_to_lte", ast.LtE())]
    if isinstance(op, ast.LtE):
        return [("lte_to_lt", ast.Lt())]
    if isinstance(op, ast.Gt):
        return [("gt_to_gte", ast.GtE())]
    if isinstance(op, ast.GtE):
        return [("gte_to_gt", ast.Gt())]
    if isinstance(op, ast.Eq):
        return [("eq_to_neq", ast.NotEq())]
    if isinstance(op, ast.NotEq):
        return [("neq_to_eq", ast.Eq())]
    return []


def _py_binop_replacements(op: ast.operator) -> list[tuple[str, ast.operator]]:
    if isinstance(op, ast.FloorDiv):
        return [("floordiv_to_div", ast.Div())]
    if isinstance(op, ast.Add):
        return [("add_to_sub", ast.Sub())]
    if isinstance(op, ast.Sub):
        return [("sub_to_add", ast.Add())]
    return []


def _py_boolop_replacements(op: ast.boolop) -> list[tuple[str, ast.boolop]]:
    if isinstance(op, ast.And):
        return [("and_to_or", ast.Or())]
    if isinstance(op, ast.Or):
        return [("or_to_and", ast.And())]
    return []


def _collect_python_sites(tree: ast.AST) -> list[dict[str, Any]]:
    sites: list[dict[str, Any]] = []
    for idx, node in enumerate(ast.walk(tree)):
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            for op_name, new_op in _py_cmp_replacements(node.ops[0]):
                sites.append({
                    "node_idx": idx,
                    "kind": "cmp",
                    "operator": f"ROR_{op_name}",
                    "category": "decision",
                    "line": getattr(node, "lineno", 0),
                    "before": type(node.ops[0]).__name__,
                    "after": type(new_op).__name__,
                    "new_op": new_op,
                    "priority": 1,
                })
        elif isinstance(node, ast.BinOp):
            for op_name, new_op in _py_binop_replacements(node.op):
                prio = 0 if isinstance(node.op, ast.FloorDiv) else 2
                sites.append({
                    "node_idx": idx,
                    "kind": "binop",
                    "operator": f"AOR_{op_name}",
                    "category": "value",
                    "line": getattr(node, "lineno", 0),
                    "before": type(node.op).__name__,
                    "after": type(new_op).__name__,
                    "new_op": new_op,
                    "priority": prio,
                })
        elif isinstance(node, ast.BoolOp):
            for op_name, new_op in _py_boolop_replacements(node.op):
                sites.append({
                    "node_idx": idx,
                    "kind": "boolop",
                    "operator": f"LCR_{op_name}",
                    "category": "decision",
                    "line": getattr(node, "lineno", 0),
                    "before": type(node.op).__name__,
                    "after": type(new_op).__name__,
                    "new_op": new_op,
                    "priority": 1,
                })
        elif isinstance(node, ast.Continue):
            # Classic CP mutation: disabling lazy-deletion / skip guards (e.g., Dijkstra).
            sites.append({
                "node_idx": idx,
                "kind": "continue_to_pass",
                "operator": "STMT_continue_to_pass",
                "category": "statement",
                "line": getattr(node, "lineno", 0),
                "before": "continue",
                "after": "pass",
                "new_op": None,
                "priority": 0,
            })
        elif isinstance(node, ast.Constant) and type(node.value) is int and node.value == 1:
            sites.append({
                "node_idx": idx,
                "kind": "const_int",
                "operator": "VAL_1_to_0",
                "category": "value",
                "line": getattr(node, "lineno", 0),
                "before": "1",
                "after": "0",
                "new_op": 0,
                "priority": 3,
            })
    # Prefer high-signal CP mutations first and spread across categories/lines.
    sites.sort(key=lambda s: (s["priority"], s["line"], s["operator"]))
    return sites


def _apply_python_site(tree: ast.AST, site: dict[str, Any]) -> str | None:
    cloned = copy.deepcopy(tree)
    nodes = list(ast.walk(cloned))
    target = nodes[site["node_idx"]]
    kind = site["kind"]

    if kind == "cmp":
        target.ops[0] = site["new_op"]
    elif kind == "binop":
        target.op = site["new_op"]
    elif kind == "boolop":
        target.op = site["new_op"]
    elif kind == "const_int":
        target.value = site["new_op"]
    elif kind == "continue_to_pass":
        replaced = False
        for parent in ast.walk(cloned):
            for field_name in ("body", "orelse", "finalbody"):
                lst = getattr(parent, field_name, None)
                if isinstance(lst, list):
                    for pos, stmt in enumerate(lst):
                        if stmt is target:
                            lst[pos] = ast.copy_location(ast.Pass(), stmt)
                            replaced = True
                            break
                if replaced:
                    break
            if replaced:
                break
        if not replaced:
            return None
    else:
        return None

    ast.fix_missing_locations(cloned)
    mutated = ast.unparse(cloned)
    # Guard against generating invalid Python (prevents stillborn Python mutants).
    ast.parse(mutated)
    return mutated


def generate_python_mutants(code: str, base_id: str, max_mutants: int = 4) -> list[Mutant]:
    tree = ast.parse(code)
    canonical = ast.unparse(tree)
    sites = _collect_python_sites(tree)

    mutants: list[Mutant] = []
    seen_codes: set[str] = {canonical}
    seen_cats: set[str] = set()

    # Pass 1: pick up to 1 per category first for operator diversity.
    # Pass 2: fill remaining slots by priority order.
    for require_new_cat in (True, False):
        for site in sites:
            if len(mutants) >= max_mutants:
                return mutants
            if require_new_cat and site["category"] in seen_cats:
                continue
            try:
                mutated = _apply_python_site(tree, site)
            except SyntaxError:
                continue
            if not mutated or mutated in seen_codes:
                continue
            seen_codes.add(mutated)
            seen_cats.add(site["category"])
            mid = f"{base_id}__m{len(mutants) + 1}_{site['operator']}"
            mutants.append(
                Mutant(
                    mutant_id=mid,
                    language="python",
                    operator=site["operator"],
                    category=site["category"],
                    line=site["line"],
                    before=site["before"],
                    after=site["after"],
                    code=mutated,
                )
            )
    return mutants


def _cpp_site_meta(kind: str, before: str, after: str) -> tuple[int, str, str]:
    if kind == "ll_literal":
        if before in ("0LL", "0ll"):
            return 0, "CP_0LL_to_0", "value"
        return 0, "CP_1LL_to_1", "value"
    if kind == "dup_shrink":
        return 0, "CP_drop_dup_shrink", "statement"
    if kind == "type_specifier":
        return 1, "CP_ll_to_int", "value"
    if kind == "comparison":
        names = {
            ("<", "<="): "ROR_lt_to_lte",
            ("<=", "<"): "ROR_lte_to_lt",
            (">", ">="): "ROR_gt_to_gte",
            (">=", ">"): "ROR_gte_to_gt",
            ("==", "!="): "ROR_eq_to_neq",
            ("!=", "=="): "ROR_neq_to_eq",
        }
        return 1, names.get((before, after), "ROR_cmp"), "decision"
    if kind == "logical":
        return 1, "LCR_and_to_or" if before == "&&" else "LCR_or_to_and", "decision"
    if kind == "arithmetic":
        return 2, "AOR_add_to_sub" if before == "+" else "AOR_sub_to_add", "value"
    if kind == "literal_offbyone":
        return 3, f"VAL_{before}_to_{after}", "value"
    return 3, f"MUT_{kind}", "value"


def generate_cpp_mutants(code: str, base_id: str, max_mutants: int = 4) -> list[Mutant]:
    raw_bytes = code.encode("utf-8")
    sites = find_cpp_mutation_sites(code)
    candidates: list[tuple[int, int, str, str, str, str, str]] = []

    for site in sites:
        before = site["original"]
        for repl in site["replacements"]:
            prio, op_name, category = _cpp_site_meta(site["kind"], before, repl)
            mutated_bytes = (
                raw_bytes[: site["start_byte"]]
                + repl.encode("utf-8")
                + raw_bytes[site["end_byte"] :]
            )
            full_code = mutated_bytes.decode("utf-8")
            if full_code == code:
                continue
            candidates.append(
                (prio, site["line"], op_name, category, before.strip(), repl.strip() or "<deleted>", full_code)
            )

    candidates.sort(key=lambda c: (c[0], c[1], c[2]))

    mutants: list[Mutant] = []
    seen_codes: set[str] = {code}
    seen_cats: set[str] = set()

    for require_new_cat in (True, False):
        for _prio, line_no, op_name, category, before, after, full_code in candidates:
            if len(mutants) >= max_mutants:
                return mutants
            if require_new_cat and category in seen_cats:
                continue
            if full_code in seen_codes:
                continue
            if not check_syntax("cpp", full_code)["valid"]:
                continue
            seen_codes.add(full_code)
            seen_cats.add(category)
            mid = f"{base_id}__m{len(mutants) + 1}_{op_name}"
            mutants.append(
                Mutant(
                    mutant_id=mid,
                    language="cpp",
                    operator=op_name,
                    category=category,
                    line=line_no,
                    before=before,
                    after=after,
                    code=full_code,
                )
            )
    return mutants


def generate_mutants(language: str, code: str, base_id: str, max_mutants: int = 4) -> list[Mutant]:
    with gateway_span("unstuck.verify.mutator", language=language, max_mutants=max_mutants):
        if language == "python":
            return generate_python_mutants(code, base_id, max_mutants=max_mutants)
        if language == "cpp":
            return generate_cpp_mutants(code, base_id, max_mutants=max_mutants)
        raise ValueError(f"Unsupported language for mutation testing: {language!r}")


def compute_mutation_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute mutation_kill_rate = killed / (total - stillborn - equivalent)."""
    killed = sum(1 for r in rows if r["outcome"] == "killed")
    survived = sum(1 for r in rows if r["outcome"] == "survived")
    stillborn = sum(1 for r in rows if r["outcome"] == "stillborn")
    equivalent = sum(1 for r in rows if r["outcome"] == "equivalent")
    total = len(rows)
    denom = total - stillborn - equivalent
    rate = (killed / denom) if denom > 0 else None
    return {
        "total": total,
        "killed": killed,
        "survived": survived,
        "stillborn": stillborn,
        "equivalent": equivalent,
        "valid_non_equivalent": denom,
        "mutation_kill_rate": round(rate, 4) if rate is not None else None,
    }