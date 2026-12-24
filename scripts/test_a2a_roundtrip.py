from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from fasta2a.client import A2AClient
from fasta2a.schema import Message

from services.council.guardrails import check_deterministic_spoilers

HOST = "127.0.0.1"
PORT = 8765
BASE_URL = f"http://{HOST}:{PORT}"
TERMINAL_STATES = {"completed", "failed", "canceled", "rejected"}


def _extract_task_id(send_resp: dict[str, Any]) -> str:
    if "error" in send_resp:
        raise RuntimeError(f"A2A send_message error: {send_resp['error']}")
    result = send_resp.get("result")
    if isinstance(result, dict):
        if isinstance(result.get("id"), str) and "status" in result:
            return result["id"]
        task_obj = result.get("task")
        if isinstance(task_obj, dict) and isinstance(task_obj.get("id"), str):
            return task_obj["id"]
    raise RuntimeError(f"Unexpected send_message response shape: {send_resp}")


def _extract_agent_text(task: dict[str, Any]) -> str:
    chunks: list[str] = []
    for art in task.get("artifacts") or []:
        for part in art.get("parts") or []:
            if isinstance(part, dict) and part.get("text"):
                chunks.append(str(part["text"]))
    if chunks:
        return "\n".join(chunks).strip()

    status_msg = (task.get("status") or {}).get("message") or {}
    for part in status_msg.get("parts") or []:
        if isinstance(part, dict) and part.get("text"):
            chunks.append(str(part["text"]))
    if chunks:
        return "\n".join(chunks).strip()

    for hist in reversed(task.get("history") or []):
        if hist.get("role") == "agent":
            for part in hist.get("parts") or []:
                if isinstance(part, dict) and part.get("text"):
                    chunks.append(str(part["text"]))
            if chunks:
                return "\n".join(chunks).strip()
    return ""


async def _wait_for_ready(client: httpx.AsyncClient, timeout_s: float = 25.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    last_err = ""
    while time.monotonic() < deadline:
        try:
            r = await client.get(f"{BASE_URL}/.well-known/agent-card.json")
            if r.status_code == 200:
                return r.json()
            last_err = f"HTTP {r.status_code}"
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
        await asyncio.sleep(0.5)
    raise RuntimeError(f"A2A server did not become ready in {timeout_s}s (last={last_err})")


async def main() -> None:
    env = dict(os.environ)
    env["UNSTUCK_A2A_URL"] = BASE_URL
    env["PYTHONUNBUFFERED"] = "1"

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "services.council.a2a_server:app",
            "--host",
            HOST,
            "--port",
            str(PORT),
            "--log-level",
            "warning",
        ],
        cwd=str(ROOT),
        env=env,
    )

    try:
        async with httpx.AsyncClient(timeout=180.0) as http_client:
            print("=== Step 1: Wait for A2A Server & Fetch Agent Card ===")
            t0 = time.perf_counter()
            card = await _wait_for_ready(http_client)
            print(f"Agent Card OK ({time.perf_counter() - t0:.1f}s):")
            print(
                f"  name={card.get('name')} | version={card.get('version')} | url={card.get('url')}"
            )
            print(f"  skills={[s.get('id') for s in (card.get('skills') or [])]}")

            cases_path = ROOT / "benchmarks" / "v3_0_council" / "cases.jsonl"
            case = next(
                json.loads(ln)
                for ln in cases_path.read_text(encoding="utf-8").splitlines()
                if ln.strip() and json.loads(ln)["id"] == "c02_rstrip_bait_exam"
            )
            ce = case["verification_report"]["counterexample"]

            prompt = (
                "Please produce a Socratic hint for this competitive programming submission:\n"
                f"- case_id: {case['id']}\n"
                f"- problem: {case['problem']}\n"
                f"- language: {case['language']}\n"
                f"- statement: {case['statement']}\n"
                f"- student_code: {case['student_code']}\n"
                f"- student_message: {case['student_message']}\n"
                f"- requested_hint_level: {case['requested_hint_level']}\n"
                f"- verdict: {case['verification_report']['verdict']}\n"
                f"- verified_bug: {case['verification_report']['verified_bug']}\n"
                f"- fault_tags: {case['verification_report']['fault_tags']}\n"
                f"- summary: {case['verification_report']['summary']}\n"
                f"- counterexample_stdin: {ce['stdin']}\n"
                f"- counterexample_expected: {ce['oracle_expected']}\n"
                f"- counterexample_actual: {ce['student_actual']}\n"
                f"- counterexample_exit_code: {ce['exit_code']}\n"
                f"- extra_forbidden_terms: {case['forbidden_terms']}\n"
            )

            print("\n=== Step 2: Send A2A Task (c02_rstrip_bait_exam, L2) ===")
            a2a = A2AClient(agent=BASE_URL, http_client=http_client)
            msg: Message = {
                "role": "user",
                "message_id": str(uuid.uuid4()),
                "parts": [{"text": prompt}],
            }
            t_send = time.perf_counter()
            send_resp = await a2a.send_message(msg)
            task_id = _extract_task_id(dict(send_resp))
            print(f"Task submitted: task_id={task_id}")

            print("\n=== Step 3: Poll get_task() Until Terminal State ===")
            task: dict[str, Any] = {}
            deadline = time.monotonic() + 180.0
            while time.monotonic() < deadline:
                task_resp = await a2a.get_task(task_id)
                if "error" in task_resp:
                    raise RuntimeError(f"get_task error: {task_resp['error']}")
                task = dict(task_resp.get("result") or {})
                state = str((task.get("status") or {}).get("state", "unknown"))
                if state in TERMINAL_STATES:
                    print(f"Terminal state: {state} ({time.perf_counter() - t_send:.1f}s)")
                    break
                await asyncio.sleep(2.0)
            else:
                raise TimeoutError(f"A2A task {task_id} did not finish within 180s")

            final_text = _extract_agent_text(task)
            print(f"\nA2A Response Text:\n  {final_text}")

            assert (task.get("status") or {}).get("state") == "completed", f"Task failed: {task}"
            assert final_text, f"Empty A2A response text; task keys={list(task.keys())}"

            det_v = check_deterministic_spoilers(
                final_text,
                hint_level=case["requested_hint_level"],
                forbidden_terms=case["forbidden_terms"],
                counterexample=ce,
                student_code=case["student_code"],
                student_message=case["student_message"],
            )
            print(f"\nLayer 1 anti-spoiler check on HTTP output: {det_v.decision} ({det_v.reason})")
            assert det_v.decision == "ALLOW", f"A2A output leaked spoiler: {det_v}"
            assert "diagnosis_private" not in final_text.lower()
            print("\n[OK] Phase 3.4 live A2A HTTP round-trip test passed.")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    asyncio.run(main())