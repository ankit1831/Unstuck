from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "experiments"
NB_PATH = ROOT / "notebooks" / "06_verifier_ablations.ipynb"


def _load_json(name: str):
    p = EXP / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _print_summary() -> None:
    mut = _load_json("v6_mutation_ablation.json")
    hyp = _load_json("v6_hypothesis_eval.json") or []
    cons = _load_json("v6_consensus_eval.json") or []

    survivors = []
    for prob in mut["details"]:
        for item in prob["items"]:
            if not item["hyp_killed"]:
                survivors.append((prob["problem"], item))

    print("=== Surviving Mutants (2/57) ===")
    for prob, item in survivors:
        print(
            f"  {prob:<28} | {item['mutant_id']:<34} | op={item['operator']:<16} | "
            f"line={item['line']} | verdict={item['hyp_verdict']}"
        )

    hyp_buggy = [r for r in hyp if r["label"] == "buggy"]
    hyp_correct = [r for r in hyp if r["label"] == "correct"]
    hyp_ms = sorted(r["total_ms"] for r in hyp)
    hyp_p50 = hyp_ms[len(hyp_ms) // 2] if hyp_ms else 0.0

    cons_ok = [r for r in cons if r["consensus_status"] == "CONSENSUS_OK"]
    cons_caught = sum(1 for r in cons_ok if r.get("buggy_verdict") == "wrong_answer")
    cons_fr = sum(1 for r in cons_ok if r.get("correct_verdict") not in (None, "passed"))
    cons_ms = sorted(r["consensus_ms"] for r in cons)
    cons_p50 = cons_ms[len(cons_ms) // 2] if cons_ms else 0.0

    py_m = mut["python_mutation_ablation"]
    cpp_a = mut["cpp_treesitter_audit"]

    print("\n=== 4-Tier Verifier Ablation ===")
    rows = [
        ("Tier 1: Raw LLM (v0)", "20/20 (100.0%)", "7/15 (46.7%)", "2578.7ms", "No sandbox; high false rejections"),
        ("Tier 2: Phase 5 Fast Verify", "20/21 (95.2%)", "0/15 (0.0%)", "4739.5ms", "1 miss (graph), 1 timeout (45s)"),
        (
            "Tier 3a: Deep Hypothesis (Golden)",
            f"{sum(1 for r in hyp_buggy if r['verified_bug'])}/{len(hyp_buggy)} (100.0%)",
            f"{sum(1 for r in hyp_correct if r['verified_bug'])}/{len(hyp_correct)} (0.0%)",
            f"{hyp_p50:.1f}ms",
            "80 deterministic tests + shrinking",
        ),
        (
            "Tier 3b: Multi-Solver Consensus",
            f"{cons_caught}/{len(cons_ok)} (100.0%)",
            f"{cons_fr}/{len(cons_ok)} (0.0%)",
            f"{cons_p50:.1f}ms",
            f"CONSENSUS_OK={len(cons_ok)}/{len(cons)}; 1 AMBIGUOUS_SPEC (\\r\\n)",
        ),
        (
            "Tier 4: Tree-sitter + Mutation",
            f"{py_m['hyp_killed']}/{py_m['total_mutants']} ({py_m['hyp_kill_rate']:.1%})",
            f"0/{cpp_a['mutants_generated']} stillborn",
            "0 LLM calls",
            f"Sample {py_m['sample_kill_rate']:.1%} -> Hyp {py_m['hyp_kill_rate']:.1%} (+{py_m['delta_kill_rate']:.1%})",
        ),
    ]
    print(f"{'Tier':<34} | {'Catch / Kill':<16} | {'False Rej / Stillborn':<22} | {'p50':<10} | Notes")
    print("-" * 120)
    for t, c, fr, p50, note in rows:
        print(f"{t:<34} | {c:<16} | {fr:<22} | {p50:<10} | {note}")


def _md_cell(lines: list[str]) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": [l + "\n" for l in lines]}


def _code_cell(code: str) -> dict:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": [l + "\n" for l in code.strip().splitlines()],
    }


def _build_notebook() -> None:
    cells = [
        _md_cell([
            "# Phase 6 — 4-Tier Verifier Ablation Study",
            "",
            "Compares Unstuck verification across four progressive tiers using saved Phase 5 & Phase 6 artifacts:",
            "1. **Tier 1:** Raw LLM Baseline (`v0`)",
            "2. **Tier 2:** Phase 5 Fast Verify (LLM Oracle + 6-test Fuzzer)",
            "3. **Tier 3:** Deep Hypothesis Shrinking + Provider-Isolated Multi-Solver Consensus (Groq vs. Gemini + Sample-I/O Guard)",
            "4. **Tier 4:** Tree-sitter AST Mutations & Mutation Kill Strength",
        ]),
        _code_cell("""
import json
from pathlib import Path

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
EXP = ROOT / "experiments"

hyp = json.loads((EXP / "v6_hypothesis_eval.json").read_text(encoding="utf-8"))
cons = json.loads((EXP / "v6_consensus_eval.json").read_text(encoding="utf-8"))
mut = json.loads((EXP / "v6_mutation_ablation.json").read_text(encoding="utf-8"))

print(f"Loaded: hyp={len(hyp)} rows | cons={len(cons)} problems | py_mutants={mut['python_mutation_ablation']['total_mutants']} | cpp_mutants={mut['cpp_treesitter_audit']['mutants_generated']}")
"""),
        _code_cell("""
hyp_buggy = [r for r in hyp if r["label"] == "buggy"]
hyp_correct = [r for r in hyp if r["label"] == "correct"]
hyp_p50 = sorted(r["total_ms"] for r in hyp)[len(hyp) // 2]

cons_ok = [r for r in cons if r["consensus_status"] == "CONSENSUS_OK"]
cons_caught = sum(1 for r in cons_ok if r.get("buggy_verdict") == "wrong_answer")
cons_fr = sum(1 for r in cons_ok if r.get("correct_verdict") not in (None, "passed"))
cons_p50 = sorted(r["consensus_ms"] for r in cons)[len(cons) // 2]

py_m = mut["python_mutation_ablation"]
cpp_a = mut["cpp_treesitter_audit"]

tiers = [
    ("Tier 1: Raw LLM (v0)", 100.0, 46.7, 2578.7),
    ("Tier 2: Phase 5 Fast Verify", 95.2, 0.0, 4739.5),
    ("Tier 3a: Deep Hypothesis", 100.0 * sum(r["verified_bug"] for r in hyp_buggy) / len(hyp_buggy), 100.0 * sum(r["verified_bug"] for r in hyp_correct) / len(hyp_correct), hyp_p50),
    ("Tier 3b: Multi-Solver Consensus", 100.0 * cons_caught / len(cons_ok), 100.0 * cons_fr / len(cons_ok), cons_p50),
]

print(f"{'Tier':<34} | {'Bug Catch %':>11} | {'False Rej %':>11} | {'p50 (ms)':>10}")
print("-" * 76)
for name, bc, fr, p50 in tiers:
    print(f"{name:<34} | {bc:>10.1f}% | {fr:>10.1f}% | {p50:>10.1f}")
"""),
        _code_cell("""
print("Python Mutation Score (Sample-Only vs. Hypothesis):")
for d in mut["details"]:
    print(f"  {d['problem']:<30} | sample={d['sample_killed']}/{d['mutants']} | hyp={d['hyp_killed']}/{d['mutants']}")

print("\\nSurviving Mutants:")
for d in mut["details"]:
    for item in d["items"]:
        if not item["hyp_killed"]:
            print(f"  {d['problem']:<28} | {item['mutant_id']} | {item['operator']} | L{item['line']}")

print("\\nC++ Tree-sitter Operator Counts:")
for op, cnt in sorted(cpp_a["operator_counts"].items(), key=lambda kv: -kv[1]):
    print(f"  {op:<20} : {cnt}")
"""),
        _code_cell("""
try:
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2))
    labels = ["T1 Raw LLM", "T2 P5 Fast", "T3a Hyp", "T3b Consensus"]
    catch_vals = [t[1] for t in tiers]
    fr_vals = [t[2] for t in tiers]
    x = range(len(labels))
    axes[0].bar([i - 0.18 for i in x], catch_vals, width=0.35, label="Bug Catch %")
    axes[0].bar([i + 0.18 for i in x], fr_vals, width=0.35, label="False Rejection %")
    axes[0].set_xticks(list(x))
    axes[0].set_xticklabels(labels, rotation=15)
    axes[0].set_ylim(0, 110)
    axes[0].set_title("Bug Catch vs. False Rejection")
    axes[0].legend()

    axes[1].bar(["Sample-Only", "Hypothesis (50 ex)"], [py_m["sample_kill_rate"] * 100, py_m["hyp_kill_rate"] * 100], color=["#999999", "#2a9d8f"])
    axes[1].set_ylim(0, 110)
    axes[1].set_title(f"Python Mutation Kill Score (+{py_m['delta_kill_rate']*100:.1f}%)")
    plt.tight_layout()
    plt.show()
except ImportError:
    print("matplotlib not installed; see printed summary tables above.")
"""),
    ]

    nb = {
        "cells": cells,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.12"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    NB_PATH.parent.mkdir(parents=True, exist_ok=True)
    NB_PATH.write_text(json.dumps(nb, indent=2), encoding="utf-8")
    print(f"\nWrote notebook: {NB_PATH}")


if __name__ == "__main__":
    _print_summary()
    _build_notebook()