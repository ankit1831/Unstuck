from __future__ import annotations

import io
import re
import time
from typing import Any, Literal
from services.gateway import ROLE_ROUTING_TABLE, create_routed_agent, gateway_span
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from pydantic_ai import Agent, BinaryContent

OCRKind = Literal["code", "problem"]

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB upload cap
MAX_IMAGE_DIM = 2048

FORMAT_TO_MEDIA_TYPE: dict[str, str] = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
}
'''
OCR_PRIMARY_MODEL = "google:gemini-3.5-flash-lite"
OCR_FALLBACKS = (
    "google:gemini-3.6-flash",
    "google:gemini-3.8-flash",
    "google:gemini-helium",
)
'''
OCR_PRIMARY_MODEL = ROLE_ROUTING_TABLE["ocr"].primary
OCR_FALLBACK_MODELS = list(ROLE_ROUTING_TABLE["ocr"].fallbacks)

CODE_OCR_INSTRUCTIONS = (
    "You are a literal code OCR transcriber for a competitive programming debugger.\n"
    "Transcribe every visible line of source code EXACTLY as written in the image.\n"
    "CRITICAL RULES:\n"
    "  1. Do NOT fix, optimize, or auto-correct bugs (keep typos like rstrip('.py'), "
    "int 0 instead of 0LL, '/' instead of '//', '<=' instead of '<', or 'pass').\n"
    "  2. Preserve indentation, punctuation, quotes, headers, and operators verbatim.\n"
    "  3. Put ONLY raw source code in `code` — no Markdown triple-backtick fences.\n"
    "  4. If any character is genuinely blurry or ambiguous (e.g. 'l' vs '1', '0' vs 'O'), "
    "record it in `notes` and set `confidence` accordingly."
    "  5. Normalize mathematical typography glyphs to ASCII operators ('<=' for '≤', '>=' for '≥', "
    "'!=' for '≠', '-' for '−') and straight quotes ('\"' / \"'\") so code stays syntactically valid.\n"

)

PROBLEM_OCR_INSTRUCTIONS = (
    "You are a structured problem-statement OCR extractor for competitive programming.\n"
    "Extract `title`, `statement`, `constraints`, `input_format`, `output_format`, and "
    "visible `samples` (`stdin` and `expected_stdout`) faithfully from the image.\n"
    "Normalize math comparison symbols consistently as ASCII ('<=', '>=', '!=') when unambiguous. "
    "Do NOT invent constraints or sample cases that are not visible. "
    "Record any clipped or blurry region in `notes` and set `confidence` accordingly."
)


class CodeExtraction(BaseModel):
    language: Literal["python", "cpp", "unknown"] = "unknown"
    code: str
    confidence: Literal["high", "medium", "low"] = "high"
    notes: list[str] = Field(default_factory=list)


class SampleIO(BaseModel):
    stdin: str
    expected_stdout: str


class ProblemExtraction(BaseModel):
    title: str
    statement: str
    constraints: str = ""
    input_format: str = ""
    output_format: str = ""
    samples: list[SampleIO] = Field(default_factory=list)
    suggested_language: Literal["python", "cpp", "either"] = "either"
    confidence: Literal["high", "medium", "low"] = "high"
    notes: list[str] = Field(default_factory=list)


class OCRResult(BaseModel):
    kind: OCRKind
    model_used: str
    latency_ms: float
    image_width: int
    image_height: int
    media_type: str
    code_extraction: CodeExtraction | None = None
    problem_extraction: ProblemExtraction | None = None
    warnings: list[str] = Field(default_factory=list)


_UNICODE_CODE_FIXES = str.maketrans({
    "\u2264": "<=",  # ≤
    "\u2265": ">=",  # ≥
    "\u2260": "!=",  # ≠
    "\u2212": "-",   # −
    "\u2018": "'",   # ‘
    "\u2019": "'",   # ’
    "\u201c": '"',   # “
    "\u201d": '"',   # ”
})


def strip_code_fences(text: str) -> str:
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    m = re.fullmatch(r"```[A-Za-z0-9_+-]*\s*\n(.*?)\n?```", raw, flags=re.DOTALL)
    body = m.group(1).strip("\n") if m else raw
    return body.translate(_UNICODE_CODE_FIXES)


