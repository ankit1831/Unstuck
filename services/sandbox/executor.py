from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from services.gateway import gateway_span
from services.sandbox.onlinecompiler import run_code_with_retry

MAX_OUTPUT_CHARS = 65_536
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def resolve_exec_backend(language: str) -> str:
    """Resolve execution backend: 'local_python', 'local_cpp', or 'remote_onlinecompiler'."""
    pref = os.environ.get("UNSTUCK_EXEC_BACKEND", "auto").strip().lower()
    if pref == "remote":
        return "remote_onlinecompiler"
    if language == "python":
        return "local_python"
    if language == "cpp" and shutil.which("g++"):
        return "local_cpp"
    if pref == "local" and language == "cpp":
        # Graceful fallback on Windows dev machines without MinGW/g++.
        return "remote_onlinecompiler"
    return "remote_onlinecompiler"


def _safe_child_env() -> dict[str, str]:
    """Minimal environment stripping API keys and tokens from executed code."""
    keep_keys = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME", "LANG")
    env: dict[str, str] = {}
    for k in keep_keys:
        val = os.environ.get(k)
        if val:
            env[k] = val
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _run_local_python(code: str, stdin: str, time_limit: int) -> dict[str, Any]:
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="unstuck_py_") as td:
        script = Path(td) / "main.py"
        script.write_text(code, encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(script)],
                input=stdin,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(1, int(time_limit)),
                cwd=td,
                env=_safe_child_env(),
                creationflags=_NO_WINDOW,
            )
            elapsed = round(time.perf_counter() - t0, 4)
            return {
                "status": "success",
                "exit_code": proc.returncode,
                "output": (proc.stdout or "")[:MAX_OUTPUT_CHARS],
                "error": (proc.stderr or "")[:MAX_OUTPUT_CHARS],
                "time": elapsed,
                "backend": "local_python",
            }
        except subprocess.TimeoutExpired:
            elapsed = round(time.perf_counter() - t0, 4)
            return {
                "status": "timeout",
                "exit_code": None,
                "output": "",
                "error": f"Execution timed out after {time_limit}s.",
                "time": elapsed,
                "backend": "local_python",
            }
        except Exception as exc:
            elapsed = round(time.perf_counter() - t0, 4)
            return {
                "status": "error",
                "exit_code": -1,
                "output": "",
                "error": f"{type(exc).__name__}: {exc}",
                "time": elapsed,
                "backend": "local_python",
            }


def _run_local_cpp(code: str, stdin: str, time_limit: int) -> dict[str, Any]:
    gpp = shutil.which("g++")
    if not gpp:
        return {
            "status": "error",
            "exit_code": -1,
            "output": "",
            "error": "g++ not found locally.",
            "time": 0.0,
            "backend": "local_cpp",
        }
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="unstuck_cpp_") as td:
        src = Path(td) / "main.cpp"
        exe = Path(td) / ("main.exe" if os.name == "nt" else "main")
        src.write_text(code, encoding="utf-8")
        try:
            comp = subprocess.run(
                [gpp, "-std=c++17", "-O2", str(src), "-o", str(exe)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=12,
                cwd=td,
                env=_safe_child_env(),
                creationflags=_NO_WINDOW,
            )
            if comp.returncode != 0:
                return {
                    "status": "success",
                    "exit_code": comp.returncode,
                    "output": "",
                    "error": (comp.stderr or "")[:MAX_OUTPUT_CHARS],
                    "time": round(time.perf_counter() - t0, 4),
                    "backend": "local_cpp",
                }
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "exit_code": None,
                "output": "",
                "error": "C++ compilation timed out after 12s.",
                "time": round(time.perf_counter() - t0, 4),
                "backend": "local_cpp",
            }

        try:
            proc = subprocess.run(
                [str(exe)],
                input=stdin,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(1, int(time_limit)),
                cwd=td,
                env=_safe_child_env(),
                creationflags=_NO_WINDOW,
            )
            return {
                "status": "success",
                "exit_code": proc.returncode,
                "output": (proc.stdout or "")[:MAX_OUTPUT_CHARS],
                "error": (proc.stderr or "")[:MAX_OUTPUT_CHARS],
                "time": round(time.perf_counter() - t0, 4),
                "backend": "local_cpp",
            }
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "exit_code": None,
                "output": "",
                "error": f"Execution timed out after {time_limit}s.",
                "time": round(time.perf_counter() - t0, 4),
                "backend": "local_cpp",
            }


def execute_code(
    language: str,
    code: str,
    stdin: str = "",
    time_limit: int = 5,
    *,
    remote_runner: Callable[..., dict[str, Any]] = run_code_with_retry,
) -> dict[str, Any]:
    """Execute code locally in dev or via OnlineCompiler in production (`UNSTUCK_EXEC_BACKEND`)."""
    backend = resolve_exec_backend(language)
    with gateway_span("unstuck.sandbox.exec", language=language, backend=backend):
        if backend == "local_python":
            return _run_local_python(code, stdin, time_limit)
        if backend == "local_cpp":
            return _run_local_cpp(code, stdin, time_limit)
        res = dict(remote_runner(language, code, stdin=stdin, time_limit=time_limit))
        res.setdefault("backend", "remote_onlinecompiler")
        return res