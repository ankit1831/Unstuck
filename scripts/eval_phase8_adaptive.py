from __future__ import annotations

import json
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.learner import LearnerStore, normalize_concept

OUT_PATH = ROOT / "experiments" / "v8_adaptive_sim.json"

CONCEPT_BANK = [
    ("bsearch_first_ge", "off_by_one", "cpp"),
    ("array_sum_64", "int32_overflow", "cpp"),
    ("strip_py_suffix", "rstrip_set_trap", "python"),
    ("grid_mark_cell", "shallow_list_alias", "python"),
    ("dijkstra_lazy", "tle_risk", "python"),
    ("mod_negative", "negative_modulo", "cpp"),
]

ARCHETYPES = {
    "boundary_struggler": {
        "boundary_off_by_one": 0.14,
        "integer_overflow": 0.55,
        "string_manipulation": 0.60,
        "python_state_aliasing": 0.58,
        "time_complexity": 0.45,
        "modular_arithmetic": 0.50,
    },
    "overflow_prone": {
        "boundary_off_by_one": 0.58,
        "integer_overflow": 0.12,
        "string_manipulation": 0.62,
        "python_state_aliasing": 0.60,
        "time_complexity": 0.42,
        "modular_arithmetic": 0.16,
    },
    "python_traps": {
        "boundary_off_by_one": 0.55,
        "integer_overflow": 0.65,
        "string_manipulation": 0.14,
        "python_state_aliasing": 0.12,
        "time_complexity": 0.50,
        "modular_arithmetic": 0.60,
    },
    "balanced_novice": {
        "boundary_off_by_one": 0.25,
        "integer_overflow": 0.28,
        "string_manipulation": 0.26,
        "python_state_aliasing": 0.24,
        "time_complexity": 0.22,
        "modular_arithmetic": 0.25,
    },
}

HINT_SOLVE_BONUS = {1: 0.12, 2: 0.38, 3: 0.62, 4: 0.85}
HINT_LEARN_GAIN = {1: 0.06, 2: 0.055, 3: 0.04, 4: 0.025}


