from __future__ import annotations

from collections import Counter
from typing import Any

from services.learner.store import LearnerStore

LEVEL_TIERS: tuple[tuple[int, str, str], ...] = (
    (0, "Novice", "Building core debugging fundamentals"),
    (100, "Apprentice", "Recognizing recurring bug patterns"),
    (300, "Problem Solver", "Solving edge cases with light conceptual nudges"),
    (700, "Strategist", "Strong invariant checking and low hint reliance"),
    (1500, "Grandmaster", "Independent, edge-case-proof competitive coder"),
)

CONCEPT_COACHING: dict[str, dict[str, str]] = {
    "boundary_off_by_one": {
        "title": "Boundary & Off-by-One Invariants",
        "tip": "Hand-trace 1-element and 2-element arrays before submitting; check `<` vs `<=` and loop shrink invariants.",
        "preset_hint": "bsearch",
    },
    "integer_overflow": {
        "title": "64-Bit Integer Overflow Safety",
        "tip": "Promote accumulators and intermediate products (`1LL * a * b`, `0LL`) before arithmetic happens.",
        "preset_hint": "overflow",
    },
    "string_manipulation": {
        "title": "String Suffix & Character-Set Traps",
        "tip": "Watch methods like `rstrip()` that treat arguments as character sets rather than exact substrings.",
        "preset_hint": "rstrip_trap",
    },
    "python_state_aliasing": {
        "title": "Python Mutability & Reference Aliasing",
        "tip": "Avoid mutable default arguments and `[[0]*n]*m` shallow row replication.",
        "preset_hint": "shallow",
    },
    "time_complexity": {
        "title": "Asymptotic Complexity & TLE Guarding",
        "tip": "Estimate worst-case ops against `10^8` operations/sec; replace nested scans with two pointers, heaps, or hashing.",
        "preset_hint": "tle",
    },
    "modular_arithmetic": {
        "title": "Signed Modulo & Sign Handling",
        "tip": "Normalize C++ negative remainders with `((a % m) + m) % m`.",
        "preset_hint": "mod",
    },
    "iteration_invariants": {
        "title": "Safe Iteration & Container Mutation",
        "tip": "Never delete or resize a collection while iterating over it in place.",
        "preset_hint": "iter",
    },
}


def _compute_tier(xp: int) -> dict[str, Any]:
    current_idx = 0
    for idx, (min_xp, _name, _desc) in enumerate(LEVEL_TIERS):
        if xp >= min_xp:
            current_idx = idx
    min_xp, name, desc = LEVEL_TIERS[current_idx]
    if current_idx + 1 < len(LEVEL_TIERS):
        next_min, next_name, _ = LEVEL_TIERS[current_idx + 1]
        pct = round(min(100.0, max(0.0, (xp - min_xp) / max(next_min - min_xp, 1) * 100.0)), 1)
    else:
        next_min, next_name, pct = min_xp, "Max Tier", 100.0
    return {
        "tier_index": current_idx + 1,
        "tier_name": name,
        "tier_description": desc,
        "xp": xp,
        "next_tier_name": next_name,
        "next_tier_xp": next_min,
        "tier_progress_pct": pct,
    }


def _match_preset_id(concept: str, presets: dict[str, Any] | None) -> str | None:
    if not presets:
        return None
    hint = (CONCEPT_COACHING.get(concept) or {}).get("preset_hint", "")
    if hint and hint in presets:
        return hint
    for pid, pdata in presets.items():
        blob = f"{pid} {pdata.get('problem', '')} {pdata.get('title', '')}".lower()
        if hint and hint in blob:
            return pid
    return next(iter(presets.keys()), None)


