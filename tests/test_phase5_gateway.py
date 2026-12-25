from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import httpx
import pytest

from services.api import app as api_app
from services.api.app import create_app, default_infer_problem
from services.gateway import (
    ROLE_ROUTING_TABLE,
    BudgetExceededError,
    GatewayCache,
    SessionCallBudget,
    create_routed_agent,
    extract_fallback_meta,
    get_gateway_status,
    make_cache_key,
    reset_default_cache,
    resolve_route,
)


def test_resolve_route_direct_hybrid_and_full_gateway():
    p_dir, fb_dir, lbl_dir = resolve_route("oracle", mode="direct", gateway_key_present=True)
    assert lbl_dir == "direct"
    assert p_dir == "groq:openai/gpt-oss-120b"
    assert not any(m.startswith("gateway/") for m in fb_dir)

    p_nokey, _, lbl_nokey = resolve_route("oracle", mode="gateway", gateway_key_present=False)
    assert lbl_nokey == "direct"
    assert p_nokey == "groq:openai/gpt-oss-120b"

    p_hyb, fb_hyb, lbl_hyb = resolve_route(
        "oracle",
        mode="gateway",
        gateway_key_present=True,
        gateway_providers=frozenset({"groq"}),
    )
    assert lbl_hyb == "gateway_hybrid"
    assert p_hyb == "gateway/groq:openai/gpt-oss-120b"
    assert fb_hyb[0] == "google:gemini-3.5-flash-lite"

    p_full, fb_full, lbl_full = resolve_route(
        "oracle",
        mode="gateway",
        gateway_key_present=True,
        gateway_providers=frozenset({"groq", "google"}),
    )
    assert lbl_full == "gateway"
    assert p_full.startswith("gateway/")
    assert all(m.startswith("gateway/") for m in fb_full)


def test_role_routing_table_covers_expected_roles_and_avoids_helium_hot_paths():
    expected_roles = {
        "infer_problem",
        "oracle",
        "oracle_secondary",
        "fuzzer",
        "fuzzer_secondary",
        "ocr",
        "diagnostician_deep",
        "strategist_deep",
        "tutor_deep",
        "diagnostician_fast",
        "strategist_fast",
        "tutor_fast",
        "judge",
    }
    assert expected_roles.issubset(ROLE_ROUTING_TABLE.keys())
    for hot_role in ("oracle", "oracle_secondary", "fuzzer", "fuzzer_secondary", "infer_problem", "ocr"):
        assert "gemini-helium" not in ROLE_ROUTING_TABLE[hot_role].primary


def test_gateway_cache_preserves_operators_ttl_and_blocks_tutor_chat(tmp_path):
    assert make_cache_key("oracle_spec", "n < 10") != make_cache_key("oracle_spec", "n <= 10")
    assert make_cache_key("oracle_spec", "  a\r\n   b ") == make_cache_key("oracle_spec", "a\nb")

    cache = GatewayCache(tmp_path / "gw.db")
    try:
        assert cache.get("oracle_spec", "n < 10") is None
        cache.set("oracle_spec", "n < 10", {"ans": 1}, model_used="test-model")
        assert cache.get("oracle_spec", "n < 10") == {"ans": 1}
        assert cache.get("oracle_spec", "n <= 10") is None

        cache.set("oracle_spec", "short", {"ans": 2}, ttl_seconds=0.05)
        time.sleep(0.08)
        assert cache.get("oracle_spec", "short") is None

        with pytest.raises(ValueError):
            cache.set("tutor_chat", "turn1", {"msg": "hint"})

        stats = cache.stats()
        assert stats["hits"] == 1
        assert stats["misses"] == 3
        assert stats["entries"] == 1
    finally:
        cache.close()


