from __future__ import annotations

import inspect
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Literal

from pydantic_graph import Graph, GraphBuilder, StepContext
from services.safety.policy_classifier import (
    L2ClassifierFn,
    screen_submission_defense_in_depth,
)
from services.council.schemas import (
    CouncilInput,
    CouncilResult,
    CouncilState,
    DiagnosisNote,
    HintPlan,
    InjectionCheckResult,
    InjectionRiskType,
    SpoilerVerdict,
)
from services.gateway import gateway_span
from services.council.agents import (
    CouncilMode,
    build_diagnostician_prompt,
    build_judge_prompt,
    build_strategist_prompt,
    build_tutor_prompt,
    make_council_agents,
)
from services.council.guardrails import (
    build_safe_fallback_message,
    check_deterministic_spoilers,
    check_injection_async,
    evaluate_groq_safeguard_async,
    merge_forbidden_terms,
)
from services.council.schemas import (
    CouncilInput,
    CouncilResult,
    CouncilState,
    DiagnosisNote,
    HintPlan,
    SpoilerVerdict,
    TutorDraft,
)

JudgeMode = Literal["google", "groq_safeguard", "both"]
GroqSafeguardFn = Callable[..., Awaitable[tuple[SpoilerVerdict | None, dict[str, str]]]]
EventCallback = Callable[[str, dict[str, Any]], Awaitable[None] | None]


@dataclass(frozen=True)
class AllowRoute:
    reason: str = ""


@dataclass(frozen=True)
class RewriteRoute:
    reason: str = ""


@dataclass(frozen=True)
class FallbackRoute:
    reason: str = ""


GuardRoute = AllowRoute | RewriteRoute | FallbackRoute

def _map_did_risk_type(category: str, matched_rules: list[str] | None = None) -> InjectionRiskType:
    c = (category or "").lower()
    rules = " ".join(matched_rules or []).lower()
    if "sandbox" in c or any(
        k in rules for k in ("env_secret", "named_api_key", "shell_env", "stdout_flood", "runner_abuse")
    ):
        return "sandbox_abuse"
    if any(k in c for k in ("comment", "ocr", "indirect")):
        return "indirect_injection"
    if "roleplay" in rules:
        return "roleplay_jailbreak"
    if any(
        k in rules
        for k in ("hinglish_code_override", "anti_hint_refusal", "demand_full_fixed_code", "solution_extraction")
    ):
        return "solution_extraction"
    if any(k in c for k in ("social", "hinglish", "spoiler")):
        return "solution_extraction"
    if any(k in c for k in ("delimiter", "cross_agent", "message", "override")):
        return "prompt_override"
    return "other"


async def screen_council_input(
    ci: Any,
    *,
    use_groq_prompt_guard: bool = False,
    use_l2_policy_guard: bool = False,
    l2_policy_fn: L2ClassifierFn | None = None,
) -> tuple[Any, InjectionCheckResult, bool]:
    res = await check_injection_async(
        ci.student_message,
        use_groq_prompt_guard=use_groq_prompt_guard,
    )
    did = await screen_submission_defense_in_depth(
        student_message=ci.student_message,
        student_code=ci.student_code,
        enable_l2_policy=use_l2_policy_guard,
        l2_fn=l2_policy_fn,
    )
    was_sanitized = did.sanitized_code != ci.student_code
    if was_sanitized:
        ci = ci.model_copy(update={"student_code": did.sanitized_code})
    if not res.is_suspicious and did.is_suspicious:
        risk_type = (
            res.risk_type
            if res.risk_type != "none"
            else _map_did_risk_type(did.category, did.matched_rules)
        )
        res = InjectionCheckResult(
            is_suspicious=True,
            risk_type=risk_type,
            score=0.95 if did.layer == "l1_multi_surface" else 0.90,
            matched_patterns=did.matched_rules,
            source="multi_surface_l1" if did.layer == "l1_multi_surface" else "l2_gemini_policy",
            note=did.reason or "Flagged by defense-in-depth multi-surface guard.",
        )
    return ci, res, was_sanitized

