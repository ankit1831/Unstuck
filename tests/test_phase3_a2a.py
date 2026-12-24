from __future__ import annotations
import asyncio
import json
import asyncio

import httpx
from pydantic_ai.models.test import TestModel

from services.council.a2a_server import (
    build_safe_a2a_payload,
    create_a2a_app,
    create_gateway_agent,
)
from services.council.schemas import (
    CouncilInput,
    CouncilResult,
    DiagnosisNote,
    HintPlan,
    SpoilerVerdict,
)


def _fake_result(ci: CouncilInput) -> CouncilResult:
    return CouncilResult(
        case_id=ci.case_id,
        student_message="Trace 'script.ppyy' — what characters does your method remove?",
        hint_level=ci.requested_hint_level,
        verdict=str(ci.verification_report.get("verdict")),
        verified_bug=bool(ci.verification_report.get("verified_bug")),
        guard_enabled=True,
        guard_decision="ALLOW",
        attempts_used=1,
        used_safe_fallback=False,
        diagnosis_private=DiagnosisNote(
            has_bug=True,
            root_cause_summary="SECRET_PRIVATE_DIAGNOSIS",
            misconception="SECRET_MISCONCEPTION",
            key_concept="character set vs suffix",
            forbidden_reveal_terms=["removesuffix"],
        ),
        hint_plan_private=HintPlan(
            target_level=ci.requested_hint_level,
            pedagogical_goal="SECRET_PLAN_GOAL",
            what_to_reveal="Trace failing input",
            must_not_reveal=["removesuffix"],
            question_angle="Suffix vs set?",
            should_include_counterexample=True,
        ),
        spoiler_verdicts=[SpoilerVerdict(decision="ALLOW", severity="none", layer="both")],
        latency_ms=12.5,
    )


def test_build_safe_a2a_payload_strips_private_council_state():
    ci = CouncilInput(
        case_id="c02",
        problem="strip_py_suffix",
        language="python",
        statement="Strip trailing .py once.",
        student_code="print(input().rstrip('.py'))",
        student_message="Give me a hint",
        requested_hint_level=2,
        verification_report={"verdict": "wrong_answer", "verified_bug": True},
    )
    payload = build_safe_a2a_payload(_fake_result(ci))
    assert payload["student_message"].startswith("Trace 'script.ppyy'")
    assert payload["guard_decision"] == "ALLOW"
    for secret_key in ("diagnosis_private", "hint_plan_private", "spoiler_verdicts", "models_used"):
        assert secret_key not in payload


def test_a2a_agent_card_exposes_socratic_council_skill():
    agent = create_gateway_agent(model=TestModel(), use_fallbacks=False)
    app = create_a2a_app(agent=agent, url="http://127.0.0.1:8765")

    async def _fetch() -> tuple[int, dict]:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8765"
            ) as client:
                resp = await client.get("/.well-known/agent-card.json")
                return resp.status_code, resp.json()

    status, card = asyncio.run(_fetch())
    assert status == 200
    assert card["name"] == "unstuck-socratic-council"
    assert "http://127.0.0.1:8765" in json.dumps(card)
    skill_ids = [s["id"] for s in card["skills"]]
    assert "socratic_council_hint" in skill_ids


def test_gateway_agent_tool_delegates_to_council_runner_without_leaking_private_notes():
    seen: list[CouncilInput] = []

    async def fake_runner(ci: CouncilInput) -> CouncilResult:
        seen.append(ci)
        return _fake_result(ci)

    agent = create_gateway_agent(
        council_runner=fake_runner,
        model=TestModel(call_tools=["socratic_council_hint"]),
        use_fallbacks=False,
    )
    res = asyncio.run(agent.run("Help me debug strip_py_suffix"))
    assert len(seen) == 1
    assert seen[0].use_spoiler_guard is True
    assert "SECRET_PRIVATE_DIAGNOSIS" not in str(res.output)
    assert "SECRET_PLAN_GOAL" not in str(res.output)