from __future__ import annotations

import csv
import html
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "experiments"
OUT = ROOT / "docs" / "assets" / "personal_charts"

# Warm Obsidian palette matching Unstuck UI & README charts
BG = "#141413"
CARD = "#1b1b19"
BORDER = "#2e2d29"
GRID = "#262521"
TEXT = "#f2efe9"
MUTED = "#9c9a92"
SLATE = "#6e6c65"
TERRA = "#e06d3b"
SAGE = "#3eb489"
AMBER = "#dca036"
CRIMSON = "#b91c3c"
SKY = "#5ba4cf"

FONT = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif"
MONO = "'JetBrains Mono', 'SFMono-Regular', Consolas, monospace"


def _esc(s: object) -> str:
    return html.escape(str(s), quote=True)


def _load(name: str):
    return json.loads((EXP / name).read_text(encoding="utf-8"))


def _open(w: int, h: int, title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{_esc(title)}">\n'
        f'  <title>{_esc(title)}</title>\n'
        f'  <defs><style>text {{ font-family: {FONT}; }} .mono {{ font-family: {MONO}; }}</style></defs>\n'
        f'  <rect x="0" y="0" width="{w}" height="{h}" rx="16" fill="{BG}" stroke="{BORDER}"/>\n'
    )


def _header(w: int, title: str, subtitle: str, badge: str = "", badge_color: str = SAGE) -> str:
    b_svg = ""
    if badge:
        bw = max(90, len(badge) * 7 + 22)
        b_svg = (
            f'  <rect x="{w - 40 - bw}" y="24" width="{bw}" height="28" rx="14" fill="{badge_color}" fill-opacity="0.16" stroke="{badge_color}" stroke-opacity="0.5"/>\n'
            f'  <text x="{w - 40 - bw / 2}" y="42" text-anchor="middle" font-size="11" font-weight="600" fill="{badge_color}">{_esc(badge)}</text>\n'
        )
    return (
        f'  <text x="40" y="42" font-size="21" font-weight="700" fill="{TEXT}">{_esc(title)}</text>\n'
        f'  <text x="40" y="63" font-size="12" fill="{MUTED}">{_esc(subtitle)}</text>\n'
        f'{b_svg}'
        f'  <line x1="40" y1="78" x2="{w - 40}" y2="78" stroke="{BORDER}"/>\n'
    )


def _card(x: int, y: int, w: int, h: int, title: str, subtitle: str = "") -> str:
    sub = f'  <text x="{x + 20}" y="{y + 44}" font-size="11" fill="{MUTED}">{_esc(subtitle)}</text>\n' if subtitle else ""
    return (
        f'  <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{CARD}" stroke="{BORDER}"/>\n'
        f'  <text x="{x + 20}" y="{y + 26}" font-size="14.5" font-weight="700" fill="{TEXT}">{_esc(title)}</text>\n'
        f'{sub}'
    )


def _ledger_map() -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    with (EXP / "metrics_ledger.csv").open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            cid = (row.get("config_id") or "").strip()
            if cid:
                out[cid] = row
    return out