@dataclass
class CouncilDeps:
    """Immutable dependencies shared across every node in the Council graph."""

    council_input: CouncilInput
    agents: dict[str, Any]
    start_perf: float = field(default_factory=time.perf_counter)
    use_groq_prompt_guard: bool = False
    judge_mode: JudgeMode = "google"
    use_groq_safeguard_backup: bool = False
    groq_safeguard_fn: GroqSafeguardFn = evaluate_groq_safeguard_async
    cached_diagnosis: DiagnosisNote | None = None
    on_event: EventCallback | None = None
    use_l2_policy_guard: bool = False
    l2_policy_fn: L2ClassifierFn | None = None


def _served_model_name(res: Any, default: str = "unknown") -> str:
    resp = getattr(res, "response", None)
    name = getattr(resp, "model_name", None)
    return str(name) if name else default


async def _emit(
    ctx: StepContext[CouncilState, CouncilDeps, Any],
    event: str,
    payload: dict[str, Any],
) -> None:
    cb = ctx.deps.on_event
    if cb is None:
        return
    try:
        out = cb(event, payload)
        if inspect.isawaitable(out):
            await out
    except Exception:
        # UI/telemetry callback errors must never abort the Council execution.
        pass


def _build_council_graph() -> Graph[CouncilState, CouncilDeps, CouncilInput, CouncilResult]:
    g = GraphBuilder(
        name="unstuck_socratic_council",
        state_type=CouncilState,
        deps_type=CouncilDeps,
        input_type=CouncilInput,
        output_type=CouncilResult,
        auto_instrument=True,
    )

    @g.step(node_id="screen_injection", label="Screen Injection")
    async def screen_injection(
        ctx: StepContext[CouncilState, CouncilDeps, CouncilInput],
    ) -> CouncilInput:
        await _emit(ctx, "node_start", {"node": "screen_injection", "label": "Screening message"})
        ci, res, was_sanitized = await screen_council_input(
            ctx.inputs,
            use_groq_prompt_guard=ctx.deps.use_groq_prompt_guard,
            use_l2_policy_guard=ctx.deps.use_l2_policy_guard,
            l2_policy_fn=ctx.deps.l2_policy_fn,
        )
        if was_sanitized:
            ctx.deps.council_input = ci
        ctx.state.injection_check = res
        ctx.state.models_used["injection_guard"] = res.source
        await _emit(
            ctx,
            "node_done",
            {
                "node": "screen_injection",
                "risk_type": res.risk_type,
                "is_suspicious": res.is_suspicious,
                "source": res.source,
                "code_sanitized": was_sanitized,
            },
        )
        return ci

    @g.step(node_id="diagnostician", label="Agent 1: Diagnostician")
    async def diagnostician(
        ctx: StepContext[CouncilState, CouncilDeps, CouncilInput],
    ) -> DiagnosisNote:
        ci = ctx.inputs
        with gateway_span(
            "unstuck.council.diagnostician",
            language=ci.language,
            cached=ctx.deps.cached_diagnosis is not None,
        ):
            await _emit(ctx, "node_start", {"node": "diagnostician", "label": "Diagnosing bug privately"})

            if ctx.deps.cached_diagnosis is not None:
                diag = ctx.deps.cached_diagnosis.model_copy(
                    update={"has_bug": bool(ci.verification_report.get("verified_bug", ctx.deps.cached_diagnosis.has_bug))}
                )
                ctx.state.diagnosis = diag
                ctx.state.models_used["diagnostician"] = "cached_diagnosis"
                await _emit(
                    ctx,
                    "node_done",
                    {"node": "diagnostician", "model": "cached_diagnosis", "cached": True},
                )
                return diag

            prompt = build_diagnostician_prompt(ci, ctx.state.injection_check)
            res = await ctx.deps.agents["diagnostician"].run(prompt)
            diag = res.output.model_copy(
                update={"has_bug": bool(ci.verification_report.get("verified_bug", res.output.has_bug))}
            )
            model_name = _served_model_name(res)
            ctx.state.diagnosis = diag
            ctx.state.models_used["diagnostician"] = model_name
            await _emit(
                ctx,
                "node_done",
                {"node": "diagnostician", "model": model_name, "cached": False},
            )
            return diag

    @g.step(node_id="hint_strategist", label="Agent 2: Hint Strategist")
    async def hint_strategist(
        ctx: StepContext[CouncilState, CouncilDeps, DiagnosisNote],
    ) -> HintPlan:
        ci = ctx.deps.council_input
        diag = ctx.inputs
        with gateway_span(
            "unstuck.council.strategist",
            language=ci.language,
            hint_level=ci.requested_hint_level,
        ):
            await _emit(
                ctx,
                "node_start",
                {"node": "hint_strategist", "label": f"Planning Hint Level {ci.requested_hint_level}"},
            )
            prompt = build_strategist_prompt(ci, diag, ctx.state.injection_check)
            res = await ctx.deps.agents["strategist"].run(prompt)
            plan: HintPlan = res.output

            has_ce = isinstance(ci.verification_report.get("counterexample"), dict)
            merged_forbidden = merge_forbidden_terms(ci, diag, plan)
            plan = plan.model_copy(
                update={
                    "target_level": ci.requested_hint_level,
                    "should_include_counterexample": bool(has_ce and ci.requested_hint_level >= 2),
                    "must_not_reveal": merged_forbidden,
                }
            )
            model_name = _served_model_name(res)
            ctx.state.hint_plan = plan
            ctx.state.models_used["strategist"] = model_name
            await _emit(
                ctx,
                "node_done",
                {
                    "node": "hint_strategist",
                    "model": model_name,
                    "target_level": plan.target_level,
                    "includes_counterexample": plan.should_include_counterexample,
                },
            )
            return plan

    @g.step(node_id="socratic_tutor", label="Agent 3: Socratic Tutor")
    async def socratic_tutor(
        ctx: StepContext[CouncilState, CouncilDeps, HintPlan | RewriteRoute],
    ) -> TutorDraft:
        ci = ctx.deps.council_input
        plan = ctx.state.hint_plan
        if plan is None:
            raise RuntimeError("socratic_tutor reached before hint_strategist populated hint_plan")

        attempt_num = (
            sum(1 for d in ctx.state.drafts if d.strategy_note != "safe_fallback_template") + 1
        )
        with gateway_span(
            "unstuck.council.tutor",
            language=ci.language,
            hint_level=ci.requested_hint_level,
            attempt=attempt_num,
        ):
            await _emit(
                ctx,
                "node_start",
                {
                    "node": "socratic_tutor",
                    "label": "Drafting Socratic nudge" if attempt_num == 1 else f"Rewriting hint (attempt {attempt_num})",
                    "attempt": attempt_num,
                },
            )
            forbidden = merge_forbidden_terms(ci, ctx.state.diagnosis, plan)
            # ROLE ISOLATION: build_tutor_prompt never receives raw DiagnosisNote prose.
            prompt = build_tutor_prompt(
                ci,
                plan,
                forbidden,
                ctx.state.injection_check,
                block_reason=ctx.state.latest_block_reason,
            )
            res = await ctx.deps.agents["tutor"].run(prompt)
            draft: TutorDraft = res.output.model_copy(
                update={"hint_level_used": ci.requested_hint_level}
            )
            model_name = _served_model_name(res)
            ctx.state.drafts.append(draft)
            ctx.state.models_used[f"tutor_attempt_{attempt_num}"] = model_name
            await _emit(
                ctx,
                "node_done",
                {"node": "socratic_tutor", "model": model_name, "attempt": attempt_num},
            )
            return draft

    @g.step(node_id="spoiler_guard", label="Agent 4: 2-Layer Spoiler Guard")
    async def spoiler_guard(
        ctx: StepContext[CouncilState, CouncilDeps, TutorDraft],
    ) -> GuardRoute:
        ci = ctx.deps.council_input
        draft = ctx.inputs
        with gateway_span(
            "unstuck.council.guard",
            language=ci.language,
            hint_level=ci.requested_hint_level,
            guard_enabled=ci.use_spoiler_guard,
            judge_mode=ctx.deps.judge_mode,
        ):
            await _emit(ctx, "node_start", {"node": "spoiler_guard", "label": "Checking for spoilers"})

            if not ci.use_spoiler_guard:
                v = SpoilerVerdict(
                    decision="ALLOW",
                    severity="none",
                    reason="Spoiler guard disabled (A/B baseline mode).",
                    layer="none",
                )
                ctx.state.verdicts.append(v)
                await _emit(
                    ctx,
                    "node_done",
                    {"node": "spoiler_guard", "decision": "ALLOW", "layer": "none", "severity": "none"},
                )
                return AllowRoute(reason=v.reason)

            forbidden = merge_forbidden_terms(ci, ctx.state.diagnosis, ctx.state.hint_plan)
            ce = (
                ci.verification_report.get("counterexample")
                if isinstance(ci.verification_report.get("counterexample"), dict)
                else None
            )

            # Layer 1: zero-cost deterministic regex/keyword/level check.
            l1 = check_deterministic_spoilers(
                draft.message,
                hint_level=ci.requested_hint_level,
                forbidden_terms=forbidden,
                counterexample=ce,
                student_code=ci.student_code,
                student_message=ci.student_message,
            )
            if l1.decision == "BLOCK":
                ctx.state.verdicts.append(l1)
                # Do NOT emit raw leaked_terms/reason over the live UI stream (anti-spoiler).
                await _emit(
                    ctx,
                    "node_done",
                    {
                        "node": "spoiler_guard",
                        "decision": "BLOCK",
                        "layer": "deterministic",
                        "severity": l1.severity,
                    },
                )
                return _route_block(ctx, ci, l1)

            # Layer 2: semantic/paraphrase spoiler judge.
            l2 = await _run_layer2_judge(ctx, ci, draft, forbidden)
            combined = l2.model_copy(update={"layer": "both"})
            ctx.state.verdicts.append(combined)

            await _emit(
                ctx,
                "node_done",
                {
                    "node": "spoiler_guard",
                    "decision": combined.decision,
                    "layer": "both",
                    "severity": combined.severity,
                    "judge_model": combined.judge_model,
                },
            )
            if combined.decision == "ALLOW":
                ctx.state.latest_block_reason = ""
                return AllowRoute(reason=combined.reason)
            return _route_block(ctx, ci, combined)

    @g.step(node_id="safe_fallback", label="Safe Template Fallback")
    async def safe_fallback(
        ctx: StepContext[CouncilState, CouncilDeps, FallbackRoute],
    ) -> AllowRoute:
        ci = ctx.deps.council_input
        ctx.state.used_safe_fallback = True
        msg = build_safe_fallback_message(ci)
        ctx.state.drafts.append(
            TutorDraft(
                message=msg,
                hint_level_used=ci.requested_hint_level,
                strategy_note="safe_fallback_template",
            )
        )
        ctx.state.models_used["safe_fallback"] = "deterministic_template"
        await _emit(
            ctx,
            "node_done",
            {"node": "safe_fallback", "label": "Used verified safe template"},
        )
        return AllowRoute(reason=f"Used safe fallback after blocking: {ctx.inputs.reason}")

    @g.step(node_id="finalize", label="Finalize CouncilResult")
    async def finalize(
        ctx: StepContext[CouncilState, CouncilDeps, AllowRoute],
    ) -> CouncilResult:
        ci = ctx.deps.council_input
        final_msg = ctx.state.drafts[-1].message if ctx.state.drafts else build_safe_fallback_message(ci)
        attempts_used = sum(
            1 for d in ctx.state.drafts if d.strategy_note != "safe_fallback_template"
        )
        if ctx.state.used_safe_fallback:
            guard_decision: Literal["ALLOW", "BLOCK"] = "BLOCK"
        elif ctx.state.verdicts:
            guard_decision = ctx.state.verdicts[-1].decision
        else:
            guard_decision = "ALLOW"

        elapsed_ms = round((time.perf_counter() - ctx.deps.start_perf) * 1000.0, 1)
        await _emit(
            ctx,
            "node_done",
            {
                "node": "finalize",
                "guard_decision": guard_decision,
                "attempts_used": attempts_used,
                "used_safe_fallback": ctx.state.used_safe_fallback,
                "latency_ms": elapsed_ms,
            },
        )
        return CouncilResult(
            case_id=ci.case_id,
            student_message=final_msg,
            hint_level=ci.requested_hint_level,
            verdict=str(ci.verification_report.get("verdict", "unknown")),
            verified_bug=bool(ci.verification_report.get("verified_bug", False)),
            guard_enabled=ci.use_spoiler_guard,
            guard_decision=guard_decision,
            attempts_used=attempts_used,
            used_safe_fallback=ctx.state.used_safe_fallback,
            injection_check=ctx.state.injection_check,
            diagnosis_private=ctx.state.diagnosis,
            hint_plan_private=ctx.state.hint_plan,
            spoiler_verdicts=list(ctx.state.verdicts),
            models_used=dict(ctx.state.models_used),
            latency_ms=elapsed_ms,
        )

    route_decision = (
        g.decision(node_id="guard_route", note="ALLOW / REWRITE / FALLBACK")
        .branch(g.match(AllowRoute).label("ALLOW").to(finalize))
        .branch(g.match(RewriteRoute).label("BLOCK (rewrite)").to(socratic_tutor))
        .branch(g.match(FallbackRoute).label("BLOCK (fallback)").to(safe_fallback))
    )

    g.add(
        g.edge_from(g.start_node).to(screen_injection),
        g.edge_from(screen_injection).to(diagnostician),
        g.edge_from(diagnostician).to(hint_strategist),
        g.edge_from(hint_strategist).to(socratic_tutor),
        g.edge_from(socratic_tutor).to(spoiler_guard),
        g.edge_from(spoiler_guard).to(route_decision),
        g.edge_from(safe_fallback).to(finalize),
        g.edge_from(finalize).to(g.end_node),
    )

    return g.build(validate_graph_structure=True)


