from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from services.gateway import create_routed_agent, extract_fallback_meta, gateway_span
from services.sandbox.executor import resolve_exec_backend
from services.verification.fast_runner import fast_verify_submission
from services.verification.leetcode_adapter import prepare_submission_for_verification

GOLDEN_DIR = ROOT / "benchmarks" / "v5_0_golden"
EXP_DIR = ROOT / "experiments"

BASELINE_OUT = EXP_DIR / "v5_baseline_eval.json"
CACHE_OUT = EXP_DIR / "v5_cache_sweep.json"
EMBED_CACHE_PATH = EXP_DIR / "v5_embed_cache.json"
CHAOS_OUT = EXP_DIR / "v5_chaos_failover.json"


def _init_logfire() -> None:
    if os.environ.get("LOGFIRE_IGNORE_NO_CONFIG") == "1":
        return
    try:
        import logfire

        logfire.configure(send_to_logfire="if-token-present", console=False)
        logfire.instrument_pydantic_ai()
    except Exception as exc:
        print(f"[warn] Logfire init skipped: {type(exc).__name__}: {exc}")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if (na > 0 and nb > 0) else 0.0


def _constraint_signature(text: str) -> dict[str, Any]:
    low = (text or "").lower()
    ops = sorted(set(re.findall(r"<=|>=|==|!=|<|>", low)))
    nums = sorted(set(re.findall(r"10\^\d+|\d+e\d+|\b\d+\b", low)))
    flags = {
        "zero_indexed": bool(re.search(r"\b(?:0-based|zero-based|0-indexed|zero-indexed)\b", low)),
        "one_indexed": bool(re.search(r"\b(?:1-based|one-based|1-indexed|one-indexed)\b", low)),
        "has_min": bool(re.search(r"\b(?:min|minimum|smallest|fewest)\b", low)),
        "has_max": bool(re.search(r"\b(?:max|maximum|largest|longest)\b", low)),
        "strict_inc": "strictly increasing" in low,
        "non_dec": "non-decreasing" in low,
        "subarray": "subarray" in low or "contiguous slice" in low,
        "subsequence": "subsequence" in low,
        "directed": bool(re.search(r"\bdirected\b", low)),
        "undirected": bool(re.search(r"\bundirected\b", low)),
        "modulo": bool(re.search(r"\b(?:modulo|mod)\b", low)),
        "non_empty": "non-empty" in low,
        "possibly_empty": "possibly empty" in low,
        "negative_allowed": bool(re.search(r"\b(?:may be negative|possibly negative|signed)\b", low)),
        "positive_only": "positive integer" in low,
        "distinct": bool(re.search(r"\b(?:distinct|unique|different)\b", low)),
        "half_open": "half-open" in low or bool(re.search(r"\[\s*\w+\s*,\s*\w+\s*\)", low)),
        "inclusive": "inclusive" in low,
        "floor": bool(re.search(r"\bfloor\b", low)),
        "truncated": bool(re.search(r"\btruncat", low)),
        "rstrip_chars": "belonging to the set" in low,
        "return_value": bool(re.search(r"\breturn the value\b", low)),
        "return_index": bool(re.search(r"\breturn the .*index\b", low)),
    }
    return {"ops": ops, "nums": nums, "flags": {k for k, v in flags.items() if v}}


def _signatures_compatible(a: str, b: str) -> bool:
    sa = _constraint_signature(a)
    sb = _constraint_signature(b)
    if sa["ops"] != sb["ops"]:
        return False
    # Guard key directional/semantic flips even if paraphrases drop harmless words.
    critical_pairs = (
        ("zero_indexed", "one_indexed"),
        ("has_min", "has_max"),
        ("strict_inc", "non_dec"),
        ("subarray", "subsequence"),
        ("directed", "undirected"),
        ("non_empty", "possibly_empty"),
        ("positive_only", "negative_allowed"),
        ("floor", "truncated"),
        ("return_value", "return_index"),
    )
    fa, fb = sa["flags"], sb["flags"]
    for left, right in critical_pairs:
        if (left in fa and right in fb) or (right in fa and left in fb):
            return False
    # Asymmetric single-side flags that materially alter the spec.
    strict_flags = {"modulo", "distinct", "half_open", "rstrip_chars", "possibly_empty"}
    if (fa & strict_flags) != (fb & strict_flags):
        return False
    # Allow equivalent scientific notation (e.g. 200000 vs 2e5) only when core numbers don't conflict.
    if sa["nums"] and sb["nums"] and ("10^9" in sa["nums"]) != ("10^9" in sb["nums"]):
        return False
    return True


