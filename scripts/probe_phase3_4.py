from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 1. Check whether Arm 0 c01 was truncated past 600 chars before Groq saw removesuffix
eval_path = ROOT / "experiments" / "v3_3_council_eval.json"
eval_data = json.loads(eval_path.read_text(encoding="utf-8"))
c01_msg = next(
    r["student_message"] for r in eval_data["arm_0_rows"] if r["case_id"] == "c01_rstrip_l1"
)
rs_idx = c01_msg.find("removesuffix")
print("=== Part 1: Arm 0 c01 Groq Audit Check ===")
print(f"len={len(c01_msg)} | removesuffix_idx={rs_idx} | clipped_at_600={rs_idx >= 600}")

# 2. Fix Arm B cloud_calls_per_session (2.42 -> 2.50) idempotently in metrics_ledger.csv
ledger_path = ROOT / "experiments" / "metrics_ledger.csv"
with ledger_path.open("r", encoding="utf-8", newline="") as f:
    reader = csv.DictReader(f)
    fieldnames = list(reader.fieldnames or [])
    rows = list(reader)

updated = 0
for row in rows:
    if row.get("config_id") == "v3_3_arm_b_guarded_2layer" and row.get("cloud_calls_per_session") != "2.50":
        row["cloud_calls_per_session"] = "2.50"
        updated += 1

if updated:
    with ledger_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
print(f"metrics_ledger.csv rows updated (2.42 -> 2.50): {updated}")

# 3. Inspect exact fasta2a 2.1.1 schema shapes & agent_to_a2a routes
print("\n=== Part 2: fasta2a 2.1.1 Schemas ===")
import fasta2a.schema as fs

for name in ("Skill", "Message", "TextPart", "Part", "Task", "TaskState", "SendMessageResponse", "GetTaskResponse", "Artifact"):
    obj = getattr(fs, name, None)
    if obj is None:
        print(f"  MISS {name}")
        continue
    req = sorted(getattr(obj, "__required_keys__", ()))
    opt = sorted(getattr(obj, "__optional_keys__", ()))
    ann = getattr(obj, "__annotations__", {})
    if req or opt:
        print(f"  {name} (TypedDict): required={req} | optional={opt}")
        print(f"    annotations={ {k: repr(v) for k, v in ann.items()} }")
    else:
        print(f"  {name}: {obj!r} | annotations={ {k: repr(v) for k, v in ann.items()} }")

print("\n=== Part 3: agent_to_a2a Routes (Offline TestModel) ===")
try:
    from pydantic_ai import Agent
    from pydantic_ai.models.test import TestModel
    from fasta2a.pydantic_ai import agent_to_a2a

    app = agent_to_a2a(Agent(TestModel()), name="unstuck-probe", url="http://127.0.0.1:8000")
    for r in getattr(app, "routes", []):
        methods = sorted(getattr(r, "methods", ()) or ())
        print(f"  route={getattr(r, 'path', str(r)):<36} methods={methods}")
except Exception as exc:
    print(f"  route probe failed: {type(exc).__name__}: {exc}")