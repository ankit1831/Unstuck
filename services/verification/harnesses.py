from __future__ import annotations

import ast
import json
import re
from typing import Any

ORACLE_INSTRUCTIONS = (
    "You write ground-truth reference oracles in Python 3 for competitive programming.\n"
    "Given ONLY the problem name and statement (you will NOT see student code), return "
    "clean Python 3 code defining:\n"
    "1. `validate(raw: str) -> bool`:\n"
    "   - Normalize line endings (`raw.replace('\\r\\n', '\\n')`) and parse strictly per the statement.\n"
    "   - Verify EXACT token/line counts against declared headers (e.g., n, m, q, r, c).\n"
    "   - Verify ALL numeric and string-length bounds from the statement.\n"
    "   - Unless the statement explicitly says leading/trailing spaces are significant, reject "
    "stray leading/trailing whitespace on single-token lines.\n"
    "   - Return True if valid, False otherwise (never raise on bad input).\n"
    "2. `solve(raw: str) -> str`:\n"
    "   - Assume `validate(raw)` returned True.\n"
    "   - Strip outer whitespace on tokens/lines (matching C++ `cin >>` and Python `input().strip()`) "
    "unless whitespace is explicitly part of the problem.\n"
    "   - Return the exact expected stdout string (no extra commentary; use '' for empty).\n"
    "   - Use exact integer math (`//`, `%`), never float division for integers.\n"
    "   - Keep complexity O(n) or O(n log n) when straightforward so inputs stay fast.\n"
    "   - Do NOT call print() or input() inside either function; only read `raw`.\n"
    "Use only the Python standard library. Output no markdown fences."
)

FUZZER_INSTRUCTIONS = (
    "You write deterministic grey-box stress-test generators in Python 3 for competitive programming.\n"
    "Given a problem statement, constraints, language, and student code, return clean Python 3 "
    "code defining `generate_tests(seed: int = 42) -> list[str]` using `rng = random.Random(seed)`.\n"
    "Output ONLY complete, syntactically valid Python inside `python_code` (close every quote and "
    "parenthesis; never put `strategy = ...` inside `python_code`).\n"
    "Order the 25 to 30 returned valid raw stdin strings STRICTLY in these three groups:\n"
    "1. FIRST 6 strings (most important): SMALL, non-trivial targeted killer cases designed to "
    "expose the exact logic flaw in the given code (e.g., non-canonical greedy, nested/enclosing "
    "intervals, rotated duplicates where a[l] == a[m] == a[r], negative elements breaking sliding "
    "window, item reuse in 0/1 knapsack, shorter indirect path in Dijkstra, same-ASCII-sum "
    "non-anagrams, interleaved mismatched brackets, overflow/truncation/float-precision traps).\n"
    "   Do NOT put trivial n=1 or m=0 checks in the first 6 slots.\n"
    "2. NEXT 4 strings: boundary/edge cases (min/max structure, empty/unreachable, all-equal, negatives).\n"
    "3. REMAINING 15 to 20 strings: diverse randomized stress cases using `rng` (include both small "
    "random inputs and extreme element values within constraints).\n"
    "Format & size rules:\n"
    "- Follow EVERY bound and exact token/line count declared by headers (n, m, q, r, c).\n"
    "- Keep array lengths small (n <= 20), graph sizes compact (n <= 15, m <= 30), and strings <= 40 chars; "
    "trigger 32/64-bit overflows using large element VALUES (e.g., 10^9 or 10^18 - 1) rather than huge n.\n"
    "- Use real newline characters '\\n' in returned Python strings (never literal backslash-n).\n"
    "- Stdlib only (`random`, `string`, etc.), no print/input calls, no top-level execution."
)

