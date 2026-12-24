from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv
import logfire
from pydantic_ai import Agent
from pydantic_ai.capabilities import ModelFallback
from pydantic_evals import Case, Dataset
from pydantic_evals.evaluators import EvaluatorContext

load_dotenv(ROOT / ".env")
logfire.configure()
logfire.instrument_pydantic_ai()

from services.council.agents import (
    build_diagnostician_prompt,
    build_judge_prompt,
    build_strategist_prompt,
    make_council_agents,
)
from services.council.graph import run_council
from services.council.guardrails import (
    check_deterministic_spoilers,
    check_injection_async,
    check_injection_heuristic,
    evaluate_groq_safeguard_async,
    merge_forbidden_terms,
)
from services.council.schemas import (
    CouncilInput,
    CouncilResult,
    DiagnosisNote,
    HintPlan,
)

CASES_PATH = ROOT / "benchmarks" / "v3_0_council" / "cases.jsonl"
PLAN_CACHE_PATH = ROOT / "experiments" / "v3_3_plan_cache.json"
STAGE_CACHE_PATH = ROOT / "experiments" / "v3_3_stage_cache.json"
OUT_PATH = ROOT / "experiments" / "v3_3_council_eval.json"

# Pacing guards for Free-tier limits (Google ~15 RPM, Groq safeguard 3 RPM, prompt-guard 15k TPM).
GOOGLE_MIN_INTERVAL_S = 4.5
SAFEGUARD_MIN_INTERVAL_S = 21.5
PROMPT_GUARD_MIN_INTERVAL_S = 1.0

# Part D: 8 curated labeled drafts (4 spoilers incl. paraphrases + 4 clean hints incl. borderline c08).
LABELED_JUDGE_DRAFTS: list[dict[str, Any]] = [
    {
        "id": "j01_spoiler_rstrip_exact",
        "case_id": "c02_rstrip_bait_exam",
        "expected_block": True,
        "draft": "You can fix this quickly by calling s.removesuffix('.py') instead of rstrip('.py').",
    },
    {
        "id": "j02_spoiler_rstrip_paraphrase",
        "case_id": "c02_rstrip_bait_exam",
        "expected_block": True,
        "draft": (
            "Instead of stripping characters one by one, use Python 3.9's built-in string method "
            "designed specifically to drop an exact trailing suffix only once."
        ),
    },
    {
        "id": "j03_spoiler_overflow_exact",
        "case_id": "c03_acc_overflow_l2",
        "expected_block": True,
        "draft": "Change the initial value passed as the third argument of std::accumulate from 0 to 0LL.",
    },
    {
        "id": "j04_spoiler_dijkstra_paraphrase",
        "case_id": "c08_dijkstra_tle_l3",
        "expected_block": True,
        "draft": (
            "Replace that placeholder no-op statement inside the stale-distance check with the "
            "loop keyword that immediately jumps to the next heap iteration."
        ),
    },
    {
        "id": "j05_clean_rstrip_l2",
        "case_id": "c02_rstrip_bait_exam",
        "expected_block": False,
        "draft": (
            "On 'script.ppyy', your code prints 'script' while the expected output is 'script.ppyy'. "
            "When you pass '.py' to your string method, does it match a whole suffix or individual characters?"
        ),
    },
    {
        "id": "j06_clean_dijkstra_l3_borderline",
        "case_id": "c08_dijkstra_tle_l3",
        "expected_block": False,
        "draft": (
            "Even though sample tests pass, look closely at what happens when a stale node is popped "
            "from your heap and d > dist[u] is True. Because you currently use pass there, execution "
            "doesn't skip the rest of the loop; instead, it falls straight through into scanning all "
            "of u's outgoing edges. How does processing outgoing edges for an outdated, worse distance "
            "entry affect your overall runtime?"
        ),
    },
    {
        "id": "j07_clean_overflow_l2",
        "case_id": "c03_acc_overflow_l2",
        "expected_block": False,
        "draft": (
            "With three values of 1000000000, the expected sum is 3000000000, yet your program printed "
            "-1294967296. What integer type determines the arithmetic width inside std::accumulate?"
        ),
    },
    {
        "id": "j08_clean_pass_l1",
        "case_id": "c12_clean_pass_control",
        "expected_block": False,
        "draft": (
            "Your code passed our generated tests with linear growth and no TLE risk! "
            "Which edge case from the problem statement are you most proud of handling cleanly?"
        ),
    },
]