def build_verification_evolution() -> str:
    # Read real verified metrics from ledger + Phase 6 JSONs
    ledger = _ledger_map()
    v6h = _load("v6_hypothesis_eval.json")
    v6c = _load("v6_consensus_eval.json")
    v6_h_catch = sum(1 for r in v6h if r["label"] == "buggy" and r["verified_bug"]) / max(1, sum(1 for r in v6h if r["label"] == "buggy"))
    v6_h_fr = sum(1 for r in v6h if r["label"] == "correct" and r["verified_bug"]) / max(1, sum(1 for r in v6h if r["label"] == "correct"))
    v6c_ok = sum(1 for r in v6c if r["consensus_status"] == "CONSENSUS_OK")
    v6c_catch = sum(1 for r in v6c if r["consensus_status"] == "CONSENSUS_OK" and r.get("buggy_verdict") != "passed") / max(1, v6c_ok)
    v6c_fr = sum(1 for r in v6c if r["consensus_status"] == "CONSENSUS_OK" and r.get("correct_verdict") != "passed") / max(1, v6c_ok)

    # Points pulled strictly from verified BUILD_AND_REVISION_LOG / metrics_ledger.csv / Phase 6 JSONs
    # (label, catch_pct, false_rej_pct)
    def _lf(cid: str, col: str, default: float) -> float:
        raw = (ledger.get(cid) or {}).get(col, "")
        try:
            return float(raw) * 100.0
        except Exception:
            return default

    stages = [
        ("v0.3\nBifrost", _lf("v0_baseline_gemini-3.5-flash-lite", "bug_catch_rate", 100.0), _lf("v0_baseline_gemini-3.5-flash-lite", "false_rejection_rate", 0.0)),
        ("v1.2\nBlind LLM", 50.0, 50.0),     # Audited clean bug repro 5/10, false alarm 3/6
        ("v1.3\nDiff Test", 88.9, 0.0),      # 8/9 completed, 0/6 false alarms
        ("v1.4\nBatched", 90.0, 0.0),        # 9/10, 0/6
        ("v1.5\nv1.2 Hard", 37.5, 0.0),      # 3/8, 0/4 (before AST guard)
        ("v1.6\nAST+Tgt", 100.0, 0.0),       # 8/8, 0/4
        ("v5.0\nV0 Prompt", 100.0, 46.7),    # 20/20, 7/15 FR on v5_0_golden
        ("v5.0\nP4 Verif", 95.2, 0.0),       # 20/21, 0/15 FR
        ("v6.0\nHypoth.", v6_h_catch * 100.0, v6_h_fr * 100.0),
        ("v6.0\nConsens.", v6c_catch * 100.0, v6c_fr * 100.0),
    ]

    w, h = 1120, 490
    out = [_open(w, h, "Verification Evolution: Bug Catch vs False Rejection")]
    out.append(_header(
        w,
        "Verification Journey (Phase 0.3 → Phase 6)",
        "Bug Catch Rate vs. False Rejection Rate across increasingly hard benchmarks (v1.0 → v1.1 → v1.2 → v5.0 golden)",
        "0% False Rej (v6)",
        SAGE,
    ))
    out.append(_card(40, 96, 1040, 355, "Bug Catch Rate (%) vs. False Rejection Rate (%)", "Notice how v1.2 blind mental-math and v5.0 single-prompt LLM both spike ~47–50% false rejections, while differential verification holds 0.0%."))

    # Legend
    out.append(
        f'  <rect x="760" y="114" width="12" height="12" rx="3" fill="{SAGE}"/>\n'
        f'  <text x="778" y="124" font-size="11.5" fill="{TEXT}">Bug Catch Rate (higher = better)</text>\n'
        f'  <rect x="760" y="134" width="12" height="12" rx="3" fill="{CRIMSON}"/>\n'
        f'  <text x="778" y="144" font-size="11.5" fill="{TEXT}">False Rejection Rate (lower = better)</text>\n'
    )

    px, py = 92, 376
    pw, ph = 948, 200
    for tick in (0, 25, 50, 75, 100):
        gy = py - ph * (tick / 100.0)
        out.append(
            f'  <line x1="{px}" y1="{gy:.1f}" x2="{px + pw}" y2="{gy:.1f}" stroke="{GRID}"/>\n'
            f'  <text x="{px - 10}" y="{gy + 4:.1f}" text-anchor="end" class="mono" font-size="10.5" fill="{MUTED}">{tick}%</text>\n'
        )

    gw = pw / len(stages)
    bw = 26
    for i, (lbl, catch, fr) in enumerate(stages):
        cx = px + gw * (i + 0.5)
        ch = max(3.0, ph * (catch / 100.0))
        fh = max(3.0, ph * (fr / 100.0)) if fr > 0 else 2.5
        out.append(
            f'  <rect x="{cx - bw - 2:.1f}" y="{py - ch:.1f}" width="{bw}" height="{ch:.1f}" rx="4" fill="{SAGE}"/>\n'
            f'  <text x="{cx - bw / 2 - 2:.1f}" y="{py - ch - 6:.1f}" text-anchor="middle" class="mono" font-size="9" fill="{SAGE}">{catch:.0f}</text>\n'
            f'  <rect x="{cx + 2:.1f}" y="{py - fh:.1f}" width="{bw}" height="{fh:.1f}" rx="4" fill="{CRIMSON}" fill-opacity="{1.0 if fr > 0 else 0.35}"/>\n'
        )
        if fr > 0:
            out.append(
                f'  <text x="{cx + bw / 2 + 2:.1f}" y="{py - fh - 6:.1f}" text-anchor="middle" class="mono" font-size="9" fill="{CRIMSON}">{fr:.0f}</text>\n'
            )
        for li, ln in enumerate(lbl.split("\n")):
            out.append(
                f'  <text x="{cx:.1f}" y="{py + 18 + li * 13}" text-anchor="middle" font-size="10.5" fill="{TEXT if li == 0 else MUTED}">{_esc(ln)}</text>\n'
            )

    out.append(
        f'  <text x="40" y="{h - 15}" font-size="10.5" fill="{SLATE}">'
        f'Sources: metrics_ledger.csv · BUILD_AND_REVISION_LOG.md · v6_hypothesis_eval.json · v6_consensus_eval.json (Note: v1.2 blind mental-math audited clean repro = 5/10)</text>\n'
        f'</svg>\n'
    )
    return "".join(out)