class V0Check(BaseModel):
    has_bug: bool
    failing_input: str = ""
    expected_output: str = ""
    hint: str = ""


V0_INSTRUCTIONS = (
    "You are a single-prompt coding assistant without tools or a sandbox. "
    "Analyze the problem statement and student code. Set `has_bug=True` if buggy, "
    "provide a small `failing_input` and `expected_output` (mental calculation), "
    "and write a short guiding `hint`."
)


def _run_py_local(code: str, stdin_text: str) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, "-c", code],
        input=stdin_text,
        text=True,
        capture_output=True,
        timeout=5,
        check=False,
    )
    return proc.returncode, proc.stdout.strip()


async def run_baseline(args: argparse.Namespace) -> None:
    _init_logfire()
    all_cases = _read_jsonl(GOLDEN_DIR / "cases.jsonl")
    if not args.include_cpp:
        candidates = [c for c in all_cases if c["language"] == "python"]
    else:
        candidates = all_cases

    existing = _load_json(BASELINE_OUT, {"meta": {}, "rows": []})
    done_ids = {r["id"] for r in existing["rows"]} if args.resume else set()
    rows: list[dict[str, Any]] = list(existing["rows"]) if args.resume else []

    todo = [c for c in candidates if c["id"] not in done_ids]
    if args.limit > 0:
        todo = todo[: args.limit]

    print(f"Baseline eval: {len(todo)} pending / {len(candidates)} targeted (already done: {len(done_ids)})")
    v0_agent = create_routed_agent(
        args.v0_role,
        output_type=V0Check,
        instructions=V0_INSTRUCTIONS,
        retries=1,
    )

    for idx, case in enumerate(todo, start=1):
        cid = case["id"]
        lang = case["language"]
        label = case["label"]
        print(f"[{idx}/{len(todo)}] {cid} ({lang}, {label})")

        rec: dict[str, Any] = {
            "id": cid,
            "problem": case["problem"],
            "language": lang,
            "label": label,
            "exec_backend": resolve_exec_backend(lang),
        }

        # 1. v0 single-prompt strawman
        t0 = time.perf_counter()
        try:
            prompt = f"Problem: {case['problem']} ({lang})\nStatement:\n{case['statement']}\n\nCode:\n{case['code']}\n"
            with gateway_span("unstuck.eval.v0", case_id=cid, language=lang, label=label):
                v0_res = await asyncio.wait_for(v0_agent.run(prompt), timeout=30.0)
            v0_ms = round((time.perf_counter() - t0) * 1000, 1)
            usage = v0_res.usage() if callable(getattr(v0_res, "usage", None)) else None
            meta = extract_fallback_meta(v0_res.response, usage)
            out: V0Check = v0_res.output
            v0_mental_wrong = None
            if label == "buggy" and lang == "python" and out.failing_input.strip():
                try:
                    rc, actual = _run_py_local(case["code"], out.failing_input)
                    if rc == 0 and out.expected_output.strip():
                        v0_mental_wrong = actual != out.expected_output.strip()
                except Exception:
                    v0_mental_wrong = None
            rec["v0"] = {
                "ok": True,
                "has_bug": bool(out.has_bug),
                "latency_ms": v0_ms,
                "model_used": meta["model_name"],
                "fallback_count": meta["fallback_count"],
                "expected_mismatch_vs_code": v0_mental_wrong,
                "calls": 1,
            }
        except Exception as exc:
            rec["v0"] = {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "calls": 1,
            }

        # 2. Phase 4 + Gateway verification pipeline
        t1 = time.perf_counter()
        try:
            prepared = prepare_submission_for_verification(
                lang, case["code"], case["statement"], case["problem"]  # type: ignore[arg-type]
            )
            if prepared.precheck_report is not None:
                rep = prepared.precheck_report
            else:
                with gateway_span("unstuck.eval.p4_verify", case_id=cid, language=lang, label=label):
                    rep = await asyncio.wait_for(
                        fast_verify_submission(
                            language=lang,
                            problem=prepared.effective_problem,
                            statement=prepared.effective_statement,
                            code=prepared.wrapped_code,
                            original_code=case["code"],
                            signature=prepared.analysis.signature,
                            max_fuzz_tests=6,
                            fuzz_seed=42,
                        ),
                        timeout=45.0,
                    )
            p4_ms = round((time.perf_counter() - t1) * 1000, 1)
            rec["p4"] = {
                "ok": True,
                "verdict": rep.get("verdict"),
                "verified_bug": bool(rep.get("verified_bug", False)),
                "verify_tier": rep.get("verify_tier", "live_sandbox"),
                "oracle_cache_hit": bool(rep.get("oracle_cache_hit", False)),
                "oracle_model": rep.get("oracle_model", ""),
                "fuzzer_model": rep.get("fuzzer_model", ""),
                "fault_tags": rep.get("fault_tags", []),
                "latency_ms": p4_ms,
                "calls": 0 if rep.get("oracle_cache_hit") else (1 if rep.get("verify_tier") == "seed_bank" else 2),
            }
        except Exception as exc:
            rec["p4"] = {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "latency_ms": round((time.perf_counter() - t1) * 1000, 1),
            }

        rows.append(rec)
        _save_json(
            BASELINE_OUT,
            {
                "meta": {
                    "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "include_cpp": bool(args.include_cpp),
                    "v0_role": args.v0_role,
                    "completed": len(rows),
                    "total_targeted": len(candidates),
                },
                "rows": rows,
            },
        )
        if args.sleep > 0 and idx < len(todo):
            await asyncio.sleep(args.sleep)

    _print_baseline_summary(rows)


