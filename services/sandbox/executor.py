from __future__ import annotations

import os
import re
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


_JAVA_PUBLIC_CLASS_RE = re.compile(r"\bpublic\s+class\s+([A-Za-z_]\w*)")


def get_available_runnable_languages() -> list[str]:
    """Dynamically report locally available sandbox runtimes for GET /health."""
    available: list[str] = []
    if shutil.which("gcc"):
        available.append("c")
    if shutil.which("g++"):
        available.append("cpp")
    if shutil.which("javac") and shutil.which("java"):
        available.append("java")
    if shutil.which("node"):
        available.append("javascript")
    if shutil.which("python") or shutil.which("python3") or sys.executable:
        available.append("python")
    return sorted(available)


def resolve_exec_backend(language: str) -> str:
    """Resolve local execution backend or fall back to remote OnlineCompiler."""
    pref = os.environ.get("UNSTUCK_EXEC_BACKEND", "auto").strip().lower()
    if pref == "remote":
        return "remote_onlinecompiler"
    if language == "python":
        return "local_python"
    if language == "cpp" and shutil.which("g++"):
        return "local_cpp"
    if language == "c" and shutil.which("gcc"):
        return "local_c"
    if language == "javascript" and shutil.which("node"):
        return "local_javascript"
    if language == "java" and shutil.which("javac") and shutil.which("java"):
        return "local_java"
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


def _run_local_c(code: str, stdin: str, time_limit: int) -> dict[str, Any]:
    gcc = shutil.which("gcc")
    if not gcc:
        return {
            "status": "error",
            "exit_code": -1,
            "output": "",
            "error": "gcc not found locally.",
            "time": 0.0,
            "backend": "local_c",
        }
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="unstuck_c_") as td:
        src = Path(td) / "main.c"
        exe = Path(td) / ("main.exe" if os.name == "nt" else "main")
        src.write_text(code, encoding="utf-8")
        try:
            comp = subprocess.run(
                [gcc, "-O2", "-std=c17", str(src), "-o", str(exe)],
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
                    "backend": "local_c",
                }
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "exit_code": None,
                "output": "",
                "error": "C compilation timed out after 12s.",
                "time": round(time.perf_counter() - t0, 4),
                "backend": "local_c",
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
                "backend": "local_c",
            }
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "exit_code": None,
                "output": "",
                "error": f"Execution timed out after {time_limit}s.",
                "time": round(time.perf_counter() - t0, 4),
                "backend": "local_c",
            }


def _run_local_javascript(code: str, stdin: str, time_limit: int) -> dict[str, Any]:
    node = shutil.which("node")
    if not node:
        return {
            "status": "error",
            "exit_code": -1,
            "output": "",
            "error": "node not found locally.",
            "time": 0.0,
            "backend": "local_javascript",
        }
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="unstuck_js_") as td:
        script = Path(td) / "main.js"
        script.write_text(code, encoding="utf-8")
        try:
            proc = subprocess.run(
                [node, str(script)],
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
                "backend": "local_javascript",
            }
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "exit_code": None,
                "output": "",
                "error": f"Execution timed out after {time_limit}s.",
                "time": round(time.perf_counter() - t0, 4),
                "backend": "local_javascript",
            }
        except Exception as exc:
            return {
                "status": "error",
                "exit_code": -1,
                "output": "",
                "error": f"{type(exc).__name__}: {exc}",
                "time": round(time.perf_counter() - t0, 4),
                "backend": "local_javascript",
            }


def _run_local_java(code: str, stdin: str, time_limit: int) -> dict[str, Any]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if not javac or not java:
        return {
            "status": "error",
            "exit_code": -1,
            "output": "",
            "error": "javac/java not found locally.",
            "time": 0.0,
            "backend": "local_java",
        }
    m = _JAVA_PUBLIC_CLASS_RE.search(code)
    class_name = m.group(1) if m else "Main"
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="unstuck_java_") as td:
        src = Path(td) / f"{class_name}.java"
        src.write_text(code, encoding="utf-8")
        try:
            comp = subprocess.run(
                [javac, src.name],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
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
                    "backend": "local_java",
                }
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "exit_code": None,
                "output": "",
                "error": "Java compilation timed out after 15s.",
                "time": round(time.perf_counter() - t0, 4),
                "backend": "local_java",
            }

        try:
            proc = subprocess.run(
                [java, "-Xmx128m", "-Xms32m", "-cp", td, class_name],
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
                "backend": "local_java",
            }
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "exit_code": None,
                "output": "",
                "error": f"Execution timed out after {time_limit}s.",
                "time": round(time.perf_counter() - t0, 4),
                "backend": "local_java",
            }


def execute_code(
    language: str,
    code: str,
    stdin: str = "",
    time_limit: int = 5,
    *,
    remote_runner: Callable[..., dict[str, Any]] = run_code_with_retry,
) -> dict[str, Any]:
    """Execute code locally in dev/Docker or via OnlineCompiler (`UNSTUCK_EXEC_BACKEND`)."""
    backend = resolve_exec_backend(language)
    with gateway_span("unstuck.sandbox.exec", language=language, backend=backend):
        if backend == "local_python":
            return _run_local_python(code, stdin, time_limit)
        if backend == "local_cpp":
            return _run_local_cpp(code, stdin, time_limit)
        if backend == "local_c":
            return _run_local_c(code, stdin, time_limit)
        if backend == "local_javascript":
            return _run_local_javascript(code, stdin, time_limit)
        if backend == "local_java":
            return _run_local_java(code, stdin, time_limit)
        res = dict(remote_runner(language, code, stdin=stdin, time_limit=time_limit))
        res.setdefault("backend", "remote_onlinecompiler")
        return res