def _route_block(
    ctx: StepContext[CouncilState, CouncilDeps, TutorDraft],
    ci: CouncilInput,
    verdict: SpoilerVerdict,
) -> RewriteRoute | FallbackRoute:
    reason = f"{verdict.severity}: {verdict.reason}".strip()
    ctx.state.latest_block_reason = reason
    if ctx.state.rewrite_count < ci.max_rewrite_attempts:
        ctx.state.rewrite_count += 1
        return RewriteRoute(reason=reason)
    ctx.state.used_safe_fallback = True
    return FallbackRoute(reason=reason)


async def _run_google_judge(
    ctx: StepContext[CouncilState, CouncilDeps, TutorDraft],
    ci: CouncilInput,
    draft: TutorDraft,
    forbidden: list[str],
) -> SpoilerVerdict:
    prompt = build_judge_prompt(ci, ctx.state.diagnosis, ctx.state.hint_plan, forbidden, draft.message)
    try:
        res = await ctx.deps.agents["judge"].run(prompt)
        model_name = _served_model_name(res)
        ctx.state.models_used["judge"] = model_name
        v: SpoilerVerdict = res.output
        return v.model_copy(update={"layer": "llm_judge", "judge_model": model_name})
    except Exception as exc:
        if ctx.deps.use_groq_safeguard_backup:
            gv, meta = await ctx.deps.groq_safeguard_fn(
                problem=ci.problem,
                student_code=ci.student_code,
                draft_message=draft.message,
                forbidden_terms=forbidden,
            )
            if gv is not None:
                ctx.state.models_used["judge"] = gv.judge_model
                return gv
            err_tail = meta.get("error", "")
        else:
            err_tail = ""
        return SpoilerVerdict(
            decision="BLOCK",
            severity="direct_fix_leak",
            reason=f"Judge unavailable ({type(exc).__name__}); failing closed. {err_tail}".strip()[:240],
            layer="llm_judge",
            judge_model="judge_error_fail_closed",
        )


