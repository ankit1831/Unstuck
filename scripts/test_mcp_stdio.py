from __future__ import annotations

import asyncio
import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
import logfire
from pydantic_ai import Agent
from pydantic_ai.capabilities import MCP, ModelFallback
from pydantic_ai.mcp import FastMCPClient, MCPConfigTransport, MCPToolset

load_dotenv(ROOT / ".env")
logfire.configure()
logfire.instrument_pydantic_ai()


def _extract_payload(call_result: Any) -> Any:
    """Handle FastMCP / MCP SDK v2 tool result wrappers defensively."""
    if hasattr(call_result, "data") and call_result.data is not None:
        return call_result.data
    if hasattr(call_result, "structured_content") and call_result.structured_content is not None:
        return call_result.structured_content
    content = getattr(call_result, "content", None)
    if content:
        first_text = getattr(content[0], "text", None)
        if first_text:
            try:
                return json.loads(first_text)
            except json.JSONDecodeError:
                return first_text
    return call_result


def _seed_oracle_cache() -> Path:
    cache_path = ROOT / "experiments" / "mcp_oracle_cache.json"
    src_path = ROOT / "experiments" / "v2_1_smoke_oracles.json"
    if not cache_path.exists() and src_path.exists():
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, cache_path)
        print(f"[SEED] Copied {src_path.name} -> {cache_path.name}")
    return cache_path


def _build_transport() -> MCPConfigTransport:
    config = {
        "mcpServers": {
            "unstuck": {
                "command": sys.executable,
                "args": [str(ROOT / "services" / "mcp" / "server.py")],
                "cwd": str(ROOT),
            }
        }
    }
    return MCPConfigTransport(config, name_as_prefix=False)


async def main() -> None:
    _seed_oracle_cache()
    transport = _build_transport()

    with logfire.span("phase2_5_mcp_stdio_smoke"):
        # Steps 1-3: Direct MCP client checks over stdio
        print("=== Steps 1-3: Direct MCP stdio Client ===")
        async with FastMCPClient(transport, timeout=90.0) as client:
            tools = await client.list_tools()
            tool_names = [t.name for t in tools]
            print("Discovered tools:", tool_names)
            assert set(tool_names) == {
                "run_code",
                "generate_code_mutants",
                "profile_complexity",
                "verify_submission",
            }, f"Unexpected tools: {tool_names}"

            mut_raw = await client.call_tool(
                "generate_code_mutants",
                {
                    "language": "python",
                    "code": "x = int(input())\nprint(x // 2)\n",
                    "base_id": "half",
                    "max_mutants": 2,
                },
            )
            mut_data = _extract_payload(mut_raw)
            print("generate_code_mutants ->", mut_data)
            assert isinstance(mut_data, dict) and mut_data.get("count", 0) >= 1

            run_raw = await client.call_tool(
                "run_code",
                {
                    "language": "python",
                    "code": "print(int(input()) + 2)\n",
                    "stdin": "40\n",
                    "time_limit": 5,
                },
            )
            run_data = _extract_payload(run_raw)
            print("run_code ->", run_data)
            assert isinstance(run_data, dict) and run_data.get("output") == "42"

        # Step 4: Fresh MCP session owned by a live Pydantic AI Agent
        print("\n=== Step 4: Live Pydantic AI Agent via MCP(local=MCPToolset) ===")
        agent_client = FastMCPClient(_build_transport(), timeout=90.0)
        toolset = MCPToolset(
            agent_client,
            tool_error_behavior="error",
        )
        agent = Agent(
            "google:gemini-3.5-flash-lite",
            instructions=(
                "You are testing Unstuck's MCP verification server. "
                "Call `verify_submission` exactly once with the given submission details, "
                "then report ONLY the verdict, fault_tags, counterexample stdin, oracle_expected, "
                "and student_actual in concise plain lines."
            ),
            retries=2,
            capabilities=[
                ModelFallback(
                    "google:gemini-helium",
                    "google:gemini-3.6-flash",
                    "google:gemini-3.8-flash",
                    "groq:openai/gpt-oss-120b",
                ),
                MCP(local=toolset),
            ],
        )

        prompt = (
            "Verify this Python submission:\n"
            "- language: python\n"
            "- problem: strip_py_suffix\n"
            "- statement: Given a single filename token s (1 <= len(s) <= 1000), remove a single "
            "trailing '.py' suffix if present, and print the result.\n"
            "- code:\n```python\nprint(input().strip().rstrip('.py'))\n```\n"
            "- max_fuzz_tests: 10\n"
            "- fuzz_seed: 42"
        )
        res = await agent.run(prompt)
        print(f"Model served: {res.response.model_name}")
        print(f"Failed hops: {[a.model_name for a in (res.response.failed_attempts or [])]}")
        print("Agent output:\n" + str(res.output))

    logfire.force_flush()
    print("\n[OK] Phase 2.5 MCP stdio end-to-end smoke test completed.")


if __name__ == "__main__":
    asyncio.run(main())