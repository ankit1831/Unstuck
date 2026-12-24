from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

# Ensure repo root is importable whether run as `python -m services.mcp.server` or a script path.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer

from services.mcp.tools import (
    generate_code_mutants_tool,
    profile_complexity_tool,
    run_code_tool,
    verify_submission_tool,
)

load_dotenv(ROOT / ".env")

mcp = MCPServer("unstuck-verifier")


@mcp.tool()
async def run_code(
    language: str,
    code: str,
    stdin: str = "",
    time_limit: int = 5,
    memory_limit: int = 256,
) -> dict[str, Any]:
    """Execute C++ or Python code in OnlineCompiler.io with Free-tier caps (1-10s, <=512MB)."""
    return await asyncio.to_thread(
        run_code_tool,
        language=language,
        code=code,
        stdin=stdin,
        time_limit=time_limit,
        memory_limit=memory_limit,
    )


@mcp.tool()
def generate_code_mutants(
    language: str,
    code: str,
    base_id: str = "submission",
    max_mutants: int = 4,
) -> dict[str, Any]:
    """Generate first-order competitive-programming mutants locally (0 API calls)."""
    return generate_code_mutants_tool(
        language=language,
        code=code,
        base_id=base_id,
        max_mutants=max_mutants,
    )


@mcp.tool()
async def profile_complexity(
    language: str,
    code: str,
    scaling_inputs: list[dict[str, Any]],
    max_n: int = 100_000,
    time_limit: int = 5,
) -> dict[str, Any]:
    """Measure op-counts across 3-8 scaling inputs and fit empirical Big-O + TLE risk (0 LLM calls)."""
    return await asyncio.to_thread(
        profile_complexity_tool,
        language=language,
        code=code,
        scaling_inputs=scaling_inputs,
        max_n=max_n,
        time_limit=time_limit,
    )


@mcp.tool()
async def verify_submission(
    language: str,
    problem: str,
    statement: str,
    code: str,
    max_fuzz_tests: int = 10,
    fuzz_seed: int = 42,
) -> dict[str, Any]:
    """Run blind Python oracle + grey-box fuzzer + differential tests; return VerificationReport."""
    return await verify_submission_tool(
        language=language,
        problem=problem,
        statement=statement,
        code=code,
        max_fuzz_tests=max_fuzz_tests,
        fuzz_seed=fuzz_seed,
    )


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()