def build_user_dashboard(
    store: LearnerStore,
    learner_id: str,
    *,
    presets: dict[str, Any] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    profile = store.get_profile(learner_id, now=now, recent_limit=25)
    attempts = store.get_attempts_history(learner_id, limit=200)

    total = len(attempts)
    passed_rows = [a for a in attempts if (not a["verified_bug"]) and a["verdict"] == "passed"]
    pass_count = len(passed_rows)
    fail_count = total - pass_count
    l1_passes = sum(1 for a in passed_rows if a["hint_level_used"] == 1)

    xp = pass_count * 25 + total * 5 + l1_passes * 15
    tier = _compute_tier(xp)

    # Pass streaks
    cur_streak = 0
    best_streak = 0
    for a in attempts:
        if (not a["verified_bug"]) and a["verdict"] == "passed":
            cur_streak += 1
            best_streak = max(best_streak, cur_streak)
        else:
            cur_streak = 0

    # Independence & Hint Dependency Meter
    level_counts = {1: 0, 2: 0, 3: 0, 4: 0}
    for a in attempts:
        lvl = min(max(int(a["hint_level_used"]), 1), 4)
        level_counts[lvl] += 1

    indep_weights = {1: 100.0, 2: 72.0, 3: 42.0, 4: 18.0}
    if total:
        independence_score = round(
            sum(level_counts[lvl] * indep_weights[lvl] for lvl in (1, 2, 3, 4)) / total,
            1,
        )
        avg_hint_level = round(
            sum(level_counts[lvl] * lvl for lvl in (1, 2, 3, 4)) / total,
            2,
        )
    else:
        independence_score = 0.0
        avg_hint_level = 0.0

    # Trajectory (cumulative + rolling-5 pass rate)
    trajectory: list[dict[str, Any]] = []
    cum_pass = 0
    window: list[int] = []
    for idx, a in enumerate(attempts, start=1):
        ok = 1 if ((not a["verified_bug"]) and a["verdict"] == "passed") else 0
        cum_pass += ok
        window.append(ok)
        if len(window) > 5:
            window.pop(0)
        trajectory.append(
            {
                "step": idx,
                "problem": a["problem"],
                "language": a["language"],
                "passed": bool(ok),
                "hint_level": a["hint_level_used"],
                "cumulative_pass_pct": round(cum_pass / idx * 100.0, 1),
                "rolling5_pass_pct": round(sum(window) / len(window) * 100.0, 1),
            }
        )

    if total < 4:
        trend = "new"
    else:
        half = total // 2
        early_rate = sum(1 for t in trajectory[:half] if t["passed"]) / max(half, 1)
        recent_rate = sum(1 for t in trajectory[half:] if t["passed"]) / max(total - half, 1)
        if recent_rate >= early_rate + 0.08:
            trend = "improving"
        elif recent_rate <= early_rate - 0.08:
            trend = "needs_focus"
        else:
            trend = "steady"

    # Where You Get Stuck diagnostics
    verdict_counter: Counter[str] = Counter()
    fault_counter: Counter[str] = Counter()
    lang_agg: dict[str, dict[str, Any]] = {}

    for a in attempts:
        verdict_counter[a["verdict"]] += 1
        if a["verified_bug"]:
            for tag in a["fault_tags"]:
                fault_counter[str(tag)] += 1
        lang = a["language"] or "unknown"
        bucket = lang_agg.setdefault(lang, {"language": lang, "attempts": 0, "passed": 0, "hint_sum": 0})
        bucket["attempts"] += 1
        bucket["hint_sum"] += int(a["hint_level_used"])
        if (not a["verified_bug"]) and a["verdict"] == "passed":
            bucket["passed"] += 1

    language_stats = [
        {
            "language": b["language"],
            "attempts": b["attempts"],
            "passed": b["passed"],
            "pass_rate": round(b["passed"] / max(b["attempts"], 1), 4),
            "avg_hint_level": round(b["hint_sum"] / max(b["attempts"], 1), 2),
        }
        for b in sorted(lang_agg.values(), key=lambda x: -x["attempts"])
    ]

    # Enriched Concept Mastery + Status
    concept_cards: list[dict[str, Any]] = []
    for c in sorted(profile.concepts.values(), key=lambda x: x["decayed_mastery"]):
        dm = float(c["decayed_mastery"])
        status = "mastered" if dm >= 0.75 else ("developing" if dm >= 0.45 else "needs_work")
        coaching = CONCEPT_COACHING.get(c["concept"], {})
        concept_cards.append(
            {
                **c,
                "title": coaching.get("title") or c["concept"].replace("_", " ").title(),
                "decay_delta": round(float(c["raw_mastery"]) - dm, 4),
                "status": status,
            }
        )

    # Actionable "What to Improve Next" Queue
    recommendations: list[dict[str, Any]] = []
    for item in profile.spaced_review_queue[:5]:
        cname = item["concept"]
        coaching = CONCEPT_COACHING.get(cname, {})
        reason_bits = []
        if item["consecutive_fails"] >= 2:
            reason_bits.append(f"{item['consecutive_fails']} consecutive fails")
        if item["decayed_mastery"] < 0.45:
            reason_bits.append(f"low mastery ({int(item['decayed_mastery'] * 100)}%)")
        if item["days_since_seen"] >= 7:
            reason_bits.append(f"{int(item['days_since_seen'])}d forgetting decay")
        recommendations.append(
            {
                "concept": cname,
                "title": coaching.get("title") or cname.replace("_", " ").title(),
                "tip": coaching.get("tip")
                or "Review edge cases and hand-trace a minimal counterexample before editing code.",
                "decayed_mastery": item["decayed_mastery"],
                "review_priority": item["review_priority"],
                "why_now": ", ".join(reason_bits) or "scheduled spaced review",
                "recommended_preset_id": _match_preset_id(cname, presets),
            }
        )

    readiness_score = round(
        (profile.overall_mastery * 55.0)
        + (profile.pass_rate * 25.0)
        + ((independence_score / 100.0) * 20.0),
        1,
    ) if total else 0.0

    return {
        "learner_id": profile.learner_id,
        "display_name": profile.display_name or profile.learner_id,
        "tier": tier,
        "overview": {
            "total_attempts": total,
            "pass_count": pass_count,
            "fail_count": fail_count,
            "pass_rate": profile.pass_rate,
            "overall_mastery": profile.overall_mastery,
            "readiness_score": readiness_score,
            "current_pass_streak": cur_streak,
            "best_pass_streak": best_streak,
            "trend": trend,
        },
        "independence": {
            "independence_score": independence_score,
            "avg_hint_level": avg_hint_level,
            "l1_independent_passes": l1_passes,
            "hint_level_counts": {f"L{k}": v for k, v in level_counts.items()},
        },
        "stuck_diagnostics": {
            "recurring_traps": profile.recurring_traps,
            "top_fault_tags": [
                {"tag": tag, "count": cnt} for tag, cnt in fault_counter.most_common(8)
            ],
            "verdict_breakdown": dict(verdict_counter),
            "language_stats": language_stats,
        },
        "concepts": concept_cards,
        "recommendations": recommendations,
        "trajectory": trajectory[-30:],
        "recent_attempts": profile.recent_attempts[:15],
    }