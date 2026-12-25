from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from services.api.presets import get_preset
from services.council.agents import make_council_agents
from services.council.graph import run_council
from services.council.schemas import ChatTurn, CouncilInput


async def main() -> None:
    preset = get_preset("rstrip_trap")
    assert preset is not None
    agents = make_council_agents(retries=2, mode="fast")

    ci1 = CouncilInput(
        case_id="smoke_t1",
        problem=preset["problem"],
        language=preset["language"],
        statement=preset["statement"],
        student_code=preset["student_code"],
        student_message="Can you give me a gentle nudge on what might be wrong?",
        requested_hint_level=1,
        verification_report=preset["verified_report"],
        extra_forbidden_terms=preset["extra_forbidden_terms"],
    )
    r1 = await run_council(ci1, agents=agents, mode="fast")
    print(f"\n=== Turn 1 ({r1.latency_ms}ms | models={r1.models_used}) ===")
    print(r1.student_message)

    ci2 = ci1.model_copy(
        update={
            "case_id": "smoke_t2",
            "student_message": "I don't know what rstrip does, can you explain?",
            "chat_history": [
                ChatTurn(role="user", content=ci1.student_message, hint_level=1),
                ChatTurn(role="assistant", content=r1.student_message, hint_level=1),
            ],
        }
    )
    r2 = await run_council(
        ci2,
        agents=agents,
        mode="fast",
        cached_diagnosis=r1.diagnosis_private,
    )
    print(f"\n=== Turn 2 ({r2.latency_ms}ms | models={r2.models_used}) ===")
    print(r2.student_message)


if __name__ == "__main__":
    asyncio.run(main())