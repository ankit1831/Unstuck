from __future__ import annotations

from fastapi.testclient import TestClient

from scripts.eval_phase10_release_gate import run_release_gate
from services.api.app import create_app
from services.learner import LearnerStore


def test_release_gate_passes_all_checks():
    report = run_release_gate()
    failed = [c for c in report["checks"] if not c["passed"]]
    assert report["gate_passed"] is True, f"Release gate failed: {failed}"
    assert report["passed_count"] == report["total_checks"]


def test_dashboard_page_and_static_assets_serve_cleanly(tmp_path):
    app = create_app(learner_store=LearnerStore(db_path=tmp_path / "ui_test.db"))
    client = TestClient(app)

    r_html = client.get("/dashboard")
    assert r_html.status_code == 200
    assert "My Learning" in r_html.text
    assert "System &amp; Evals" in r_html.text

    r_js = client.get("/static/dashboard.js")
    assert r_js.status_code == 200
    assert "/api/learner/" in r_js.text

    r_css = client.get("/static/dashboard.css")
    assert r_css.status_code == 200