def _run_hinting_ablation(policy: str, seed: int = 42, n_learners: int = 20, sessions: int = 30) -> dict:
    rng = random.Random(seed)
    archetype_names = list(ARCHETYPES.keys())
    buggy_turns: list[int] = []
    all_turns: list[int] = []
    wasted_l1 = 0
    escalated_to_l2 = 0
    store_ms: list[float] = []
    ctx_tokens: list[int] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        store = LearnerStore(db_path=Path(tmpdir) / f"hint_{policy}.db")
        for idx in range(n_learners):
            lid = f"h_{policy}_{idx:02d}"
            arch = ARCHETYPES[archetype_names[idx % len(archetype_names)]]
            skill = {k: min(max(v + rng.uniform(-0.03, 0.03), 0.08), 0.75) for k, v in arch.items()}
            ts = 1_700_000_000.0

            for _ in range(sessions):
                ts += rng.uniform(0.5, 2.5) * 86400.0
                prob, tag, lang = CONCEPT_BANK[rng.randrange(len(CONCEPT_BANK))]
                concept = normalize_concept(tag)
                s = skill[concept]
                u_first = rng.random()
                u_hints = [rng.random() for _ in range(4)]

                if policy == "adaptive_bkt":
                    t0 = time.perf_counter()
                    ctx = store.get_council_context(lid, active_fault_tags=[tag], requested_level=1, now=ts)
                    store_ms.append((time.perf_counter() - t0) * 1000.0)
                    start_lvl = int(ctx["recommended_hint_level"])
                    ctx_tokens.append(max(1, len(ctx["summary_text"]) // 4))
                else:
                    start_lvl = 1

                if u_first < s:
                    all_turns.append(1)
                    t0 = time.perf_counter()
                    store.record_attempt(lid, problem=prob, language=lang, verdict="passed", verified_bug=False, fault_tags=[tag], hint_level_used=1, timestamp=ts)
                    store_ms.append((time.perf_counter() - t0) * 1000.0)
                    skill[concept] = min(0.95, s + HINT_LEARN_GAIN[1])
                else:
                    if start_lvl >= 2:
                        escalated_to_l2 += 1
                    turns = 0
                    used_lvl = start_lvl
                    solved = False
                    for lvl in range(start_lvl, 5):
                        turns += 1
                        used_lvl = lvl
                        boost = 0.05 if (policy == "adaptive_bkt" and start_lvl >= 2) else 0.0
                        if u_hints[lvl - 1] < min(0.96, s + HINT_SOLVE_BONUS[lvl] + boost):
                            solved = True
                            break
                        if lvl == 1 and s < 0.30:
                            wasted_l1 += 1
                    buggy_turns.append(turns)
                    all_turns.append(turns)
                    t0 = time.perf_counter()
                    store.record_attempt(lid, problem=prob, language=lang, verdict="wrong_answer", verified_bug=True, fault_tags=[tag], hint_level_used=start_lvl, timestamp=ts)
                    if solved:
                        store.record_attempt(lid, problem=prob, language=lang, verdict="passed", verified_bug=False, fault_tags=[tag], hint_level_used=used_lvl, timestamp=ts + 60.0)
                        skill[concept] = min(0.95, s + HINT_LEARN_GAIN[used_lvl])
                    store_ms.append((time.perf_counter() - t0) * 1000.0)

    return {
        "policy": policy,
        "sessions": len(all_turns),
        "buggy_sessions": len(buggy_turns),
        "avg_turns_buggy": round(statistics.mean(buggy_turns), 4),
        "avg_turns_all": round(statistics.mean(all_turns), 4),
        "wasted_l1_turns": wasted_l1,
        "adaptive_l2_starts": escalated_to_l2,
        "avg_store_op_ms": round(statistics.mean(store_ms), 3),
        "avg_context_tokens": round(statistics.mean(ctx_tokens), 1) if ctx_tokens else 0.0,
    }


def _run_curriculum_ablation(policy: str, seed: int = 99, n_learners: int = 20, sessions: int = 30) -> dict:
    rng = random.Random(seed)
    concept_to_item = {normalize_concept(tag): (prob, tag, lang) for prob, tag, lang in CONCEPT_BANK}
    archetype_names = list(ARCHETYPES.keys())
    init_weakest: list[float] = []
    final_weakest: list[float] = []
    below_half_final = 0

    with tempfile.TemporaryDirectory() as tmpdir:
        store = LearnerStore(db_path=Path(tmpdir) / f"curr_{policy}.db")
        for idx in range(n_learners):
            lid = f"c_{policy}_{idx:02d}"
            arch = ARCHETYPES[archetype_names[idx % len(archetype_names)]]
            skill = {k: min(max(v + rng.uniform(-0.03, 0.03), 0.08), 0.75) for k, v in arch.items()}
            init_weakest.append(min(skill.values()))
            ts = 1_700_000_000.0

            for step in range(sessions):
                ts += rng.uniform(0.5, 2.5) * 86400.0
                if step < len(CONCEPT_BANK):
                    prob, tag, lang = CONCEPT_BANK[step]
                elif policy == "spaced_review":
                    prof = store.get_profile(lid, now=ts)
                    top_c = prof.spaced_review_queue[0]["concept"]
                    prob, tag, lang = concept_to_item[top_c]
                else:
                    prob, tag, lang = CONCEPT_BANK[rng.randrange(len(CONCEPT_BANK))]

                concept = normalize_concept(tag)
                s = skill[concept]
                if rng.random() < s:
                    store.record_attempt(lid, problem=prob, language=lang, verdict="passed", verified_bug=False, fault_tags=[tag], hint_level_used=1, timestamp=ts)
                    skill[concept] = min(0.95, s + 0.06)
                else:
                    store.record_attempt(lid, problem=prob, language=lang, verdict="wrong_answer", verified_bug=True, fault_tags=[tag], hint_level_used=1, timestamp=ts)
                    store.record_attempt(lid, problem=prob, language=lang, verdict="passed", verified_bug=False, fault_tags=[tag], hint_level_used=2, timestamp=ts + 60.0)
                    skill[concept] = min(0.95, s + 0.055)

            final_weakest.append(min(skill.values()))
            below_half_final += sum(1 for v in skill.values() if v < 0.50)

    return {
        "policy": policy,
        "initial_weakest_skill": round(statistics.mean(init_weakest), 4),
        "final_weakest_skill": round(statistics.mean(final_weakest), 4),
        "weakest_skill_gain": round(statistics.mean(final_weakest) - statistics.mean(init_weakest), 4),
        "concepts_below_0_50_remaining": below_half_final,
    }


def main() -> None:
    h_static = _run_hinting_ablation("static_l1")
    h_adapt = _run_hinting_ablation("adaptive_bkt")
    c_rand = _run_curriculum_ablation("random_practice")
    c_spaced = _run_curriculum_ablation("spaced_review")

    buggy_turns_drop = round((h_static["avg_turns_buggy"] - h_adapt["avg_turns_buggy"]) / h_static["avg_turns_buggy"] * 100.0, 2)
    wasted_drop = round((h_static["wasted_l1_turns"] - h_adapt["wasted_l1_turns"]) / max(h_static["wasted_l1_turns"], 1) * 100.0, 2)
    weak_delta = round(c_spaced["weakest_skill_gain"] - c_rand["weakest_skill_gain"], 4)

    payload = {
        "ablation_a_paired_hinting": {"static_l1": h_static, "adaptive_bkt": h_adapt, "buggy_turns_saved_pct": buggy_turns_drop, "wasted_l1_drop_pct": wasted_drop},
        "ablation_b_curriculum": {"random_practice": c_rand, "spaced_review": c_spaced, "weakest_skill_gain_delta": weak_delta},
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("=== Ablation A: Paired Stream Hinting (n=600 sessions, 0 LLM calls) ===")
    print(f"{'Policy':<14} | {'BuggyTurns':>10} | {'AllTurns':>8} | {'WastedL1':>8} | {'L2Starts':>8} | {'StoreMs':>8}")
    print("-" * 70)
    for r in (h_static, h_adapt):
        print(f"{r['policy']:<14} | {r['avg_turns_buggy']:>10.3f} | {r['avg_turns_all']:>8.3f} | {r['wasted_l1_turns']:>8d} | {r['adaptive_l2_starts']:>8d} | {r['avg_store_op_ms']:>6.3f}ms")
    print(f"Deltas: buggy_turns_saved={buggy_turns_drop:+.2f}% | wasted_l1_drop={wasted_drop:+.2f}% | ctx_tokens={h_adapt['avg_context_tokens']}")

    print("\n=== Ablation B: Spaced-Review Curriculum vs. Random (n=600 sessions) ===")
    print(f"{'Policy':<16} | {'InitWeak':>8} | {'FinalWeak':>9} | {'WeakGain':>8} | {'Concepts<0.50':>13}")
    print("-" * 66)
    for r in (c_rand, c_spaced):
        print(f"{r['policy']:<16} | {r['initial_weakest_skill']:>8.3f} | {r['final_weakest_skill']:>9.3f} | +{r['weakest_skill_gain']:>7.3f} | {r['concepts_below_0_50_remaining']:>13d}")
    print(f"Delta: weakest_skill_gain={weak_delta:+.4f} | saved={OUT_PATH}")


if __name__ == "__main__":
    main()