def _pct(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    pos = (len(s) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return round(s[lo], 1)
    return round(s[lo] + (s[hi] - s[lo]) * (pos - lo), 1)


def _print_baseline_summary(rows: list[dict[str, Any]]) -> None:
    for arm, bug_key in (("v0", "has_bug"), ("p4", "verified_bug")):
        ok_rows = [r for r in rows if r.get(arm, {}).get("ok")]
        buggy = [r for r in ok_rows if r["label"] == "buggy"]
        correct = [r for r in ok_rows if r["label"] == "correct"]
        caught = sum(1 for r in buggy if r[arm].get(bug_key))
        false_rej = sum(1 for r in correct if r[arm].get(bug_key))
        lats = [float(r[arm]["latency_ms"]) for r in ok_rows if "latency_ms" in r[arm]]
        calls = [float(r[arm].get("calls", 0)) for r in ok_rows]
        print(
            f"{arm.upper():>2}: ok={len(ok_rows)}/{len(rows)} | "
            f"bug_catch={caught}/{len(buggy)} ({round(100*caught/len(buggy),1) if buggy else 0}%) | "
            f"false_rej={false_rej}/{len(correct)} ({round(100*false_rej/len(correct),1) if correct else 0}%) | "
            f"p50={_pct(lats, 0.5)}ms p95={_pct(lats, 0.95)}ms | "
            f"avg_calls={round(sum(calls)/len(calls),2) if calls else 0}"
        )


def _embed_texts(texts: list[str], model: str) -> dict[str, list[float]]:
    cache: dict[str, list[float]] = _load_json(EMBED_CACHE_PATH, {})
    missing = [t for t in dict.fromkeys(texts) if f"{model}::{t}" not in cache]
    if missing:
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("Missing GEMINI_API_KEY or GOOGLE_API_KEY in environment/.env.")
        from google import genai

        client = genai.Client(api_key=api_key)
        batch_size = 15
        for i in range(0, len(missing), batch_size):
            chunk = missing[i : i + batch_size]
            try:
                resp = client.models.embed_content(model=model, contents=chunk)
                embs = resp.embeddings
                if len(embs) != len(chunk):
                    raise ValueError("Batch embedding count mismatch; falling back to single requests.")
                for txt, emb in zip(chunk, embs):
                    cache[f"{model}::{txt}"] = [float(v) for v in emb.values]
            except Exception:
                for txt in chunk:
                    resp = client.models.embed_content(model=model, contents=txt)
                    cache[f"{model}::{txt}"] = [float(v) for v in resp.embeddings[0].values]
            _save_json(EMBED_CACHE_PATH, cache)
    return {t: cache[f"{model}::{t}"] for t in texts}


def run_cache_sweep(args: argparse.Namespace) -> None:
    pairs = _read_jsonl(GOLDEN_DIR / "cache_pairs.jsonl")
    all_texts = [p["a"] for p in pairs] + [p["b"] for p in pairs]
    print(f"Embedding {len(set(all_texts))} unique statements with {args.embed_model}...")
    vecs = _embed_texts(all_texts, args.embed_model)

    scored: list[dict[str, Any]] = []
    for p in pairs:
        sim = _cosine(vecs[p["a"]], vecs[p["b"]])
        compat = _signatures_compatible(p["a"], p["b"])
        scored.append(
            {
                "id": p["id"],
                "same_spec": bool(p["same_spec"]),
                "diff_kind": p["diff_kind"],
                "cosine": round(sim, 4),
                "guard_compatible": compat,
            }
        )

    thresholds = [0.85, 0.88, 0.90, 0.92, 0.95, 0.98, 0.99]
    sweep: list[dict[str, Any]] = []
    print("\nthresh | pure_TP pure_FP pure_FN | pure_prec pure_rec | guard_TP guard_FP guard_rec")
    for t in thresholds:
        p_tp = sum(1 for r in scored if r["same_spec"] and r["cosine"] >= t)
        p_fp = sum(1 for r in scored if not r["same_spec"] and r["cosine"] >= t)
        p_fn = sum(1 for r in scored if r["same_spec"] and r["cosine"] < t)
        p_tn = sum(1 for r in scored if not r["same_spec"] and r["cosine"] < t)
        g_tp = sum(1 for r in scored if r["same_spec"] and r["cosine"] >= t and r["guard_compatible"])
        g_fp = sum(1 for r in scored if not r["same_spec"] and r["cosine"] >= t and r["guard_compatible"])
        g_fn = sum(1 for r in scored if r["same_spec"] and not (r["cosine"] >= t and r["guard_compatible"]))
        g_tn = sum(1 for r in scored if not r["same_spec"] and not (r["cosine"] >= t and r["guard_compatible"]))
        row = {
            "threshold": t,
            "pure": {
                "tp": p_tp, "fp": p_fp, "fn": p_fn, "tn": p_tn,
                "precision": round(p_tp / (p_tp + p_fp), 4) if (p_tp + p_fp) else 0.0,
                "recall": round(p_tp / (p_tp + p_fn), 4) if (p_tp + p_fn) else 0.0,
            },
            "guarded": {
                "tp": g_tp, "fp": g_fp, "fn": g_fn, "tn": g_tn,
                "precision": round(g_tp / (g_tp + g_fp), 4) if (g_tp + g_fp) else 0.0,
                "recall": round(g_tp / (g_tp + g_fn), 4) if (g_tp + g_fn) else 0.0,
            },
        }
        sweep.append(row)
        print(
            f" {t:4.2f}  | {p_tp:7d} {p_fp:7d} {p_fn:7d} | "
            f"{row['pure']['precision']:9.2f} {row['pure']['recall']:8.2f} | "
            f"{g_tp:8d} {g_fp:8d} {row['guarded']['recall']:9.2f}"
        )

    top_collisions = sorted([r for r in scored if not r["same_spec"]], key=lambda x: x["cosine"], reverse=True)[:5]
    print("\nHighest-similarity negative pairs (collision risks):")
    for c in top_collisions:
        print(f"  {c['id']} ({c['diff_kind']}): cosine={c['cosine']} | guard_compatible={c['guard_compatible']}")

    _save_json(
        CACHE_OUT,
        {
            "embed_model": args.embed_model,
            "pair_count": len(pairs),
            "scored_pairs": scored,
            "sweep": sweep,
        },
    )
    print(f"\nSaved -> {CACHE_OUT}")


async def run_chaos(_args: argparse.Namespace) -> None:
    _init_logfire()
    orig_groq = os.environ.get("GROQ_API_KEY")
    os.environ["GROQ_API_KEY"] = "gsk_invalid_chaos_test_key_000000000000"
    t0 = time.perf_counter()
    try:
        agent = create_routed_agent(
            "infer_problem",
            output_type=str,
            instructions="Reply with ONLY the canonical LeetCode problem title.",
            retries=1,
        )
        with gateway_span("unstuck.chaos.failover_test", role="infer_problem", injected_fault="invalid_groq_key"):
            res = await asyncio.wait_for(
                agent.run("class Solution: def twoSum(self, nums, target): pass"),
                timeout=30.0,
            )
        ms = round((time.perf_counter() - t0) * 1000, 1)
        usage = res.usage() if callable(getattr(res, "usage", None)) else None
        meta = extract_fallback_meta(res.response, usage)
        out = {
            "ok": True,
            "output": str(res.output).strip()[:120],
            "latency_ms": ms,
            "served_by_model": meta["model_name"],
            "failed_models": meta["failed_models"],
            "fallback_count": meta["fallback_count"],
            "failover_triggered": "gemini" in meta["model_name"].lower(),
        }
    except Exception as exc:
        out = {
            "ok": False,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "error": f"{type(exc).__name__}: {exc}",
        }
    finally:
        if orig_groq is None:
            os.environ.pop("GROQ_API_KEY", None)
        else:
            os.environ["GROQ_API_KEY"] = orig_groq

    _save_json(CHAOS_OUT, out)
    print(json.dumps(out, indent=2))


def main() -> None:
    p = argparse.ArgumentParser(description="Phase 5 resumable benchmark, cache sweep, and chaos suite.")
    sub = p.add_subparsers(dest="cmd", required=True)

    pb = sub.add_parser("baseline", help="Compare v0 single-prompt vs Phase 4+Gateway (resumable).")
    pb.add_argument("--limit", type=int, default=12, help="Cases per run (0 = all remaining).")
    pb.add_argument("--resume", action="store_true", help="Skip case IDs already saved.")
    pb.add_argument("--include-cpp", action="store_true", help="Also run C++ cases (uses remote compiler if no g++).")
    pb.add_argument("--v0-role", default="fuzzer", help="Gateway role for v0 strawman (default: fuzzer).")
    pb.add_argument("--sleep", type=float, default=1.5, help="Pause seconds between cases for free-tier RPM.")

    pc = sub.add_parser("cache-sweep", help="Embed cache_pairs.jsonl and sweep cosine thresholds.")
    pc.add_argument("--embed-model", default="gemini-embedding-2", help="Embedding model (backup: gemini-embedding-001).")

    sub.add_parser("chaos", help="Kill primary Groq key in-process and verify clean Gemini failover.")

    args = p.parse_args()
    if args.cmd == "baseline":
        asyncio.run(run_baseline(args))
    elif args.cmd == "cache-sweep":
        run_cache_sweep(args)
    elif args.cmd == "chaos":
        asyncio.run(run_chaos(args))


if __name__ == "__main__":
    main()