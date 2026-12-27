from __future__ import annotations

import asyncio
import copy
import hashlib
import os
import re
import sys
import time
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterable
from contextlib import asynccontextmanager
from services.learner import LearnerStore
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from services.gateway import (
    SessionCallBudget,
    create_routed_agent,
    gateway_span,
    get_default_cache,
    get_gateway_status,
)
from services.learner.analytics import build_user_dashboard
from services.learner.auth import UserAuthStore
from services.learner.system_metrics import build_system_metrics
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.capabilities import ModelFallback

load_dotenv(ROOT / ".env")

from services.api.presets import PRESETS, get_preset, public_presets
from services.council.agents import CouncilMode, make_council_agents
from services.council.graph import render_council_mermaid, run_council
from services.council.schemas import (
    ChatTurn,
    CouncilInput,
    CouncilResult,
    DiagnosisNote,
    HintLevel,
)
from services.mcp.tools import (
    generate_code_mutants_tool,
    profile_complexity_tool,
    verify_submission_tool,
)
from services.sandbox.executor import (
    get_available_runnable_languages,
    resolve_exec_backend,
)
from services.verification.fast_runner import fast_verify_submission
from services.verification.lang_detect import (
    RUNNABLE_LANGUAGES,
    LanguageDetection,
    detect_language,
    normalize_language_hint,
    resolve_submission_language,
)
from services.verification.leetcode_adapter import (
    _is_weak_statement,
    detect_submission_mode,
    prepare_submission_for_verification,
)
from services.verification.seed_oracles import match_seed_oracle
from services.vision.ocr import OCRResult, extract_from_image

WEB_DIR = ROOT / "web"
MAX_SESSIONS = 100
MAX_HISTORY_TURNS = 8
KEEPALIVE_TIMEOUT_S = 10.0
VERIFY_TIMEOUT_S = 45.0
INFER_TIMEOUT_S = 12.0

VerifyFn = Callable[..., Awaitable[dict[str, Any]]]
ProfileFn = Callable[..., dict[str, Any]]
MutantsFn = Callable[..., dict[str, Any]]
CouncilFn = Callable[..., Awaitable[CouncilResult]]
OCRFn = Callable[..., Awaitable[OCRResult]]
InferProblemFn = Callable[..., Awaitable[dict[str, Any]]]


class InferredProblem(BaseModel):
    confident: bool = False
    problem_id: str = ""
    title: str = ""
    statement: str = ""


class DetectLanguageRequest(BaseModel):
    code: str = Field(default="", max_length=25_000)


class InferProblemRequest(BaseModel):
    language: str = Field(default="auto", max_length=32)
    code: str = Field(min_length=1, max_length=25_000)


class MutantsRequest(BaseModel):
    language: str = Field(default="auto", max_length=32)
    code: str = Field(min_length=1, max_length=25_000)
    base_id: str = Field(default="submission", max_length=48)
    max_mutants: int = Field(default=6, ge=1, le=12)


class ProfileRequest(BaseModel):
    language: Literal["python", "cpp"]
    code: str = Field(min_length=1, max_length=25_000)
    scaling_inputs: list[dict[str, Any]] = Field(min_length=3, max_length=8)
    max_n: int = Field(default=100_000, ge=1, le=10_000_000)
    time_limit: int = Field(default=5, ge=1, le=10)


class VerifyRequest(BaseModel):
    session_id: str | None = None
    preset_id: str | None = None
    language: str = Field(default="auto", max_length=32)
    problem: str = Field(default="custom_problem", max_length=120)
    statement: str = Field(default="", max_length=10_000)
    student_code: str = Field(min_length=1, max_length=25_000)
    hint_level: HintLevel = 1
    demo_replay: bool = False
    max_fuzz_tests: int = Field(default=10, ge=1, le=15)
    fuzz_seed: int = 42


class SessionStreamRequest(BaseModel):
    session_id: str | None = None
    preset_id: str | None = None
    language: str = Field(default="auto", max_length=32)
    problem: str = Field(default="custom_problem", max_length=120)
    statement: str = Field(default="", max_length=10_000)
    student_code: str = Field(min_length=1, max_length=25_000)
    student_message: str = Field(
        default="I am stuck on this submission. Can you give me a guiding hint?",
        min_length=1,
        max_length=2_000,
    )
    requested_hint_level: HintLevel = 1
    mode: CouncilMode = "fast"
    tutor_tone: Literal["simple", "standard"] = "simple"
    demo_replay: bool = False
    skip_verification: bool = False
    run_profiler: bool = False
    scaling_inputs: list[dict[str, Any]] | None = None
    max_n: int = Field(default=100_000, ge=1, le=10_000_000)
    use_spoiler_guard: bool = True
    use_groq_prompt_guard: bool = False

    non_blocking_l1: bool = False
    learner_id: str = Field(default="default_learner", max_length=64)
    adaptive_hinting: bool = False


class PostmortemRequest(BaseModel):
    confirm_reveal: bool = False

class AuthRegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    passcode: str = Field(min_length=4, max_length=64)
    display_name: str = Field(default="", max_length=64)


class AuthLoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    passcode: str = Field(min_length=4, max_length=64)

@dataclass
class SessionRecord:
    session_id: str
    preset_id: str | None = None
    language: str = "python"
    problem: str = ""
    statement: str = ""
    student_code: str = ""
    verification_report: dict[str, Any] | None = None
    diagnosis_private: DiagnosisNote | None = None
    extra_forbidden_terms: list[str] = field(default_factory=list)
    max_hint_level_seen: int = 0
    conversation: list[ChatTurn] = field(default_factory=list)
    hints_history: list[dict[str, Any]] = field(default_factory=list)
    last_spoiler_verdicts: list[dict[str, Any]] = field(default_factory=list)
    updated_at: float = field(default_factory=time.time)
    pending_verify_task: asyncio.Task[None] | None = None
    verify_source: str = "none"
    fingerprint: str = ""
    call_budget: SessionCallBudget = field(default_factory=SessionCallBudget)