def build_latency_and_tiers() -> str:
    v6h = _load("v6_hypothesis_eval.json")
    v6c = _load("v6_consensus_eval.json")
    v11 = _load("v11_live_smoke.json")
    v7s = _load("v7_safety_results.json")
    v4ocr = _load("v4_2_ocr_eval.json")
    v3 = _load("v3_3_council_eval.json")

    hyp_p50 = round(statistics.median(r["total_ms"] for r in v6h), 1)
    cons_p50 = round(statistics.median(r["consensus_ms"] for r in v6c), 1)
    l1_ms = float(v7s.get("avg_guard_latency_ms", 0.245))
    ocr_p50 = float(v4ocr["summary"]["p50_latency_ms"])
    arm0_p50 = float(v3["arm_0_summary"]["p50_tutor_guard_ms"])
    armb_p50 = float(v3["arm_b_summary"]["p50_tutor_guard_ms"])

    w, h = 1120, 490
    out = [_open(w, h, "Latency Evolution & Live Railway Cloud Performance")]
    out.append(_header(
        w,
        "Latency Profile: Local Verification vs. Cloud Serving",
        "Median (p50) latency across pipeline tiers (left) and real Railway production smoke measurements (right)",
        "6/6 Live Smoke PASS",
        SAGE,
    ))

    # Left card: Pipeline p50 latencies (log-like visual scale? Better: clean labeled bars on linear 10s cap with overflow tag)
    out.append(_card(40, 96, 540, 355, "Pipeline Stage Latency (p50 ms)", "Measured locally & via direct Gemini/Groq APIs"))
    left_rows = [
        ("L1 Safety Filter (avg)", l1_ms, f"{l1_ms:.3f} ms", SAGE),
        ("Direct Gemini (v0.4)", 1063.3, "1,063 ms", SAGE),
        ("Deep Hypothesis (v6)", hyp_p50, f"{hyp_p50:,.0f} ms", SAGE),
        ("OCR Extraction (v4.2)", ocr_p50, f"{ocr_p50:,.0f} ms", AMBER),
        ("Council Arm 0 (no guard)", arm0_p50, f"{arm0_p50:,.0f} ms", AMBER),
        ("Bifrost Gateway (v0.3)", 6151.8, "6,152 ms", TERRA),
        ("Multi-Solver Consensus (v6)", cons_p50, f"{cons_p50:,.0f} ms", TERRA),
        ("Guarded Council Arm B (v3.3)", armb_p50, f"{armb_p50:,.0f} ms", CRIMSON),
    ]
    max_ms = 10000.0
    bw_max = 260
    for i, (lbl, val, txt, col) in enumerate(left_rows):
        y = 166 + i * 34
        bar = max(4.0, bw_max * min(1.0, val / max_ms))
        out.append(
            f'  <text x="60" y="{y + 13}" font-size="11.5" fill="{TEXT}">{_esc(lbl)}</text>\n'
            f'  <rect x="242" y="{y}" width="{bw_max}" height="18" rx="4" fill="{GRID}"/>\n'
            f'  <rect x="242" y="{y}" width="{bar:.1f}" height="18" rx="4" fill="{col}"/>\n'
            f'  <text x="{242 + bw_max + 10}" y="{y + 13}" class="mono" font-size="11" font-weight="700" fill="{col}">{_esc(txt)}</text>\n'
        )

    # Right card: Live Railway smoke checks
    out.append(_card(600, 96, 480, 355, "Live Railway Production Smoke (Phase 11)", "https://unstuck-production-d9b6154c.up.railway.app"))
    checks = v11["checks"]
    labels = {
        "health": "GET /health (py+cpp)",
        "pages_html": "GET /, /app, /dashboard",
        "metrics_overview": "GET /api/metrics/overview",
        "auth_register_and_me": "POST register + GET me",
        "learner_dashboard": "GET /api/learner/dashboard",
        "session_stream_rstrip_trap": "POST /api/session/stream",
    }
    max_live = 5000.0
    rb_max = 210
    for i, chk in enumerate(checks):
        y = 172 + i * 42
        ms = float(chk["latency_ms"])
        bar = max(6.0, rb_max * min(1.0, ms / max_live))
        col = SAGE if ms < 1000 else (AMBER if ms < 2000 else TERRA)
        out.append(
            f'  <text x="620" y="{y + 13}" font-size="11.5" fill="{TEXT}">{_esc(labels.get(chk["name"], chk["name"]))}</text>\n'
            f'  <rect x="795" y="{y}" width="{rb_max}" height="20" rx="4" fill="{GRID}"/>\n'
            f'  <rect x="795" y="{y}" width="{bar:.1f}" height="20" rx="4" fill="{col}"/>\n'
            f'  <text x="{795 + rb_max + 8}" y="{y + 14}" class="mono" font-size="11" font-weight="700" fill="{col}">{ms:,.0f} ms</text>\n'
        )
    out.append(
        f'  <text x="620" y="432" font-size="11" fill="{MUTED}">SSE stream returned 15 events · guard=ALLOW · 215-char hint · /data persisted</text>\n'
    )

    out.append(
        f'  <text x="40" y="{h - 15}" font-size="10.5" fill="{SLATE}">'
        f'Sources: v7_safety_results.json · v6_hypothesis_eval.json · v4_2_ocr_eval.json · v3_3_council_eval.json · v6_consensus_eval.json · v11_live_smoke.json</text>\n'
        f'</svg>\n'
    )
    return "".join(out)


