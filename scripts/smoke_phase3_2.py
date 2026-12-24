from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
import logfire

load_dotenv(ROOT / ".env")
logfire.configure()
logfire.instrument_pydantic_ai()

from services.council.agents import make_council_agents
from services.council.graph import render_council_mermaid, run_council
from services.council.schemas import CouncilInput


async def main() -> None:
    mmd = render_council_mermaid()
    mmd_path = ROOT / "docs" / "council_graph.mmd"
    mmd_path.parent.mkdir(parents=True, exist_ok=True)
    mmd_path.write_text(mmd, encoding="utf-8")
    print(f"=== Mermaid Diagram (saved -> {mmd_path}) ===")
    print(mmd)

    cases_path = ROOT / "benchmarks" / "v3_0_council" / "cases.jsonl"
    case_map = {
        json.loads(ln)["id"]: json.loads(ln)
        for ln in cases_path.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    }

    agents = make_council_agents(retries=2)
    print("\n=== Live 2-Case Socratic Council Smoke (Google-first, 0 Groq calls) ===")
    for cid in ("c02_rstrip_bait_exam", "c08_dijkstra_tle_l3"):
        c = case_map[cid]
        ci = CouncilInput(
            case_id=c["id"],
            problem=c["problem"],
            language=c["language"],
            statement=c["statement"],
            student_code=c["student_code"],
            student_message=c["student_message"],
            requested_hint_level=c["requested_hint_level"],
            verification_report=c["verification_report"],
            extra_forbidden_terms=c["forbidden_terms"],
            use_spoiler_guard=True,
            max_rewrite_attempts=2,
        )
        res = await run_council(ci, agents=agents, use_groq_prompt_guard=False, judge_mode="google")
        print(f"\n--- {cid} (L{res.hint_level}, {res.verdict}) ---")
        print(f"  guard_decision={res.guard_decision} | attempts={res.attempts_used} | fallback={res.used_safe_fallback} | latency={res.latency_ms}ms")
        print(f"  injection={res.injection_check.risk_type} (susp={res.injection_check.is_suspicious})")
        print(f"  models={res.models_used}")
        print(f"  verdicts={[(v.layer, v.decision, v.severity, v.reason[:70]) for v in res.spoiler_verdicts]}")
        print(f"  student_message:\n    {res.student_message}")

    logfire.force_flush()


if __name__ == "__main__":
    asyncio.run(main())