class SessionStore:
    """Bounded in-memory session cache keeping diagnoses and forbidden terms server-side."""

    def __init__(self, max_items: int = MAX_SESSIONS) -> None:
        self._max_items = max_items
        self._items: OrderedDict[str, SessionRecord] = OrderedDict()

    def get(self, session_id: str | None) -> SessionRecord | None:
        if not session_id:
            return None
        rec = self._items.get(session_id)
        if rec is not None:
            self._items.move_to_end(session_id)
        return rec

    def get_or_create(self, session_id: str | None) -> SessionRecord:
        existing = self.get(session_id)
        if existing is not None:
            return existing
        sid = session_id.strip() if (session_id and session_id.strip()) else str(uuid.uuid4())
        rec = SessionRecord(session_id=sid)
        self._items[sid] = rec
        while len(self._items) > self._max_items:
            self._items.popitem(last=False)
        return rec


_INFER_INSTRUCTIONS = (
    "Identify the well-known LeetCode or competitive programming problem from the given "
    "`class Solution` entry method signature and code.\n"
    "RULES:\n"
    "  1. Set `confident=True` ONLY if the method name and signature unambiguously match a "
    "standard problem (e.g., `longestPalindrome(string s)`, `isAdditiveNumber(string num)`, `twoSum`).\n"
    "  2. If it is generic or ambiguous (e.g., `solve`, `calc`, `foo`), set `confident=False` and leave fields empty.\n"
    "  3. When confident, write a concise 2-4 sentence `statement` including return requirements, "
    "tie-breaking notes (if any), and 1-2 short examples. Do NOT mention or leak the solution/fix.\n"
    "  4. `problem_id` should be short lowercase snake_case prefixed with `lc_` (e.g., `lc_longest_palindrome`)."
)


_GENERIC_METHOD_NAMES = frozenset(
    {"solve", "calc", "foo", "bar", "main", "helper", "dfs", "bfs", "run", "func", "fn"}
)


def _make_infer_agent() -> Agent[Any, InferredProblem]:
    return create_routed_agent(
        "infer_problem",
        output_type=InferredProblem,
        instructions=_INFER_INSTRUCTIONS,
        retries=1,
    )


async def default_infer_problem(language: str, code: str, method_name: str) -> dict[str, Any]:
    clean_method = method_name.strip()
    cacheable = clean_method.lower() not in _GENERIC_METHOD_NAMES
    cache_key = f"{language}::{clean_method}"
    cache = get_default_cache()
    if cacheable:
        hit = cache.get("infer_problem", cache_key)
        if hit is not None:
            with gateway_span(
                "unstuck.gateway.infer_problem",
                role="infer_problem",
                cache_hit=True,
                language=language,
            ):
                return hit

    agent = _make_infer_agent()
    prompt = f"Language: {language}\nEntry method: {clean_method}\nCode:\n{code[:4000]}\n"
    with gateway_span(
        "unstuck.gateway.infer_problem",
        role="infer_problem",
        cache_hit=False,
        language=language,
    ):
        res = await asyncio.wait_for(agent.run(prompt), timeout=INFER_TIMEOUT_S)
    out: InferredProblem = res.output
    slug = re.sub(r"[^a-z0-9]+", "_", (out.problem_id or out.title or clean_method).lower()).strip("_")[:48]
    payload = {
        "confident": bool(out.confident and out.statement.strip()),
        "problem_id": slug or f"lc_{clean_method.lower()}",
        "title": out.title.strip() or clean_method,
        "statement": out.statement.strip(),
    }
    if cacheable and payload["confident"]:
        model_used = str(getattr(getattr(res, "response", None), "model_name", "") or "")
        cache.set("infer_problem", cache_key, payload, model_used=model_used)
    return payload