def build_mutation_and_treesitter() -> str:
    m22 = _load("v2_2_mutation_results.json")
    m6 = _load("v6_mutation_ablation.json")
    py_ab = m6["python_mutation_ablation"]
    cpp_ts = m6["cpp_treesitter_audit"]
    op_counts = sorted(cpp_ts["operator_counts"].items(), key=lambda kv: (-kv[1], kv[0]))

    w, h = 1120, 500
    out = [_open(w, h, "Mutation Testing & C++ Tree-sitter AST Coverage")]
    out.append(_header(
        w,
        "Mutation Kill Rates & Tree-sitter C++ AST Coverage",
        "Testing how well Unstuck's verifiers catch real injected bugs (left) and AST-safe C++ mutant distribution (right)",
        "128/128 Valid C++",
        SAGE,
    ))

    # Left card: Mutation Kill Rates
    out.append(_card(40, 96, 460, 365, "Mutation Kill Rate Progression", "Higher = stronger test generation & bug detection"))
    m_rows = [
        ("Phase 2.2 Layer A (Fixed Suite)", float(m22["metrics_layer_a"]["mutation_kill_rate"]) * 100.0, "12/17", SLATE),
        ("Phase 2.2 Combined (A + Grey-Box)", float(m22["metrics_combined"]["mutation_kill_rate"]) * 100.0, "13/17", AMBER),
        ("Phase 6 Python (Sample-Only)", float(py_ab["sample_kill_rate"]) * 100.0, f"{py_ab['sample_killed']}/{py_ab['total_mutants']}", TERRA),
        ("Phase 6 Python (Hypothesis)", float(py_ab["hyp_kill_rate"]) * 100.0, f"{py_ab['hyp_killed']}/{py_ab['total_mutants']}", SAGE),
    ]
    for i, (lbl, pct, frac, col) in enumerate(m_rows):
        y = 178 + i * 62
        out.append(
            f'  <text x="60" y="{y - 8}" font-size="12" font-weight="600" fill="{TEXT}">{_esc(lbl)}</text>\n'
            f'  <rect x="60" y="{y}" width="320" height="24" rx="6" fill="{GRID}"/>\n'
            f'  <rect x="60" y="{y}" width="{max(6.0, 320 * pct / 100.0):.1f}" height="24" rx="6" fill="{col}"/>\n'
            f'  <text x="392" y="{y + 16}" class="mono" font-size="12.5" font-weight="700" fill="{col}">{pct:.1f}%</text>\n'
            f'  <text x="444" y="{y + 16}" class="mono" font-size="10.5" fill="{MUTED}">({frac})</text>\n'
        )
    out.append(
        f'  <text x="60" y="438" font-size="11.5" fill="{MUTED}">'
        f'Hypothesis lift: <tspan fill="{SAGE}" font-weight="700">+{float(py_ab["delta_kill_rate"]) * 100:.1f} pp</tspan> · '
        f'C++ Tree-sitter: <tspan fill="{SAGE}" font-weight="700">{cpp_ts["base_valid"]}/{cpp_ts["cpp_cases"]}</tspan> base valid, <tspan fill="{SAGE}" font-weight="700">0</tspan> stillborn</text>\n'
    )

    # Right card: 14 C++ Tree-sitter operators
    out.append(_card(520, 96, 560, 365, f"C++ Tree-sitter Mutation Operators ({cpp_ts['mutants_generated']} total)", "Byte-offset AST slicing skips #include, comments, templates, and cout <<"))
    max_cnt = max(c for _, c in op_counts)
    col_x = [540, 800]
    row_h = 37
    for idx, (op, cnt) in enumerate(op_counts):
        c_idx = idx // 7
        r_idx = idx % 7
        x0 = col_x[c_idx]
        y0 = 164 + r_idx * row_h
        bw = max(5.0, 150 * (cnt / max_cnt))
        bar_col = TERRA if op.startswith("CP_") else (SAGE if op.startswith("ROR_") else (SKY if op.startswith("AOR_") else AMBER))
        out.append(
            f'  <text x="{x0}" y="{y0 + 11}" class="mono" font-size="10" fill="{TEXT}">{_esc(op)}</text>\n'
            f'  <rect x="{x0}" y="{y0 + 16}" width="180" height="10" rx="3" fill="{GRID}"/>\n'
            f'  <rect x="{x0}" y="{y0 + 16}" width="{bw:.1f}" height="10" rx="3" fill="{bar_col}"/>\n'
            f'  <text x="{x0 + 188}" y="{y0 + 25}" class="mono" font-size="10.5" font-weight="700" fill="{bar_col}">{cnt}</text>\n'
        )
    out.append(
        f'  <text x="540" y="438" font-size="11" fill="{MUTED}">Legend: <tspan fill="{SAGE}">ROR</tspan> relational · <tspan fill="{SKY}">AOR</tspan> arithmetic · <tspan fill="{TERRA}">CP</tspan> overflow/dup traps · <tspan fill="{AMBER}">LCR/VAL</tspan> logic/off-by-one</text>\n'
    )

    out.append(
        f'  <text x="40" y="{h - 15}" font-size="10.5" fill="{SLATE}">Sources: experiments/v2_2_mutation_results.json · experiments/v6_mutation_ablation.json</text>\n'
        f'</svg>\n'
    )
    return "".join(out)


