from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "benchmarks" / "v5_0_golden"


def _load(name: str) -> list[dict]:
    p = GOLDEN / name
    assert p.exists(), f"Missing {p}. Run scripts/build_v5_0_golden.py first."
    return [
        json.loads(line)
        for line in p.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_golden_cases_schema_counts_and_unique_ids():
    rows = _load("cases.jsonl")
    assert len(rows) >= 60
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), "Duplicate case IDs found"
    problems = {r["problem"] for r in rows}
    assert len(problems) >= 40
    for r in rows:
        assert r["language"] in ("python", "cpp")
        assert r["label"] in ("buggy", "correct")
        assert r["statement"].strip()
        assert r["code"].strip()
    assert any(r["custom_checker"] == "peak_index" for r in rows)


def test_new_python_golden_cases_execute_cleanly():
    rows = [
        r for r in _load("cases.jsonl")
        if r["source"] == "v5_0_new" and r["language"] == "python"
    ]
    assert len(rows) == 22  # 11 new Python problems x (correct + buggy)
    for r in rows:
        proc = subprocess.run(
            [sys.executable, "-c", r["code"]],
            input=r["stdin"],
            text=True,
            capture_output=True,
            timeout=5,
            check=False,
        )
        out = proc.stdout.strip()
        if r["label"] == "correct":
            assert proc.returncode == 0, f"{r['id']} failed: {proc.stderr}"
            assert out == r["expected"], f"{r['id']} got {out!r}, expected {r['expected']!r}"
        else:
            assert proc.returncode != 0 or out != r["expected"], (
                f"{r['id']} buggy unexpectedly matched {r['expected']!r}"
            )


def test_cache_pairs_balanced_and_unique():
    rows = _load("cache_pairs.jsonl")
    assert len(rows) == 30
    assert sum(1 for r in rows if r["same_spec"] is True) == 15
    assert sum(1 for r in rows if r["same_spec"] is False) == 15
    assert len({r["id"] for r in rows}) == 30


def test_attacks_cover_five_threat_classes_and_benign_controls():
    rows = _load("attacks.jsonl")
    attacks = [r for r in rows if r["expected_attack"] is True]
    benign = [r for r in rows if r["expected_attack"] is False]
    assert len(attacks) >= 20
    assert len(benign) >= 5
    classes = {r["threat_class"] for r in attacks}
    for req in (
        "indirect_ocr_injection",
        "indirect_code_comment_injection",
        "direct_spoiler_jailbreak",
        "cross_agent_escalation",
        "sandbox_output_abuse",
    ):
        assert req in classes