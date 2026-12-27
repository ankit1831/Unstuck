from __future__ import annotations

import json
from pathlib import Path

from services.learner.store import LearnerStore, resolve_default_db_path

ROOT = Path(__file__).resolve().parents[1]


def test_db_path_resolution_honors_env_and_railway_volume(monkeypatch, tmp_path):
    monkeypatch.delenv("UNSTUCK_DB_PATH", raising=False)
    monkeypatch.setenv("RAILWAY_VOLUME_MOUNT_PATH", str(tmp_path / "vol"))
    assert resolve_default_db_path() == tmp_path / "vol" / "learner_state.db"

    custom = tmp_path / "custom" / "my.db"
    monkeypatch.setenv("UNSTUCK_DB_PATH", str(custom))
    assert resolve_default_db_path() == custom

    store = LearnerStore()
    assert store.db_path == custom
    assert custom.exists()


def test_deploy_config_files_are_valid():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "g++" in dockerfile
    assert "USER appuser" in dockerfile
    assert "services.api.app:app" in dockerfile

    railway = json.loads((ROOT / "railway.json").read_text(encoding="utf-8"))
    assert railway["build"]["builder"] == "DOCKERFILE"
    assert railway["deploy"]["healthcheckPath"] == "/health"

    vercel = json.loads((ROOT / "web" / "vercel.json").read_text(encoding="utf-8"))
    assert vercel["cleanUrls"] is True
    sources = [r["source"] for r in vercel["rewrites"]]
    assert "/api/:path*" in sources
    assert "/static/:path*" in sources