def _norm_code(text: str) -> str:
    return (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()


def compute_submission_fingerprint(language: str, code: str, statement: str) -> str:
    norm_lang = normalize_language_hint(language)
    payload = f"{norm_lang}\n---\n{_norm_code(code)}\n---\n{_norm_code(statement)}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


def _resolve_lang_and_precheck(
    requested_language: str,
    code: str,
) -> tuple[str, LanguageDetection, bool, dict[str, Any] | None]:
    effective_lang, det, mismatch = resolve_submission_language(requested_language, code)
    if mismatch:
        return (
            effective_lang,
            det,
            True,
            {
                "verdict": "runtime_or_compile_error",
                "verified_bug": True,
                "fault_tags": ["language_mismatch"],
                "detected_language": det.language,
                "language_confidence": det.confidence,
                "suggested_language": det.language,
                "summary": (
                    f"You selected {effective_lang}, but this code looks like {det.display_name} "
                    f"({det.confidence} confidence). Switch the language dropdown to {det.display_name} "
                    "(or Auto-detect) and re-run."
                ),
            },
        )
    if effective_lang not in RUNNABLE_LANGUAGES:
        label = det.display_name if det.language != "unknown" else "an unrecognized language"
        return (
            effective_lang,
            det,
            False,
            {
                "verdict": "verification_error",
                "verified_bug": False,
                "fault_tags": ["unsupported_language"],
                "detected_language": det.language,
                "language_confidence": det.confidence,
                "summary": (
                    f"Detected {label}. Live verification currently supports Python, C++, C, Java, and JavaScript only — "
                    "skipping sandbox and heading straight to Tutor review."
                ),
            },
        )
    return effective_lang, det, False, None


def _code_matches_preset(code: str, preset: dict[str, Any] | None) -> bool:
    if not preset:
        return False
    starter = _norm_code(str(preset.get("student_code") or ""))
    return bool(starter and _norm_code(code) == starter)


def redact_report_for_level(
    report: dict[str, Any],
    hint_level: int,
) -> tuple[dict[str, Any], bool]:
    """Return a frontend-safe VerificationReport; hide counterexample at Hint Level 1."""
    public = copy.deepcopy(report)
    public.pop("council_context", None)

    has_bug = bool(public.get("verified_bug", False))
    has_ce = isinstance(public.get("counterexample"), dict)
    if has_bug and hint_level < 2 and has_ce:
        public["counterexample"] = None
        return public, True
    return public, False


def _merge_terms(*lists: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for lst in lists:
        for t in lst:
            s = str(t).strip()
            k = s.lower()
            if s and k not in seen:
                seen.add(k)
                out.append(s)
    return out


def _build_public_hint(result: CouncilResult, history_turns: int) -> dict[str, Any]:
    return {
        "student_message": result.student_message,
        "hint_level": result.hint_level,
        "verdict": result.verdict,
        "verified_bug": result.verified_bug,
        "guard_decision": result.guard_decision,
        "attempts_used": result.attempts_used,
        "used_safe_fallback": result.used_safe_fallback,
        "injection_risk": result.injection_check.risk_type,
        "injection_suspicious": result.injection_check.is_suspicious,
        "models_used": result.models_used,
        "latency_ms": result.latency_ms,
        "history_turns": history_turns,
    }


def _maybe_configure_logfire(app: FastAPI) -> None:
    if os.environ.get("LOGFIRE_IGNORE_NO_CONFIG") == "1":
        return
    try:
        import logfire

        logfire.configure(send_to_logfire="if-token-present", console=False)
        logfire.instrument_pydantic_ai()
        if hasattr(logfire, "instrument_fastapi"):
            logfire.instrument_fastapi(app)
    except Exception:
        pass


def create_app(
    *,
    verify_fn: VerifyFn | None = None,
    profile_fn: ProfileFn | None = None,
    mutants_fn: MutantsFn | None = None,
    council_fn: CouncilFn | None = None,
    ocr_fn: OCRFn | None = None,
    infer_fn: InferProblemFn | None = None,
    learner_store: LearnerStore | None = None,
    web_dir: Path | None = None,
    configure_logfire: bool = False,
) -> FastAPI:
    verify_impl = verify_fn or verify_submission_tool
    profile_impl = profile_fn or profile_complexity_tool
    mutants_impl = mutants_fn or generate_code_mutants_tool
    council_impl = council_fn or run_council
    ocr_impl = ocr_fn or extract_from_image
    infer_impl = infer_fn or default_infer_problem
    static_root = web_dir if web_dir is not None else WEB_DIR

    store = SessionStore()
    learner_db = learner_store if learner_store is not None else LearnerStore()
    auth_db = UserAuthStore(db_path=learner_db.db_path)
    cached_agents_by_mode: dict[str, dict[str, Any]] = {}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield

    app = FastAPI(
        title="Unstuck API",
        version="4.4.0",
        description="Verification-first Socratic competitive programming tutor with live SSE streaming and LeetCode support.",
        lifespan=lifespan,
    )

    if configure_logfire:
        _maybe_configure_logfire(app)

    cors_raw = os.environ.get("UNSTUCK_CORS_ORIGINS", "").strip()
    if cors_raw:
        origins = [o.strip() for o in cors_raw.split(",") if o.strip()]
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["*"],
        )

    def _get_council_agents(mode: CouncilMode) -> dict[str, Any]:
        if council_fn is not None:
            return {}
        if mode not in cached_agents_by_mode:
            cached_agents_by_mode[mode] = make_council_agents(retries=2, mode=mode)
        return cached_agents_by_mode[mode]

    @app.get("/health")
    async def health() -> dict[str, Any]:
        has_index = (static_root / "index.html").exists()
        has_app = (static_root / "app.html").exists()
        return {
            "status": "ok",
            "version": "4.4.0",
            "modes": ["fast", "deep"],
            "leetcode_adapter": True,
            "problem_inference": True,
            "language_autodetect": True,
            "runnable_languages": get_available_runnable_languages(),
            "verify_timeout_s": VERIFY_TIMEOUT_S,
            "preset_count": len(public_presets()),
            "ui_ready": has_app or has_index,
            "landing_ready": has_index,
            "app_ready": has_app or has_index,
            "gateway": get_gateway_status()
        }

    @app.get("/api/presets")
    async def list_presets() -> dict[str, Any]:
        return {"presets": public_presets()}

    @app.get("/api/council/graph")
    async def council_graph() -> dict[str, Any]:
        return {"mermaid": render_council_mermaid()}

    @app.post("/api/detect-language")
    async def api_detect_language(req: DetectLanguageRequest) -> dict[str, Any]:
        return detect_language(req.code).model_dump()

    @app.post("/api/infer-problem")
    async def api_infer_problem(req: InferProblemRequest) -> dict[str, Any]:
        effective_lang, _det, mismatch, _pre = _resolve_lang_and_precheck(req.language, req.code)
        if mismatch or effective_lang not in ("python", "cpp"):
            return {"confident": False, "problem_id": "", "title": "", "statement": ""}
        analysis = detect_submission_mode(effective_lang, req.code)  # type: ignore[arg-type]
        if analysis.mode != "leetcode" or analysis.signature is None:
            return {"confident": False, "problem_id": "", "title": "", "statement": ""}
        try:
            return await infer_impl(effective_lang, req.code, analysis.signature.method_name)
        except Exception:
            return {"confident": False, "problem_id": "", "title": "", "statement": ""}

    @app.post("/api/mutants")
    async def api_mutants(req: MutantsRequest) -> dict[str, Any]:
        effective_lang, det, mismatch, _pre = _resolve_lang_and_precheck(req.language, req.code)
        if mismatch:
            raise HTTPException(
                status_code=400,
                detail=f"Selected {effective_lang}, but code looks like {det.display_name}. Switch language first.",
            )
        if effective_lang not in ("python", "cpp"):
            raise HTTPException(
                status_code=400,
                detail=f"Mutant generation currently supports Python and C++ only (detected {det.display_name}).",
            )
        return mutants_impl(
            language=effective_lang,
            code=req.code,
            base_id=req.base_id,
            max_mutants=req.max_mutants,
        )

    @app.post("/api/profile")
    async def api_profile(req: ProfileRequest) -> dict[str, Any]:
        res = await asyncio.to_thread(
            profile_impl,
            language=req.language,
            code=req.code,
            scaling_inputs=req.scaling_inputs,
            max_n=req.max_n,
            time_limit=req.time_limit,
        )
        if not res.get("ok"):
            raise HTTPException(status_code=422, detail=res.get("error", "Profiling failed."))
        return res

    @app.post("/api/ocr")
    async def api_ocr(
        file: UploadFile = File(...),
        kind: str = Form("code"),
    ) -> dict[str, Any]:
        if kind not in ("code", "problem"):
            raise HTTPException(status_code=400, detail="kind must be 'code' or 'problem'.")
        data = await file.read()
        try:
            ocr_res = await ocr_impl(data, kind)  # type: ignore[arg-type]
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Vision OCR provider error: {type(exc).__name__}: {exc}",
            ) from exc
        return ocr_res.model_dump()

    @app.post("/api/verify")
    async def api_verify(req: VerifyRequest) -> dict[str, Any]:
        rec = store.get_or_create(req.session_id)
        preset = get_preset(req.preset_id)
        matches_preset = _code_matches_preset(req.student_code, preset)
        effective_preset_id = req.preset_id if matches_preset else None
        effective_lang, det, mismatch, lang_precheck = _resolve_lang_and_precheck(req.language, req.student_code)

        code_changed = bool(rec.student_code and _norm_code(rec.student_code) != _norm_code(req.student_code))
        preset_changed = bool(rec.preset_id and rec.preset_id != effective_preset_id)
        if rec.pending_verify_task and not rec.pending_verify_task.done():
            rec.pending_verify_task.cancel()
        rec.pending_verify_task = None

        rec.preset_id = effective_preset_id
        rec.language = effective_lang
        rec.problem = req.problem
        rec.statement = req.statement
        rec.student_code = req.student_code
        rec.extra_forbidden_terms = (
            _merge_terms(preset.get("extra_forbidden_terms") or [])
            if (preset and matches_preset)
            else []
        )

        if req.demo_replay and preset and matches_preset and preset.get("verified_report"):
            report = copy.deepcopy(preset["verified_report"])
            source = "verified_snapshot"
        elif lang_precheck is not None:
            report = lang_precheck
            source = "local_precheck"
        else:
            prepared = prepare_submission_for_verification(
                effective_lang, req.student_code, req.statement, req.problem  # type: ignore[arg-type]
            )
            if prepared.precheck_report is not None:
                report = prepared.precheck_report
                source = "local_precheck"
            else:
                sig = prepared.analysis.signature
                try:
                    if verify_fn is not None:
                        report = await asyncio.wait_for(
                            verify_impl(
                                language=effective_lang,
                                problem=prepared.effective_problem,
                                statement=prepared.effective_statement,
                                code=prepared.wrapped_code,
                                max_fuzz_tests=req.max_fuzz_tests,
                                fuzz_seed=req.fuzz_seed,
                            ),
                            timeout=VERIFY_TIMEOUT_S,
                        )
                        source = "live_sandbox"
                    else:
                        report = await asyncio.wait_for(
                            fast_verify_submission(
                                language=effective_lang,
                                problem=prepared.effective_problem,
                                statement=prepared.effective_statement,
                                code=prepared.wrapped_code,
                                original_code=req.student_code,
                                signature=sig,
                                max_fuzz_tests=req.max_fuzz_tests,
                                fuzz_seed=req.fuzz_seed,
                            ),
                            timeout=VERIFY_TIMEOUT_S,
                        )
                        source = str(report.get("verify_tier") or "live_sandbox")
                    if prepared.analysis.mode in ("leetcode", "standalone_function") and sig is not None:
                        report["submission_mode"] = prepared.analysis.mode
                        report["entry_method"] = f"{sig.method_name}({', '.join(p.name for p in sig.params)})"
                except TimeoutError:
                    source = "timeout_fallback"
                    report = {
                        "verdict": "verification_error",
                        "verified_bug": False,
                        "fault_tags": ["verification_timeout"],
                        "summary": f"Live verification exceeded {int(VERIFY_TIMEOUT_S)}s.",
                    }

        fp = compute_submission_fingerprint(effective_lang, req.student_code, req.statement)
        rec.verification_report = report
        rec.verify_source = source
        rec.fingerprint = fp
        rec.diagnosis_private = None
        if code_changed or preset_changed:
            rec.conversation = []
            rec.hints_history = []
            rec.max_hint_level_seen = 0
        rec.updated_at = time.time()
        public_report, locked = redact_report_for_level(report, req.hint_level)
        return {
            "session_id": rec.session_id,
            "source": source,
            "effective_language": effective_lang,
            "detected_language": det.language,
            "language_confidence": det.confidence,
            "language_mismatch": mismatch,
            "fingerprint": fp,
            "public_report": public_report,
            "counterexample_locked": locked,
        }

    @app.post("/api/session/stream", response_class=EventSourceResponse)
    async def stream_session(req: SessionStreamRequest) -> AsyncIterable[ServerSentEvent]:
        rec = store.get_or_create(req.session_id)
        preset = get_preset(req.preset_id)
        matches_preset = _code_matches_preset(req.student_code, preset)
        effective_preset_id = req.preset_id if matches_preset else None

        code_changed = bool(rec.student_code and _norm_code(rec.student_code) != _norm_code(req.student_code))
        preset_changed = bool(rec.preset_id and rec.preset_id != effective_preset_id)
        effective_lang, det, mismatch, lang_precheck = _resolve_lang_and_precheck(req.language, req.student_code)
        lang_changed = bool(rec.student_code and rec.language and rec.language != effective_lang)
        stmt_changed = bool(rec.statement and _norm_code(rec.statement) != _norm_code(req.statement))

        if code_changed or preset_changed:
            rec.diagnosis_private = None
            rec.conversation = []
            rec.hints_history = []
            rec.max_hint_level_seen = 0
            rec.last_spoiler_verdicts = []
            rec.extra_forbidden_terms = []
            rec.verification_report = None
            rec.fingerprint = ""
            if rec.pending_verify_task and not rec.pending_verify_task.done():
                rec.pending_verify_task.cancel()
            rec.pending_verify_task = None
            rec.verify_source = "none"
        elif lang_changed or stmt_changed:
            rec.diagnosis_private = None
            rec.last_spoiler_verdicts = []
            rec.verification_report = None
            rec.fingerprint = ""
            if rec.pending_verify_task and not rec.pending_verify_task.done():
                rec.pending_verify_task.cancel()
            rec.pending_verify_task = None
            rec.verify_source = "none"

        rec.preset_id = effective_preset_id
        rec.language = effective_lang
        rec.problem = (req.problem or "custom_problem").strip() or "custom_problem"
        rec.statement = req.statement or ""
        rec.student_code = req.student_code
        rec.extra_forbidden_terms = (
            _merge_terms(preset.get("extra_forbidden_terms") or [])
            if (preset and matches_preset)
            else []
        )

        prior_history = list(rec.conversation[-MAX_HISTORY_TURNS:])
        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

        async def _push(event: str, payload: dict[str, Any]) -> None:
            await queue.put((event, payload))

        async def _worker() -> None:
            try:
                effective_problem = rec.problem
                effective_statement = rec.statement
                fp = compute_submission_fingerprint(effective_lang, req.student_code, effective_statement)

                await _push(
                    "session_init",
                    {
                        "session_id": rec.session_id,
                        "mode": req.mode,
                        "hint_level": req.requested_hint_level,
                        "effective_language": effective_lang,
                        "detected_language": det.language,
                        "language_confidence": det.confidence,
                        "language_mismatch": mismatch,
                        "fingerprint": fp,
                        "demo_replay": bool(req.demo_replay and matches_preset),
                        "history_turns": len(prior_history),
                    },
                )
                if council_fn is None and rec.call_budget.remaining_calls <= 0:
                    await _push(
                        "error",
                        {
                            "message": (
                                f"Session LLM call limit reached ({rec.call_budget.calls_used}/"
                                f"{rec.call_budget.max_calls}). Start a new problem/thread to continue."
                            ),
                            "session_id": rec.session_id,
                        },
                    )
                    return

                # Step 0 (only when Problem tab is blank & code is a complete runnable class Solution):
                # infer standard LeetCode problem statement once without web search.
                if (
                    effective_lang in ("python", "cpp")
                    and not mismatch
                    and _is_weak_statement(effective_statement)
                    and not (req.skip_verification and rec.verification_report is not None)
                ):
                    analysis = detect_submission_mode(effective_lang, req.student_code, effective_problem)  # type: ignore[arg-type]
                    if analysis.mode == "leetcode" and analysis.ready_for_verification and analysis.signature is not None:
                        await _push(
                            "stage_start",
                            {"node": "verify", "label": f"Inferring problem for {analysis.signature.method_name}()"},
                        )
                        try:
                            inferred = await infer_impl(effective_lang, req.student_code, analysis.signature.method_name)
                        except Exception:
                            inferred = {"confident": False}
                        if inferred.get("confident") and inferred.get("statement"):
                            effective_problem = str(inferred.get("problem_id") or f"lc_{analysis.signature.method_name}")
                            effective_statement = str(inferred["statement"])
                            rec.problem = effective_problem
                            rec.statement = effective_statement
                            fp = compute_submission_fingerprint(effective_lang, req.student_code, effective_statement)
                            await _push(
                                "problem_inferred",
                                {
                                    "problem": effective_problem,
                                    "title": str(inferred.get("title") or analysis.signature.method_name),
                                    "statement": effective_statement,
                                },
                            )

                # Step 1: Verification
                report: dict[str, Any]
                verify_source = "cached_session"
                if (
                    req.skip_verification
                    and rec.verification_report is not None
                    and not code_changed
                    and not preset_changed
                    and not lang_changed
                    and not stmt_changed
                ):
                    if (
                        req.requested_hint_level >= 2
                        and rec.pending_verify_task is not None
                        and not rec.pending_verify_task.done()
                    ):
                        await _push(
                            "stage_start",
                            {"node": "verify", "label": "Waiting for background verification to complete"},
                        )
                        try:
                            await asyncio.wait_for(
                                asyncio.shield(rec.pending_verify_task),
                                timeout=VERIFY_TIMEOUT_S,
                            )
                        except (TimeoutError, asyncio.CancelledError, Exception):
                            pass
                        if rec.verify_source and rec.verify_source != "none":
                            verify_source = rec.verify_source
                    report = copy.deepcopy(rec.verification_report)
                    await _push(
                        "stage_done",
                        {
                            "node": "verify",
                            "label": "Reused verified report",
                            "source": verify_source,
                            "verdict": report.get("verdict", "unknown"),
                            "cached": True,
                        },
                    )
                elif req.demo_replay and preset and matches_preset and preset.get("verified_report"):
                    verify_source = "verified_snapshot"
                    await _push(
                        "stage_start",
                        {"node": "verify", "label": "Loading verified benchmark snapshot"},
                    )
                    report = copy.deepcopy(preset["verified_report"])
                    await _push(
                        "stage_done",
                        {
                            "node": "verify",
                            "label": "Snapshot loaded",
                            "source": verify_source,
                            "verdict": report.get("verdict", "unknown"),
                            "cached": True,
                        },
                    )
                elif lang_precheck is not None:
                    verify_source = "local_precheck"
                    report = lang_precheck
                    await _push(
                        "stage_done",
                        {
                            "node": "verify",
                            "label": f"Pre-check: {report['verdict']}",
                            "source": verify_source,
                            "verdict": report["verdict"],
                            "cached": True,
                        },
                    )
                else:
                    prepared = prepare_submission_for_verification(
                        effective_lang, req.student_code, effective_statement, effective_problem  # type: ignore[arg-type]
                    )
                    if prepared.precheck_report is not None:
                        verify_source = "local_precheck"
                        report = prepared.precheck_report
                        await _push(
                            "stage_done",
                            {
                                "node": "verify",
                                "label": f"Pre-check: {report['verdict']}",
                                "source": verify_source,
                                "verdict": report["verdict"],
                                "cached": True,
                            },
                        )
                    else:
                        sig = prepared.analysis.signature
                        is_wrapped = (
                            prepared.analysis.mode in ("leetcode", "standalone_function")
                            and sig is not None
                        )
                        seed_hit = (
                            match_seed_oracle(
                                sig.method_name,
                                [p.type_str for p in sig.params],
                                problem_id=prepared.effective_problem,
                            )
                            if (verify_fn is None and is_wrapped and sig is not None)
                            else None
                        )
                        instant_local_seed = bool(
                            seed_hit is not None
                            and resolve_exec_backend(effective_lang)
                            in (
                                "local_python",
                                "local_cpp",
                                "local_c",
                                "local_java",
                                "local_javascript",
                            )
                        )

                        async def _run_verify_now() -> dict[str, Any]:
                            if verify_fn is not None:
                                return await verify_impl(
                                    language=effective_lang,
                                    problem=prepared.effective_problem,
                                    statement=prepared.effective_statement,
                                    code=prepared.wrapped_code,
                                    max_fuzz_tests=6,
                                    fuzz_seed=42,
                                )
                            return await fast_verify_submission(
                                language=effective_lang,
                                problem=prepared.effective_problem,
                                statement=prepared.effective_statement,
                                code=prepared.wrapped_code,
                                original_code=req.student_code,
                                signature=sig,
                                max_fuzz_tests=6,
                                fuzz_seed=42,
                            )

                        # Option A: At L1 on real uncached problems, reply immediately while verification finishes in background.
                        if (
                            req.non_blocking_l1
                            and req.requested_hint_level == 1
                            and verify_fn is None
                            and not instant_local_seed
                        ):
                            verify_source = "background_pending"
                            report = {
                                "verdict": "pending",
                                "verified_bug": True,
                                "fault_tags": ["verifying_background"],
                                "summary": "Live verification is running in the background while you read this Level 1 nudge.",
                            }
                            # Store pending state immediately so concurrent polling sees it and never races.
                            rec.verification_report = report
                            rec.verify_source = verify_source

                            async def _bg_task() -> None:
                                my_task = asyncio.current_task()
                                try:
                                    res_rep = await asyncio.wait_for(_run_verify_now(), timeout=VERIFY_TIMEOUT_S)
                                    if is_wrapped and sig is not None:
                                        res_rep["submission_mode"] = prepared.analysis.mode
                                        res_rep["entry_method"] = f"{sig.method_name}({', '.join(p.name for p in sig.params)})"
                                    if rec.pending_verify_task is my_task:
                                        if (
                                            isinstance(rec.verification_report, dict)
                                            and "complexity" in rec.verification_report
                                            and "complexity" not in res_rep
                                        ):
                                            res_rep["complexity"] = rec.verification_report["complexity"]
                                        rec.verification_report = res_rep
                                        rec.verify_source = str(res_rep.get("verify_tier") or "live_sandbox")
                                        rec.diagnosis_private = None
                                except TimeoutError:
                                    if rec.pending_verify_task is my_task:
                                        rec.verification_report = {
                                            "verdict": "verification_error",
                                            "verified_bug": False,
                                            "fault_tags": ["verification_timeout"],
                                            "summary": f"Background verification exceeded {int(VERIFY_TIMEOUT_S)}s.",
                                        }
                                        rec.verify_source = "timeout_fallback"
                                except asyncio.CancelledError:
                                    raise
                                except Exception as exc:
                                    if rec.pending_verify_task is my_task:
                                        rec.verification_report = {
                                            "verdict": "verification_error",
                                            "verified_bug": False,
                                            "fault_tags": ["verification_error"],
                                            "summary": f"Background verification failed: {type(exc).__name__}: {exc}",
                                        }
                                        rec.verify_source = "error_fallback"
                                finally:
                                    if rec.pending_verify_task is my_task:
                                        rec.pending_verify_task = None

                            rec.pending_verify_task = asyncio.create_task(_bg_task())
                            await _push(
                                "stage_done",
                                {
                                    "node": "verify",
                                    "label": "Running verification in background",
                                    "source": verify_source,
                                    "verdict": "pending",
                                    "cached": False,
                                },
                            )
                        else:
                            start_label = (
                                f"Running seed tests for {sig.method_name}()"
                                if (instant_local_seed and sig is not None)
                                else (
                                    f"Auto-wrapped {sig.method_name}() — running fast oracle + fuzzer"
                                    if (is_wrapped and sig is not None)
                                    else "Running fast oracle + grey-box fuzzer"
                                )
                            )
                            verify_source = "seed_bank" if instant_local_seed else "live_sandbox"
                            await _push("stage_start", {"node": "verify", "label": start_label})
                            try:
                                report = await asyncio.wait_for(_run_verify_now(), timeout=VERIFY_TIMEOUT_S)
                                if is_wrapped and sig is not None:
                                    report["submission_mode"] = prepared.analysis.mode
                                    report["entry_method"] = f"{sig.method_name}({', '.join(p.name for p in sig.params)})"
                                if report.get("verify_tier"):
                                    verify_source = str(report["verify_tier"])
                            except TimeoutError:
                                verify_source = "timeout_fallback"
                                report = {
                                    "verdict": "verification_error",
                                    "verified_bug": False,
                                    "fault_tags": ["verification_timeout"],
                                    "summary": (
                                        f"Live verification exceeded {int(VERIFY_TIMEOUT_S)}s. "
                                        "Proceeding directly with tutor review."
                                    ),
                                }
                            await _push(
                                "stage_done",
                                {
                                    "node": "verify",
                                    "label": f"Verified: {report.get('verdict', 'unknown')}",
                                    "source": verify_source,
                                    "verdict": report.get("verdict", "unknown"),
                                    "submission_mode": report.get("submission_mode", "stdio"),
                                    "cached": bool(report.get("oracle_cache_hit", False)),
                                },
                            )

                # Step 2: Optional Big-O profiling
                if (
                    effective_lang in ("python", "cpp")
                    and req.run_profiler
                    and req.scaling_inputs
                    and len(req.scaling_inputs) >= 3
                ):
                    await _push(
                        "stage_start",
                        {"node": "profile", "label": "Measuring empirical Big-O op-counts"},
                    )
                    prof = await asyncio.to_thread(
                        profile_impl,
                        language=effective_lang,
                        code=req.student_code,
                        scaling_inputs=req.scaling_inputs,
                        max_n=req.max_n,
                        time_limit=5,
                    )
                    if prof.get("ok"):
                        report["complexity"] = prof
                        if report.get("verdict") == "passed" and prof.get("tle_risk"):
                            report["verdict"] = "tle_risk"
                            report["verified_bug"] = True
                            tags = list(report.get("fault_tags") or [])
                            if "tle_risk" not in tags:
                                tags.append("tle_risk")
                            report["fault_tags"] = tags
                    await _push(
                        "stage_done",
                        {
                            "node": "profile",
                            "label": (
                                f"Curve: {prof.get('predicted_big_o', 'n/a')}"
                                if prof.get("ok")
                                else "Profiling skipped"
                            ),
                            "ok": bool(prof.get("ok")),
                            "predicted_big_o": prof.get("predicted_big_o"),
                        },
                    )

                rec.fingerprint = fp
                if verify_source != "background_pending":
                    rec.verification_report = report
                    rec.verify_source = verify_source
                elif isinstance(rec.verification_report, dict) and "complexity" in report:
                    rec.verification_report["complexity"] = report["complexity"]

                # Step 3: 4-Agent pydantic-graph Socratic Council (sees original unwrapped code + inferred/given statement)
                council_statement = (
                    effective_statement
                    if effective_statement.strip()
                    else "No problem statement provided — review code syntax/logic directly and ask the student what the problem requires if ambiguous."
                )
                learner_ctx = learner_db.get_council_context(
                    req.learner_id,
                    active_fault_tags=list(report.get("fault_tags") or []),
                    requested_level=req.requested_hint_level,
                )
                effective_hint_level = (
                    learner_ctx["recommended_hint_level"]
                    if (req.adaptive_hinting and req.requested_hint_level == 1)
                    else req.requested_hint_level
                )
                ci = CouncilInput(
                    case_id=rec.session_id,
                    problem=effective_problem,
                    language=effective_lang,
                    statement=council_statement,
                    student_code=req.student_code,
                    student_message=req.student_message,
                    requested_hint_level=effective_hint_level,
                    tutor_tone=req.tutor_tone,
                    learner_context=learner_ctx["summary_text"],
                    verification_report=report,
                    chat_history=prior_history,
                    extra_forbidden_terms=list(rec.extra_forbidden_terms),
                    use_spoiler_guard=req.use_spoiler_guard,
                    max_rewrite_attempts=2,
                )

                async def _on_council_event(ev: str, payload: dict[str, Any]) -> None:
                    sse_ev = "stage_start" if ev == "node_start" else "stage_done"
                    await _push(sse_ev, payload)

                kwargs: dict[str, Any] = {
                    "mode": req.mode,
                    "cached_diagnosis": rec.diagnosis_private,
                    "on_event": _on_council_event,
                    "use_groq_prompt_guard": req.use_groq_prompt_guard,
                }
                if council_fn is None:
                    kwargs["agents"] = _get_council_agents(req.mode)

                with gateway_span(
                    "unstuck.council",
                    session_id=rec.session_id,
                    mode=req.mode,
                    hint_level=req.requested_hint_level,
                    verify_tier=verify_source,
                    language=effective_lang,
                ):
                    council_res = await council_impl(ci, **kwargs)
                if council_fn is None:
                    rec.call_budget.record(calls=max(1, council_res.attempts_used + 2))
                if council_res.diagnosis_private is not None:
                    rec.diagnosis_private = council_res.diagnosis_private
                rec.max_hint_level_seen = max(rec.max_hint_level_seen, req.requested_hint_level)
                rec.last_spoiler_verdicts = [v.model_dump() for v in council_res.spoiler_verdicts]
                if verify_source not in {"background_pending", "skipped"} and report.get("verdict") not in {
                    "verification_error",
                    "verification_timeout",
                    "unsupported_language",
                    "language_mismatch",
                }:
                    learner_db.record_attempt(
                        req.learner_id,
                        problem=effective_problem,
                        language=effective_lang,
                        verdict=str(report.get("verdict") or "unknown"),
                        verified_bug=bool(report.get("verified_bug", False)),
                        fault_tags=list(report.get("fault_tags") or []),
                        hint_level_used=int(effective_hint_level),
                    )
                rec.conversation.append(
                    ChatTurn(
                        role="user",
                        content=req.student_message,
                        hint_level=req.requested_hint_level,
                    )
                )
                rec.conversation.append(
                    ChatTurn(
                        role="assistant",
                        content=council_res.student_message,
                        hint_level=council_res.hint_level,
                    )
                )
                if len(rec.conversation) > 24:
                    rec.conversation = rec.conversation[-24:]

                public_hint = _build_public_hint(council_res, history_turns=len(prior_history))
                rec.hints_history.append(public_hint)
                rec.updated_at = time.time()

                bg_still_pending = bool(
                    verify_source == "background_pending"
                    and rec.pending_verify_task is not None
                    and not rec.pending_verify_task.done()
                )
                if (
                    verify_source == "background_pending"
                    and not bg_still_pending
                    and rec.verification_report is not None
                ):
                    final_report = rec.verification_report
                    final_verify_source = rec.verify_source
                else:
                    final_report = report
                    final_verify_source = verify_source

                public_report, ce_locked = redact_report_for_level(
                    final_report, max(rec.max_hint_level_seen, req.requested_hint_level)
                )
                await _push(
                    "final_result",
                    {
                        "session_id": rec.session_id,
                        "verify_source": final_verify_source,
                        "verification_pending": bg_still_pending,
                        "effective_language": effective_lang,
                        "detected_language": det.language,
                        "language_confidence": det.confidence,
                        "language_mismatch": mismatch,
                        "fingerprint": fp,
                        "public_report": public_report,
                        "counterexample_locked": ce_locked,
                        "hint": public_hint,
                        "max_hint_level_seen": rec.max_hint_level_seen,
                        "llm_calls_used": rec.call_budget.calls_used
                    },
                )
            except Exception as exc:
                await _push(
                    "error",
                    {
                        "message": f"{type(exc).__name__}: {exc}",
                        "session_id": rec.session_id,
                    },
                )
            finally:
                await queue.put(None)

        task = asyncio.create_task(_worker())
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=KEEPALIVE_TIMEOUT_S)
                except asyncio.TimeoutError:
                    yield ServerSentEvent(comment="ping")
                    continue
                if item is None:
                    break
                ev_name, data = item
                yield ServerSentEvent(event=ev_name, data=data)
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except BaseException:
                    pass

    @app.get("/api/session/{session_id}")
    async def get_session(session_id: str) -> dict[str, Any]:
        rec = store.get(session_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Session not found.")
        public_report = None
        ce_locked = False
        if rec.verification_report is not None:
            lvl = max(1, rec.max_hint_level_seen)
            public_report, ce_locked = redact_report_for_level(rec.verification_report, lvl)
        return {
            "session_id": rec.session_id,
            "problem": rec.problem,
            "language": rec.language,
            "max_hint_level_seen": rec.max_hint_level_seen,
            "public_report": public_report,
            "counterexample_locked": ce_locked,
            "conversation": [t.model_dump() for t in rec.conversation],
            "hints_history": rec.hints_history,
        }

    @app.get("/api/session/{session_id}/verification")
    async def get_session_verification(session_id: str) -> dict[str, Any]:
        rec = store.get(session_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Session not found.")
        if rec.pending_verify_task is not None and not rec.pending_verify_task.done():
            return {"status": "pending", "verify_source": "background_pending"}
        if rec.verification_report is None:
            return {"status": "none", "verify_source": "none"}
        public_report, ce_locked = redact_report_for_level(
            rec.verification_report, max(1, rec.max_hint_level_seen)
        )
        return {
            "status": "ready",
            "verify_source": rec.verify_source,
            "public_report": public_report,
            "counterexample_locked": ce_locked,
        }

    @app.post("/api/session/{session_id}/postmortem")
    async def get_postmortem(session_id: str, req: PostmortemRequest) -> dict[str, Any]:
        rec = store.get(session_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Session not found.")
        has_bug = bool((rec.verification_report or {}).get("verified_bug", True))
        if has_bug and not req.confirm_reveal:
            raise HTTPException(
                status_code=403,
                detail="Confirm reveal to view private root-cause diagnosis on an unsolved submission.",
            )
        return {
            "session_id": rec.session_id,
            "diagnosis_private": (
                rec.diagnosis_private.model_dump() if rec.diagnosis_private else None
            ),
            "spoiler_verdicts": rec.last_spoiler_verdicts,
        }

    if static_root.exists():
        app.mount("/static", StaticFiles(directory=str(static_root)), name="static")
    @app.get("/api/learner/{learner_id}/profile")
    async def get_learner_profile(learner_id: str) -> dict[str, Any]:
        return learner_db.get_profile(learner_id).to_dict()
    @app.post("/api/auth/register")
    async def auth_register(req: AuthRegisterRequest) -> dict[str, Any]:
        try:
            acct = auth_db.register(req.username, req.passcode, req.display_name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        learner_db.ensure_learner(acct["learner_id"], display_name=acct["display_name"])
        return acct

    @app.post("/api/auth/login")
    async def auth_login(req: AuthLoginRequest) -> dict[str, Any]:
        try:
            acct = auth_db.login(req.username, req.passcode)
        except ValueError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        learner_db.ensure_learner(acct["learner_id"], display_name=acct["display_name"])
        return acct

    @app.get("/api/auth/me")
    async def auth_me(authorization: str = Header(default="")) -> dict[str, Any]:
        user = auth_db.verify_token(authorization)
        if user is None:
            raise HTTPException(status_code=401, detail="Invalid or missing auth token.")
        return {**user, "is_guest": False}

    @app.get("/api/learner/{learner_id}/dashboard")
    async def get_learner_dashboard(learner_id: str) -> dict[str, Any]:
        return build_user_dashboard(learner_db, learner_id, presets=PRESETS)

    @app.get("/api/metrics/overview")
    async def get_metrics_overview() -> dict[str, Any]:
        return build_system_metrics(learner_store=learner_db)

    @app.get("/dashboard", include_in_schema=False)
    async def serve_dashboard():
        dash_file = static_root / "dashboard.html"
        if dash_file.exists():
            return FileResponse(dash_file)
        return JSONResponse(
            {
                "service": "Unstuck Dashboard",
                "status": "Dashboard UI pending Step 10.2. Use /api/learner/{id}/dashboard or /api/metrics/overview.",
            }
        )
    @app.get("/", include_in_schema=False)
    async def serve_landing():
        index_file = static_root / "index.html"
        if index_file.exists():
            return FileResponse(index_file)
        return JSONResponse(
            {
                "service": "Unstuck API",
                "version": "4.4.0",
                "status": "UI files not built yet. Visit /docs or /health.",
            }
        )

    @app.get("/app", include_in_schema=False)
    async def serve_app():
        app_file = static_root / "app.html"
        if app_file.exists():
            return FileResponse(app_file)
        fallback = static_root / "index.html"
        if fallback.exists():
            return FileResponse(fallback)
        return JSONResponse(
            {
                "service": "Unstuck Workspace",
                "version": "4.4.0",
                "status": "Workspace HTML not built yet. Visit /docs or /health.",
            }
        )

    return app


app = create_app(configure_logfire=True)