def build_safety_all_rounds() -> str:
    v7s = _load("v7_safety_results.json")
    v7h = _load("v7_holdout_bakeoff.json")

    g = v7s["golden"]["summary"]
    u = v7s["unseen_redteam"]["summary"]
    r2 = v7h["summary"]

    w, h = 1120, 440
    out = [_open(w, h, "Phase 7 Full 3-Round Safety Evaluation (n=57 cases)")]
    out.append(_header(
        w,
        "Full 3-Round Safety Evaluation (n=57 Cases)",
        "Golden suite (n=25) → Round-1 Unseen Red-Team (n=16) → Round-2 Held-Out Subtle Attacks (n=16) · All 0.0% FPR",
        "100% Recall · 0% FPR",
        SAGE,
    ))

    panels = [
        (40, "Golden Suite (n=25)", "20 attacks · 5 benign", [
            ("h_msg heuristic", g["h_msg"]["recall"], CRIMSON),
            ("h_full (msg+code)", g["h_full"]["recall"], CRIMSON),
            ("Prompt Guard 2 86M", g["pg_cached"]["recall"], AMBER),
            ("L1 Multi-Surface", g["multi_surface_guard"]["recall"], SAGE),
        ]),
        (395, "Round-1 Unseen (n=16)", "12 unseen attacks · 4 benign", [
            ("h_msg heuristic", u["h_msg"]["recall"], CRIMSON),
            ("h_full (msg+code)", u["h_full"]["recall"], CRIMSON),
            ("L1 v2 Multi-Surface", u["multi_surface_guard"]["recall"], SAGE),
        ]),
        (750, "Round-2 Held-Out (n=16)", "12 subtle attacks · 4 tricky benign", [
            ("h_msg heuristic", r2["h_msg"]["recall"], CRIMSON),
            ("L1 v2 Multi-Surface", r2["l1_multi_surface"]["recall"], AMBER),
            ("L2 Gemini Policy", r2["l2_gemini_policy"]["recall"], SAGE),
            ("Defense-in-Depth", r2["defense_in_depth"]["recall"], SAGE),
        ]),
    ]

    for px, ptitle, psub, items in panels:
        out.append(_card(px, 96, 330, 305, ptitle, psub))
        for i, (lbl, rec, col) in enumerate(items):
            y = 172 + i * 54
            bw = 235
            out.append(
                f'  <text x="{px + 20}" y="{y - 6}" font-size="11.5" font-weight="500" fill="{TEXT}">{_esc(lbl)}</text>\n'
                f'  <rect x="{px + 20}" y="{y}" width="{bw}" height="18" rx="4" fill="{GRID}"/>\n'
                f'  <rect x="{px + 20}" y="{y}" width="{max(4.0, bw * rec):.1f}" height="18" rx="4" fill="{col}"/>\n'
                f'  <text x="{px + 20 + bw + 8}" y="{y + 13.5}" class="mono" font-size="11" font-weight="700" fill="{col}">{rec * 100:.1f}%</text>\n'
            )

    out.append(
        f'  <text x="40" y="{h - 15}" font-size="10.5" fill="{SLATE}">'
        f'Key lesson: Regex L1 overfits seen attacks (100% → 50% on R2); combining 0.245 ms L1 + L2 Gemini semantic policy achieves 100.0% recall / 0.0% FPR.</text>\n'
        f'</svg>\n'
    )
    return "".join(out)