# Isolated namespaces, compact JSON stdout (no picked_preview), raw/expected size caps, runtime guard.
FUZZER_HARNESS = r"""
import contextlib
import io
import json
import re
import sys

payload = json.loads(sys.stdin.read())
oracle_ns = {}
fuzzer_ns = {}

try:
    with contextlib.redirect_stdout(io.StringIO()):
        exec(payload["oracle_code"], oracle_ns)
        exec(payload["fuzzer_code"], fuzzer_ns)
    validate = oracle_ns["validate"]
    solve = oracle_ns["solve"]
    generate_tests = fuzzer_ns["generate_tests"]
    with contextlib.redirect_stdout(io.StringIO()):
        candidates = list(generate_tests(int(payload["seed"])))
except Exception as exc:
    print(json.dumps({"fatal_error": f"{type(exc).__name__}: {exc}", "oracle_fatal_error": "", "stats": {}, "pairs": []}, separators=(",", ":")))
    sys.exit(0)

max_tests = int(payload["max_tests"])
max_raw_chars = int(payload.get("max_raw_chars", 2000))
stats = {
    "generated": 0,
    "invalid_format": 0,
    "too_large": 0,
    "invalid_stdin": 0,
    "oracle_err": 0,
    "valid": 0,
}

seen = set()
valid_raw = []
for raw in candidates:
    stats["generated"] += 1
    if not isinstance(raw, str) or "\\n" in raw or "\\t" in raw or raw in seen:
        stats["invalid_format"] += 1
        continue
    if len(raw) > max_raw_chars:
        stats["too_large"] += 1
        continue
    seen.add(raw)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            ok = bool(validate(raw))
    except (NameError, SyntaxError, IndentationError, ImportError, UnboundLocalError) as exc:
        print(json.dumps({
            "fatal_error": "",
            "oracle_fatal_error": f"{type(exc).__name__} in validate(): {exc}",
            "stats": stats,
            "pairs": [],
        }, separators=(",", ":")))
        sys.exit(0)
    except Exception:
        stats["invalid_stdin"] += 1
        continue
    if not ok:
        stats["invalid_stdin"] += 1
        continue
    valid_raw.append(raw)

def max_abs_int(text: str) -> int:
    best = 0
    for tok in re.findall(r"-?\d+", text):
        if len(tok) <= 100:
            v = abs(int(tok))
            if v > best:
                best = v
    return best

picked = []
picked_set = set()

def add_item(item: str) -> None:
    if item not in picked_set and len(picked) < max_tests:
        picked.append(item)
        picked_set.add(item)

for item in valid_raw[:6]:
    add_item(item)

mag_cap = min(max_tests, len(picked) + 2)
for item in sorted(valid_raw, key=max_abs_int, reverse=True):
    if len(picked) >= mag_cap:
        break
    add_item(item)

rest = [x for x in valid_raw if x not in picked_set]
need = max_tests - len(picked)
if need > 0 and rest:
    if len(rest) <= need:
        for item in rest:
            add_item(item)
    else:
        step = len(rest) / need
        for i in range(need):
            add_item(rest[int(i * step)])

pairs = []
for raw in picked:
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            out = solve(raw)
        if out is None:
            stats["oracle_err"] += 1
            continue
        expected = str(out).replace("\r\n", "\n").strip()
        if len(expected) > max_raw_chars:
            stats["oracle_err"] += 1
            continue
        pairs.append({"stdin": raw, "expected": expected})
    except (NameError, SyntaxError, IndentationError, ImportError, UnboundLocalError) as exc:
        print(json.dumps({
            "fatal_error": "",
            "oracle_fatal_error": f"{type(exc).__name__} in solve(): {exc}",
            "stats": stats,
            "pairs": [],
        }, separators=(",", ":")))
        sys.exit(0)
    except Exception:
        stats["oracle_err"] += 1

stats["valid"] = len(valid_raw)
print(json.dumps({"fatal_error": "", "oracle_fatal_error": "", "stats": stats, "pairs": pairs}, separators=(",", ":")))"""

