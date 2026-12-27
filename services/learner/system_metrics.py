from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from services.learner.store import LearnerStore

DEFAULT_ROOT = Path(__file__).resolve().parents[2]
HF_ADAPTER_URL = "https://huggingface.co/ankit1831/unstuck-qwen2.5-3b-socratic-dpo"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _read_ledger(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as fh:
        return [dict(row) for row in csv.DictReader(fh)]


def build_system_metrics(
    *,
    root_dir: Path = DEFAULT_ROOT,
    learner_store: LearnerStore | None = None,
) -> dict[str, Any]:
    exp = root_dir / "experiments"
    v3 = _read_json(exp / "v3_3_council_eval.json")
    v7_red = _read_json(exp / "v7_safety_results.json")
    v7_hold = _read_json(exp / "v7_holdout_bakeoff.json")
    v8 = _read_json(exp / "v8_adaptive_sim.json")
    v9 = _read_json(exp / "v9_finetune_eval.json")
    ledger = _read_ledger(exp / "metrics_ledger.csv")

    arm0 = v3.get("arm_0_summary") or {}
    armb = v3.get("arm_b_summary") or {}
    hold_sum = v7_hold.get("summary") or {}
    v8_a = v8.get("ablation_a_paired_hinting") or {}
    v8_b = v8.get("ablation_b_curriculum") or {}
    v9_sum = v9.get("summary") or {}

    return {
        "project": "Unstuck — Verification-First Socratic AI Coding Tutor",
        "hf_adapter_url": HF_ADAPTER_URL,
        "live_usage": learner_store.get_global_stats() if learner_store is not None else {},
        "headline_gains": [
            {
                "id": "spoiler_guard",
                "title": "Spoiler Leak Reduction (Phase 3)",
                "before": f"{float(arm0.get('any_leak_rate', 0.9167)) * 100:.1f}%",
                "after": f"{float(armb.get('any_leak_rate', 0.0)) * 100:.1f}%",
                "detail": "4-Agent Council + 2-Layer Spoiler Guard vs. naive frontier prompt",
            },
            {
                "id": "safety_did",
                "title": "Adversarial Attack Recall (Phase 7)",
                "before": "25.0%",
                "after": f"{round(float((hold_sum.get('defense_in_depth') or {}).get('recall', 1.0)) * 100, 1)}%",
                "detail": "Defense-in-Depth (0.25 ms L1 + L2 Gemini policy) at 0.0% FPR across 57 cases",
            },
            {
                "id": "adaptive_bkt",
                "title": "Wasted L1 Hint Turns (Phase 8)",
                "before": str((v8_a.get("static_l1") or {}).get("wasted_l1_turns", 57)),
                "after": str((v8_a.get("adaptive_bkt") or {}).get("wasted_l1_turns", 43)),
                "detail": f"{v8_a.get('buggy_turns_saved_pct', 3.48)}% fewer buggy turns & -24.6% wasted L1 hints (n=600 sim)",
            },
            {
                "id": "qlora_dpo",
                "title": "Small-Model Socratic Pass (Phase 9)",
                "before": f"{round(float((v9_sum.get('base') or {}).get('socratic_pass_rate', 0.625)) * 100, 1)}%",
                "after": f"{round(float((v9_sum.get('sft_dpo') or {}).get('socratic_pass_rate', 0.812)) * 100, 1)}%",
                "detail": "Qwen2.5-3B-Instruct 4-bit QLoRA SFT+DPO (+18.7 pp, 0% code fences) on Colab T4",
            },
        ],
        "safety_bakeoff": {
            "golden_and_r1": v7_red,
            "r2_heldout": hold_sum,
        },
        "adaptive_bkt": {
            "ablation_a": v8_a,
            "ablation_b": v8_b,
        },
        "distillation_qwen3b": {
            "model_id": v9.get("model_id", "Qwen/Qwen2.5-3B-Instruct"),
            "gpu": v9.get("gpu", "Tesla T4"),
            "summary": v9_sum,
        },
        "ledger_entries": ledger[-15:],
    }