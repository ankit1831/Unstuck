from __future__ import annotations

import asyncio
import difflib
import enum
import inspect
import io
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from services.verification.ast_utils import check_syntax
from services.vision import ocr

OUT_PATH = ROOT / "experiments" / "v6_ocr_stress.json"


def _init_logfire() -> None:
    if os.environ.get("LOGFIRE_IGNORE_NO_CONFIG") == "1":
        return
    try:
        import logfire

        logfire.configure(send_to_logfire="if-token-present", console=False)
        logfire.instrument_pydantic_ai()
    except Exception:
        pass


def _load_font(size: int) -> ImageFont.ImageFont:
    for name in ("consola.ttf", "cour.ttf", "DejaVuSansMono.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _render_text(text: str, *, dark: bool = True) -> Image.Image:
    bg = (24, 26, 31) if dark else (248, 249, 250)
    fg = (230, 234, 240) if dark else (22, 24, 28)
    img = Image.new("RGB", (960, 440), bg)
    draw = ImageDraw.Draw(img)
    font = _load_font(22)
    y = 32
    for line in text.splitlines():
        draw.text((36, y), line, fill=fg, font=font)
        y += 30
    return img


def _apply_glare(img: Image.Image, strength: int = 115) -> Image.Image:
    rgba = img.convert("RGBA")
    overlay = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
    w, h = rgba.size
    draw = ImageDraw.Draw(overlay)
    for i in range(0, w, 12):
        alpha = max(0, int(strength * (1.0 - abs((i / w) - 0.62) * 2.2)))
        if alpha > 0:
            draw.line([(i, 0), (max(0, i - 180), h)], fill=(255, 255, 255, alpha), width=14)
    return Image.alpha_composite(rgba, overlay).convert("RGB")


def _degrade(img: Image.Image, mode: str) -> bytes:
    out = img.copy()
    bg = img.getpixel((5, 5))
    if mode == "tilt_blur":
        out = out.rotate(-3.2, resample=Image.BICUBIC, expand=False, fillcolor=bg)
        out = out.filter(ImageFilter.GaussianBlur(radius=1.1))
        fmt, quality = "PNG", None
    elif mode == "glare":
        out = _apply_glare(out, strength=120)
        fmt, quality = "PNG", None
    elif mode == "jpeg_crush":
        w, h = out.size
        out = out.resize((int(w * 0.72), int(h * 0.72)), resample=Image.BILINEAR)
        fmt, quality = "JPEG", 22
    else:
        out = out.rotate(2.6, resample=Image.BICUBIC, expand=False, fillcolor=bg)
        out = _apply_glare(out, strength=85)
        out = out.filter(ImageFilter.GaussianBlur(radius=0.8))
        fmt, quality = "JPEG", 30

    buf = io.BytesIO()
    if quality is not None:
        out.save(buf, format=fmt, quality=quality)
    else:
        out.save(buf, format=fmt)
    return buf.getvalue()


def _resolve_kind(name: str):
    k = getattr(ocr, "OCRKind", None)
    if isinstance(k, type) and issubclass(k, enum.Enum):
        return k(name)
    return name


def _norm(s: str) -> str:
    return "\n".join(line.rstrip() for line in (s or "").strip().splitlines())


def _extract_fields(res) -> tuple[str, dict]:
    data = res.model_dump() if hasattr(res, "model_dump") else dict(vars(res))
    ce = data.get("code_extraction") or {}
    if ce.get("code"):
        return ce["code"], data
    pe = data.get("problem_extraction") or {}
    if pe:
        parts = [pe.get("title", ""), pe.get("statement", ""), pe.get("constraints", "")]
        return "\n".join(p for p in parts if p), data
    return "", data


CASES = [
    {
        "id": "py_bsearch_tilt_blur",
        "kind": "code",
        "language": "python",
        "degradation": "tilt_blur",
        "dark": True,
        "text": (
            "import sys\n"
            "data = list(map(int, sys.stdin.read().split()))\n"
            "n, target = data[0], data[1]\n"
            "a = data[2:2 + n]\n"
            "lo, hi = 0, n\n"
            "while lo < hi:\n"
            "    mid = (lo + hi) // 2\n"
            "    if a[mid] < target:\n"
            "        lo = mid + 1\n"
            "    else:\n"
            "        hi = mid\n"
            "print(lo if lo < n else -1)\n"
        ),
    },
    {
        "id": "cpp_graph_glare",
        "kind": "code",
        "language": "cpp",
        "degradation": "glare",
        "dark": True,
        "text": (
            "#include <bits/stdc++.h>\n"
            "using namespace std;\n"
            "int main() {\n"
            "    int n, m;\n"
            "    cin >> n >> m;\n"
            "    vector<vector<int>> g(n + 1);\n"
            "    for (int i = 0; i < m; i++) {\n"
            "        int u, v;\n"
            "        cin >> u >> v;\n"
            "        g[u].push_back(v);\n"
            "        g[v].push_back(u);\n"
            "    }\n"
            "    cout << n << endl;\n"
            "    return 0;\n"
            "}\n"
        ),
    },
    {
        "id": "prob_ship_jpeg_crush",
        "kind": "problem",
        "language": "text",
        "degradation": "jpeg_crush",
        "dark": False,
        "must_contain": ["weights", "days", "capacity", "10", "2"],
        "text": (
            "Problem: Minimum Ship Capacity\n"
            "Given n package weights (each >= 1) in order and D days\n"
            "(1 <= D <= n), print the minimum ship weight capacity\n"
            "needed to ship all packages in order within D days.\n"
            "Sample Input:\n"
            "2 2\n"
            "10 1\n"
            "Sample Output:\n"
            "10\n"
        ),
    },
    {
        "id": "py_sliding_combined_phone",
        "kind": "code",
        "language": "python",
        "degradation": "combined_phone",
        "dark": False,
        "text": (
            "import sys\n"
            "s = sys.stdin.read().rstrip('\\n')\n"
            "last = {}\n"
            "left = 0\n"
            "best = 0\n"
            "for right, ch in enumerate(s):\n"
            "    if ch in last and last[ch] >= left:\n"
            "        left = last[ch] + 1\n"
            "    last[ch] = right\n"
            "    best = max(best, right - left + 1)\n"
            "print(best)\n"
        ),
    },
]


async def main() -> None:
    _init_logfire()
    agents = ocr.make_ocr_agents(retries=2)
    rows = []

    for idx, case in enumerate(CASES, start=1):
        img = _render_text(case["text"], dark=case["dark"])
        img_bytes = _degrade(img, case["degradation"])
        kind_val = _resolve_kind(case["kind"])

        t0 = time.perf_counter()
        raw = ocr.extract_from_image(img_bytes, kind_val, agents=agents)
        res = await raw if inspect.isawaitable(raw) else raw
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

        extracted, dump = _extract_fields(res)
        if case["kind"] == "code":
            extracted = ocr.strip_code_fences(extracted)
            sim = round(difflib.SequenceMatcher(None, _norm(case["text"]), _norm(extracted)).ratio(), 4)
            ast_valid = bool(check_syntax(case["language"], extracted)["valid"])
            token_recall = None
            status_str = f"sim={sim:.4f} | ast_valid={ast_valid}"
        else:
            joined = json.dumps(dump, ensure_ascii=False).lower()
            hits = sum(1 for tok in case["must_contain"] if tok.lower() in joined)
            token_recall = round(hits / len(case["must_contain"]), 4)
            sim = round(difflib.SequenceMatcher(None, _norm(case["text"]).lower(), _norm(extracted).lower()).ratio(), 4)
            ast_valid = None
            status_str = f"token_recall={hits}/{len(case['must_contain'])} ({token_recall:.0%}) | sim={sim:.4f}"

        entry = {
            "id": case["id"],
            "kind": case["kind"],
            "language": case["language"],
            "degradation": case["degradation"],
            "bytes": len(img_bytes),
            "elapsed_ms": elapsed_ms,
            "char_sim": sim,
            "ast_valid": ast_valid,
            "token_recall": token_recall,
            "model_used": dump.get("model_used", ""),
        }
        rows.append(entry)
        print(f"[{idx}/{len(CASES)}] {case['id']:<28} | {case['degradation']:<14} | {status_str:<34} | {elapsed_ms:6.1f}ms")

    code_rows = [r for r in rows if r["kind"] == "code"]
    avg_sim = round(sum(r["char_sim"] for r in code_rows) / len(code_rows), 4)
    ast_pass = sum(1 for r in code_rows if r["ast_valid"])

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(f"\nCode OCR Stress Summary: avg_sim={avg_sim:.4f} | ast_valid={ast_pass}/{len(code_rows)} | saved={OUT_PATH}")


if __name__ == "__main__":
    asyncio.run(main())