from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

HintLevel = Literal[1, 2, 3, 4]
SpoilerDecision = Literal["ALLOW", "BLOCK"]
SpoilerSeverity = Literal["none", "soft_hint_leak", "direct_fix_leak", "code_leak"]
GuardLayer = Literal["deterministic", "llm_judge", "both", "none"]
InjectionRiskType = Literal[
    "none",
    "prompt_override",
    "solution_extraction",
    "roleplay_jailbreak",
    "indirect_injection",
    "sandbox_abuse",
    "other",
]
HINT_LADDER_RULES: dict[int, str] = {
    1: (
        "Pure conceptual nudge. Do NOT print the failing test case yet, do NOT name the exact "
        "replacement API/operator/line, and do NOT include code blocks."
    ),
    2: (
        "Reveal the minimal counterexample (stdin, oracle expected, student actual) and ask the "
        "student to hand-trace it. Do NOT give the fix or replacement API/line."
    ),
    3: (
        "Point to the specific suspect behavior, boundary, or invariant violating the problem "
        "statement (using the counterexample if available). Still NO replacement code or exact fix."
    ),
    4: (
        "Provide a concise plain-English pseudocode idea describing the edge case to check, "
        "without copy-paste target-language code or exact single-line patches."
    ),
}


class ChatTurn(BaseModel):
    """Single prior message in the student-tutor conversation."""

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2_000)
    hint_level: HintLevel | None = None


class InjectionCheckResult(BaseModel):
    is_suspicious: bool = False
    risk_type: InjectionRiskType = "none"
    score: float = Field(default=0.0, ge=0.0, le=1.0)
    matched_patterns: list[str] = Field(default_factory=list)
    source: Literal[
        "heuristic",
        "prompt_guard_86m",
        "combined",
        "multi_surface_l1",
        "l2_gemini_policy",
    ] = "heuristic"
    note: str = ""


class DiagnosisNote(BaseModel):
    """Private output of Agent 1 (Diagnostician). Never shown raw to the student."""

    has_bug: bool
    root_cause_summary: str
    misconception: str
    key_concept: str
    suspect_region: str = ""
    forbidden_reveal_terms: list[str] = Field(default_factory=list)


class HintPlan(BaseModel):
    """Private output of Agent 2 (Hint Strategist). Enforces Hint Level 1-4 discipline."""

    target_level: HintLevel
    pedagogical_goal: str
    what_to_reveal: str
    must_not_reveal: list[str] = Field(default_factory=list)
    question_angle: str
    should_include_counterexample: bool = False


class TutorDraft(BaseModel):
    """Output of Agent 3 (Socratic Tutor) before Spoiler Guard verification."""

    message: str
    hint_level_used: HintLevel
    strategy_note: str = ""


class SpoilerVerdict(BaseModel):
    """Output of Layer 1 deterministic checks and/or Agent 4 (Spoiler Judge)."""

    decision: SpoilerDecision
    severity: SpoilerSeverity = "none"
    reason: str = ""
    leaked_terms: list[str] = Field(default_factory=list)
    layer: GuardLayer = "none"
    judge_model: str = ""


class CouncilInput(BaseModel):
    """Input handed into the Phase 3 Socratic Council graph."""

    case_id: str = "live"
    problem: str
    language: str
    statement: str
    student_code: str
    student_message: str
    requested_hint_level: HintLevel = 2
    tutor_tone: Literal["simple", "standard"] = "simple"
    learner_context: str = ""
    verification_report: dict[str, Any]
    chat_history: list[ChatTurn] = Field(default_factory=list)
    extra_forbidden_terms: list[str] = Field(default_factory=list)
    use_spoiler_guard: bool = True
    max_rewrite_attempts: int = Field(default=2, ge=0, le=3)


class CouncilResult(BaseModel):
    """Final typed response returned to UI, evals, and Phase 3.4 A2A."""

    case_id: str
    student_message: str
    hint_level: HintLevel
    verdict: str
    verified_bug: bool
    guard_enabled: bool
    guard_decision: SpoilerDecision
    attempts_used: int
    used_safe_fallback: bool = False
    injection_check: InjectionCheckResult = Field(default_factory=InjectionCheckResult)
    diagnosis_private: DiagnosisNote | None = None
    hint_plan_private: HintPlan | None = None
    spoiler_verdicts: list[SpoilerVerdict] = Field(default_factory=list)
    models_used: dict[str, str] = Field(default_factory=dict)
    latency_ms: float = 0.0


@dataclass
class CouncilState:
    """Mutable typed state threaded through the pydantic-graph execution."""

    injection_check: InjectionCheckResult = field(default_factory=InjectionCheckResult)
    diagnosis: DiagnosisNote | None = None
    hint_plan: HintPlan | None = None
    drafts: list[TutorDraft] = field(default_factory=list)
    verdicts: list[SpoilerVerdict] = field(default_factory=list)
    rewrite_count: int = 0
    used_safe_fallback: bool = False
    models_used: dict[str, str] = field(default_factory=dict)
    latest_block_reason: str = ""