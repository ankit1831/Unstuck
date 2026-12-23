from __future__ import annotations

import os
import time
from typing import Any, Callable

import httpx
import logfire

ONLINECOMPILER_URL = "https://api.onlinecompiler.io/api/run-code-sync/"
COMPILERS: dict[str, str] = {
    "cpp": "g++-15-cpp20",
    "python": "python-3.14",
}
FREE_MAX_MEMORY_MB = 512


def norm_out(text: str | None) -> str:
    return (text or "").replace("\r\n", "\n").strip()


def classify_result(sb_result: dict[str, Any], expected: str) -> tuple[str, str]:
    actual = norm_out(sb_result.get("output", ""))
    exit_code = sb_result.get("exit_code")
    status = sb_result.get("status")
    if exit_code == 124:
        return "timeout", actual
    if status != "success" or exit_code != 0:
        return "runtime_or_compile_error", actual
    if actual != expected:
        return "wrong_answer", actual
    return "passed", actual


def _parse_retry_after(header_value: str | None, default_s: float = 2.0, cap_s: float = 10.0) -> float:
    if not header_value:
        return default_s
    try:
        return max(0.0, min(float(header_value), cap_s))
    except ValueError:
        return default_s


def run_code_with_retry(
    language: str,
    code: str,
    stdin: str = "",
    time_limit: int = 5,
    memory_limit: int = 256,
    max_retries: int = 2,
    timeout_s: float = 20.0,
    api_key: str | None = None,
    client: httpx.Client | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    if language not in COMPILERS:
        raise ValueError(f"Unsupported language {language!r}; expected one of {sorted(COMPILERS)}")
    if memory_limit > FREE_MAX_MEMORY_MB:
        raise ValueError(
            f"memory_limit={memory_limit} MB exceeds OnlineCompiler.io free cap ({FREE_MAX_MEMORY_MB} MB)"
        )

    compiler = COMPILERS[language]
    key = api_key if api_key is not None else os.environ["ONLINECOMPILER_API_KEY"]
    payload = {
        "compiler": compiler,
        "code": code,
        "input": stdin,
        "time_limit": int(time_limit),
        "memory_limit": int(memory_limit),
    }
    headers = {
        "Authorization": key,
        "Content-Type": "application/json",
    }

    def _send(active_client: httpx.Client) -> dict[str, Any]:
        for attempt in range(max_retries + 1):
            resp = active_client.post(ONLINECOMPILER_URL, json=payload, headers=headers)
            if resp.status_code == 429 and attempt < max_retries:
                sleep_fn(_parse_retry_after(resp.headers.get("Retry-After")))
                continue
            resp.raise_for_status()
            return resp.json()
        raise RuntimeError("Exceeded retry attempts without response")

    with logfire.span("sandbox.run_code", language=language, compiler=compiler) as span:
        if client is not None:
            data = _send(client)
        else:
            with httpx.Client(timeout=timeout_s) as owned_client:
                data = _send(owned_client)
        span.set_attribute("exit_code", data.get("exit_code"))
        span.set_attribute("status", data.get("status"))
        span.set_attribute("time_s", data.get("time"))
        return data