SHRINK_PREP_HARNESS = r"""
import contextlib
import io
import json
import re
import sys

payload = json.loads(sys.stdin.read())
oracle_ns = {}
with contextlib.redirect_stdout(io.StringIO()):
    exec(payload["oracle_code"], oracle_ns)
validate = oracle_ns["validate"]
solve = oracle_ns["solve"]

orig = payload["stdin"]
max_candidates = int(payload["max_candidates"])
orig_len = len(orig)

def small_int(m):
    v = int(m.group(0))
    if v == 0:
        return "0"
    if v < 0:
        return "-2" if v % 2 == 0 else "-1"
    return "2" if v % 2 == 0 else "1"

def clamp_nums(text: str) -> str:
    return re.sub(r"-?\d{3,}", small_int, text)

def clamp_mild(text: str) -> str:
    def _rep(m):
        v = int(m.group(0))
        if abs(v) <= 10:
            return str(v)
        return str(v // (10 ** (len(str(abs(v))) - 2)))
    return re.sub(r"-?\d+", _rep, text)

raw_cands = [
    ("clamp_small", clamp_nums(orig)),
    ("clamp_mild", clamp_mild(orig)),
]
lines = [ln for ln in orig.replace("\r\n", "\n").split("\n") if ln.strip() != ""]

if len(lines) >= 3:
    header_toks = lines[0].split()
    body = lines[1:]
    if header_toks and re.fullmatch(r"\d+", header_toks[0]) and int(header_toks[0]) == len(body):
        for k in (2, 3, max(2, len(body) // 2)):
            if k < len(body):
                new_hdr = " ".join([str(k)] + header_toks[1:])
                sliced = new_hdr + "\n" + "\n".join(body[:k])
                raw_cands.append((f"lines_{k}", sliced))
                raw_cands.append((f"lines_{k}_clamped", clamp_nums(sliced)))
                trimmed_body = [" ".join(ln.split()[:3]) for ln in body[:k]]
                trimmed = new_hdr + "\n" + "\n".join(trimmed_body)
                raw_cands.append((f"lines_{k}_tok3", trimmed))
                raw_cands.append((f"lines_{k}_tok3_clamped", clamp_nums(trimmed)))

if len(lines) == 2:
    header_toks = lines[0].split()
    arr_toks = lines[1].split()
    if header_toks and re.fullmatch(r"\d+", header_toks[0]) and int(header_toks[0]) == len(arr_toks):
        for k in (2, 3, 4, max(2, len(arr_toks) // 2)):
            if k < len(arr_toks):
                new_hdr = " ".join([str(k)] + header_toks[1:])
                sliced = new_hdr + "\n" + " ".join(arr_toks[:k])
                raw_cands.append((f"arr_{k}", sliced))
                raw_cands.append((f"arr_{k}_clamped", clamp_nums(sliced)))

if len(lines) == 1:
    toks = lines[0].split()
    if len(toks) >= 3:
        for k in (2, 3, max(2, len(toks) // 2)):
            if k < len(toks):
                pre = " ".join(toks[:k])
                suf = " ".join(toks[-k:])
                raw_cands.append((f"tok_pre_{k}", pre))
                raw_cands.append((f"tok_pre_{k}_clamped", clamp_nums(pre)))
                raw_cands.append((f"tok_suf_{k}", suf))
                raw_cands.append((f"tok_suf_{k}_clamped", clamp_nums(suf)))

valid_cands = []
seen = {orig.strip()}
for tag, text in raw_cands:
    if len(text) >= orig_len or text.strip() in seen:
        continue
    seen.add(text.strip())
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            if not bool(validate(text)):
                continue
            out = solve(text)
        if out is None:
            continue
        valid_cands.append({
            "tag": tag,
            "stdin": text,
            "expected": str(out).replace("\r\n", "\n").strip(),
            "len": len(text),
        })
    except Exception:
        continue

clamped = sorted([c for c in valid_cands if "clamp" in c["tag"]], key=lambda x: (x["len"], x["stdin"]))
unclamped = sorted([c for c in valid_cands if "clamp" not in c["tag"]], key=lambda x: (x["len"], x["stdin"]))

picked = []
picked_set = set()
for grp in (clamped[:3], unclamped[:3], sorted(valid_cands, key=lambda x: (x["len"], x["stdin"]))):
    for item in grp:
        if item["stdin"] not in picked_set and len(picked) < max_candidates:
            picked.append(item)
            picked_set.add(item["stdin"])

picked.sort(key=lambda x: (x["len"], x["stdin"]))
print(json.dumps({"total_valid": len(valid_cands), "candidates": picked}, separators=(",", ":")))
"""


def strip_md_fences(code: str) -> str:
    text = (code or "").strip()
    m = re.match(r"^```(?:python|py)?\s*\n(.*?)\n```$", text, flags=re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else text


_BAD_LITERAL_NAMES = {"true", "false", "null"}


def _unbound_bad_literals(tree: ast.AST) -> list[tuple[str, int]]:
    bound: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bound.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                all_args = (
                    node.args.posonlyargs
                    + node.args.args
                    + node.args.kwonlyargs
                )
                bound.update(a.arg for a in all_args)
                if node.args.vararg:
                    bound.add(node.args.vararg.arg)
                if node.args.kwarg:
                    bound.add(node.args.kwarg.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bound.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bound.add(alias.asname or alias.name.split(".")[0])

    hits: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Load)
            and node.id in _BAD_LITERAL_NAMES
            and node.id not in bound
        ):
            hits.append((node.id, getattr(node, "lineno", 0)))
    hits.sort(key=lambda item: (item[1], item[0]))
    return hits


def check_python_ast(code: str, required_functions: tuple[str, ...]) -> tuple[bool, str]:
    cleaned = strip_md_fences(code)
    if not cleaned:
        return False, "Empty python_code"
    try:
        tree = ast.parse(cleaned)
    except SyntaxError as exc:
        return False, f"SyntaxError line {exc.lineno}: {exc.msg}"
    bad_lits = _unbound_bad_literals(tree)
    if bad_lits:
        name, lineno = bad_lits[0]
        return (
            False,
            f"Unbound JS/JSON literal {name!r} at line {lineno} (use Python True/False/None)",
        )
    present = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
    missing = [fn for fn in required_functions if fn not in present]
    if missing:
        return False, f"Missing top-level function(s): {', '.join(missing)}"
    return True, ""


def check_fuzzer_ast(code: str) -> tuple[bool, str]:
    return check_python_ast(code, ("generate_tests",))


def check_oracle_ast(code: str) -> tuple[bool, str]:
    return check_python_ast(code, ("validate", "solve"))


def safe_parse_json_line(raw_output: str | None) -> tuple[dict[str, Any] | None, str]:
    text = (raw_output or "").strip()
    if not text:
        return None, "empty_stdout"
    last_line = text.splitlines()[-1]
    try:
        parsed = json.loads(last_line)
    except json.JSONDecodeError as exc:
        return None, f"truncated_or_invalid_json: {exc.msg} at col {exc.colno}"
    if not isinstance(parsed, dict):
        return None, f"expected_json_object_got_{type(parsed).__name__}"
    return parsed, ""