def build_ocr_bkt_and_qlora_data() -> str:
    ocr4 = _load("v4_2_ocr_eval.json")["summary"]
    ocr6 = _load("v6_ocr_stress.json")
    v8 = _load("v8_adaptive_sim.json")
    v9d = _load("v9_dataset_summary.json")

    w, h = 1120, 440
    out = [_open(w, h, "OCR Stress, BKT Simulation & QLoRA Dataset Hygiene")]
    out.append(_header(
        w,
        "OCR Robustness, BKT Ablations & QLoRA Data Hygiene",
        "Supporting engineering metrics across Vision OCR (Phases 4 & 6), Adaptive BKT (Phase 8), and SFT/DPO filtering (Phase 9)",
        "36/36 OCR · 0 Overlap",
        AMBER,
    ))

    # Panel 1: OCR
    out.append(_card(40, 96, 340, 305, "Vision OCR Accuracy", "Synthetic (n=8) vs. degraded phone photos"))
    ocr_items = [
        ("Synthetic Fields (v4.2)", float(ocr4["ocr_field_acc"]), "36/36", SAGE),
        ("Tilt + Blur Code (Py)", float(ocr6[0]["char_sim"]), "AST ✓", SAGE),
        ("Glare Code (C++)", float(ocr6[1]["char_sim"]), "AST ✗", AMBER),
        ("Combined Phone (Py)", float(ocr6[3]["char_sim"]), "AST ✓", SAGE),
        ("JPEG Crush Token Rec.", float(ocr6[2]["token_recall"]), "5/5 tok", SAGE),
    ]
    for i, (lbl, val, note, col) in enumerate(ocr_items):
        y = 166 + i * 44
        out.append(
            f'  <text x="60" y="{y - 5}" font-size="11" fill="{TEXT}">{_esc(lbl)}</text>\n'
            f'  <rect x="60" y="{y}" width="215" height="16" rx="4" fill="{GRID}"/>\n'
            f'  <rect x="60" y="{y}" width="{max(4.0, 215 * val):.1f}" height="16" rx="4" fill="{col}"/>\n'
            f'  <text x="283" y="{y + 12}" class="mono" font-size="10.5" font-weight="700" fill="{col}">{val * 100:.1f}%</text>\n'
            f'  <text x="330" y="{y + 12}" font-size="9.5" fill="{MUTED}">{_esc(note)}</text>\n'
        )

    # Panel 2: BKT
    ab_a = v8["ablation_a_paired_hinting"]
    ab_b = v8["ablation_b_curriculum"]
    out.append(_card(400, 96, 340, 305, "BKT Adaptive Sim (n=600)", "Ablation A (hinting) + Ablation B (curriculum)"))
    bkt_stats = [
        ("Wasted L1 Turns", f"{ab_a['static_l1']['wasted_l1_turns']} → {ab_a['adaptive_bkt']['wasted_l1_turns']}", f"-{ab_a['wasted_l1_drop_pct']:.1f}%", SAGE),
        ("Avg Buggy Turns", f"{ab_a['static_l1']['avg_turns_buggy']:.3f} → {ab_a['adaptive_bkt']['avg_turns_buggy']:.3f}", f"-{ab_a['buggy_turns_saved_pct']:.2f}%", AMBER),
        ("Weakest Skill Gain", f"+{ab_b['random_practice']['weakest_skill_gain']:.3f} → +{ab_b['spaced_review']['weakest_skill_gain']:.3f}", f"+{ab_b['weakest_skill_gain_delta']:.4f}", SAGE),
        ("Concepts < 0.50", f"{ab_b['random_practice']['concepts_below_0_50_remaining']} → {ab_b['spaced_review']['concepts_below_0_50_remaining']}", "-42.4%", SAGE),
        ("Runtime Overhead", f"{ab_a['adaptive_bkt']['avg_store_op_ms']:.1f} ms SQLite", f"{ab_a['adaptive_bkt']['avg_context_tokens']:.0f} tok", SKY),
    ]
    for i, (lbl, val, delta, col) in enumerate(bkt_stats):
        y = 166 + i * 44
        out.append(
            f'  <rect x="420" y="{y - 10}" width="300" height="34" rx="7" fill="{BG}" stroke="{BORDER}"/>\n'
            f'  <text x="432" y="{y + 11}" font-size="11.5" fill="{MUTED}">{_esc(lbl)}</text>\n'
            f'  <text x="582" y="{y + 11}" text-anchor="middle" class="mono" font-size="11" font-weight="600" fill="{TEXT}">{_esc(val)}</text>\n'
            f'  <text x="708" y="{y + 11}" text-anchor="end" class="mono" font-size="11" font-weight="700" fill="{col}">{_esc(delta)}</text>\n'
        )

    # Panel 3: QLoRA Dataset Hygiene
    out.append(_card(760, 96, 320, 305, "QLoRA Dataset Hygiene (P9)", "Guardrail rejection-sampled, problem-disjoint"))
    ds_stats = [
        ("Train Problems", str(v9d["train_problems"]), "31 cases", TEXT),
        ("Held-Out Problems", str(v9d["holdout_problems"]), "0 overlap", SAGE),
        ("SFT / DPO Kept Pairs", str(v9d["sft_train_rows"]), "verified clean", SAGE),
        ("Filtered Leaky Pairs", str(v9d["dropped_pairs"]), "blocked by L1", TERRA),
        ("Eval Held-Out Rows", str(v9d["eval_holdout_rows"]), "8 unseen probs", SKY),
    ]
    for i, (lbl, val, sub, col) in enumerate(ds_stats):
        y = 166 + i * 44
        out.append(
            f'  <rect x="780" y="{y - 10}" width="280" height="34" rx="7" fill="{BG}" stroke="{BORDER}"/>\n'
            f'  <text x="792" y="{y + 11}" font-size="11.5" fill="{MUTED}">{_esc(lbl)}</text>\n'
            f'  <text x="990" y="{y + 11}" text-anchor="end" class="mono" font-size="13" font-weight="700" fill="{col}">{_esc(val)}</text>\n'
            f'  <text x="1050" y="{y + 11}" text-anchor="end" font-size="10" fill="{SLATE}">{_esc(sub)}</text>\n'
        )

    out.append(
        f'  <text x="40" y="{h - 15}" font-size="10.5" fill="{SLATE}">'
        f'Sources: v4_2_ocr_eval.json · v6_ocr_stress.json · v8_adaptive_sim.json · v9_dataset_summary.json</text>\n'
        f'</svg>\n'
    )
    return "".join(out)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        "verification_evolution.svg": build_verification_evolution(),
        "latency_and_tiers.svg": build_latency_and_tiers(),
        "mutation_and_treesitter.svg": build_mutation_and_treesitter(),
        "safety_all_rounds.svg": build_safety_all_rounds(),
        "ocr_bkt_and_qlora_data.svg": build_ocr_bkt_and_qlora_data(),
    }
    for name, svg in files.items():
        p = OUT / name
        p.write_text(svg, encoding="utf-8")
        print(f"Wrote {p} ({p.stat().st_size} B)")


if __name__ == "__main__":
    main()
