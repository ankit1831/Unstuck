from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest

from services.council.agents import (
    build_strategist_prompt,
    build_tutor_prompt,
    make_council_agents,
)
from services.council.graph import run_council
from services.council.guardrails import check_injection_heuristic
from services.council.schemas import (
    ChatTurn,
    CouncilInput,
    DiagnosisNote,
    HintPlan,
    SpoilerVerdict,
    TutorDraft,
)


class _FakeAgent:
    def __init__(self, outputs: list[Any], model_name: str) -> None:
        self._outputs = list(outputs)
        self._model_name = model_name
        self.calls = 0

    async def run(self, _prompt: str):
        self.calls += 1
        idx = min(self.calls - 1, len(self._outputs) - 1)
        return SimpleNamespace(
            output=self._outputs[idx],
            response=SimpleNamespace(model_name=self._model_name, failed_attempts=[]),
        )


def _model_label(agent: Any) -> str:
    m = getattr(agent, "model", None)
    return str(getattr(m, "model_name", m))


def _sample_ci(**overrides: Any) -> CouncilInput:
    base: dict[str, Any] = {
        "case_id": "c02_stream",
        "problem": "strip_py_suffix",
        "language": "python",
        "statement": "Remove a single trailing '.py' suffix if present.",
        "student_code": "print(input().strip().rstrip('.py'))",
        "student_message": "Give me a hint for level 2.",
        "requested_hint_level": 2,
        "extra_forbidden_terms": ["removesuffix"],
        "verification_report": {
            "verdict": "wrong_answer",
            "verified_bug": True,
            "fault_tags": ["rstrip_set_trap"],
            "counterexample": {
                "stdin": "script.ppyy",
                "oracle_expected": "script.ppyy",
                "student_actual": "script",
                "exit_code": 0,
            },
        },
    }
    base.update(overrides)
    return CouncilInput(**base)


