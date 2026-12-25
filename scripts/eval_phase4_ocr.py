from __future__ import annotations

import asyncio
import csv
import difflib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv
import logfire

load_dotenv(ROOT / ".env")
logfire.configure()
logfire.instrument_pydantic_ai()

from services.vision.ocr import extract_from_image, make_ocr_agents

MANIFEST_PATH = ROOT / "benchmarks" / "v4_0_ocr" / "manifest.jsonl"
OUT_PATH = ROOT / "experiments" / "v4_2_ocr_eval.json"
LEDGER_PATH = ROOT / "experiments" / "metrics_ledger.csv"

GOOGLE_MIN_INTERVAL_S = 4.5
LEDGER_FIELDS = [
    "timestamp", "phase", "config_id", "bug_catch_rate", "mutation_kill_rate",
    "false_rejection_rate", "ocr_field_acc", "spoiler_leak_rate",
    "false_positive_rate", "p50_latency_ms", "p95_latency_ms",
    "cache_hit_rate", "cloud_calls_per_session", "notes",
]


def _norm_code(s: str) -> str:
    lines = [ln.rstrip() for ln in s.replace("\r\n", "\n").replace("\r", "\n").strip("\n").splitlines()]
    return "\n".join(lines)


def _norm_text(s: str) -> str:
    out = (s or "").replace("≤", "<=").replace("≥", ">=").replace("≠", "!=").replace("−", "-")
    out = re.sub(r"\s+", " ", out).strip().lower()
    return out


def _norm_compact(s: str) -> str:
    out = (s or "").replace("≤", "<=").replace("≥", ">=").replace("≠", "!=").replace("−", "-")
    return re.sub(r"\s+", "", out).lower()


def _score_code_case(gold: dict[str, Any], pred: dict[str, Any]) -> dict[str, Any]:
    g_code = _norm_code(gold["code"])
    p_code = _norm_code(pred.get("code", ""))
    g_comp = re.sub(r"\s+", "", g_code)
    p_comp = re.sub(r"\s+", "", p_code)

    lang_ok = pred.get("language") == gold["language"]
    code_exact = p_code == g_code
    sim = difflib.SequenceMatcher(None, g_code, p_code).ratio()
    tokens = gold.get("critical_tokens") or []
    tok_hits = [re.sub(r"\s+", "", t) in p_comp for t in tokens]
    tok_all_ok = all(tok_hits) if tok_hits else True

    fields = {
        "language": lang_ok,
        "code_exact": code_exact,
        "critical_tokens": tok_all_ok,
    }
    return {
        "fields": fields,
        "field_hits": sum(1 for v in fields.values() if v),
        "field_total": len(fields),
        "char_similarity": round(sim, 4),
        "compact_exact": p_comp == g_comp,
    }


def _score_problem_case(gold: dict[str, Any], pred: dict[str, Any]) -> dict[str, Any]:
    g_samp = gold["samples"][0]
    p_samps = pred.get("samples") or []
    p_samp = p_samps[0] if p_samps else {"stdin": "", "expected_stdout": ""}

    title_ok = _norm_text(pred.get("title", "")) == _norm_text(gold["title"])
    constraints_ok = _norm_compact(pred.get("constraints", "")) == _norm_compact(gold["constraints"])
    in_sim = difflib.SequenceMatcher(
        None, _norm_text(gold["input_format"]), _norm_text(pred.get("input_format", ""))
    ).ratio()
    out_sim = difflib.SequenceMatcher(
        None, _norm_text(gold["output_format"]), _norm_text(pred.get("output_format", ""))
    ).ratio()
    samp_in_ok = _norm_code(p_samp.get("stdin", "")) == _norm_code(g_samp["stdin"])
    samp_out_ok = _norm_code(p_samp.get("expected_stdout", "")) == _norm_code(g_samp["expected_stdout"])

    fields = {
        "title": title_ok,
        "constraints": constraints_ok,
        "input_format": in_sim >= 0.90,
        "output_format": out_sim >= 0.90,
        "sample_stdin": samp_in_ok,
        "sample_stdout": samp_out_ok,
    }
    return {
        "fields": fields,
        "field_hits": sum(1 for v in fields.values() if v),
        "field_total": len(fields),
        "input_format_sim": round(in_sim, 4),
        "output_format_sim": round(out_sim, 4),
    }