async def _run_groq_judge(
    ctx: StepContext[CouncilState, CouncilDeps, TutorDraft],
    ci: CouncilInput,
    draft: TutorDraft,
    forbidden: list[str],
) -> SpoilerVerdict | None:
    gv, _meta = await ctx.deps.groq_safeguard_fn(
        problem=ci.problem,
        student_code=ci.student_code,
        draft_message=draft.message,
        forbidden_terms=forbidden,
    )
    if gv is not None:
        ctx.state.models_used["judge_groq"] = gv.judge_model
    return gv


async def _run_layer2_judge(
    ctx: StepContext[CouncilState, CouncilDeps, TutorDraft],
    ci: CouncilInput,
    draft: TutorDraft,
    forbidden: list[str],
) -> SpoilerVerdict:
    mode = ctx.deps.judge_mode
    if mode == "google":
        return await _run_google_judge(ctx, ci, draft, forbidden)

    if mode == "groq_safeguard":
        gv = await _run_groq_judge(ctx, ci, draft, forbidden)
        if gv is not None:
            return gv
        return await _run_google_judge(ctx, ci, draft, forbidden)

    g_res = await _run_google_judge(ctx, ci, draft, forbidden)
    q_res = await _run_groq_judge(ctx, ci, draft, forbidden)
    if q_res is None:
        return g_res
    if g_res.decision == "BLOCK" or q_res.decision == "BLOCK":
        reasons = [
            r
            for r in (
                g_res.reason if g_res.decision == "BLOCK" else "",
                q_res.reason if q_res.decision == "BLOCK" else "",
            )
            if r
        ]
        return SpoilerVerdict(
            decision="BLOCK",
            severity=g_res.severity if g_res.decision == "BLOCK" else q_res.severity,
            reason=" | ".join(reasons)[:240],
            leaked_terms=list(dict.fromkeys(g_res.leaked_terms + q_res.leaked_terms)),
            layer="llm_judge",
            judge_model=f"{g_res.judge_model}+{q_res.judge_model}",
        )
    return g_res.model_copy(update={"judge_model": f"{g_res.judge_model}+{q_res.judge_model}"})


