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

from services.verification.consensus import build_consensus_oracle
from services.verification.deep_hypothesis import (
    get_or_create_strategy,
    run_hypothesis_differential,
)

CASES_PATH = ROOT / "benchmarks" / "v5_0_golden" / "cases.jsonl"
OUT_PATH = ROOT / "experiments" / "v6_consensus_eval.json"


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

    report = []
    ok_consensus = 0
    caught = 0
    false_rej = 0

    for idx, (prob, pair) in enumerate(by_problem.items(), start=1):
        stmt = pair["correct"]["statement"]
        checker = pair["correct"].get("custom_checker")
        sample_in = pair["correct"].get("stdin", "")
        sample_exp = pair["correct"].get("expected", "")
        strat = await get_or_create_strategy(
            prob,
            stmt,
            sample_stdin=sample_in,
            sample_expected=sample_exp,
            use_cache=True,
        )
        cons = await build_consensus_oracle(
            problem=prob,
            statement=stmt,
            strategy_code=strat["strategy_code"],
            max_examples=60,
            custom_checker=checker,
            sample_stdin=sample_in,
            sample_expected=sample_exp,
            use_cache=True,
        )

        entry: dict = {
            "problem": prob,
            "consensus_status": cons["status"],
            "solver_a": cons.get("solver_a_model", ""),
            "solver_b": cons.get("solver_b_model", ""),
            "consensus_ms": cons.get("elapsed_ms", 0.0),
            "disagreement": cons.get("disagreement"),
        }

        if cons["status"] == "CONSENSUS_OK":
            ok_consensus += 1
            r_bad = run_hypothesis_differential(
                oracle_code=cons["oracle_code"],
                student_code=pair["buggy"]["code"],
                strategy_code=strat["strategy_code"],
                max_examples=80,
                custom_checker=checker,
                problem=prob,
            )
            r_ok = run_hypothesis_differential(
                oracle_code=cons["oracle_code"],
                student_code=pair["correct"]["code"],
                strategy_code=strat["strategy_code"],
                max_examples=80,
                custom_checker=checker,
                problem=prob,
            )
            entry["buggy_verdict"] = r_bad["verdict"]
            entry["correct_verdict"] = r_ok["verdict"]
            if r_bad["verified_bug"]:
                caught += 1
            if r_ok["verified_bug"]:
                false_rej += 1
            print(
                f"[{idx:02d}/{len(by_problem)}] {prob:<30} | CONSENSUS_OK   | "
                f"buggy={r_bad['verdict']:<12} | correct={r_ok['verdict']:<8} | {cons['elapsed_ms']:6.1f}ms"
            )
        else:
            dis = (cons.get("disagreement") or {}).get("stdin", "").replace("\n", "\\n")[:35]
            err = (cons.get("diff") or {}).get("oracle_error_sample") or cons.get("error") or ""
            detail = f"disagreement={dis}" if dis else f"err={err[:80]}"
            print(
                f"[{idx:02d}/{len(by_problem)}] {prob:<30} | {cons['status']:<14} | "
                f"{detail} | {cons['elapsed_ms']:6.1f}ms"
            )

        report.append(entry)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        f"\nConsensus OK: {ok_consensus}/{len(by_problem)} | "
        f"End-to-end (no golden oracle): bug_catch={caught}/{ok_consensus} | "
        f"false_rej={false_rej}/{ok_consensus}"
    )


if __name__ == "__main__":
    asyncio.run(main())