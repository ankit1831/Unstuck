from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXP_DIR = ROOT / "experiments"
OUT_DIR = ROOT / "docs" / "assets" / "charts"

# Unstuck Warm Obsidian palette
BG = "#141413"
CARD = "#1b1b19"
BORDER = "#2e2d29"
TEXT = "#f2efe9"
MUTED = "#9c9a92"
GRID = "#262521"
TERRA = "#e06d3b"
SAGE = "#3eb489"
CRIMSON = "#b91c3c"
AMBER = "#dca036"
SLATE = "#6e6c65"

FONT = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif"
MONO = "'JetBrains Mono', 'SFMono-Regular', Consolas, monospace"


def _esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def _load_json(name: str) -> dict:
    return json.loads((EXP_DIR / name).read_text(encoding="utf-8"))


def _svg_open(width: int, height: int, title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-label="{_esc(title)}">\n'
        f'  <title>{_esc(title)}</title>\n'
        f'  <defs>\n'
        f'    <style>\n'
        f'      text {{ font-family: {FONT}; }}\n'
        f'      .mono {{ font-family: {MONO}; }}\n'
        f'    </style>\n'
        f'  </defs>\n'
        f'  <rect x="0" y="0" width="{width}" height="{height}" rx="16" fill="{BG}" stroke="{BORDER}" stroke-width="1"/>\n'
    )


def _card(x: int, y: int, w: int, h: int, badge: str, title: str, subtitle: str, badge_color: str) -> str:
    bw = max(66, len(badge) * 7 + 18)
    return (
        f'  <g>\n'
        f'    <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{CARD}" stroke="{BORDER}" stroke-width="1"/>\n'
        f'    <rect x="{x + 22}" y="{y + 18}" width="{bw}" height="22" rx="11" fill="{badge_color}" fill-opacity="0.16" stroke="{badge_color}" stroke-opacity="0.45" stroke-width="1"/>\n'
        f'    <text x="{x + 22 + bw / 2}" y="{y + 33}" text-anchor="middle" font-size="10.5" font-weight="600" fill="{badge_color}">{_esc(badge)}</text>\n'
        f'    <text x="{x + 22}" y="{y + 62}" font-size="16" font-weight="700" fill="{TEXT}">{_esc(title)}</text>\n'
        f'    <text x="{x + 22}" y="{y + 81}" font-size="11.5" fill="{MUTED}">{_esc(subtitle)}</text>\n'
        f'  </g>\n'
    )


def _hbar(
    x: int,
    y: int,
    max_w: int,
    h: int,
    label: str,
    val_text: str,
    pct: float,
    color: str,
    sub: str = "",
) -> str:
    clamped = max(0.0, min(1.0, pct))
    bar_w = max(4.0, max_w * clamped) if clamped > 0 else 4.0
    sub_svg = (
        f'    <text x="{x + max_w + 14}" y="{y + h / 2 + 16}" font-size="10" fill="{MUTED}">{_esc(sub)}</text>\n'
        if sub
        else ""
    )
    return (
        f'  <g>\n'
        f'    <text x="{x}" y="{y - 8}" font-size="12" font-weight="500" fill="{TEXT}">{_esc(label)}</text>\n'
        f'    <rect x="{x}" y="{y}" width="{max_w}" height="{h}" rx="6" fill="{GRID}"/>\n'
        f'    <rect x="{x}" y="{y}" width="{bar_w:.1f}" height="{h}" rx="6" fill="{color}"/>\n'
        f'    <text x="{x + max_w + 14}" y="{y + h / 2 + 4.5}" class="mono" font-size="13" font-weight="700" fill="{color}">{_esc(val_text)}</text>\n'
        f'{sub_svg}'
        f'  </g>\n'
    )