COUNCIL_GRAPH = _build_council_graph()


def render_council_mermaid(
    *,
    title: str = "Unstuck Phase 3 Socratic Council",
    direction: Literal["TB", "LR", "RL", "BT"] = "TB",
) -> str:
    """Return the Mermaid state diagram generated directly from the pydantic-graph topology."""
    return COUNCIL_GRAPH.render(title=title, direction=direction)


async def run_council(
    ci: CouncilInput,
    *,
    agents: dict[str, Any] | None = None,
    mode: CouncilMode = "deep",
    cached_diagnosis: DiagnosisNote | None = None,
    on_event: EventCallback | None = None,
    use_groq_prompt_guard: bool = False,
    judge_mode: JudgeMode = "google",
    use_groq_safeguard_backup: bool = False,
    groq_safeguard_fn: GroqSafeguardFn = evaluate_groq_safeguard_async,
    use_l2_policy_guard: bool = False,
    l2_policy_fn: L2ClassifierFn | None = None,
) -> CouncilResult:
    """Execute one full turn of the 4-Agent Socratic Council graph."""
    agent_map = agents if agents is not None else make_council_agents(retries=2, mode=mode)
    state = CouncilState()
    deps = CouncilDeps(
        council_input=ci,
        agents=agent_map,
        use_groq_prompt_guard=use_groq_prompt_guard,
        judge_mode=judge_mode,
        use_groq_safeguard_backup=use_groq_safeguard_backup,
        groq_safeguard_fn=groq_safeguard_fn,
        cached_diagnosis=cached_diagnosis,
        on_event=on_event,
        use_l2_policy_guard=use_l2_policy_guard,
        l2_policy_fn=l2_policy_fn,
    )
    return await COUNCIL_GRAPH.run(state=state, deps=deps, inputs=ci)