from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BKTParams:
    p_init: float = 0.40
    p_learn: float = 0.18
    p_slip: float = 0.10
    p_guess: float = 0.20
    half_life_days: float = 21.0


DEFAULT_BKT = BKTParams()

FAULT_TAG_TO_CONCEPT: dict[str, str] = {
    "int32_overflow": "integer_overflow",
    "integer_overflow": "integer_overflow",
    "float_precision_loss": "floating_point_precision",
    "negative_modulo": "modular_arithmetic",
    "sign_bug": "modular_arithmetic",
    "off_by_one": "boundary_off_by_one",
    "boundary_bug": "boundary_off_by_one",
    "rstrip_set_trap": "string_manipulation",
    "string_boundary_bug": "string_manipulation",
    "mutable_default_arg": "python_state_aliasing",
    "shallow_list_alias": "python_state_aliasing",
    "mutation_during_iteration": "iteration_invariants",
    "tle_risk": "time_complexity",
    "complexity_mismatch": "time_complexity",
    "timeout": "time_complexity",
    "recursion_error": "recursion_base_case",
    "runtime_error": "runtime_safety",
    "compile_error": "syntax_and_types",
    "wrong_answer": "algorithmic_logic",
}

HINT_CREDIT_WEIGHT: dict[int, float] = {
    1: 1.00,
    2: 0.45,
    3: 0.25,
    4: 0.10,
}


def normalize_concept(tag: str) -> str:
    key = (tag or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not key:
        return "algorithmic_logic"
    return FAULT_TAG_TO_CONCEPT.get(key, key)


def decay_mastery(
    p_mastery: float,
    elapsed_days: float,
    params: BKTParams = DEFAULT_BKT,
) -> float:
    if elapsed_days <= 0.0:
        return round(min(max(p_mastery, 0.01), 0.99), 4)
    lam = math.log(2.0) / max(params.half_life_days, 1.0)
    factor = math.exp(-lam * elapsed_days)
    decayed = params.p_init + (p_mastery - params.p_init) * factor
    return round(min(max(decayed, 0.01), 0.99), 4)


def bkt_update(
    p_prior: float,
    *,
    passed: bool,
    hint_level_used: int = 1,
    params: BKTParams = DEFAULT_BKT,
) -> float:
    p = min(max(p_prior, 0.01), 0.99)
    if passed:
        num = p * (1.0 - params.p_slip)
        den = num + (1.0 - p) * params.p_guess
        p_post = num / max(den, 1e-9)
        weight = HINT_CREDIT_WEIGHT.get(int(hint_level_used), 0.5)
        p_weighted = p + (p_post - p) * weight
        p_next = p_weighted + (1.0 - p_weighted) * (params.p_learn * weight)
    else:
        num = p * params.p_slip
        den = num + (1.0 - p) * (1.0 - params.p_guess)
        p_post = num / max(den, 1e-9)
        p_next = p_post + (1.0 - p_post) * (params.p_learn * 0.25)
    return round(min(max(p_next, 0.02), 0.98), 4)


def recommend_hint_level(
    mastery_by_concept: dict[str, dict[str, Any]],
    active_fault_tags: list[str] | None = None,
    requested_level: int | None = None,
) -> tuple[int, str]:
    concepts = [normalize_concept(t) for t in (active_fault_tags or [])]
    if requested_level is not None and requested_level >= 2:
        return min(max(int(requested_level), 1), 4), "explicit_user_escalation"

    recurring = [
        c for c in concepts
        if (mastery_by_concept.get(c) or {}).get("consecutive_fails", 0) >= 2
    ]
    weak = [
        c for c in concepts
        if (mastery_by_concept.get(c) or {}).get("decayed_mastery", DEFAULT_BKT.p_init) < 0.35
    ]

    if recurring:
        return 2, f"recurring_trap:{recurring[0]}"
    if weak:
        return 2, f"low_mastery:{weak[0]}"
    return 1, "standard_conceptual_start"


def format_learner_context(
    profile: dict[str, Any],
    active_fault_tags: list[str] | None = None,
    recommended_level: int = 1,
    reason: str = "standard_conceptual_start",
) -> str:
    total = int(profile.get("total_attempts", 0))
    if total == 0:
        return "New learner profile (0 prior verified attempts). Start with standard Level 1 conceptual guidance."

    overall = float(profile.get("overall_mastery", DEFAULT_BKT.p_init))
    active_concepts = sorted({normalize_concept(t) for t in (active_fault_tags or [])})
    mastery_map = profile.get("concepts") or {}

    parts = [
        f"Learner history: {total} verified attempts, overall mastery {overall:.2f}.",
        f"Recommended starting hint level: L{recommended_level} ({reason}).",
    ]

    recurring = profile.get("recurring_traps") or []
    if recurring:
        top_traps = ", ".join(
            f"{r['concept']} ({r['consecutive_fails']} recent fails, mastery {r['decayed_mastery']:.2f})"
            for r in recurring[:3]
        )
        parts.append(f"Recurring traps: {top_traps}.")

    active_notes = []
    for c in active_concepts[:3]:
        row = mastery_map.get(c)
        if row:
            active_notes.append(f"{c}={row['decayed_mastery']:.2f} (fails={row['fail_count']})")
    if active_notes:
        parts.append("Active concept mastery: " + ", ".join(active_notes) + ".")

    weakest = profile.get("weakest_concepts") or []
    if weakest and not active_notes:
        w_str = ", ".join(f"{w['concept']}={w['decayed_mastery']:.2f}" for w in weakest[:3])
        parts.append(f"Weakest concepts: {w_str}.")

    return " ".join(parts)[:520]