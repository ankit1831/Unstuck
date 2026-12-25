from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "benchmarks" / "v4_0_ocr"
IMG_DIR = OUT_DIR / "images"

MONO_CANDIDATES = (
    r"C:\Windows\Fonts\consola.ttf",
    r"C:\Windows\Fonts\cour.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
)
SANS_CANDIDATES = (
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)
SANS_BOLD_CANDIDATES = (
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


def _load_font(candidates: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in candidates:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size=size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _render_code_image(path: Path, filename: str, code: str, *, dark: bool) -> None:
    lines = code.rstrip("\n").splitlines()
    font = _load_font(MONO_CANDIDATES, 22)
    header_font = _load_font(SANS_BOLD_CANDIDATES, 18)

    bg = (15, 23, 42) if dark else (248, 250, 252)
    bar = (30, 41, 59) if dark else (226, 232, 240)
    border = (51, 65, 85) if dark else (203, 213, 225)
    gutter_fg = (100, 116, 139) if dark else (148, 163, 184)
    text_fg = (226, 232, 240) if dark else (15, 23, 42)
    header_fg = (203, 213, 225) if dark else (30, 41, 59)

    w = 1080
    line_h = 34
    top_pad = 64
    h = max(280, top_pad + len(lines) * line_h + 44)

    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, w, 46], fill=bar)
    draw.line([0, 46, w, 46], fill=border, width=2)

    # Traffic-light window dots + filename tab
    for i, col in enumerate(((244, 63, 94), (245, 158, 11), (16, 185, 129))):
        cx = 26 + i * 24
        draw.ellipse([cx - 7, 16, cx + 7, 30], fill=col)
    draw.text((112, 12), filename, fill=header_fg, font=header_font)

    for idx, line in enumerate(lines, 1):
        y = top_pad + (idx - 1) * line_h
        draw.text((22, y), f"{idx:2d}", fill=gutter_fg, font=font)
        draw.text((78, y), line, fill=text_fg, font=font)

    img.save(path, format="PNG")


def _render_problem_image(path: Path, item: dict[str, Any], *, dark: bool) -> None:
    title_font = _load_font(SANS_BOLD_CANDIDATES, 28)
    head_font = _load_font(SANS_BOLD_CANDIDATES, 19)
    body_font = _load_font(SANS_CANDIDATES, 20)
    mono_font = _load_font(MONO_CANDIDATES, 19)

    bg = (15, 23, 42) if dark else (255, 255, 255)
    card = (30, 41, 59) if dark else (241, 245, 249)
    title_fg = (125, 211, 252) if dark else (30, 64, 175)
    head_fg = (165, 180, 252) if dark else (51, 65, 85)
    body_fg = (226, 232, 240) if dark else (15, 23, 42)
    border = (51, 65, 85) if dark else (203, 213, 225)

    w = 1080
    tmp = Image.new("RGB", (w, 100), bg)
    td = ImageDraw.Draw(tmp)
    margin = 44
    max_w = w - 2 * margin

    sections: list[tuple[str, str, bool]] = [
        ("Problem Statement", item["statement"], False),
        ("Input Format", item["input_format"], False),
        ("Output Format", item["output_format"], False),
        ("Constraints", item["constraints"], True),
    ]

    h = 102
    wrapped_sections: list[tuple[str, list[str], bool]] = []
    for label, content, is_mono in sections:
        fnt = mono_font if is_mono else body_font
        wlines = _wrap_text(td, content, fnt, max_w)
        wrapped_sections.append((label, wlines, is_mono))
        h += 34 + len(wlines) * 30 + 18

    sample = item["samples"][0]
    in_lines = sample["stdin"].splitlines()
    out_lines = sample["expected_stdout"].splitlines()
    sample_box_h = 46 + max(len(in_lines), len(out_lines)) * 28 + 18
    h += 34 + sample_box_h + 36

    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)
    draw.text((margin, 32), item["title"], fill=title_fg, font=title_font)
    draw.line([margin, 74, w - margin, 74], fill=border, width=2)

    y = 94
    for label, wlines, is_mono in wrapped_sections:
        draw.text((margin, y), label, fill=head_fg, font=head_font)
        y += 32
        fnt = mono_font if is_mono else body_font
        for ln in wlines:
            draw.text((margin, y), ln, fill=body_fg, font=fnt)
            y += 30
        y += 18

    draw.text((margin, y), "Sample 1", fill=head_fg, font=head_font)
    y += 32
    half_w = (max_w - 20) // 2
    draw.rectangle([margin, y, margin + half_w, y + sample_box_h], fill=card, outline=border, width=2)
    draw.rectangle(
        [margin + half_w + 20, y, w - margin, y + sample_box_h], fill=card, outline=border, width=2
    )
    draw.text((margin + 16, y + 10), "Input:", fill=head_fg, font=head_font)
    for i, ln in enumerate(in_lines):
        draw.text((margin + 16, y + 40 + i * 28), ln, fill=body_fg, font=mono_font)
    draw.text((margin + half_w + 36, y + 10), "Output:", fill=head_fg, font=head_font)
    for i, ln in enumerate(out_lines):
        draw.text((margin + half_w + 36, y + 40 + i * 28), ln, fill=body_fg, font=mono_font)

    img.save(path, format="PNG")


