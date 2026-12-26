from __future__ import annotations

from services.learner import (
    DEFAULT_BKT,
    LearnerStore,
    bkt_update,
    decay_mastery,
    normalize_concept,
    recommend_hint_level,
)


def test_bkt_update_direction_and_hint_weighting():
    p0 = 0.40
    p_fail = bkt_update(p0, passed=False, hint_level_used=1)
    p_pass_l1 = bkt_update(p0, passed=True, hint_level_used=1)
    p_pass_l4 = bkt_update(p0, passed=True, hint_level_used=4)

    assert p_fail < p0
    assert p_pass_l1 > p_pass_l4 > p0


def test_decay_mastery_pulls_toward_prior_over_time():
    high = decay_mastery(0.92, elapsed_days=21.0)
    assert DEFAULT_BKT.p_init < high < 0.92
    assert abs(high - (DEFAULT_BKT.p_init + (0.92 - DEFAULT_BKT.p_init) * 0.5)) < 1e-3

    low = decay_mastery(0.10, elapsed_days=42.0)
    assert 0.10 < low < DEFAULT_BKT.p_init


def test_store_tracks_recurring_traps_persists_and_adapts_hint_level(tmp_path):
    db = tmp_path / "learner.db"
    t0 = 1_700_000_000.0
    store = LearnerStore(db_path=db)

    store.record_attempt(
        "ankit_01",
        problem="bsearch_first_ge",
        language="cpp",
        verdict="wrong_answer",
        verified_bug=True,
        fault_tags=["off_by_one"],
        hint_level_used=1,
        timestamp=t0,
    )
    store.record_attempt(
        "ankit_01",
        problem="ship_capacity_bsearch",
        language="cpp",
        verdict="wrong_answer",
        verified_bug=True,
        fault_tags=["off_by_one"],
        hint_level_used=2,
        timestamp=t0 + 3600,
    )
    store.record_attempt(
        "ankit_01",
        problem="array_sum",
        language="cpp",
        verdict="passed",
        verified_bug=False,
        fault_tags=["int32_overflow"],
        hint_level_used=1,
        timestamp=t0 + 7200,
    )

    reopened = LearnerStore(db_path=db)
    prof = reopened.get_profile("ankit_01", now=t0 + 7200)
    assert prof.total_attempts == 3
    assert abs(prof.pass_rate - round(1 / 3, 4)) < 1e-4
    assert normalize_concept("off_by_one") == "boundary_off_by_one"
    assert len(prof.recurring_traps) == 1
    assert prof.recurring_traps[0]["concept"] == "boundary_off_by_one"
    assert prof.recurring_traps[0]["consecutive_fails"] == 2
    assert prof.spaced_review_queue[0]["concept"] == "boundary_off_by_one"

    ctx_trap = reopened.get_council_context(
        "ankit_01",
        active_fault_tags=["off_by_one"],
        requested_level=1,
        now=t0 + 7200,
    )
    assert ctx_trap["recommended_hint_level"] == 2
    assert "recurring_trap:boundary_off_by_one" in ctx_trap["recommendation_reason"]
    assert "```" not in ctx_trap["summary_text"]
    assert len(ctx_trap["summary_text"]) <= 520

    ctx_strong = reopened.get_council_context(
        "ankit_01",
        active_fault_tags=["int32_overflow"],
        requested_level=1,
        now=t0 + 7200,
    )
    assert ctx_strong["recommended_hint_level"] == 1


def test_store_isolates_learners_and_resets_streak_on_pass(tmp_path):
    db = tmp_path / "learner.db"
    t0 = 1_700_000_000.0
    store = LearnerStore(db_path=db)

    for i in range(2):
        store.record_attempt(
            "u1",
            problem=f"p{i}",
            language="python",
            verdict="wrong_answer",
            verified_bug=True,
            fault_tags=["rstrip_set_trap"],
            timestamp=t0 + i * 60,
        )
    store.record_attempt(
        "u1",
        problem="p2",
        language="python",
        verdict="passed",
        verified_bug=False,
        fault_tags=["rstrip_set_trap"],
        hint_level_used=1,
        timestamp=t0 + 300,
    )

    p1 = store.get_profile("u1", now=t0 + 300)
    p2 = store.get_profile("u2", now=t0 + 300)
    assert p1.concepts["string_manipulation"]["consecutive_fails"] == 0
    assert p1.recurring_traps == []
    assert p2.total_attempts == 0


def test_recommend_hint_level_respects_explicit_escalation():
    lvl, reason = recommend_hint_level({}, active_fault_tags=["off_by_one"], requested_level=3)
    assert lvl == 3
    assert reason == "explicit_user_escalation"