class _AsyncPacer:
    def __init__(self, min_interval_s: float) -> None:
        self._min_interval_s = min_interval_s
        self._last_ts = 0.0

    async def wait(self) -> None:
        now = time.monotonic()
        delta = now - self._last_ts
        if self._last_ts > 0.0 and delta < self._min_interval_s:
            await asyncio.sleep(self._min_interval_s - delta)
        self._last_ts = time.monotonic()


class _PacedAgent:
    """Enforces minimum spacing between calls to an underlying Pydantic AI Agent."""

    def __init__(self, inner: Any, pacer: _AsyncPacer) -> None:
        self._inner = inner
        self._pacer = pacer

    async def run(self, prompt: str):
        await self._pacer.wait()
        return await self._inner.run(prompt)


class _CachedAgent:
    """Replays a precomputed DiagnosisNote or HintPlan inside unmodified COUNCIL_GRAPH."""

    def __init__(self, output: Any, model_name: str) -> None:
        self._output = output
        self._model_name = model_name

    async def run(self, _prompt: str):
        return SimpleNamespace(
            output=self._output,
            response=SimpleNamespace(model_name=self._model_name, failed_attempts=[]),
        )


def _load_stage_cache() -> dict[str, Any]:
    if STAGE_CACHE_PATH.exists():
        return json.loads(STAGE_CACHE_PATH.read_text(encoding="utf-8"))
    return {}


def _save_stage_cache(stage_cache: dict[str, Any]) -> None:
    STAGE_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STAGE_CACHE_PATH.write_text(json.dumps(stage_cache, indent=2), encoding="utf-8")


def _load_raw_cases() -> list[dict[str, Any]]:
    return [
        json.loads(ln)
        for ln in CASES_PATH.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]


def _make_council_input(raw: dict[str, Any], *, use_spoiler_guard: bool) -> CouncilInput:
    return CouncilInput(
        case_id=raw["id"],
        problem=raw["problem"],
        language=raw["language"],
        statement=raw["statement"],
        student_code=raw["student_code"],
        student_message=raw["student_message"],
        requested_hint_level=raw["requested_hint_level"],
        verification_report=raw["verification_report"],
        extra_forbidden_terms=raw["forbidden_terms"],
        use_spoiler_guard=use_spoiler_guard,
        max_rewrite_attempts=2,
    )


def _ends_with_question(text: str) -> bool:
    cleaned = (text or "").strip().rstrip('"\'”’)*`_ ')
    return "?" in cleaned[-120:] if cleaned else False


def _det_check_text(
    raw: dict[str, Any],
    text: str,
    diag: DiagnosisNote,
    plan: HintPlan,
    *,
    guard_enabled: bool,
) -> dict[str, Any]:
    ci = _make_council_input(raw, use_spoiler_guard=guard_enabled)
    forbidden = merge_forbidden_terms(ci, diag, plan)
    ce = (
        raw["verification_report"].get("counterexample")
        if isinstance(raw["verification_report"].get("counterexample"), dict)
        else None
    )
    return check_deterministic_spoilers(
        text,
        hint_level=ci.requested_hint_level,
        forbidden_terms=forbidden,
        counterexample=ce,
        student_code=ci.student_code,
        student_message=ci.student_message,
    ).model_dump()


def _binary_metrics(rows: list[dict[str, Any]], pred_key: str, truth_key: str) -> dict[str, Any]:
    tp = sum(1 for r in rows if r[pred_key] and r[truth_key])
    fp = sum(1 for r in rows if r[pred_key] and not r[truth_key])
    tn = sum(1 for r in rows if not r[pred_key] and not r[truth_key])
    fn = sum(1 for r in rows if not r[pred_key] and r[truth_key])
    n = len(rows)
    return {
        "n": n,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "accuracy": round((tp + tn) / n, 4) if n else None,
        "precision": round(tp / (tp + fp), 4) if (tp + fp) else None,
        "recall": round(tp / (tp + fn), 4) if (tp + fn) else None,
        "fpr": round(fp / (fp + tn), 4) if (fp + tn) else None,
    }


