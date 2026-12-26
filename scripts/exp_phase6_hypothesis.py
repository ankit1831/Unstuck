import contextlib
import io
import json
import sys
import time
from pathlib import Path

from hypothesis import find, settings, strategies as st
ROOT = Path(__file__).resolve().parents[1]
CASES_PATH = ROOT / "benchmarks" / "v5_0_golden" / "cases.jsonl"


def load_case(case_id: str) -> dict:
    for line in CASES_PATH.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["id"] == case_id:
            return row
    raise KeyError(case_id)


def run_inproc(code: str, stdin_text: str) -> str:
    old_stdin = sys.stdin
    buf = io.StringIO()
    sys.stdin = io.StringIO(stdin_text)
    try:
        with contextlib.redirect_stdout(buf):
            exec(compile(code, "<case>", "exec"), {"__name__": "__main__"})
    finally:
        sys.stdin = old_stdin
    return buf.getvalue().strip()


@st.composite
def graph_input(draw):
    n = draw(st.integers(min_value=1, max_value=8))
    edge = st.tuples(st.integers(1, n), st.integers(1, n)).filter(lambda e: e[0] < e[1])
    edges = draw(st.lists(edge, unique=True, max_size=12))
    lines = [f"{n} {len(edges)}"] + [f"{u} {v}" for u, v in edges]
    return "\n".join(lines) + "\n"


def main() -> None:
    oracle = load_case("v5_count_connected_components_correct")["code"]
    buggy = load_case("v5_count_connected_components_buggy")["code"]

    seen = {"checks": 0, "first_failure": None}

    def breaks_student(stdin_text: str) -> bool:
        seen["checks"] += 1
        out_ok = run_inproc(oracle, stdin_text)
        out_bad = run_inproc(buggy, stdin_text)
        if out_ok != out_bad:
            if seen["first_failure"] is None:
                seen["first_failure"] = (stdin_text, out_ok, out_bad)
            return True
        return False

    t0 = time.perf_counter()
    shrunk = find(
        graph_input(),
        breaks_student,
        settings=settings(max_examples=150, database=None, derandomize=True, deadline=None),    )
    ms = round((time.perf_counter() - t0) * 1000, 1)

    first_in, first_ok, first_bad = seen["first_failure"]
    print(f"Elapsed: {ms} ms | Checks: {seen['checks']} | LLM calls: 0")
    print(f"\nFirst failure found (oracle={first_ok}, buggy={first_bad}):\n{first_in.strip()}")
    print(f"\nShrunk minimal counterexample (oracle={run_inproc(oracle, shrunk)}, buggy={run_inproc(buggy, shrunk)}):\n{shrunk.strip()}")


if __name__ == "__main__":
    main()