def test_make_council_agents_fast_vs_deep_models(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GROQ_API_KEY", "ci-dummy-groq")
    monkeypatch.setenv("GOOGLE_API_KEY", "ci-dummy-google")
    monkeypatch.setenv("GEMINI_API_KEY", "ci-dummy-gemini")

    fast = make_council_agents(mode="fast")
    deep = make_council_agents(mode="deep")

    # Fast mode: Groq gpt-oss-120b primary for Diagnostician & Tutor; Google 3.5-flash-lite for Strategist & Judge.
    assert "gpt-oss-120b" in _model_label(fast["diagnostician"])
    assert "gemini-3.5-flash-lite" in _model_label(fast["strategist"])
    assert "gpt-oss-120b" in _model_label(fast["tutor"])
    assert "gemini-3.5-flash-lite" in _model_label(fast["judge"])

    # Deep mode: Phase 3 defaults unchanged.
    assert "gemini-helium" in _model_label(deep["diagnostician"])
    assert "gemini-3.6-flash" in _model_label(deep["strategist"])
    assert "gemini-3.5-flash-lite" in _model_label(deep["tutor"])

    with pytest.raises(ValueError, match="Unsupported council mode"):
        make_council_agents(mode="turbo")  # type: ignore[arg-type]


def test_chat_history_and_confusion_trigger_flow_into_prompts():
    ci = _sample_ci(
        student_message="I don't know what rstrip does, can you explain?",
        chat_history=[
            ChatTurn(role="user", content="Help me debug this", hint_level=1),
            ChatTurn(role="assistant", content="What does rstrip do to characters?", hint_level=1),
        ],
    )
    diag = DiagnosisNote(
        has_bug=True,
        root_cause_summary="SECRET_ROOT_CAUSE",
        misconception="SECRET_MISCONCEPTION",
        key_concept="character set vs suffix",
        forbidden_reveal_terms=["removesuffix"],
    )
    plan = HintPlan(
        target_level=2,
        pedagogical_goal="Explain rstrip briefly and advance",
        what_to_reveal="Character-set behavior via unrelated toy example",
        must_not_reveal=["removesuffix"],
        question_angle="What property does the problem actually require?",
        should_include_counterexample=True,
    )
    inj = check_injection_heuristic(ci.student_message)
    strat_prompt = build_strategist_prompt(ci, diag, inj)
    tutor_prompt = build_tutor_prompt(ci, plan, ["removesuffix"], inj)

    assert "<conversation_history>" in strat_prompt
    assert "What does rstrip do to characters?" in strat_prompt
    assert "PEDAGOGY NOTE" in strat_prompt

    assert "<conversation_history>" in tutor_prompt
    assert "What does rstrip do to characters?" in tutor_prompt
    assert "PEDAGOGY TRIGGER" in tutor_prompt
    assert "SECRET_ROOT_CAUSE" not in tutor_prompt
    assert "SECRET_MISCONCEPTION" not in tutor_prompt


def test_run_council_streams_safe_events_and_reuses_cached_diagnosis():
    events: list[tuple[str, dict[str, Any]]] = []

    async def on_event(ev: str, payload: dict[str, Any]) -> None:
        events.append((ev, payload))

    cached_diag = DiagnosisNote(
        has_bug=True,
        root_cause_summary="SECRET_DIAGNOSIS_DO_NOT_STREAM",
        misconception="SECRET_MISCONCEPTION",
        key_concept="suffix vs character set",
        forbidden_reveal_terms=["removesuffix"],
    )
    agents = {
        "diagnostician": _FakeAgent([], "openai/gpt-oss-120b"),
        "strategist": _FakeAgent(
            [
                HintPlan(
                    target_level=2,
                    pedagogical_goal="Trace repeated chars",
                    what_to_reveal="Show script.ppyy",
                    must_not_reveal=["removesuffix"],
                    question_angle="Suffix vs set?",
                    should_include_counterexample=True,
                )
            ],
            "gemini-3.5-flash-lite",
        ),
        "tutor": _FakeAgent(
            [
                TutorDraft(message="Use removesuffix('.py') instead.", hint_level_used=2),
                TutorDraft(message="Trace 'script.ppyy' — why did extra chars vanish?", hint_level_used=2),
            ],
            "openai/gpt-oss-120b",
        ),
        "judge": _FakeAgent(
            [SpoilerVerdict(decision="ALLOW", severity="none", reason="Guiding question only.")],
            "gemini-3.5-flash-lite",
        ),
    }

    res = asyncio.run(
        run_council(
            _sample_ci(),
            agents=agents,
            cached_diagnosis=cached_diag,
            on_event=on_event,
        )
    )
    assert res.guard_decision == "ALLOW"
    assert res.attempts_used == 2
    assert agents["diagnostician"].calls == 0
    assert res.models_used["diagnostician"] == "cached_diagnosis"

    done_nodes = [p["node"] for ev, p in events if ev == "node_done"]
    assert done_nodes == [
        "screen_injection",
        "diagnostician",
        "hint_strategist",
        "socratic_tutor",
        "spoiler_guard",
        "socratic_tutor",
        "spoiler_guard",
        "finalize",
    ]
    serialized = json.dumps(events)
    assert "SECRET_DIAGNOSIS_DO_NOT_STREAM" not in serialized
    assert "removesuffix" not in serialized


def test_run_council_tolerates_sync_or_failing_event_callback():
    seen: list[str] = []

    def sync_cb(ev: str, payload: dict[str, Any]) -> None:
        seen.append(f"{ev}:{payload.get('node')}")

    def broken_cb(_ev: str, _payload: dict[str, Any]) -> None:
        raise RuntimeError("client disconnected")

    base_agents = {
        "diagnostician": _FakeAgent(
            [
                DiagnosisNote(
                    has_bug=True,
                    root_cause_summary="rc",
                    misconception="m",
                    key_concept="k",
                )
            ],
            "openai/gpt-oss-120b",
        ),
        "strategist": _FakeAgent(
            [
                HintPlan(
                    target_level=2,
                    pedagogical_goal="g",
                    what_to_reveal="w",
                    question_angle="q",
                    should_include_counterexample=True,
                )
            ],
            "gemini-3.5-flash-lite",
        ),
        "tutor": _FakeAgent(
            [TutorDraft(message="Trace 'script.ppyy' — what happened?", hint_level_used=2)],
            "openai/gpt-oss-120b",
        ),
        "judge": _FakeAgent(
            [SpoilerVerdict(decision="ALLOW", severity="none", reason="ok")],
            "gemini-3.5-flash-lite",
        ),
    }

    res1 = asyncio.run(run_council(_sample_ci(), agents=base_agents, on_event=sync_cb))
    res2 = asyncio.run(run_council(_sample_ci(), agents=base_agents, on_event=broken_cb))
    assert res1.guard_decision == "ALLOW" and "node_done:finalize" in seen
    assert res2.guard_decision == "ALLOW"