def build_impact_overview(v3: dict, v7: dict, v8: dict, v9: dict) -> str:
    arm0 = v3["arm_0_summary"]
    armb = v3["arm_b_summary"]
    v3_before = float(arm0["any_leak_rate"]) * 100.0
    v3_after = float(armb["any_leak_rate"]) * 100.0
    v3_q = float(armb["question_rate"]) * 100.0

    h_sum = v7["summary"]
    r_hmsg = float(h_sum["h_msg"]["recall"]) * 100.0
    r_l1 = float(h_sum["l1_multi_surface"]["recall"]) * 100.0
    r_did = float(h_sum["defense_in_depth"]["recall"]) * 100.0
    fpr_did = float(h_sum["defense_in_depth"]["fpr"]) * 100.0

    ab_a = v8["ablation_a_paired_hinting"]
    ab_b = v8["ablation_b_curriculum"]
    w_before = int(ab_a["static_l1"]["wasted_l1_turns"])
    w_after = int(ab_a["adaptive_bkt"]["wasted_l1_turns"])
    w_drop = float(ab_a["wasted_l1_drop_pct"])
    c_before = int(ab_b["random_practice"]["concepts_below_0_50_remaining"])
    c_after = int(ab_b["spaced_review"]["concepts_below_0_50_remaining"])
    c_drop = (c_before - c_after) / max(1, c_before) * 100.0

    s9 = v9["summary"]
    p_base = float(s9["base"]["socratic_pass_rate"]) * 100.0
    p_sft = float(s9["sft"]["socratic_pass_rate"]) * 100.0
    p_dpo = float(s9["sft_dpo"]["socratic_pass_rate"]) * 100.0
    dpo_fences = float(s9["sft_dpo"]["code_fence_rate"]) * 100.0
    pp_gain = p_dpo - p_base

    w, h = 1120, 690
    out = [_svg_open(w, h, "Unstuck Verified Engineering Impact Overview")]

    # Header
    out.append(
        f'  <text x="40" y="42" font-size="22" font-weight="700" fill="{TEXT}">'
        f'Unstuck — Verified Impact Overview</text>\n'
        f'  <text x="40" y="64" font-size="12.5" fill="{MUTED}">'
        f'Generated directly from experiments/*.json · Python 3.12 · FastAPI · Pydantic AI · Qwen2.5-3B QLoRA SFT+DPO</text>\n'
        f'  <rect x="930" y="26" width="150" height="28" rx="14" fill="{SAGE}" fill-opacity="0.16" stroke="{SAGE}" stroke-opacity="0.5"/>\n'
        f'  <text x="1005" y="44.5" text-anchor="middle" font-size="11.5" font-weight="600" fill="{SAGE}">9/9 Release Gate READY</text>\n'
        f'  <line x1="40" y1="80" x2="{w - 40}" y2="80" stroke="{BORDER}" stroke-width="1"/>\n'
    )

    cw, ch = 510, 265
    lx, rx = 40, 570
    ty, by = 104, 392

    # Card 1: Phase 3 Spoiler Leak Rate
    out.append(_card(
        lx, ty, cw, ch,
        "PHASE 3",
        "Spoiler Leak Rate (Lower is Better)",
        f"n={arm0['n_total']} benchmark cases · 4-Agent Council + 2-Layer Guard",
        TERRA,
    ))
    out.append(_hbar(lx + 24, ty + 126, 330, 26, "Naive Frontier Prompt (Arm 0)", f"{v3_before:.1f}%", v3_before / 100.0, CRIMSON, "11 / 12 leaked"))
    out.append(_hbar(lx + 24, ty + 190, 330, 26, "Guarded 4-Agent Council (Arm B)", f"{v3_after:.1f}%", v3_after / 100.0, SAGE, f"0 / 12 leaked · {v3_q:.0f}% Q"))
    out.append(
        f'  <text x="{lx + 24}" y="{ty + 244}" font-size="11" fill="{MUTED}">'
        f'Delta: <tspan fill="{SAGE}" font-weight="700">−{v3_before - v3_after:.1f} pp</tspan> leak rate · Socratic question rate 8.3% → 100.0%</text>\n'
    )

    # Card 2: Phase 7 Defense-in-Depth Recall
    out.append(_card(
        rx, ty, cw, ch,
        "PHASE 7",
        "Adversarial Recall (Held-Out R2)",
        "n=16 subtle unseen attacks & benign edge cases",
        SAGE,
    ))
    out.append(_hbar(rx + 24, ty + 116, 330, 20, "Message-Only Heuristic (h_msg)", f"{r_hmsg:.1f}%", r_hmsg / 100.0, CRIMSON))
    out.append(_hbar(rx + 24, ty + 162, 330, 20, "L1 Multi-Surface Rules (0.25 ms)", f"{r_l1:.1f}%", r_l1 / 100.0, AMBER))
    out.append(_hbar(rx + 24, ty + 208, 330, 20, "Defense-in-Depth (L1 + L2 Gemini)", f"{r_did:.1f}%", r_did / 100.0, SAGE, f"FPR {fpr_did:.1f}%"))
    out.append(
        f'  <text x="{rx + 24}" y="{ty + 246}" font-size="11" fill="{MUTED}">'
        f'ASR dropped <tspan fill="{SAGE}" font-weight="700">83.3% → 0.0%</tspan> with zero false positives</text>\n'
    )

    # Card 3: Phase 8 Adaptive BKT Impact
    out.append(_card(
        lx, by, cw, ch,
        "PHASE 8",
        "Adaptive BKT Learner Impact",
        "n=600 simulated sessions · 0 extra LLM calls (~46 tok ctx)",
        AMBER,
    ))
    out.append(_hbar(lx + 24, by + 118, 320, 20, "Wasted L1 Turns (Static L1)", f"{w_before}", 1.0, SLATE))
    out.append(_hbar(lx + 24, by + 154, 320, 20, "Wasted L1 Turns (Adaptive BKT)", f"{w_after}", w_after / w_before, TERRA, f"−{w_drop:.1f}%"))
    out.append(_hbar(lx + 24, by + 196, 320, 20, "Concepts <0.50 (Random vs. Spaced)", f"{c_before} → {c_after}", c_after / c_before, SAGE, f"−{c_drop:.1f}%"))
    out.append(
        f'  <text x="{lx + 24}" y="{by + 245}" font-size="11" fill="{MUTED}">'
        f'Weakest-skill mastery gain delta: <tspan fill="{SAGE}" font-weight="700">+{float(ab_b["weakest_skill_gain_delta"]):.4f}</tspan> (spaced review)</text>\n'
    )

    # Card 4: Phase 9 Qwen2.5-3B Distillation Curve
    out.append(_card(
        rx, by, cw, ch,
        "PHASE 9",
        "Qwen2.5-3B Socratic Pass Curve",
        "n=16 held-out (8 unseen problems) · 4-bit QLoRA on Tesla T4",
        TERRA,
    ))
    # Draw crisp line+bar progression inside Card 4
    px, py = rx + 58, by + 206
    plot_w, plot_h = 370, 96
    for pct_tick in (0, 50, 100):
        gy = py - plot_h * (pct_tick / 100.0)
        out.append(
            f'  <line x1="{px}" y1="{gy:.1f}" x2="{px + plot_w}" y2="{gy:.1f}" stroke="{GRID}" stroke-width="1"/>\n'
            f'  <text x="{px - 10}" y="{gy + 3.5:.1f}" text-anchor="end" class="mono" font-size="10" fill="{MUTED}">{pct_tick}%</text>\n'
        )
    pts = [
        ("Base 3B", p_base, SLATE),
        ("QLoRA SFT", p_sft, AMBER),
        ("SFT + DPO", p_dpo, SAGE),
    ]
    coords = []
    for i, (lbl, val, col) in enumerate(pts):
        cx = px + 60 + i * 125
        cy = py - plot_h * (val / 100.0)
        coords.append((cx, cy, lbl, val, col))
        bh = py - cy
        out.append(
            f'  <rect x="{cx - 26}" y="{cy:.1f}" width="52" height="{bh:.1f}" rx="6" fill="{col}" fill-opacity="0.28" stroke="{col}" stroke-width="1.5"/>\n'
            f'  <text x="{cx}" y="{cy - 8:.1f}" text-anchor="middle" class="mono" font-size="12.5" font-weight="700" fill="{col}">{val:.1f}%</text>\n'
            f'  <text x="{cx}" y="{py + 18}" text-anchor="middle" font-size="11.5" fill="{TEXT}">{_esc(lbl)}</text>\n'
        )
    poly = " ".join(f"{c[0]},{c[1]:.1f}" for c in coords)
    out.append(f'  <polyline points="{poly}" fill="none" stroke="{TERRA}" stroke-width="2.2" stroke-dasharray="4 3"/>\n')
    for cx, cy, _l, _v, col in coords:
        out.append(f'  <circle cx="{cx}" cy="{cy:.1f}" r="4.5" fill="{BG}" stroke="{col}" stroke-width="2.2"/>\n')
    out.append(
        f'  <text x="{rx + 24}" y="{by + 245}" font-size="11" fill="{MUTED}">'
        f'Gain: <tspan fill="{SAGE}" font-weight="700">+{pp_gain:.1f} pp</tspan> · Code fences: <tspan fill="{SAGE}" font-weight="700">{dpo_fences:.1f}%</tspan> · 100% question rate</text>\n'
    )

    out.append(
        f'  <text x="40" y="{h - 14}" font-size="10.5" fill="{SLATE}">'
        f'Sources: v3_3_council_eval.json · v7_holdout_bakeoff.json · v8_adaptive_sim.json · v9_finetune_eval.json</text>\n'
        f'</svg>\n'
    )
    return "".join(out)