CODE_CASES: list[dict[str, Any]] = [
    {
        "id": "ocr_code_01_py_rstrip_dark",
        "kind": "code",
        "theme": "dark",
        "filename": "strip_py.py",
        "language": "python",
        "code": "s = input().strip()\nprint(s.rstrip('.py'))\n",
        "critical_tokens": ["input().strip()", "rstrip('.py')"],
    },
    {
        "id": "ocr_code_02_cpp_overflow_light",
        "kind": "code",
        "theme": "light",
        "filename": "sum_array.cpp",
        "language": "cpp",
        "code": (
            "#include <iostream>\n"
            "#include <vector>\n"
            "#include <numeric>\n"
            "int main() {\n"
            "    int n;\n"
            "    std::cin >> n;\n"
            "    std::vector<long long> a(n);\n"
            "    for (auto &x : a) std::cin >> x;\n"
            "    std::cout << std::accumulate(a.begin(), a.end(), 0);\n"
            "}\n"
        ),
        "critical_tokens": ["<numeric>", "vector<long long>", "std::accumulate(a.begin(), a.end(), 0)"],
    },
    {
        "id": "ocr_code_03_py_float_dark",
        "kind": "code",
        "theme": "dark",
        "filename": "half_floor.py",
        "language": "python",
        "code": "n = int(input())\nprint(int(n / 2))\n",
        "critical_tokens": ["int(input())", "int(n / 2)"],
    },
    {
        "id": "ocr_code_04_cpp_negmod_light",
        "kind": "code",
        "theme": "light",
        "filename": "mod_pos.cpp",
        "language": "cpp",
        "code": (
            "#include <iostream>\n"
            "int main() {\n"
            "    long long a, m;\n"
            "    std::cin >> a >> m;\n"
            "    std::cout << (a % m);\n"
            "}\n"
        ),
        "critical_tokens": ["long long a, m;", "std::cin >> a >> m;", "(a % m)"],
    },
]

PROBLEM_CASES: list[dict[str, Any]] = [
    {
        "id": "ocr_prob_01_strip_py_light",
        "kind": "problem",
        "theme": "light",
        "title": "Strip Trailing Extension",
        "statement": (
            "Given a single filename token s, remove a single trailing '.py' suffix if present, "
            "and print the resulting string."
        ),
        "input_format": "A single line containing string s without spaces.",
        "output_format": "Print the modified filename.",
        "constraints": "1 <= len(s) <= 1000",
        "samples": [{"stdin": "script.ppyy", "expected_stdout": "script.ppyy"}],
    },
    {
        "id": "ocr_prob_02_sum_array_dark",
        "kind": "problem",
        "theme": "dark",
        "title": "Exact Array Sum",
        "statement": "Given n integers, compute and print their exact sum without overflow.",
        "input_format": "First line contains integer n. Second line contains n space-separated integers.",
        "output_format": "Print a single integer representing the sum.",
        "constraints": "1 <= n <= 200000, -10^9 <= a[i] <= 10^9",
        "samples": [
            {
                "stdin": "3\n1000000000 1000000000 1000000000",
                "expected_stdout": "3000000000",
            }
        ],
    },
    {
        "id": "ocr_prob_03_mod_pos_light",
        "kind": "problem",
        "theme": "light",
        "title": "Non-Negative Remainder",
        "statement": "Given integer a and positive integer m, compute the canonical remainder a mod m.",
        "input_format": "One line with two integers a and m.",
        "output_format": "Print one integer in [0, m - 1].",
        "constraints": "-10^18 <= a <= 10^18, 1 <= m <= 10^9",
        "samples": [{"stdin": "-1 3", "expected_stdout": "2"}],
    },
    {
        "id": "ocr_prob_04_shortest_path_dark",
        "kind": "problem",
        "theme": "dark",
        "title": "Weighted Shortest Paths",
        "statement": (
            "Given a directed graph with n vertices, m edges, and positive edge weights, "
            "print the shortest distance from vertex 1 to every vertex."
        ),
        "input_format": "First line: n and m. Next m lines: u, v, w.",
        "output_format": "Print n space-separated shortest distances from node 1.",
        "constraints": "1 <= n <= 1000, 1 <= m <= 20000, 1 <= w <= 10^6",
        "samples": [{"stdin": "3 2\n1 2 4\n2 3 5", "expected_stdout": "0 4 9"}],
    },
]


def main() -> None:
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    manifest_rows: list[dict[str, Any]] = []

    for c in CODE_CASES:
        out_png = IMG_DIR / f"{c['id']}.png"
        _render_code_image(out_png, c["filename"], c["code"], dark=(c["theme"] == "dark"))
        row = dict(c)
        row["image_path"] = str(out_png.relative_to(ROOT)).replace("\\", "/")
        manifest_rows.append(row)

    for p in PROBLEM_CASES:
        out_png = IMG_DIR / f"{p['id']}.png"
        _render_problem_image(out_png, p, dark=(p["theme"] == "dark"))
        row = dict(p)
        row["image_path"] = str(out_png.relative_to(ROOT)).replace("\\", "/")
        manifest_rows.append(row)

    manifest_path = OUT_DIR / "manifest.jsonl"
    manifest_path.write_text(
        "\n".join(json.dumps(r) for r in manifest_rows) + "\n",
        encoding="utf-8",
    )
    print(f"Generated {len(manifest_rows)} OCR benchmark PNGs -> {IMG_DIR}")
    print(f"Saved manifest -> {manifest_path}")


if __name__ == "__main__":
    main()