def test_session_call_budget_and_fallback_meta():
    b = SessionCallBudget(max_calls=3, max_tokens=100)
    b.consume(calls=2, tokens=40)
    assert b.remaining_calls == 1
    with pytest.raises(BudgetExceededError):
        b.consume(calls=2)
    with pytest.raises(BudgetExceededError):
        b.consume(calls=1, tokens=70)
    b.record(calls=1, tokens=10)
    assert b.snapshot()["calls_used"] == 3

    resp = SimpleNamespace(
        model_name="gemini-3.5-flash-lite",
        failed_attempts=[SimpleNamespace(model_name="openai/gpt-oss-120b")],
    )
    usage = SimpleNamespace(input_tokens=120, output_tokens=30)
    meta = extract_fallback_meta(resp, usage)
    assert meta["fallback_count"] == 1
    assert meta["failed_models"] == ["openai/gpt-oss-120b"]
    assert meta["input_tokens"] == 120


def test_create_routed_agent_direct_and_gateway_prefix(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "dummy-groq")
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy-google")
    monkeypatch.setenv("PYDANTIC_AI_GATEWAY_API_KEY", "dummy-gateway")
    monkeypatch.setenv("GROQ_API_KEY", "dummy-groq")
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy-google")
    monkeypatch.setenv("PYDANTIC_AI_GATEWAY_API_KEY", "dummy-gateway")
    monkeypatch.setenv("PYDANTIC_AI_GATEWAY_BASE_URL", "https://gateway.example.test/proxy")

    a_dir = create_routed_agent(
        "oracle",
        output_type=str,
        instructions="test",
        retries=1,
        mode="direct",
    )
    assert "gpt-oss-120b" in str(a_dir.model)
    assert "gateway" not in str(a_dir.model).lower()

    a_gw = create_routed_agent(
        "oracle",
        output_type=str,
        instructions="test",
        retries=1,
        mode="gateway",
        gateway_providers=frozenset({"groq"}),
    )
    base_url = str(getattr(a_gw.model, "base_url", "") or "")
    provider_obj = getattr(a_gw.model, "_provider", None)
    provider_url = str(getattr(provider_obj, "base_url", "") or "")
    client_url = str(getattr(getattr(provider_obj, "client", None), "base_url", "") or "")
    assert "gpt-oss-120b" in str(a_gw.model)
    assert "gateway.example.test" in f"{a_gw.model} {base_url} {provider_url} {client_url}".lower()


def test_infer_problem_exact_cache_and_health_status(monkeypatch, tmp_path):
    monkeypatch.setenv("UNSTUCK_GATEWAY_CACHE_DB", str(tmp_path / "infer.db"))
    monkeypatch.setenv("PYDANTIC_AI_GATEWAY_API_KEY", "secret-should-not-leak")
    monkeypatch.setenv("UNSTUCK_GATEWAY_MODE", "direct")
    reset_default_cache()

    calls = 0

    class FakeAgent:
        async def run(self, _prompt: str):
            nonlocal calls
            calls += 1
            return SimpleNamespace(
                output=api_app.InferredProblem(
                    confident=True,
                    problem_id="lc_two_sum",
                    title="Two Sum",
                    statement="Return indices adding to target.",
                ),
                response=SimpleNamespace(model_name="openai/gpt-oss-120b"),
            )

    monkeypatch.setattr(api_app, "_make_infer_agent", lambda: FakeAgent())

    try:
        r1 = asyncio.run(default_infer_problem("python", "class Solution:\n  def twoSum(self, nums, t): pass", "twoSum"))
        r2 = asyncio.run(default_infer_problem("python", "class Solution:\n  def twoSum(self, a, b): return []", "twoSum"))
        assert r1 == r2
        assert calls == 1

        gw = get_gateway_status()
        assert gw["gateway_key_present"] is True
        assert "secret-should-not-leak" not in str(gw)

        app = create_app()

        async def _health():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
                return (await c.get("/health")).json()

        data = asyncio.run(_health())
        assert "gateway" in data
        assert "secret-should-not-leak" not in str(data)
    finally:
        reset_default_cache()