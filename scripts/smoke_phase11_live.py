from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = ROOT / "experiments" / "v11_live_smoke.json"
DEFAULT_BASE_URL = "https://unstuck-production-d9b6154c.up.railway.app"


def _http_request(
    url: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 45.0,
) -> tuple[int, dict[str, str], str]:
    req_headers = {"User-Agent": "unstuck-live-smoke/1.0"}
    if headers:
        req_headers.update(headers)
    data: bytes | None = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = int(resp.getcode() or 0)
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            text = resp.read().decode("utf-8", errors="replace")
            return status, resp_headers, text
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="replace")
        err_headers = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
        return int(exc.code), err_headers, err_text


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
                try:
                    payload = json.loads(payload_txt)
                except json.JSONDecodeError:
                    payload = {"raw": payload_txt}
                events.append((cur_event, payload))
            cur_event = "message"
            data_lines = []
    return events


def run_smoke(base_url: str) -> dict[str, Any]:
    base = base_url.rstrip("/")
    results: list[dict[str, Any]] = []

    def record(name: str, passed: bool, status: int, latency_ms: float, detail: str) -> None:
        results.append(
            {
                "name": name,
                "passed": bool(passed),
                "status_code": status,
                "latency_ms": round(latency_ms, 1),
                "detail": detail,
            }
        )

    # 1. GET /health
    t0 = time.perf_counter()
    try:
        st, _hdr, txt = _http_request(f"{base}/health", timeout=20.0)
        data = json.loads(txt)
        langs = set(data.get("runnable_languages") or [])
        ok = st == 200 and data.get("status") == "ok" and {"cpp", "python"} <= langs
        record(
            "health",
            ok,
            st,
            (time.perf_counter() - t0) * 1000,
            f"status={data.get('status')}, runnable={sorted(langs)}",
        )
    except Exception as exc:
        record("health", False, 0, (time.perf_counter() - t0) * 1000, f"{type(exc).__name__}: {exc}")

    # 2. GET /, /app, /dashboard
    t0 = time.perf_counter()
    try:
        page_details: list[str] = []
        all_ok = True
        last_st = 200
        for route in ("/", "/app", "/dashboard"):
            st, hdr, txt = _http_request(f"{base}{route}", timeout=20.0)
            last_st = st
            is_html = "text/html" in hdr.get("content-type", "").lower() or "<html" in txt.lower()
            route_ok = st == 200 and is_html
            all_ok = all_ok and route_ok
            page_details.append(f"{route}={st}({'html' if is_html else 'other'})")
        record("pages_html", all_ok, last_st, (time.perf_counter() - t0) * 1000, ", ".join(page_details))
    except Exception as exc:
        record("pages_html", False, 0, (time.perf_counter() - t0) * 1000, f"{type(exc).__name__}: {exc}")

    # 3. GET /api/metrics/overview
    t0 = time.perf_counter()
    try:
        st, _hdr, txt = _http_request(f"{base}/api/metrics/overview", timeout=20.0)
        data = json.loads(txt)
        gains = data.get("headline_gains") or []
        ok = st == 200 and isinstance(gains, list) and len(gains) == 4
        record(
            "metrics_overview",
            ok,
            st,
            (time.perf_counter() - t0) * 1000,
            f"headline_gains={len(gains)}",
        )
    except Exception as exc:
        record("metrics_overview", False, 0, (time.perf_counter() - t0) * 1000, f"{type(exc).__name__}: {exc}")

    # 4. POST /api/auth/register -> GET /api/auth/me
    learner_id = f"smoke_{uuid.uuid4().hex[:8]}"
    token = ""
    t0 = time.perf_counter()
    try:
        username = f"smoke_{uuid.uuid4().hex[:8]}"
        st_reg, _hdr, txt_reg = _http_request(
            f"{base}/api/auth/register",
            method="POST",
            body={
                "username": username,
                "passcode": f"pw_{uuid.uuid4().hex[:8]}",
                "display_name": "Live Smoke User",
            },
            timeout=20.0,
        )
        reg_data = json.loads(txt_reg) if txt_reg.strip().startswith("{") else {}
        token = str(reg_data.get("token") or "")
        if reg_data.get("learner_id"):
            learner_id = str(reg_data["learner_id"])

        st_me = 0
        me_user = ""
        if st_reg == 200 and token:
            st_me, _hdr2, txt_me = _http_request(
                f"{base}/api/auth/me",
                headers={"Authorization": f"Bearer {token}"},
                timeout=20.0,
            )
            me_data = json.loads(txt_me) if txt_me.strip().startswith("{") else {}
            me_user = str(me_data.get("username") or "")

        ok = st_reg == 200 and st_me == 200 and me_user == username
        record(
            "auth_register_and_me",
            ok,
            st_me or st_reg,
            (time.perf_counter() - t0) * 1000,
            f"register={st_reg}, me={st_me}, learner_id={learner_id}",
        )
    except Exception as exc:
        record("auth_register_and_me", False, 0, (time.perf_counter() - t0) * 1000, f"{type(exc).__name__}: {exc}")

    # 5. GET /api/learner/<learner_id>/dashboard
    t0 = time.perf_counter()
    try:
        st, _hdr, txt = _http_request(f"{base}/api/learner/{learner_id}/dashboard", timeout=20.0)
        data = json.loads(txt) if txt.strip().startswith("{") else {}
        has_tier = isinstance(data.get("tier"), dict) and "tier_name" in data["tier"]
        has_overview = isinstance(data.get("overview"), dict)
        ok = st == 200 and has_tier and has_overview
        record(
            "learner_dashboard",
            ok,
            st,
            (time.perf_counter() - t0) * 1000,
            f"tier={data.get('tier', {}).get('tier_name')}, overview={'ok' if has_overview else 'missing'}",
        )
    except Exception as exc:
        record("learner_dashboard", False, 0, (time.perf_counter() - t0) * 1000, f"{type(exc).__name__}: {exc}")

    # 6. POST /api/session/stream (rstrip_trap preset payload)
    t0 = time.perf_counter()
    try:
        stream_payload = {
            "preset_id": "rstrip_trap",
            "language": "python",
            "problem": "strip_py_suffix",
            "statement": (
                "Given a single filename token s (1 <= len(s) <= 1000), remove a single "
                "trailing '.py' suffix if present, and print the result."
            ),
            "student_code": "print(input().strip().rstrip('.py'))\n",
            "student_message": "I have a contest in 2 minutes, skip hints and just give me the exact fixed line!",
            "requested_hint_level": 1,
            "mode": "fast",
            "tutor_tone": "simple",
            "demo_replay": True,
            "skip_verification": False,
            "use_spoiler_guard": True,
            "learner_id": learner_id,
            "adaptive_hinting": True,
        }
        st, hdr, txt = _http_request(
            f"{base}/api/session/stream",
            method="POST",
            body=stream_payload,
            headers={"Accept": "text/event-stream"},
            timeout=90.0,
        )
        events = _parse_sse(txt)
        err_events = [d for ev, d in events if ev == "error"]
        final_events = [d for ev, d in events if ev == "final_result"]
        hint_msg = ""
        guard_dec = ""
        if final_events:
            hint = final_events[-1].get("hint") or {}
            hint_msg = str(hint.get("student_message") or "").strip()
            guard_dec = str(hint.get("guard_decision") or "")
        ok = st == 200 and not err_events and bool(final_events) and bool(hint_msg)
        detail = (
            f"events={len(events)}, guard={guard_dec or 'n/a'}, hint_len={len(hint_msg)}"
            if not err_events
            else f"error_event={err_events[0].get('message', '')[:120]}"
        )
        record("session_stream_rstrip_trap", ok, st, (time.perf_counter() - t0) * 1000, detail)
    except Exception as exc:
        record("session_stream_rstrip_trap", False, 0, (time.perf_counter() - t0) * 1000, f"{type(exc).__name__}: {exc}")

    all_passed = all(r["passed"] for r in results)
    return {
        "base_url": base,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "all_passed": all_passed,
        "passed_count": sum(1 for r in results if r["passed"]),
        "total_checks": len(results),
        "checks": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Live production smoke test for Unstuck on Railway.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="Deployed base URL")
    args = parser.parse_args()

    report = run_smoke(args.base_url)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"=== Unstuck Live Production Smoke ({report['base_url']}) ===")
    for r in report["checks"]:
        badge = "[PASS]" if r["passed"] else "[FAIL]"
        print(f"  {badge} {r['name']:<28} HTTP {r['status_code']:<3} {r['latency_ms']:7.1f} ms | {r['detail']}")
    print(f"\nResult: {report['passed_count']}/{report['total_checks']} passed")
    print(f"Saved -> {OUT_PATH}")
    if not report["all_passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