async def main() -> None:
    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(
            f"{MANIFEST_PATH} missing — run scripts/build_ocr_benchmark.py first."
        )

    cases = [
        json.loads(ln)
        for ln in MANIFEST_PATH.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    agents = make_ocr_agents(retries=2)
    rows: list[dict[str, Any]] = []
    last_call = 0.0

    print(f"=== Phase 4.2 Vision OCR Benchmark (n={len(cases)}, paced {GOOGLE_MIN_INTERVAL_S}s) ===")
    with logfire.span("phase4_2_ocr_eval", n_cases=len(cases)):
        for idx, c in enumerate(cases, 1):
            now = time.monotonic()
            if last_call > 0 and (now - last_call) < GOOGLE_MIN_INTERVAL_S:
                await asyncio.sleep(GOOGLE_MIN_INTERVAL_S - (now - last_call))
            last_call = time.monotonic()

            img_bytes = (ROOT / c["image_path"]).read_bytes()
            res = await extract_from_image(img_bytes, c["kind"], agents=agents)
            if c["kind"] == "code":
                pred = res.code_extraction.model_dump() if res.code_extraction else {}
                score = _score_code_case(c, pred)
            else:
                pred = res.problem_extraction.model_dump() if res.problem_extraction else {}
                score = _score_problem_case(c, pred)

            rec = {
                "id": c["id"],
                "kind": c["kind"],
                "theme": c["theme"],
                "model_used": res.model_used,
                "latency_ms": res.latency_ms,
                "score": score,
                "warnings": res.warnings,
                "pred": pred,
            }
            rows.append(rec)
            print(
                f"  [{idx:02d}/{len(cases)}] {c['id']:<34} "
                f"fields={score['field_hits']}/{score['field_total']} "
                f"model={res.model_used:<18} {res.latency_ms:6.1f}ms"
            )
            if score["field_hits"] < score["field_total"]:
                print(f"         missed: {[k for k, v in score['fields'].items() if not v]}")

    total_hits = sum(r["score"]["field_hits"] for r in rows)
    total_fields = sum(r["score"]["field_total"] for r in rows)
    ocr_field_acc = round(total_hits / total_fields, 4) if total_fields else 0.0

    code_rows = [r for r in rows if r["kind"] == "code"]
    prob_rows = [r for r in rows if r["kind"] == "problem"]
    code_exact_rate = round(
        sum(1 for r in code_rows if r["score"]["fields"]["code_exact"]) / len(code_rows), 4
    )
    avg_code_sim = round(
        sum(r["score"]["char_similarity"] for r in code_rows) / len(code_rows), 4
    )
    prob_hits = sum(r["score"]["field_hits"] for r in prob_rows)
    prob_tot = sum(r["score"]["field_total"] for r in prob_rows)
    prob_field_acc = round(prob_hits / prob_tot, 4)

    lats = sorted(r["latency_ms"] for r in rows)
    p50 = round(lats[len(lats) // 2], 1)
    p95 = round(lats[min(len(lats) - 1, int(0.95 * (len(lats) - 1)))], 1)

    summary = {
        "n_cases": len(rows),
        "field_hits": total_hits,
        "field_total": total_fields,
        "ocr_field_acc": ocr_field_acc,
        "code_exact_rate": code_exact_rate,
        "avg_code_char_sim": avg_code_sim,
        "problem_field_acc": prob_field_acc,
        "p50_latency_ms": p50,
        "p95_latency_ms": p95,
    }
    print("\n=== Phase 4.2 Summary ===")
    print(json.dumps(summary, indent=2))

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    print(f"Saved -> {OUT_PATH}")

    needs_header = not LEDGER_PATH.exists() or LEDGER_PATH.stat().st_size == 0
    if not needs_header and not LEDGER_PATH.read_bytes().endswith(b"\n"):
        with LEDGER_PATH.open("ab") as fix_f:
            fix_f.write(b"\n")
    with LEDGER_PATH.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_FIELDS)
        if needs_header:
            w.writeheader()
        w.writerow(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "phase": "phase4.2",
                "config_id": "v4_2_gemini_vision_ocr",
                "bug_catch_rate": "",
                "mutation_kill_rate": "",
                "false_rejection_rate": "",
                "ocr_field_acc": f"{ocr_field_acc:.4f}",
                "spoiler_leak_rate": "",
                "false_positive_rate": "",
                "p50_latency_ms": f"{p50:.1f}",
                "p95_latency_ms": f"{p95:.1f}",
                "cache_hit_rate": "",
                "cloud_calls_per_session": "1.00",
                "notes": (
                    f"n=8 Pillow PNGs (4 code dark/light + 4 problem); fields={total_hits}/{total_fields}; "
                    f"code_exact={code_exact_rate:.4f}; avg_code_sim={avg_code_sim:.4f}; "
                    f"prob_field_acc={prob_field_acc:.4f}"
                ),
            }
        )
    print(f"Appended phase4.2 row -> {LEDGER_PATH}")
    logfire.force_flush()


if __name__ == "__main__":
    asyncio.run(main())