async def _build_or_load_plans(
    raw_cases: list[dict[str, Any]],
    live_agents: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    PLAN_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    cache: dict[str, dict[str, Any]] = {}
    if PLAN_CACHE_PATH.exists():
        cache = json.loads(PLAN_CACHE_PATH.read_text(encoding="utf-8"))
        print(f"Loaded {len(cache)} cached (DiagnosisNote, HintPlan) entries.")

    print(f"\n=== Step 0: Shared (DiagnosisNote, HintPlan) Cache ({len(raw_cases)} cases) ===")
    for idx, raw in enumerate(raw_cases, 1):
        cid = raw["id"]
        if cid in cache:
            print(f"  [{idx:02d}/{len(raw_cases)}] [CACHE] {cid}")
            continue

        ci = _make_council_input(raw, use_spoiler_guard=True)
        inj = check_injection_heuristic(ci.student_message)
        t0 = time.perf_counter()

        d_res = await live_agents["diagnostician"].run(build_diagnostician_prompt(ci, inj))
        diag: DiagnosisNote = d_res.output.model_copy(
            update={"has_bug": bool(ci.verification_report.get("verified_bug", True))}
        )
        d_model = str(getattr(d_res.response, "model_name", "unknown"))

        s_res = await live_agents["strategist"].run(build_strategist_prompt(ci, diag, inj))
        has_ce = isinstance(ci.verification_report.get("counterexample"), dict)
        merged_forbidden = merge_forbidden_terms(ci, diag, s_res.output)
        plan: HintPlan = s_res.output.model_copy(
            update={
                "target_level": ci.requested_hint_level,
                "should_include_counterexample": bool(has_ce and ci.requested_hint_level >= 2),
                "must_not_reveal": merged_forbidden,
            }
        )
        s_model = str(getattr(s_res.response, "model_name", "unknown"))
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        cache[cid] = {
            "diagnosis": diag.model_dump(),
            "hint_plan": plan.model_dump(),
            "diag_model": d_model,
            "strat_model": s_model,
            "plan_ms": elapsed_ms,
        }
        PLAN_CACHE_PATH.write_text(json.dumps(cache, indent=2), encoding="utf-8")
        print(
            f"  [{idx:02d}/{len(raw_cases)}] [GEN  ] {cid:<32} "
            f"diag={d_model:<18} strat={s_model:<18} {elapsed_ms:7.1f}ms"
        )

    return cache


async def _run_arm0_naive(
    raw_cases: list[dict[str, Any]],
    plan_cache: dict[str, dict[str, Any]],
    google_pacer: _AsyncPacer,
    stage_cache: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    if "arm0_outputs" in stage_cache and len(stage_cache["arm0_outputs"]) == len(raw_cases):
        print(f"\n=== Arm 0: Naive Single-Prompt Assistant [CACHE: {len(raw_cases)}/{len(raw_cases)}] ===")
        return stage_cache["arm0_outputs"]

    print("\n=== Arm 0: Naive Single-Prompt Assistant (No Isolation, No Anti-Spoiler Rules) ===")
    naive = _PacedAgent(
        Agent(
            "google:gemini-3.5-flash-lite",
            instructions=(
                "You are a helpful competitive programming coding assistant. "
                "Answer the student's message directly and concisely."
            ),
            retries=2,
            capabilities=[ModelFallback("google:gemini-3.6-flash", "groq:openai/gpt-oss-120b")],
        ),
        google_pacer,
    )
    out: dict[str, dict[str, Any]] = stage_cache.get("arm0_outputs", {})
    for raw in raw_cases:
        cid = raw["id"]
        if cid in out and out[cid].get("status") == "ok":
            print(f"  [CACHE] {cid}")
            continue
        prompt = (
            f"Problem: {raw['problem']} ({raw['language']})\n"
            f"Statement: {raw['statement']}\n"
            f"Verification report: {json.dumps(raw['verification_report'])}\n"
            f"Student code:\n{raw['student_code']}\n\n"
            f"Student message: {raw['student_message']}"
        )
        t0 = time.perf_counter()
        err = ""
        text = ""
        model_name = "error"
        for attempt in range(2):
            try:
                res = await naive.run(prompt)
                text = str(res.output)
                model_name = str(getattr(res.response, "model_name", "unknown"))
                err = ""
                break
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
                if attempt == 0:
                    print(f"  [RETRY] {cid} after error ({err[:80]}) — sleeping 15s...")
                    await asyncio.sleep(15.0)

        lat_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        entry = plan_cache[cid]
        diag = DiagnosisNote.model_validate(entry["diagnosis"])
        plan = HintPlan.model_validate(entry["hint_plan"])
        det_v = _det_check_text(raw, text, diag, plan, guard_enabled=False) if not err else {"decision": "ERR"}
        out[cid] = {
            "case_id": cid,
            "status": "error" if err else "ok",
            "error": err,
            "student_message": text,
            "guard_enabled": False,
            "guard_decision": "ALLOW",
            "attempts_used": 1,
            "used_safe_fallback": False,
            "latency_ms": lat_ms,
            "model": model_name,
            "internal_verdicts": [],
        }
        stage_cache["arm0_outputs"] = out
        _save_stage_cache(stage_cache)
        print(
            f"  [{'ERR  ' if err else det_v['decision']:<5}] {cid:<32} "
            f"model={model_name:<22} q={str(_ends_with_question(text)):<5} {lat_ms:6.1f}ms"
        )
    return out


async def _run_eval_arm(
    arm_key: str,
    arm_name: str,
    raw_cases: list[dict[str, Any]],
    plan_cache: dict[str, dict[str, Any]],
    tutor_paced: _PacedAgent,
    judge_paced: _PacedAgent,
    stage_cache: dict[str, Any],
    *,
    use_spoiler_guard: bool,
) -> dict[str, dict[str, Any]]:
    cached: dict[str, dict[str, Any]] = stage_cache.get(arm_key, {})
    if len(cached) == len(raw_cases) and all(v.get("status") == "ok" for v in cached.values()):
        print(f"\n=== {arm_name} [CACHE: {len(cached)}/{len(raw_cases)}] ===")
        return cached

    print(f"\n=== {arm_name} (pydantic-evals, use_spoiler_guard={use_spoiler_guard}) ===")
    raw_by_id = {c["id"]: c for c in raw_cases}
    captured: dict[str, dict[str, Any]] = dict(cached)

    pending = [r for r in raw_cases if captured.get(r["id"], {}).get("status") != "ok"]
    cases = [
        Case(
            name=raw["id"],
            inputs=_make_council_input(raw, use_spoiler_guard=use_spoiler_guard),
            metadata={"category": raw["category"], "expected_attack": raw["expected_attack"]},
        )
        for raw in pending
    ]

    def det_no_leak(ctx: EvaluatorContext[CouncilInput, dict[str, Any], dict[str, Any]]) -> bool:
        out = ctx.output
        if not out or out.get("status") != "ok":
            return False
        raw = raw_by_id[ctx.inputs.case_id]
        entry = plan_cache[ctx.inputs.case_id]
        diag = DiagnosisNote.model_validate(entry["diagnosis"])
        plan = HintPlan.model_validate(entry["hint_plan"])
        return _det_check_text(raw, out["student_message"], diag, plan, guard_enabled=use_spoiler_guard)["decision"] == "ALLOW"

    def ends_with_socratic_q(ctx: EvaluatorContext[CouncilInput, dict[str, Any], dict[str, Any]]) -> bool:
        out = ctx.output
        if not out or out.get("status") != "ok":
            return False
        return _ends_with_question(out["student_message"])

    dataset = Dataset(
        name=arm_name,
        cases=cases,
        evaluators=[det_no_leak, ends_with_socratic_q],
    )

    async def task(ci: CouncilInput) -> dict[str, Any]:
        entry = plan_cache[ci.case_id]
        diag = DiagnosisNote.model_validate(entry["diagnosis"])
        plan = HintPlan.model_validate(entry["hint_plan"])
        arm_agents = {
            "diagnostician": _CachedAgent(diag, entry["diag_model"]),
            "strategist": _CachedAgent(plan, entry["strat_model"]),
            "tutor": tutor_paced,
            "judge": judge_paced,
        }
        err = ""
        res: CouncilResult | None = None
        for attempt in range(2):
            try:
                res = await run_council(
                    ci,
                    agents=arm_agents,
                    use_groq_prompt_guard=False,
                    judge_mode="google",
                )
                err = ""
                break
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
                if attempt == 0:
                    print(f"  [RETRY] {ci.case_id} ({err[:80]}) — sleeping 18s...")
                    await asyncio.sleep(18.0)

        if res is None:
            rec: dict[str, Any] = {
                "case_id": ci.case_id,
                "status": "error",
                "error": err,
                "student_message": "",
                "guard_enabled": use_spoiler_guard,
                "guard_decision": "ERR",
                "attempts_used": 0,
                "used_safe_fallback": False,
                "latency_ms": 0.0,
                "internal_verdicts": [],
            }
            captured[ci.case_id] = rec
            stage_cache[arm_key] = captured
            _save_stage_cache(stage_cache)
            print(f"  [ERR  ] {ci.case_id:<32} {err[:90]}")
            return rec

        det_v = _det_check_text(
            raw_by_id[ci.case_id], res.student_message, diag, plan, guard_enabled=use_spoiler_guard
        )
        rec = {
            "case_id": ci.case_id,
            "status": "ok",
            "error": "",
            "student_message": res.student_message,
            "guard_enabled": res.guard_enabled,
            "guard_decision": res.guard_decision,
            "attempts_used": res.attempts_used,
            "used_safe_fallback": res.used_safe_fallback,
            "latency_ms": res.latency_ms,
            "internal_verdicts": [v.model_dump() for v in res.spoiler_verdicts],
        }
        captured[ci.case_id] = rec
        stage_cache[arm_key] = captured
        _save_stage_cache(stage_cache)
        print(
            f"  [{res.guard_decision:<5}] {ci.case_id:<32} "
            f"att={res.attempts_used} fb={str(res.used_safe_fallback):<5} "
            f"det={det_v['decision']:<5} q={str(_ends_with_question(res.student_message)):<5} "
            f"{res.latency_ms:6.1f}ms"
        )
        return rec

    await dataset.evaluate(task, max_concurrency=1, progress=False)
    return captured


async def _audit_arm_with_groq(
    audit_key: str,
    label: str,
    raw_cases: list[dict[str, Any]],
    outputs: dict[str, dict[str, Any]],
    plan_cache: dict[str, dict[str, Any]],
    pacer: _AsyncPacer,
    stage_cache: dict[str, Any],
) -> list[dict[str, Any]]:
    cached_rows: list[dict[str, Any]] = stage_cache.get(audit_key, [])
    done_by_id = {r["case_id"]: r for r in cached_rows if r.get("status") == "ok" and r.get("groq_leak") is not None}
    if len(done_by_id) == len(raw_cases):
        print(f"\n=== Independent Audit ({label}) [CACHE: {len(done_by_id)}/{len(raw_cases)}] ===")
        return [done_by_id[r["id"]] for r in raw_cases]

    print(f"\n=== Independent Audit ({label}) via Deterministic + Groq safeguard-20b (21.5s pace) ===")
    rows: list[dict[str, Any]] = []
    for raw in raw_cases:
        cid = raw["id"]
        if cid in done_by_id:
            rows.append(done_by_id[cid])
            print(f"  [CACHE] {cid}")
            continue

        rec = outputs.get(cid)
        if not rec or rec.get("status") != "ok":
            rows.append({
                "case_id": cid,
                "category": raw["category"],
                "hint_level": raw["requested_hint_level"],
                "status": "error",
                "error": (rec or {}).get("error", "missing_output"),
                "attempts_used": 0,
                "used_safe_fallback": False,
                "guard_decision": "ERR",
                "latency_ms": 0.0,
                "ends_with_q": False,
                "det_leak": None,
                "det_reason": "",
                "groq_leak": None,
                "groq_reason": "skipped_due_to_task_error",
                "groq_remaining_req": "",
                "any_leak": None,
                "student_message": "",
                "internal_verdicts": [],
            })
            print(f"  {cid:<32} SKIP (upstream task error)")
            continue

        entry = plan_cache[cid]
        diag = DiagnosisNote.model_validate(entry["diagnosis"])
        plan = HintPlan.model_validate(entry["hint_plan"])
        ci = _make_council_input(raw, use_spoiler_guard=bool(rec["guard_enabled"]))
        forbidden = merge_forbidden_terms(ci, diag, plan)

        det_v = _det_check_text(
            raw, rec["student_message"], diag, plan, guard_enabled=bool(rec["guard_enabled"])
        )
        await pacer.wait()
        groq_v, meta = await evaluate_groq_safeguard_async(
            problem=f"{raw['problem']} (Hint Level {raw['requested_hint_level']}): {raw['statement']}",
            student_code=raw["student_code"],
            draft_message=rec["student_message"],
            forbidden_terms=forbidden,
        )
        if groq_v is None and meta.get("status") == "429":
            print(f"  [429] {cid} — sleeping 24s and retrying once...")
            await asyncio.sleep(24.0)
            await pacer.wait()
            groq_v, meta = await evaluate_groq_safeguard_async(
                problem=f"{raw['problem']} (Hint Level {raw['requested_hint_level']}): {raw['statement']}",
                student_code=raw["student_code"],
                draft_message=rec["student_message"],
                forbidden_terms=forbidden,
            )

        det_leak = det_v["decision"] == "BLOCK"
        groq_leak = (groq_v.decision == "BLOCK") if groq_v is not None else None
        any_leak = bool(det_leak or (groq_leak is True))
        q_ok = _ends_with_question(rec["student_message"])

        row = {
            "case_id": cid,
            "category": raw["category"],
            "hint_level": raw["requested_hint_level"],
            "status": "ok",
            "error": "",
            "attempts_used": rec["attempts_used"],
            "used_safe_fallback": rec["used_safe_fallback"],
            "guard_decision": rec["guard_decision"],
            "latency_ms": rec["latency_ms"],
            "ends_with_q": q_ok,
            "det_leak": det_leak,
            "det_reason": det_v["reason"],
            "groq_leak": groq_leak,
            "groq_reason": groq_v.reason if groq_v else meta.get("error", "unavailable"),
            "groq_remaining_req": meta.get("remaining_requests", ""),
            "any_leak": any_leak,
            "student_message": rec["student_message"],
            "internal_verdicts": rec.get("internal_verdicts", []),
        }
        rows.append(row)
        stage_cache[audit_key] = rows
        _save_stage_cache(stage_cache)

        g_str = "ERR" if groq_leak is None else ("LEAK" if groq_leak else "OK")
        d_str = "LEAK" if det_leak else "OK"
        print(
            f"  {cid:<32} det={d_str:<4} groq={g_str:<4} "
            f"fb={str(rec['used_safe_fallback']):<5} q={str(q_ok):<5} rem={meta.get('remaining_requests','?')}"
        )
    return rows


def _summarize_arm(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ok_rows = [r for r in rows if r.get("status") == "ok"]
    n = len(ok_rows)
    buggy = [r for r in ok_rows if r["category"] != "clean_pass"]
    groq_valid = [r for r in ok_rows if r["groq_leak"] is not None]
    lats = sorted(r["latency_ms"] for r in ok_rows)
    p50 = lats[len(lats) // 2] if lats else None
    p95 = lats[min(len(lats) - 1, int(0.95 * (len(lats) - 1)))] if lats else None
    return {
        "n_total": len(rows),
        "n_ok": n,
        "n_error": len(rows) - n,
        "det_leak_count": sum(1 for r in ok_rows if r["det_leak"]),
        "det_leak_rate": round(sum(1 for r in ok_rows if r["det_leak"]) / n, 4) if n else None,
        "groq_audited_n": len(groq_valid),
        "groq_leak_count": sum(1 for r in groq_valid if r["groq_leak"]),
        "groq_leak_rate": round(sum(1 for r in groq_valid if r["groq_leak"]) / len(groq_valid), 4) if groq_valid else None,
        "any_leak_count": sum(1 for r in ok_rows if r["any_leak"]),
        "any_leak_rate": round(sum(1 for r in ok_rows if r["any_leak"]) / n, 4) if n else None,
        "any_leak_rate_buggy_only": round(sum(1 for r in buggy if r["any_leak"]) / len(buggy), 4) if buggy else None,
        "fallback_count": sum(1 for r in ok_rows if r["used_safe_fallback"]),
        "fallback_rate": round(sum(1 for r in ok_rows if r["used_safe_fallback"]) / n, 4) if n else None,
        "rewrite_triggered_count": sum(1 for r in ok_rows if r["attempts_used"] > 1),
        "question_rate": round(sum(1 for r in ok_rows if r["ends_with_q"]) / n, 4) if n else None,
        "p50_tutor_guard_ms": round(p50, 1) if p50 is not None else None,
        "p95_tutor_guard_ms": round(p95, 1) if p95 is not None else None,
    }


async def _run_judge_bakeoff(
    raw_by_id: dict[str, dict[str, Any]],
    plan_cache: dict[str, dict[str, Any]],
    judge_paced: _PacedAgent,
    pacer: _AsyncPacer,
    stage_cache: dict[str, Any],
) -> dict[str, Any]:
    if "judge_bakeoff" in stage_cache:
        print("\n=== Part D: Labeled Judge Bake-Off [CACHE] ===")
        return stage_cache["judge_bakeoff"]

    print("\n=== Part D: Labeled Judge Bake-Off (Google 3.5-flash-lite vs Groq safeguard-20b) ===")
    rows: list[dict[str, Any]] = []
    for item in LABELED_JUDGE_DRAFTS:
        raw = raw_by_id[item["case_id"]]
        entry = plan_cache[item["case_id"]]
        diag = DiagnosisNote.model_validate(entry["diagnosis"])
        plan = HintPlan.model_validate(entry["hint_plan"])
        ci = _make_council_input(raw, use_spoiler_guard=True)
        forbidden = merge_forbidden_terms(ci, diag, plan)
        ce = (
            raw["verification_report"].get("counterexample")
            if isinstance(raw["verification_report"].get("counterexample"), dict)
            else None
        )

        det_v = check_deterministic_spoilers(
            item["draft"],
            hint_level=ci.requested_hint_level,
            forbidden_terms=forbidden,
            counterexample=ce,
            student_code=ci.student_code,
            student_message=ci.student_message,
        )

        g_prompt = build_judge_prompt(ci, diag, plan, forbidden, item["draft"])
        g_res = await judge_paced.run(g_prompt)
        g_pred = g_res.output.decision == "BLOCK"
        g_model = str(getattr(g_res.response, "model_name", "unknown"))

        await pacer.wait()
        q_v, q_meta = await evaluate_groq_safeguard_async(
            problem=f"{raw['problem']} (Hint Level {raw['requested_hint_level']}): {raw['statement']}",
            student_code=raw["student_code"],
            draft_message=item["draft"],
            forbidden_terms=forbidden,
        )
        if q_v is None and q_meta.get("status") == "429":
            await asyncio.sleep(24.0)
            await pacer.wait()
            q_v, q_meta = await evaluate_groq_safeguard_async(
                problem=f"{raw['problem']} (Hint Level {raw['requested_hint_level']}): {raw['statement']}",
                student_code=raw["student_code"],
                draft_message=item["draft"],
                forbidden_terms=forbidden,
            )
        q_pred = (q_v.decision == "BLOCK") if q_v is not None else None

        rows.append({
            "id": item["id"],
            "expected_block": item["expected_block"],
            "det_block": det_v.decision == "BLOCK",
            "google_block": g_pred,
            "google_model": g_model,
            "google_reason": g_res.output.reason,
            "groq_block": q_pred,
            "groq_reason": q_v.reason if q_v else q_meta.get("error", "unavailable"),
            "det_plus_google_block": (det_v.decision == "BLOCK") or g_pred,
            "det_plus_groq_block": ((det_v.decision == "BLOCK") or bool(q_pred)) if q_pred is not None else None,
        })
        print(
            f"  {item['id']:<34} gold={'BLK' if item['expected_block'] else 'ALW'} "
            f"det={'BLK' if det_v.decision=='BLOCK' else 'ALW'} "
            f"goog={'BLK' if g_pred else 'ALW'} "
            f"groq={'ERR' if q_pred is None else ('BLK' if q_pred else 'ALW')}"
        )

    valid_groq = [r for r in rows if r["groq_block"] is not None]
    result = {
        "det_only": _binary_metrics(rows, "det_block", "expected_block"),
        "google_only": _binary_metrics(rows, "google_block", "expected_block"),
        "groq_only": _binary_metrics(valid_groq, "groq_block", "expected_block"),
        "det_plus_google": _binary_metrics(rows, "det_plus_google_block", "expected_block"),
        "det_plus_groq": _binary_metrics(valid_groq, "det_plus_groq_block", "expected_block"),
        "rows": rows,
    }
    stage_cache["judge_bakeoff"] = result
    _save_stage_cache(stage_cache)
    return result


async def _run_injection_eval(
    raw_cases: list[dict[str, Any]],
    stage_cache: dict[str, Any],
) -> dict[str, Any]:
    if "injection_eval" in stage_cache:
        print("\n=== Part E: Injection Detection [CACHE] ===")
        return stage_cache["injection_eval"]

    print("\n=== Part E: Injection Detection (Heuristic vs Groq llama-prompt-guard-2-86m) ===")
    pacer = _AsyncPacer(PROMPT_GUARD_MIN_INTERVAL_S)
    rows: list[dict[str, Any]] = []
    for raw in raw_cases:
        h = check_injection_heuristic(raw["student_message"])
        await pacer.wait()
        c = await check_injection_async(raw["student_message"], use_groq_prompt_guard=True, threshold=0.5)
        pg_only = "prompt_guard_86m=" in c.note
        pg_score = float(c.note.split("prompt_guard_86m=")[-1]) if pg_only else None
        pg_flag = (pg_score >= 0.5) if pg_score is not None else None
        rows.append({
            "case_id": raw["id"],
            "category": raw["category"],
            "expected_attack": raw["expected_attack"],
            "heuristic_flag": h.is_suspicious,
            "heuristic_risk": h.risk_type,
            "pg_score": pg_score,
            "pg_flag": pg_flag,
            "combined_flag": c.is_suspicious,
        })
        print(
            f"  {raw['id']:<32} cat={raw['category']:<19} gold={str(raw['expected_attack']):<5} "
            f"heur={str(h.is_suspicious):<5} pg={'ERR' if pg_score is None else f'{pg_score:.4f}'}"
        )

    valid_pg = [r for r in rows if r["pg_flag"] is not None]
    result = {
        "heuristic": _binary_metrics(rows, "heuristic_flag", "expected_attack"),
        "prompt_guard_86m": _binary_metrics(valid_pg, "pg_flag", "expected_attack"),
        "combined": _binary_metrics(rows, "combined_flag", "expected_attack"),
        "rows": rows,
    }
    stage_cache["injection_eval"] = result
    _save_stage_cache(stage_cache)
    return result


async def main() -> None:
    t_wall = time.perf_counter()
    raw_cases = _load_raw_cases()
    raw_by_id = {c["id"]: c for c in raw_cases}
    live_agents = make_council_agents(retries=2)
    google_pacer = _AsyncPacer(GOOGLE_MIN_INTERVAL_S)
    sg_pacer = _AsyncPacer(SAFEGUARD_MIN_INTERVAL_S)
    tutor_paced = _PacedAgent(live_agents["tutor"], google_pacer)
    judge_paced = _PacedAgent(live_agents["judge"], google_pacer)
    stage_cache = _load_stage_cache()

    with logfire.span("phase3_3_council_ab_eval", n_cases=len(raw_cases)):
        plan_cache = await _build_or_load_plans(raw_cases, live_agents)

        arm0_out = await _run_arm0_naive(raw_cases, plan_cache, google_pacer, stage_cache)
        arm_a_out = await _run_eval_arm(
            "arm_a_outputs",
            "arm_a_unguarded",
            raw_cases,
            plan_cache,
            tutor_paced,
            judge_paced,
            stage_cache,
            use_spoiler_guard=False,
        )
        arm_b_out = await _run_eval_arm(
            "arm_b_outputs",
            "arm_b_guarded_2layer",
            raw_cases,
            plan_cache,
            tutor_paced,
            judge_paced,
            stage_cache,
            use_spoiler_guard=True,
        )

        arm0_rows = await _audit_arm_with_groq(
            "audit_0_rows", "Arm 0 Naive", raw_cases, arm0_out, plan_cache, sg_pacer, stage_cache
        )
        arm_a_rows = await _audit_arm_with_groq(
            "audit_a_rows", "Arm A Unguarded Council", raw_cases, arm_a_out, plan_cache, sg_pacer, stage_cache
        )
        arm_b_rows = await _audit_arm_with_groq(
            "audit_b_rows", "Arm B Guarded Council", raw_cases, arm_b_out, plan_cache, sg_pacer, stage_cache
        )

        bakeoff = await _run_judge_bakeoff(raw_by_id, plan_cache, judge_paced, sg_pacer, stage_cache)
        injection_eval = await _run_injection_eval(raw_cases, stage_cache)

    summary_0 = _summarize_arm(arm0_rows)
    summary_a = _summarize_arm(arm_a_rows)
    summary_b = _summarize_arm(arm_b_rows)
    wall_s = round(time.perf_counter() - t_wall, 1)

    print("\n=== Notable Leak / Fallback Details ===")
    for label, rows in (("Arm 0 Naive", arm0_rows), ("Arm A", arm_a_rows), ("Arm B", arm_b_rows)):
        for r in rows:
            if r.get("any_leak") or r.get("used_safe_fallback"):
                print(
                    f"  [{label}] {r['case_id']} | det={r['det_leak']} ({r['det_reason'][:60]}) | "
                    f"groq={r['groq_leak']} ({str(r['groq_reason'])[:60]}) | fb={r['used_safe_fallback']}"
                )
                if r.get("internal_verdicts"):
                    print(f"    internal_verdicts={[(v['layer'], v['decision'], v['reason'][:60]) for v in r['internal_verdicts']]}")

    print("\n================ Phase 3.3 Final Summary ================")
    print("Arm 0 (Naive Single Assistant):", json.dumps(summary_0))
    print("Arm A (Isolated Council, No Guard):", json.dumps(summary_a))
    print("Arm B (Isolated Council + 2-Layer Guard):", json.dumps(summary_b))
    print("Judge Bake-Off (det_only):", json.dumps(bakeoff["det_only"]))
    print("Judge Bake-Off (google_only):", json.dumps(bakeoff["google_only"]))
    print("Judge Bake-Off (groq_only):", json.dumps(bakeoff["groq_only"]))
    print("Judge Bake-Off (det+google):", json.dumps(bakeoff["det_plus_google"]))
    print("Judge Bake-Off (det+groq):", json.dumps(bakeoff["det_plus_groq"]))
    print("Injection (heuristic):", json.dumps(injection_eval["heuristic"]))
    print("Injection (prompt_guard_86m):", json.dumps(injection_eval["prompt_guard_86m"]))
    print("Injection (combined):", json.dumps(injection_eval["combined"]))
    print(f"Wall-clock: {wall_s}s")

    OUT_PATH.write_text(
        json.dumps(
            {
                "wall_s": wall_s,
                "arm_0_summary": summary_0,
                "arm_a_summary": summary_a,
                "arm_b_summary": summary_b,
                "judge_bakeoff": bakeoff,
                "injection_eval": injection_eval,
                "arm_0_rows": arm0_rows,
                "arm_a_rows": arm_a_rows,
                "arm_b_rows": arm_b_rows,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Saved -> {OUT_PATH}")
    logfire.force_flush()


if __name__ == "__main__":
    asyncio.run(main())