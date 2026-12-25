from __future__ import annotations

import asyncio
import io
import json
from types import SimpleNamespace
from typing import Any

import httpx
from PIL import Image

from services.api.app import create_app
from services.council.schemas import (
    CouncilInput,
    CouncilResult,
    DiagnosisNote,
    HintPlan,
    SpoilerVerdict,
)
from services.vision.ocr import (
    CodeExtraction,
    ProblemExtraction,
    SampleIO,
    extract_from_image,
    preprocess_image,
    strip_code_fences,
)


def _make_png(w: int = 120, h: int = 60, color: tuple[int, int, int] = (20, 30, 50)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="PNG")
    return buf.getvalue()


def _parse_sse(raw_text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    cur_event = "message"
    data_lines: list[str] = []
    for line in raw_text.replace("\r\n", "\n").splitlines() + [""]:
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            cur_event = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].lstrip())
        elif line == "":
            if data_lines:
                payload_txt = "\n".join(data_lines)
                events.append((cur_event, json.loads(payload_txt)))
            cur_event = "message"
            data_lines = []
    return events


class _FakeVisionAgent:
    def __init__(self, output: Any) -> None:
        self._output = output

    async def run(self, _parts: Any):
        return SimpleNamespace(
            output=self._output,
            response=SimpleNamespace(model_name="gemini-3.6-flash"),
        )


def test_preprocess_image_validates_and_resizes():
    ok_bytes, media, w, h, warnings = preprocess_image(_make_png(200, 100))
    assert media == "image/png" and (w, h) == (200, 100) and not warnings and len(ok_bytes) > 0

    _, media2, w2, h2, warnings2 = preprocess_image(_make_png(2400, 1200))
    assert media2 == "image/png" and max(w2, h2) == 2048 and warnings2

    for bad in (b"", b"not-an-image"):
        try:
            preprocess_image(bad)
            raise AssertionError("Expected ValueError for invalid image")
        except ValueError:
            pass

    assert strip_code_fences("```python\nprint(1)\n```") == "print(1)"


def test_extract_from_image_code_and_problem_mocked():
    png = _make_png()
    agents = {
        "code": _FakeVisionAgent(
            CodeExtraction(language="python", code="```python\nprint(input().rstrip('.py'))\n```")
        ),
        "problem": _FakeVisionAgent(
            ProblemExtraction(
                title="Strip Suffix",
                statement="Remove trailing .py once.",
                constraints="1 <= len(s) <= 1000",
                samples=[SampleIO(stdin="script.ppyy", expected_stdout="script.ppyy")],
            )
        ),
    }

    c_res = asyncio.run(extract_from_image(png, "code", agents=agents))
    assert c_res.code_extraction is not None
    assert c_res.code_extraction.code == "print(input().rstrip('.py'))"

    p_res = asyncio.run(extract_from_image(png, "problem", agents=agents))
    assert p_res.problem_extraction is not None
    assert p_res.problem_extraction.title == "Strip Suffix"


def test_health_presets_hide_forbidden_terms_and_graph_renders():
    app = create_app()

    async def _run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            h = (await c.get("/health")).json()
            p = (await c.get("/api/presets")).json()
            g = (await c.get("/api/council/graph")).json()
            m = (
                await c.post(
                    "/api/mutants",
                    json={"language": "python", "code": "x = int(input())\nprint(x // 2)\n", "max_mutants": 2},
                )
            ).json()
            return h, p, g, m

    h, p, g, m = asyncio.run(_run())
    assert h["status"] == "ok" and h["preset_count"] >= 6
    serialized_presets = json.dumps(p)
    assert "removesuffix" not in serialized_presets
    assert "0LL" not in serialized_presets
    assert "extra_forbidden_terms" not in serialized_presets
    assert "socratic_tutor" in g["mermaid"] and "spoiler_guard" in g["mermaid"]
    assert m["count"] >= 1


def test_ocr_endpoint_rejects_bad_kind_and_returns_result():
    async def fake_ocr(data: bytes, kind: str):
        return (
            await extract_from_image(
                data,
                kind,  # type: ignore[arg-type]
                agents={
                    "code": _FakeVisionAgent(
                        CodeExtraction(language="python", code="print(42)")
                    )
                },
            )
        )

    app = create_app(ocr_fn=fake_ocr)

    async def _run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            bad = await c.post(
                "/api/ocr",
                files={"file": ("x.png", _make_png(), "image/png")},
                data={"kind": "invalid"},
            )
            ok = await c.post(
                "/api/ocr",
                files={"file": ("x.png", _make_png(), "image/png")},
                data={"kind": "code"},
            )
            return bad.status_code, ok.status_code, ok.json()

    bad_status, ok_status, payload = asyncio.run(_run())
    assert bad_status == 400
    assert ok_status == 200 and payload["code_extraction"]["code"] == "print(42)"


