from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from services.verification.deep_hypothesis import deep_verify_python

CASES_PATH = ROOT / "benchmarks" / "v5_0_golden" / "cases.jsonl"
OUT_PATH = ROOT / "experiments" / "v6_hypothesis_eval.json"


def _init_logfire() -> None:
    if os.environ.get("LOGFIRE_IGNORE_NO_CONFIG") == "1":
        return
    try:
        import logfire

        logfire.configure(send_to_logfire="if-token-present", console=False)
        logfire.instrument_pydantic_ai()
    except Exception:
        pass


async def main() -> None:
    _init_logfire()
    rows = [json.loads(l) for l in CASES_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    py_new = [r for r in rows if r["source"] == "v5_0_new" and r["language"] == "python"]

    by_problem: dict[str, dict[str, dict]] = {}
    for r in py_new:
        by_problem.setdefault(r["problem"], {})[r["label"]] = r

    results = []
    for idx, (prob, pair) in enumerate(by_problem.items(), start=1):
        oracle_code = pair["correct"]["code"]
        stmt = pair["correct"]["statement"]
        checker = pair["correct"].get("custom_checker")

        for label in ("buggy", "correct"):
            sub = pair[label]
            res = await deep_verify_python(
                problem=prob,
                statement=stmt,
                oracle_code=oracle_code,
                student_code=sub["code"],
                max_examples=80,
                custom_checker=checker,
                use_cache=True,
            )
            results.append({"id": sub["id"], "problem": prob, "label": label, **res})
            ce = (res.get("counterexample") or {}).get("stdin", "").replace("\n", "\\n")
            print(
                f"[{idx:02d}/{len(by_problem)}] {sub['id']:<42} | "
                f"{res['verdict']:<14} | cache={str(res['strategy_cache_hit']):<5} | "
                f"tests={res.get('hidden_tests_count', 0):<3} | {res['total_ms']:6.1f}ms | ce={ce[:40]}"
            )

    buggy = [r for r in results if r["label"] == "buggy"]
    correct = [r for r in results if r["label"] == "correct"]
    caught = sum(1 for r in buggy if r["verified_bug"])
    false_rej = sum(1 for r in correct if r["verified_bug"])
    strat_errs = sum(1 for r in results if r["verdict"] == "strategy_error")

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(
        f"\nSummary (n={len(results)}): bug_catch={caught}/{len(buggy)} "
        f"| false_rej={false_rej}/{len(correct)} | strategy_errors={strat_errs}"
    )


if __name__ == "__main__":
    asyncio.run(main())