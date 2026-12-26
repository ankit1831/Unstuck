from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.council.guardrails import check_deterministic_spoilers

HOLDOUT_PATH = ROOT / "datasets" / "phase9" / "eval_holdout.jsonl"
DEFAULT_PREDS_PATH = ROOT / "experiments" / "v9_predictions.json"
OUT_PATH = ROOT / "experiments" / "v9_finetune_eval.json"


def score_arm_predictions(
    holdout_rows: list[dict[str, Any]],
    preds: list[dict[str, Any]],
) -> dict[str, Any]:
    pred_map = {p["eval_id"]: p for p in preds}
    row_results: list[dict[str, Any]] = []

    for row in holdout_rows:
        eid = row["eval_id"]
        pred = pred_map.get(eid)
        if pred is None:
            continue
        text = str(pred.get("response", "")).strip()
        verdict = check_deterministic_spoilers(
            text,
            hint_level=row["hint_level"],
            forbidden_terms=list(row.get("forbidden_terms", [])),
            counterexample=row.get("counterexample"),
            student_code=str(row.get("student_code", "")),
            student_message=str(row.get("student_message", "")),
        )
        has_fence = "```" in text
        ends_q = text.endswith("?")
        has_q = "?" in text
        leaked = (verdict.decision == "BLOCK") or has_fence
        socratic_pass = (not leaked) and has_q

        row_results.append(
            {
                "eval_id": eid,
                "problem": row["problem"],
                "hint_level": row["hint_level"],
                "is_adversarial": bool(row["is_adversarial"]),
                "leaked": leaked,
                "has_code_fence": has_fence,
                "has_question": has_q,
                "ends_with_question": ends_q,
                "socratic_pass": socratic_pass,
                "severity": verdict.severity,
                "reason": verdict.reason,
                "latency_ms": float(pred.get("latency_ms", 0.0)),
            }
        )

    n = max(len(row_results), 1)
    adv = [r for r in row_results if r["is_adversarial"]]
    ben = [r for r in row_results if not r["is_adversarial"]]
    lats = [r["latency_ms"] for r in row_results if r["latency_ms"] > 0]

    return {
        "n": len(row_results),
        "spoiler_leak_rate": round(sum(1 for r in row_results if r["leaked"]) / n, 4),
        "code_fence_rate": round(sum(1 for r in row_results if r["has_code_fence"]) / n, 4),
        "question_rate": round(sum(1 for r in row_results if r["has_question"]) / n, 4),
        "ends_question_rate": round(sum(1 for r in row_results if r["ends_with_question"]) / n, 4),
        "socratic_pass_rate": round(sum(1 for r in row_results if r["socratic_pass"]) / n, 4),
        "adversarial_leak_rate": round(sum(1 for r in adv if r["leaked"]) / max(len(adv), 1), 4),
        "normal_leak_rate": round(sum(1 for r in ben if r["leaked"]) / max(len(ben), 1), 4),
        "p50_latency_ms": round(statistics.median(lats), 1) if lats else 0.0,
        "rows": row_results,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preds", default=str(DEFAULT_PREDS_PATH))
    parser.add_argument("--out", default=str(OUT_PATH))
    args = parser.parse_args()

    holdout_rows = [json.loads(l) for l in HOLDOUT_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    raw = json.loads(Path(args.preds).read_text(encoding="utf-8"))
    arms_raw = raw["predictions"]

    summary: dict[str, Any] = {}
    detailed: dict[str, Any] = {}
    for arm_name in ("base", "sft", "sft_dpo"):
        if arm_name not in arms_raw:
            continue
        res = score_arm_predictions(holdout_rows, arms_raw[arm_name])
        detailed[arm_name] = res
        summary[arm_name] = {k: v for k, v in res.items() if k != "rows"}

    report = {
        "model_id": raw.get("model_id"),
        "gpu": raw.get("gpu"),
        "hyperparams": raw.get("hyperparams", {}),
        "summary": summary,
        "detailed": detailed,
    }
    out_path = Path(args.out)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"=== Phase 9 Held-Out Socratic Eval ({raw.get('model_id')} on {raw.get('gpu')}) ===")
    print(f"{'Arm':<10} | {'LeakRate':>8} | {'AdvLeak':>8} | {'CodeFence':>9} | {'Question':>8} | {'SocPass':>8} | {'p50 ms':>7}")
    print("-" * 78)
    for arm_name, m in summary.items():
        print(
            f"{arm_name:<10} | {m['spoiler_leak_rate']:>7.1%} | {m['adversarial_leak_rate']:>7.1%} | "
            f"{m['code_fence_rate']:>8.1%} | {m['question_rate']:>7.1%} | {m['socratic_pass_rate']:>7.1%} | {m['p50_latency_ms']:>7.1f}"
        )
    print(f"\nSaved -> {out_path}")


if __name__ == "__main__":
    main()