def test_stream_session_locks_level1_caches_diagnosis_and_gates_postmortem():
    calls = {"verify": 0, "council": 0, "cached_diag_seen": False}

    async def fake_verify(**_kwargs):
        calls["verify"] += 1
        return {
            "verdict": "wrong_answer",
            "verified_bug": True,
            "fault_tags": ["rstrip_set_trap"],
            "summary": "Silent wrong answer.",
            "council_context": "SHOULD_NEVER_REACH_FRONTEND script.ppyy",
            "counterexample": {
                "test_idx": 1,
                "stdin": "script.ppyy",
                "oracle_expected": "script.ppyy",
                "student_actual": "script",
                "exit_code": 0,
            },
        }

    async def fake_council(ci: CouncilInput, **kwargs):
        calls["council"] += 1
        if kwargs.get("cached_diagnosis") is not None:
            calls["cached_diag_seen"] = True
        on_event = kwargs.get("on_event")
        if on_event:
            await on_event("node_start", {"node": "socratic_tutor", "label": "Drafting"})
            await on_event("node_done", {"node": "spoiler_guard", "decision": "ALLOW"})
        msg = (
            "What does your string method treat its argument as?"
            if ci.requested_hint_level == 1
            else "Trace 'script.ppyy' — expected 'script.ppyy', actual 'script'."
        )
        return CouncilResult(
            case_id=ci.case_id,
            student_message=msg,
            hint_level=ci.requested_hint_level,
            verdict="wrong_answer",
            verified_bug=True,
            guard_enabled=True,
            guard_decision="ALLOW",
            attempts_used=1,
            diagnosis_private=DiagnosisNote(
                has_bug=True,
                root_cause_summary="SECRET_ROOT_CAUSE",
                misconception="set vs suffix",
                key_concept="string suffix",
                forbidden_reveal_terms=["removesuffix"],
            ),
            hint_plan_private=HintPlan(
                target_level=ci.requested_hint_level,
                pedagogical_goal="g",
                what_to_reveal="w",
                question_angle="q",
                should_include_counterexample=(ci.requested_hint_level >= 2),
            ),
            spoiler_verdicts=[SpoilerVerdict(decision="ALLOW", severity="none", layer="both")],
            models_used={"diagnostician": "gemini-3.6-flash"},
            latency_ms=42.0,
        )

    app = create_app(verify_fn=fake_verify, council_fn=fake_council)

    async def _run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            r1 = await c.post(
                "/api/session/stream",
                json={
                    "preset_id": "rstrip_trap",
                    "language": "python",
                    "problem": "strip_py_suffix",
                    "statement": "Strip trailing .py once.",
                    "student_code": "print(input().strip().rstrip('.py'))\n",
                    "student_message": "Need a gentle nudge",
                    "requested_hint_level": 1,
                    "mode": "fast",
                },
            )
            ev1 = _parse_sse(r1.text)
            final1 = next(d for e, d in ev1 if e == "final_result")
            sid = final1["session_id"]

            pm_blocked = await c.post(f"/api/session/{sid}/postmortem", json={"confirm_reveal": False})

            r2 = await c.post(
                "/api/session/stream",
                json={
                    "session_id": sid,
                    "preset_id": "rstrip_trap",
                    "language": "python",
                    "problem": "strip_py_suffix",
                    "statement": "Strip trailing .py once.",
                    "student_code": "print(input().strip().rstrip('.py'))\n",
                    "student_message": "Give me level 2 please",
                    "requested_hint_level": 2,
                    "mode": "fast",
                    "skip_verification": True,
                },
            )
            ev2 = _parse_sse(r2.text)
            final2 = next(d for e, d in ev2 if e == "final_result")

            pm_ok = await c.post(f"/api/session/{sid}/postmortem", json={"confirm_reveal": True})
            return r1.headers.get("content-type", ""), r1.text, final1, pm_blocked.status_code, final2, pm_ok.status_code, pm_ok.json()

    ctype, raw1, final1, pm_403, final2, pm_200, pm_body = asyncio.run(_run())
    assert "text/event-stream" in ctype
    assert final1["counterexample_locked"] is True
    assert final1["public_report"]["counterexample"] is None
    assert "SHOULD_NEVER_REACH_FRONTEND" not in raw1
    assert "script.ppyy" not in raw1
    assert "SECRET_ROOT_CAUSE" not in raw1
    assert "removesuffix" not in raw1
    assert pm_403 == 403

    assert calls["verify"] == 1
    assert calls["council"] == 2
    assert calls["cached_diag_seen"] is True
    assert final2["counterexample_locked"] is False
    assert final2["public_report"]["counterexample"]["stdin"] == "script.ppyy"
    assert pm_200 == 200 and pm_body["diagnosis_private"]["root_cause_summary"] == "SECRET_ROOT_CAUSE"

