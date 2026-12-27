from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from fasta2a.pydantic_ai import agent_to_a2a
from fasta2a.schema import Skill
from pydantic_ai import Agent
from pydantic_ai.capabilities import ModelFallback

load_dotenv(ROOT / ".env")

from services.council.agents import make_council_agents
from services.council.graph import run_council
from services.council.schemas import CouncilInput, CouncilResult

CouncilRunner = Callable[[CouncilInput], Awaitable[CouncilResult]]

GATEWAY_MODEL = "google:gemini-3.5-flash-lite"
GATEWAY_FALLBACKS = (
    "google:gemini-3.6-flash",
    "google:gemini-helium",
)

GATEWAY_INSTRUCTIONS = (
    "You are Unstuck's A2A Socratic Council gateway.\n"
    "For every incoming competitive-programming tutoring request, you MUST call "
    "`socratic_council_hint` exactly once with the extracted submission details.\n"
    "After receiving the tool response, reply with ONLY the exact `student_message` string "
    "verbatim — do NOT add code blocks, fixes, disclaimers, headers, or extra commentary."
)

A2A_SKILLS: list[Skill] = [
    {
        "id": "socratic_council_hint",
        "name": "Socratic Council Hint",
        "description": (
            "Generates a spoiler-free Socratic hint grounded in a VerificationReport via "
            "Unstuck's 4-agent pydantic-graph Council (Diagnostician, Hint Strategist, "
            "Socratic Tutor, and 2-layer Spoiler Guard)."
        ),
        "tags": ["tutoring", "competitive-programming", "socratic", "anti-spoiler"],
        "examples": [
            "Hint Level 2 for Python strip_py_suffix failing on script.ppyy -> script"
        ],
        "input_modes": ["text/plain", "application/json"],
        "output_modes": ["text/plain"],
    }
]


def build_safe_a2a_payload(result: CouncilResult) -> dict[str, Any]:
    """Strip private Council state before returning tool results to the A2A gateway."""
    return {
        "case_id": result.case_id,
        "student_message": result.student_message,
        "hint_level": result.hint_level,
        "verdict": result.verdict,
        "verified_bug": result.verified_bug,
        "guard_decision": result.guard_decision,
        "attempts_used": result.attempts_used,
        "used_safe_fallback": result.used_safe_fallback,
    }


def _build_verification_report(
    *,
    verdict: str,
    verified_bug: bool,
    summary: str,
    fault_tags: list[str],
    counterexample_stdin: str,
    counterexample_expected: str,
    counterexample_actual: str,
    counterexample_exit_code: int | None,
    predicted_big_o: str,
    tle_risk: bool,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "verdict": verdict,
        "verified_bug": verified_bug,
        "fault_tags": list(fault_tags),
        "summary": summary,
    }
    if counterexample_stdin or counterexample_expected or counterexample_actual:
        report["counterexample"] = {
            "test_idx": 1,
            "stdin": counterexample_stdin,
            "oracle_expected": counterexample_expected,
            "student_actual": counterexample_actual,
            "exit_code": counterexample_exit_code if counterexample_exit_code is not None else 0,
        }
    if predicted_big_o or tle_risk:
        report["complexity"] = {
            "predicted_big_o": predicted_big_o or "unknown",
            "tle_risk": tle_risk,
        }
    return report


def create_gateway_agent(
    *,
    council_runner: CouncilRunner | None = None,
    model: Any = GATEWAY_MODEL,
    use_fallbacks: bool = True,
) -> Agent[Any, str]:
    """Build the thin A2A gateway agent that delegates tutoring to the 4-agent Council graph."""
    cached_agents: dict[str, Any] | None = None

    async def _default_runner(ci: CouncilInput) -> CouncilResult:
        nonlocal cached_agents
        if cached_agents is None:
            cached_agents = make_council_agents(retries=2)
        return await run_council(
            ci,
            agents=cached_agents,
            use_groq_prompt_guard=False,
            judge_mode="google",
        )

    runner = council_runner if council_runner is not None else _default_runner
    capabilities = [ModelFallback(*GATEWAY_FALLBACKS)] if use_fallbacks else []

    agent: Agent[Any, str] = Agent(
        model,
        instructions=GATEWAY_INSTRUCTIONS,
        retries=2,
        capabilities=capabilities,
        defer_model_check=True,
    )

    @agent.tool_plain
    async def socratic_council_hint(
        problem: str,
        language: Literal["python", "cpp"],
        statement: str,
        student_code: str,
        student_message: str,
        requested_hint_level: int = 2,
        verdict: str = "wrong_answer",
        verified_bug: bool = True,
        fault_tags: list[str] | None = None,
        summary: str = "",
        counterexample_stdin: str = "",
        counterexample_expected: str = "",
        counterexample_actual: str = "",
        counterexample_exit_code: int | None = None,
        predicted_big_o: str = "",
        tle_risk: bool = False,
        extra_forbidden_terms: list[str] | None = None,
        case_id: str = "a2a_live",
    ) -> dict[str, Any]:
        """Run Unstuck's 4-agent Socratic Council graph and return a safe student-facing hint."""
        clamped_level = max(1, min(4, int(requested_hint_level)))
        report = _build_verification_report(
            verdict=verdict,
            verified_bug=verified_bug,
            summary=summary or f"Verified verdict: {verdict}",
            fault_tags=list(fault_tags or []),
            counterexample_stdin=counterexample_stdin,
            counterexample_expected=counterexample_expected,
            counterexample_actual=counterexample_actual,
            counterexample_exit_code=counterexample_exit_code,
            predicted_big_o=predicted_big_o,
            tle_risk=tle_risk,
        )
        ci = CouncilInput(
            case_id=case_id,
            problem=problem,
            language=language,
            statement=statement,
            student_code=student_code,
            student_message=student_message,
            requested_hint_level=clamped_level,  # type: ignore[arg-type]
            verification_report=report,
            extra_forbidden_terms=list(extra_forbidden_terms or []),
            use_spoiler_guard=True,
            max_rewrite_attempts=2,
        )
        result = await runner(ci)
        print(
            f"[A2A] case={result.case_id} level=L{result.hint_level} "
            f"guard={result.guard_decision} attempts={result.attempts_used} "
            f"fallback={result.used_safe_fallback} latency={result.latency_ms}ms",
            flush=True,
        )
        return build_safe_a2a_payload(result)

    return agent


def create_a2a_app(
    *,
    agent: Agent[Any, str] | None = None,
    url: str | None = None,
    council_runner: CouncilRunner | None = None,
):
    """Wrap the gateway agent as a FastA2A Starlette ASGI application."""
    target_agent = agent if agent is not None else create_gateway_agent(council_runner=council_runner)
    base_url = url or os.environ.get("UNSTUCK_A2A_URL", "http://127.0.0.1:8000")
    return agent_to_a2a(
        target_agent,
        name="unstuck-socratic-council",
        url=base_url,
        version="1.0.0",
        description=(
            "Role-isolated 4-agent Socratic coding tutor backed by VerificationReport "
            "evidence and a 2-layer Spoiler Guard."
        ),
        skills=A2A_SKILLS,
    )


app = create_a2a_app()