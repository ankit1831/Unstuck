from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.verification.ast_utils import check_syntax
from services.verification.deep_hypothesis import (
    get_or_create_strategy,
    run_hypothesis_differential,
)
from services.verification.mutator import generate_mutants

CASES_PATH = ROOT / "benchmarks" / "v5_0_golden" / "cases.jsonl"
HYP_PATH = ROOT / "experiments" / "v6_hypothesis_eval.json"
CONS_PATH = ROOT / "experiments" / "v6_consensus_eval.json"
OUT_PATH = ROOT / "experiments" / "v6_mutation_ablation.json"


def _safe_env() -> dict[str, str]:
    keep = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PYTHONHOME", "VIRTUAL_ENV")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _peak_ok(stdin_text: str, actual: str) -> bool:
    parts = list(map(int, stdin_text.split()))
    n = parts[0]
    a = parts[1 : 1 + n]
    try:
        idx = int(actual.strip())
    except Exception:
        return False
    if not (0 <= idx < n):
        return False
    return (idx == 0 or a[idx] > a[idx - 1]) and (idx == n - 1 or a[idx] > a[idx + 1])


def _sample_kills_mutant(
    code: str,
    sample_stdin: str,
    sample_expected: str,
    custom_checker: str | None = None,
) -> bool:
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code],
            input=sample_stdin,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=2.0,
            env=_safe_env(),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return True
    if proc.returncode != 0:
        return True
    actual = proc.stdout.strip()
    if custom_checker == "peak_index":
        return not _peak_ok(sample_stdin, actual)
    return actual != sample_expected.strip()


async def main() -> None:
    rows = [json.loads(l) for l in CASES_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    py_correct = [
        r for r in rows if r["source"] == "v5_0_new" and r["language"] == "python" and r["label"] == "correct"
    ]

    py_details = []
    total_mutants = 0
    sample_killed = 0
    hyp_killed = 0

    print("=== Python Mutation Kill Ablation (Sample-Only vs. Hypothesis) ===")
    for idx, row in enumerate(py_correct, start=1):
        prob = row["problem"]
        stmt = row["statement"]
        code = row["code"]
        s_in = row.get("stdin", "")
        s_exp = row.get("expected", "")
        checker = row.get("custom_checker")

        strat = await get_or_create_strategy(
            prob,
            stmt,
            sample_stdin=s_in,
            sample_expected=s_exp,
            use_cache=True,
        )
        mutants = generate_mutants("python", code, base_id=prob, max_mutants=6)

        p_sample = 0
        p_hyp = 0
        m_rows = []
        for m in mutants:
            sk = _sample_kills_mutant(m.code, s_in, s_exp, custom_checker=checker)
            hr = run_hypothesis_differential(
                oracle_code=code,
                student_code=m.code,
                strategy_code=strat["strategy_code"],
                max_examples=50,
                timeout_s=5.0,
                custom_checker=checker,
                problem=prob,
            )
            hk = bool(hr.get("verified_bug"))
            p_sample += int(sk)
            p_hyp += int(hk)
            m_rows.append(
                {
                    "mutant_id": m.mutant_id,
                    "operator": m.operator,
                    "line": m.line,
                    "sample_killed": sk,
                    "hyp_killed": hk,
                    "hyp_verdict": hr.get("verdict"),
                }
            )

        total_mutants += len(mutants)
        sample_killed += p_sample
        hyp_killed += p_hyp
        py_details.append(
            {
                "problem": prob,
                "strategy_cache_hit": strat.get("cache_hit", False),
                "mutants": len(mutants),
                "sample_killed": p_sample,
                "hyp_killed": p_hyp,
                "items": m_rows,
            }
        )
        print(
            f"[{idx:02d}/{len(py_correct)}] {prob:<30} | mutants={len(mutants):<2} | "
            f"sample_kill={p_sample}/{len(mutants)} | hyp_kill={p_hyp}/{len(mutants)}"
        )

    cpp_rows = [r for r in rows if r["language"] == "cpp"]
    cpp_base_valid = 0
    cpp_mutants_total = 0
    cpp_mutants_valid = 0
    cpp_ops: dict[str, int] = {}

    for r in cpp_rows:
        if check_syntax("cpp", r["code"])["valid"]:
            cpp_base_valid += 1
        ms = generate_mutants("cpp", r["code"], base_id=r["id"], max_mutants=6)
        for m in ms:
            cpp_mutants_total += 1
            cpp_ops[m.operator] = cpp_ops.get(m.operator, 0) + 1
            if check_syntax("cpp", m.code)["valid"]:
                cpp_mutants_valid += 1

    sample_rate = round(sample_killed / max(total_mutants, 1), 4)
    hyp_rate = round(hyp_killed / max(total_mutants, 1), 4)
    cpp_valid_rate = round(cpp_mutants_valid / max(cpp_mutants_total, 1), 4)

    hyp_eval = json.loads(HYP_PATH.read_text(encoding="utf-8")) if HYP_PATH.exists() else []
    cons_eval = json.loads(CONS_PATH.read_text(encoding="utf-8")) if CONS_PATH.exists() else []

    summary = {
        "python_mutation_ablation": {
            "problems": len(py_correct),
            "total_mutants": total_mutants,
            "sample_killed": sample_killed,
            "sample_kill_rate": sample_rate,
            "hyp_killed": hyp_killed,
            "hyp_kill_rate": hyp_rate,
            "delta_kill_rate": round(hyp_rate - sample_rate, 4),
        },
        "cpp_treesitter_audit": {
            "cpp_cases": len(cpp_rows),
            "base_valid": cpp_base_valid,
            "mutants_generated": cpp_mutants_total,
            "mutants_valid": cpp_mutants_valid,
            "mutants_valid_rate": cpp_valid_rate,
            "operator_counts": cpp_ops,
        },
        "tier3_snapshot": {
            "hypothesis_bug_catch": f"{sum(1 for r in hyp_eval if r['label']=='buggy' and r['verified_bug'])}/{sum(1 for r in hyp_eval if r['label']=='buggy')}",
            "hypothesis_false_rej": f"{sum(1 for r in hyp_eval if r['label']=='correct' and r['verified_bug'])}/{sum(1 for r in hyp_eval if r['label']=='correct')}",
            "consensus_ok": f"{sum(1 for r in cons_eval if r['consensus_status']=='CONSENSUS_OK')}/{len(cons_eval)}",
            "consensus_bug_catch": f"{sum(1 for r in cons_eval if r.get('buggy_verdict')=='wrong_answer')}/{sum(1 for r in cons_eval if r['consensus_status']=='CONSENSUS_OK')}",
            "consensus_false_rej": f"{sum(1 for r in cons_eval if r.get('correct_verdict') not in (None, 'passed'))}/{sum(1 for r in cons_eval if r['consensus_status']=='CONSENSUS_OK')}",
        },
        "details": py_details,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== Summary ===")
    print(
        f"Python Mutation Score: sample_only={sample_killed}/{total_mutants} ({sample_rate:.1%}) "
        f"-> hypothesis={hyp_killed}/{total_mutants} ({hyp_rate:.1%}) "
        f"(+{hyp_rate - sample_rate:.1%})"
    )
    print(
        f"C++ Tree-sitter Audit: base_valid={cpp_base_valid}/{len(cpp_rows)} | "
        f"mutants_valid={cpp_mutants_valid}/{cpp_mutants_total} ({cpp_valid_rate:.1%}) | ops={cpp_ops}"
    )


if __name__ == "__main__":
    asyncio.run(main())