from __future__ import annotations

from fastapi.testclient import TestClient

from services.api.app import create_app
from services.council.schemas import CouncilResult
from services.learner import LearnerStore


def test_api_learner_profile_records_attempts_and_adapts_hint_level(tmp_path):
    learner_db = LearnerStore(db_path=tmp_path / "api_learner.db")
    captured: list[tuple[int, str]] = []

    async def fake_verify(*_args, **_kwargs):
        return {
            "verdict": "wrong_answer",
            "verified_bug": True,
            "fault_tags": ["off_by_one"],
            "counterexample": {"stdin": "2\n1 2\n2", "oracle_expected": "1", "student_actual": "0"},
        }

    async def fake_council(ci, **_kwargs):
        captured.append((ci.requested_hint_level, ci.learner_context))
        return CouncilResult(
            case_id=ci.case_id,
            verdict="wrong_answer",
            verified_bug=True,
            hint_level=ci.requested_hint_level,
            student_message="Trace your loop bounds when l=0 and r=1 — does the search range shrink?",
            guard_enabled=True,
            guard_decision="ALLOW",
            attempts_used=1,
            used_safe_fallback=False,
            total_latency_ms=12.0,
        )

    app = create_app(verify_fn=fake_verify, council_fn=fake_council, learner_store=learner_db)
    client = TestClient(app)

    r0 = client.get("/api/learner/student_x/profile")
    assert r0.status_code == 200
    assert r0.json()["total_attempts"] == 0

    payload = {
        "learner_id": "student_x",
        "adaptive_hinting": True,
        "language": "cpp",
        "problem": "bsearch_first_ge",
        "statement": "Find first index >= target.",
        "student_code": "int main(){return 0;}",
        "student_message": "Why is it failing?",
        "requested_hint_level": 1,
    }
    for _ in range(2):
        resp = client.post("/api/session/stream", json=payload)
        assert resp.status_code == 200
        assert "event: error" not in resp.text

    assert len(captured) == 2
    assert captured[0][0] == 1
    assert captured[1][0] == 2
    assert "boundary_off_by_one" in captured[1][1]

    r1 = client.get("/api/learner/student_x/profile")
    data = r1.json()
    assert data["total_attempts"] == 2
    assert len(data["recurring_traps"]) == 1
    assert data["recurring_traps"][0]["concept"] == "boundary_off_by_one"