def preprocess_image(image_bytes: bytes) -> tuple[bytes, str, int, int, list[str]]:
    """Validate format/size, auto-orient EXIF, and cap dimensions cleanly via Pillow."""
    if not image_bytes:
        raise ValueError("Uploaded image is empty.")
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise ValueError(f"Image exceeds max size of {MAX_IMAGE_BYTES // (1024 * 1024)} MB.")

    warnings: list[str] = []
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            fmt = (img.format or "").upper()
            if fmt not in FORMAT_TO_MEDIA_TYPE:
                raise ValueError(
                    f"Unsupported image format {fmt or 'unknown'!r}. Use PNG, JPEG, or WEBP."
                )
            media_type = FORMAT_TO_MEDIA_TYPE[fmt]
            oriented = ImageOps.exif_transpose(img)
            w, h = oriented.size
            if w < 16 or h < 16:
                raise ValueError(f"Image dimensions ({w}x{h}) are too small for OCR.")

            if max(w, h) > MAX_IMAGE_DIM:
                scale = MAX_IMAGE_DIM / float(max(w, h))
                new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
                resized = oriented.resize(new_size, Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                if fmt == "JPEG":
                    resized.convert("RGB").save(buf, format="JPEG", quality=92)
                    out_media = "image/jpeg"
                else:
                    resized.save(buf, format="PNG")
                    out_media = "image/png"
                warnings.append(f"Resized image from {w}x{h} to {new_size[0]}x{new_size[1]}.")
                return buf.getvalue(), out_media, new_size[0], new_size[1], warnings

            return image_bytes, media_type, w, h, warnings
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Invalid or unreadable image file: {type(exc).__name__}: {exc}") from exc


def make_ocr_agents(retries: int = 2) -> dict[str, Agent[Any, Any]]:
    """Build Gemini Vision extraction agents (no deprecated Gemini 3 sampling knobs)."""
    return {
        "code": create_routed_agent(
            "ocr",
            output_type=CodeExtraction,
            instructions=CODE_OCR_INSTRUCTIONS,
            retries=retries,
        ),
        "problem": create_routed_agent(
            "ocr",
            output_type=ProblemExtraction,
            instructions=PROBLEM_OCR_INSTRUCTIONS,
            retries=retries,
        ),
    }


def _served_model_name(res: Any, default: str = OCR_PRIMARY_MODEL) -> str:
    resp = getattr(res, "response", None)
    name = getattr(resp, "model_name", None)
    return str(name) if name else default


async def extract_from_image(
    image_bytes: bytes,
    kind: OCRKind,
    *,
    agents: dict[str, Any] | None = None,
) -> OCRResult:
    """Validate and extract structured code or problem details from a screenshot."""
    if kind not in ("code", "problem"):
        raise ValueError(f"Unsupported OCR kind {kind!r}; expected 'code' or 'problem'.")

    processed, media_type, w, h, warnings = preprocess_image(image_bytes)
    agent_map = agents if agents is not None else make_ocr_agents(retries=2)
    t0 = time.perf_counter()

    prompt_text = (
        "Transcribe the exact source code visible in this screenshot without fixing any bugs."
        if kind == "code"
        else "Extract the structured competitive programming problem statement and visible samples from this screenshot."
    )
    with gateway_span("unstuck.gateway.ocr", role="ocr", kind=kind):
        res = await agent_map[kind].run(
            [prompt_text, BinaryContent(data=processed, media_type=media_type)]
        )
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    model_used = _served_model_name(res)

    if kind == "code":
        extraction: CodeExtraction = res.output
        cleaned_code = strip_code_fences(extraction.code)
        extraction = extraction.model_copy(update={"code": cleaned_code})
        if extraction.confidence == "low":
            warnings.append("Low OCR confidence — please review the transcribed code before verifying.")
        return OCRResult(
            kind="code",
            model_used=model_used,
            latency_ms=latency_ms,
            image_width=w,
            image_height=h,
            media_type=media_type,
            code_extraction=extraction,
            warnings=warnings,
        )

    prob: ProblemExtraction = res.output
    if prob.confidence == "low":
        warnings.append("Low OCR confidence — please verify constraints and samples before verifying.")
    return OCRResult(
        kind="problem",
        model_used=model_used,
        latency_ms=latency_ms,
        image_width=w,
        image_height=h,
        media_type=media_type,
        problem_extraction=prob,
        warnings=warnings,
    )