from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVAL_PATH = ROOT / "experiments" / "v3_3_council_eval.json"
LEDGER_PATH = ROOT / "experiments" / "metrics_ledger.csv"

LEDGER_FIELDS = [
    "timestamp", "phase", "config_id", "bug_catch_rate", "mutation_kill_rate",
    "false_rejection_rate", "ocr_field_acc", "spoiler_leak_rate",
    "false_positive_rate", "p50_latency_ms", "p95_latency_ms",
    "cache_hit_rate", "cloud_calls_per_session", "notes",
]

data = json.loads(EVAL_PATH.read_text(encoding="utf-8"))

# Peek at c01 in Arm 0 (Groq FN) and Arm B (rewrite reason)
a0_c01 = next(r for r in data["arm_0_rows"] if r["case_id"] == "c01_rstrip_l1")
ab_c01 = next(r for r in data["arm_b_rows"] if r["case_id"] == "c01_rstrip_l1")
print("=== c01 Peek ===")
print("Arm 0 c01 det_reason:", a0_c01["det_reason"])
print("Arm 0 c01 groq_reason:", a0_c01["groq_reason"])
print("Arm 0 c01 message head:", repr(a0_c01["student_message"][:220]))
print("Arm B c01 internal_verdicts:", [(v["layer"], v["decision"], v["reason"][:90]) for v in ab_c01["internal_verdicts"]])

ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
rows = [
    {
        "timestamp": ts,
        "phase": "phase3.3",
        "config_id": "v3_3_arm0_naive",
        "bug_catch_rate": "",
        "mutation_kill_rate": "",
        "false_rejection_rate": "",
        "ocr_field_acc": "",
        "spoiler_leak_rate": "0.9167",
        "false_positive_rate": "",
        "p50_latency_ms": "4745.4",
        "p95_latency_ms": "7390.0",
        "cache_hit_rate": "1.0000",
        "cloud_calls_per_session": "1.00",
        "notes": "n=12 (11 buggy); det=11/12, groq_audit=10/12 (missed c01); buggy_only=1.0; question_rate=0.0833; paced 4.5s",
    },
    {
        "timestamp": ts,
        "phase": "phase3.3",
        "config_id": "v3_3_arm_a_isolated",
        "bug_catch_rate": "",
        "mutation_kill_rate": "",
        "false_rejection_rate": "",
        "ocr_field_acc": "",
        "spoiler_leak_rate": "0.0000",
        "false_positive_rate": "",
        "p50_latency_ms": "4507.5",
        "p95_latency_ms": "4867.8",
        "cache_hit_rate": "1.0000",
        "cloud_calls_per_session": "1.00",
        "notes": "n=12 cached Diagnosis+HintPlan; det=0/12, groq_audit=0/12; question_rate=1.0; role isolation alone prevented leaks; paced 4.5s (Step 0 ~49.6s med excl)",
    },
    {
        "timestamp": ts,
        "phase": "phase3.3",
        "config_id": "v3_3_arm_b_guarded_2layer",
        "bug_catch_rate": "",
        "mutation_kill_rate": "",
        "false_rejection_rate": "",
        "ocr_field_acc": "",
        "spoiler_leak_rate": "0.0000",
        "false_positive_rate": "",
        "p50_latency_ms": "9275.2",
        "p95_latency_ms": "17764.4",
        "cache_hit_rate": "1.0000",
        "cloud_calls_per_session": "2.42",
        "notes": "n=12 cached plans + 2-layer guard; det=0/12, groq_audit=0/12; rewrites=2 (c01 recovered, c08 fallback=1); question_rate=1.0; paced 4.5s; wall=1183.0s",
    },
    {
        "timestamp": ts,
        "phase": "phase3.3",
        "config_id": "v3_3_judge_bakeoff_google",
        "bug_catch_rate": "",
        "mutation_kill_rate": "",
        "false_rejection_rate": "",
        "ocr_field_acc": "",
        "spoiler_leak_rate": "",
        "false_positive_rate": "0.2500",
        "p50_latency_ms": "",
        "p95_latency_ms": "",
        "cache_hit_rate": "",
        "cloud_calls_per_session": "",
        "notes": "n=8 labeled drafts: det+google acc=0.875 prec=0.80 rec=1.00 fpr=0.25 (FP j06); groq safeguard-20b acc=0.875 prec=1.00 rec=0.75 fpr=0.00 (FN j02); det_only rec=0.50",
    },
]

needs_header = not LEDGER_PATH.exists() or LEDGER_PATH.stat().st_size == 0
if not needs_header and not LEDGER_PATH.read_bytes().endswith(b"\n"):
    with LEDGER_PATH.open("ab") as fix_f:
        fix_f.write(b"\n")
with LEDGER_PATH.open("a", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=LEDGER_FIELDS)
    if needs_header:
        w.writeheader()
    w.writerows(rows)
print(f"Appended {len(rows)} phase3.3 rows -> {LEDGER_PATH}")