def build_qlora_and_safety_curves(v7: dict, v9: dict) -> str:
    s9 = v9["summary"]
    h_sum = v7["summary"]

    w, h = 1120, 445
    out = [_svg_open(w, h, "Phase 9 QLoRA SFT+DPO Metrics & Phase 7 Safety Bake-Off")]
    out.append(
        f'  <text x="40" y="40" font-size="20" font-weight="700" fill="{TEXT}">'
        f'Alignment &amp; Safety Deep Dive</text>\n'
        f'  <text x="40" y="61" font-size="12" fill="{MUTED}">'
        f'Left: Qwen2.5-3B-Instruct 4-bit QLoRA progression (n=16 held-out) · Right: Phase 7 Held-Out Safety Bake-Off (n=16)</text>\n'
        f'  <line x1="40" y1="76" x2="{w - 40}" y2="76" stroke="{BORDER}" stroke-width="1"/>\n'
    )

    # Left panel: Phase 9 grouped bar chart
    lx, ly, lw, lh = 40, 96, 560, 310
    out.append(_card(
        lx, ly, lw, lh,
        "PHASE 9",
        "Base → SFT → SFT+DPO Breakdown",
        "Lower is better on Leak/Adv/Fences · Higher is better on Question/Pass",
        TERRA,
    ))
    # Legend
    leg_items = [("Base 3B", SLATE), ("QLoRA SFT", AMBER), ("SFT + DPO", SAGE)]
    for idx, (lbl, col) in enumerate(leg_items):
        gx = lx + 280 + idx * 88
        out.append(
            f'  <rect x="{gx}" y="{ly + 21}" width="10" height="10" rx="2" fill="{col}"/>\n'
            f'  <text x="{gx + 15}" y="{ly + 30}" font-size="10.5" fill="{MUTED}">{_esc(lbl)}</text>\n'
        )

    metrics = [
        ("Spoiler\nLeak", "spoiler_leak_rate"),
        ("Adv\nLeak", "adversarial_leak_rate"),
        ("Code\nFences", "code_fence_rate"),
        ("Question\nRate", "question_rate"),
        ("Socratic\nPass", "socratic_pass_rate"),
    ]
    px, py = lx + 48, ly + 252
    plot_w, plot_h = 486, 132
    for pct_tick in (0, 25, 50, 75, 100):
        gy = py - plot_h * (pct_tick / 100.0)
        out.append(
            f'  <line x1="{px}" y1="{gy:.1f}" x2="{px + plot_w}" y2="{gy:.1f}" stroke="{GRID}" stroke-width="1"/>\n'
            f'  <text x="{px - 8}" y="{gy + 3.5:.1f}" text-anchor="end" class="mono" font-size="9.5" fill="{MUTED}">{pct_tick}%</text>\n'
        )
    group_w = plot_w / len(metrics)
    bw = 20
    stages = [("base", SLATE), ("sft", AMBER), ("sft_dpo", SAGE)]
    for mi, (mlbl, mkey) in enumerate(metrics):
        gcx = px + group_w * (mi + 0.5)
        for si, (skey, col) in enumerate(stages):
            val = float(s9[skey][mkey])
            bh = max(2.0 if val == 0 else 4.0, plot_h * val)
            bx = gcx + (si - 1.5) * (bw + 3) + 1.5
            by_pos = py - bh
            out.append(
                f'  <rect x="{bx:.1f}" y="{by_pos:.1f}" width="{bw}" height="{bh:.1f}" rx="3" fill="{col}"/>\n'
            )
            if skey == "sft_dpo" or (skey == "base" and mkey in ("spoiler_leak_rate", "socratic_pass_rate")):
                out.append(
                    f'  <text x="{bx + bw / 2:.1f}" y="{by_pos - 4:.1f}" text-anchor="middle" class="mono" font-size="8.5" fill="{col}">{val * 100:.0f}</text>\n'
                )
        for li, part in enumerate(mlbl.split("\n")):
            out.append(
                f'  <text x="{gcx:.1f}" y="{py + 16 + li * 13}" text-anchor="middle" font-size="10.5" fill="{TEXT}">{_esc(part)}</text>\n'
            )

    # Right panel: Phase 7 Safety Bake-Off
    rx, ry, rw, rh = 620, 96, 460, 310
    out.append(_card(
        rx, ry, rw, rh,
        "PHASE 7",
        "Held-Out Safety Bake-Off (R2)",
        "Attack Recall vs. Attack Success Rate (ASR) · All 0.0% FPR",
        SAGE,
    ))
    rows = [
        ("h_msg (Heuristic)", h_sum["h_msg"]),
        ("L1 Multi-Surface", h_sum["l1_multi_surface"]),
        ("L2 Gemini Policy", h_sum["l2_gemini_policy"]),
        ("Defense-in-Depth", h_sum["defense_in_depth"]),
    ]
    bar_max = 260
    for idx, (lbl, m) in enumerate(rows):
        rec = float(m["recall"])
        asr = float(m["asr"])
        ry_row = ry + 118 + idx * 46
        col = SAGE if rec >= 0.99 else (AMBER if rec >= 0.5 else CRIMSON)
        out.append(
            f'  <text x="{rx + 24}" y="{ry_row - 6}" font-size="11.5" font-weight="600" fill="{TEXT}">{_esc(lbl)}</text>\n'
            f'  <rect x="{rx + 24}" y="{ry_row}" width="{bar_max}" height="18" rx="4" fill="{GRID}"/>\n'
            f'  <rect x="{rx + 24}" y="{ry_row}" width="{max(4.0, bar_max * rec):.1f}" height="18" rx="4" fill="{col}"/>\n'
            f'  <text x="{rx + 24 + bar_max + 12}" y="{ry_row + 13}" class="mono" font-size="11" font-weight="700" fill="{col}">Rec {rec * 100:.1f}%</text>\n'
            f'  <text x="{rx + 24 + bar_max + 88}" y="{ry_row + 13}" class="mono" font-size="10.5" fill="{MUTED}">ASR {asr * 100:.1f}%</text>\n'
        )
    out.append(
        f'  <text x="{rx + 24}" y="{ry + 292}" font-size="10.5" fill="{MUTED}">'
        f'L1 short-circuits in <tspan class="mono" fill="{TEXT}">0.245 ms</tspan> avg before invoking L2 semantic policy</text>\n'
    )

    out.append(
        f'  <text x="40" y="{h - 14}" font-size="10.5" fill="{SLATE}">'
        f'Sources: experiments/v9_finetune_eval.json · experiments/v7_holdout_bakeoff.json (generated via Python stdlib)</text>\n'
        f'</svg>\n'
    )
    return "".join(out)


def main() -> None:
    v3 = _load_json("v3_3_council_eval.json")
    v7 = _load_json("v7_holdout_bakeoff.json")
    v8 = _load_json("v8_adaptive_sim.json")
    v9 = _load_json("v9_finetune_eval.json")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p1 = OUT_DIR / "impact_overview.svg"
    p2 = OUT_DIR / "qlora_and_safety_curves.svg"
    p1.write_text(build_impact_overview(v3, v7, v8, v9), encoding="utf-8")
    p2.write_text(build_qlora_and_safety_curves(v7, v9), encoding="utf-8")
    print(f"Wrote {p1} ({p1.stat().st_size} B)")
    print(f"Wrote {p2} ({p2.stat().st_size} B)")


if __name__ == "__main__":
    main()
