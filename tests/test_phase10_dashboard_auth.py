from __future__ import annotations

from fastapi.testclient import TestClient

from services.api.app import create_app
from services.learner import LearnerStore


def test_auth_register_login_and_me_flow(tmp_path):
    learner_db = LearnerStore(db_path=tmp_path / "auth_test.db")
    app = create_app(learner_store=learner_db)
    client = TestClient(app)

    reg = client.post(
        "/api/auth/register",
        json={"username": "ankit_dev", "passcode": "secret123", "display_name": "Ankit"},
    )
    assert reg.status_code == 200
    body = reg.json()
    assert body["learner_id"] == "usr_ankit_dev"
    assert body["token"]

    dup = client.post(
        "/api/auth/register",
        json={"username": "ankit_dev", "passcode": "otherpass"},
    )
    assert dup.status_code == 400

    bad = client.post(
        "/api/auth/login",
        json={"username": "ankit_dev", "passcode": "wrongpass"},
    )
    assert bad.status_code == 401

    ok = client.post(
        "/api/auth/login",
        json={"username": "ankit_dev", "passcode": "secret123"},
    )
    assert ok.status_code == 200
    token = ok.json()["token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["learner_id"] == "usr_ankit_dev"
    assert me.json()["display_name"] == "Ankit"


def test_user_dashboard_and_system_metrics_endpoints(tmp_path):
    learner_db = LearnerStore(db_path=tmp_path / "dash_test.db")
    t0 = 1_700_000_000.0
    learner_db.record_attempt(
        "usr_coder",
        problem="bsearch_first_ge",
        language="cpp",
        verdict="wrong_answer",
        verified_bug=True,
        fault_tags=["off_by_one"],
        hint_level_used=1,
        timestamp=t0,
    )
    learner_db.record_attempt(
        "usr_coder",
        problem="ship_capacity",
        language="cpp",
        verdict="wrong_answer",
        verified_bug=True,
        fault_tags=["off_by_one"],
        hint_level_used=2,
        timestamp=t0 + 120,
    )
    learner_db.record_attempt(
        "usr_coder",
        problem="strip_py_suffix",
        language="python",
        verdict="passed",
        verified_bug=False,
        fault_tags=["rstrip_set_trap"],
        hint_level_used=1,
        timestamp=t0 + 240,
    )

    app = create_app(learner_store=learner_db)
    client = TestClient(app)

    r_dash = client.get("/api/learner/usr_coder/dashboard")
    assert r_dash.status_code == 200
    d = r_dash.json()
    assert d["overview"]["total_attempts"] == 3
    assert d["overview"]["pass_count"] == 1
    assert d["tier"]["xp"] > 0
    assert d["independence"]["l1_independent_passes"] == 1
    assert len(d["stuck_diagnostics"]["recurring_traps"]) == 1
    assert d["stuck_diagnostics"]["top_fault_tags"][0]["tag"] == "off_by_one"
    assert len(d["recommendations"]) >= 1
    assert len(d["trajectory"]) == 3

    r_sys = client.get("/api/metrics/overview")
    assert r_sys.status_code == 200
    s = r_sys.json()
    assert len(s["headline_gains"]) == 4
    assert s["live_usage"]["total_attempts"] == 3
    assert "summary" in s["distillation_qwen3b"]