def test_stream_session_forwards_chat_history_and_skips_stale_preset_snapshot():
    seen_histories: list[int] = []
    seen_forbidden: list[list[str]] = []
    verify_calls = {"n": 0}

    async def fake_verify(**_kwargs):
        verify_calls["n"] += 1
        return {
            "verdict": "wrong_answer",
            "verified_bug": True,
            "fault_tags": ["custom_bug"],
            "summary": "Live sandbox ran for changed code.",
        }

    async def fake_council(ci: CouncilInput, **_kwargs):
        seen_histories.append(len(ci.chat_history))
        seen_forbidden.append(list(ci.extra_forbidden_terms))
        return CouncilResult(
            case_id=ci.case_id,
            student_message=f"Reply with {len(ci.chat_history)} prior turns.",
            hint_level=ci.requested_hint_level,
            verdict=str(ci.verification_report.get("verdict")),
            verified_bug=True,
            guard_enabled=True,
            guard_decision="ALLOW",
            attempts_used=1,
            latency_ms=10.0,
        )

    app = create_app(verify_fn=fake_verify, council_fn=fake_council)

    async def _run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            # Turn 1: matches rstrip_trap starter code -> uses verified_snapshot (0 verify calls)
            r1 = await c.post(
                "/api/session/stream",
                json={
                    "preset_id": "rstrip_trap",
                    "language": "python",
                    "problem": "strip_py_suffix",
                    "statement": "Strip trailing .py once.",
                    "student_code": "print(input().strip().rstrip('.py'))\n",
                    "student_message": "Turn 1",
                    "requested_hint_level": 1,
                    "demo_replay": True,
                },
            )
            f1 = next(d for e, d in _parse_sse(r1.text) if e == "final_result")
            sid = f1["session_id"]

            # Turn 2: same code + skip_verification -> history should contain 2 prior turns
            r2 = await c.post(
                "/api/session/stream",
                json={
                    "session_id": sid,
                    "preset_id": "rstrip_trap",
                    "language": "python",
                    "problem": "strip_py_suffix",
                    "statement": "Strip trailing .py once.",
                    "student_code": "print(input().strip().rstrip('.py'))\n",
                    "student_message": "I don't know what rstrip does",
                    "requested_hint_level": 1,
                    "demo_replay": True,
                    "skip_verification": True,
                },
            )
            f2 = next(d for e, d in _parse_sse(r2.text) if e == "final_result")

            # Turn 3: different code pasted under stale preset_id -> MUST bypass snapshot & clear forbidden terms
            r3 = await c.post(
                "/api/session/stream",
                json={
                    "session_id": sid,
                    "preset_id": "rstrip_trap",
                    "language": "python",
                    "problem": "custom_problem",
                    "statement": "Different task.",
                    "student_code": "print(sum(map(int, input().split())))\n",
                    "student_message": "Check this new code",
                    "requested_hint_level": 1,
                    "demo_replay": True,
                    "skip_verification": True,
                },
            )
            f3 = next(d for e, d in _parse_sse(r3.text) if e == "final_result")
            app_route = await c.get("/app")
            return f1, f2, f3, app_route.status_code

    f1, f2, f3, app_status = asyncio.run(_run())
    assert f1["verify_source"] == "verified_snapshot"
    assert f2["hint"]["history_turns"] == 2
    assert f3["verify_source"] == "live_sandbox"
    assert f3["hint"]["history_turns"] == 0
    assert seen_histories == [0, 2, 0]
    assert "removesuffix" in seen_forbidden[0]
    assert seen_forbidden[2] == []
    assert verify_calls["n"] == 1
    assert app_status == 200