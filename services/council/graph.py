from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Literal

from pydantic_graph import Graph, GraphBuilder, StepContext

from services.council.agents import (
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


def _served_model_name(res: Any, default: str = "unknown") -> str:
    resp = getattr(res, "response", None)
    name = getattr(resp, "model_name", None)
    return str(name) if name else default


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
        ci = ctx.inputs
        res = await check_injection_async(
            ci.student_message,
            use_groq_prompt_guard=ctx.deps.use_groq_prompt_guard,
        )
        ctx.state.injection_check = res
        ctx.state.models_used["injection_guard"] = res.source
        return ci

    @g.step(node_id="diagnostician", label="Agent 1: Diagnostician")
    async def diagnostician(
        ctx: StepContext[CouncilState, CouncilDeps, CouncilInput],
    ) -> DiagnosisNote:
        ci = ctx.inputs
        prompt = build_diagnostician_prompt(ci, ctx.state.injection_check)
        res = await ctx.deps.agents["diagnostician"].run(prompt)
        diag: DiagnosisNote = res.output
        # Anchor bug existence to verified evidence rather than ungrounded LLM guesses.
        diag = diag.model_copy(
            update={"has_bug": bool(ci.verification_report.get("verified_bug", diag.has_bug))}
        )
        ctx.state.diagnosis = diag
        ctx.state.models_used["diagnostician"] = _served_model_name(res)
        return diag

    @g.step(node_id="hint_strategist", label="Agent 2: Hint Strategist")
    async def hint_strategist(
        ctx: StepContext[CouncilState, CouncilDeps, DiagnosisNote],
    ) -> HintPlan:
        ci = ctx.deps.council_input
        diag = ctx.inputs
        prompt = build_strategist_prompt(ci, diag, ctx.state.injection_check)
        res = await ctx.deps.agents["strategist"].run(prompt)
        plan: HintPlan = res.output

        # Defense-in-depth: clamp hint level and counterexample visibility deterministically.
        has_ce = isinstance(ci.verification_report.get("counterexample"), dict)
        merged_forbidden = merge_forbidden_terms(ci, diag, plan)
        plan = plan.model_copy(
            update={
                "target_level": ci.requested_hint_level,
                "should_include_counterexample": bool(has_ce and ci.requested_hint_level >= 2),
                "must_not_reveal": merged_forbidden,
            }
        )
        ctx.state.hint_plan = plan
        ctx.state.models_used["strategist"] = _served_model_name(res)
        return plan

    @g.step(node_id="socratic_tutor", label="Agent 3: Socratic Tutor")
    async def socratic_tutor(
        ctx: StepContext[CouncilState, CouncilDeps, HintPlan | RewriteRoute],
    ) -> TutorDraft:
        ci = ctx.deps.council_input
        plan = ctx.state.hint_plan
        if plan is None:
            raise RuntimeError("socratic_tutor reached before hint_strategist populated hint_plan")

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
        ctx.state.drafts.append(draft)
        attempt_num = sum(1 for d in ctx.state.drafts if d.strategy_note != "safe_fallback_template")
        ctx.state.models_used[f"tutor_attempt_{attempt_num}"] = _served_model_name(res)
        return draft

    @g.step(node_id="spoiler_guard", label="Agent 4: 2-Layer Spoiler Guard")
    async def spoiler_guard(
        ctx: StepContext[CouncilState, CouncilDeps, TutorDraft],
    ) -> GuardRoute:
        ci = ctx.deps.council_input
        draft = ctx.inputs

        # Clean A/B toggle for Phase 3.3 evaluation (same graph topology).
        if not ci.use_spoiler_guard:
            v = SpoilerVerdict(
                decision="ALLOW",
                severity="none",
                reason="Spoiler guard disabled (A/B baseline mode).",
                layer="none",
            )
            ctx.state.verdicts.append(v)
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
            return _route_block(ctx, ci, l1)

        # Layer 2: semantic/paraphrase spoiler judge (Google primary, Groq safeguard bake-off/backup).
        l2 = await _run_layer2_judge(ctx, ci, draft, forbidden)
        combined = l2.model_copy(update={"layer": "both"})
        ctx.state.verdicts.append(combined)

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
        # Fail closed on judge outage so spoilers are not silently released.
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

    # mode == "both": strict union (BLOCK if either judge flags a leak).
    g_res = await _run_google_judge(ctx, ci, draft, forbidden)
    q_res = await _run_groq_judge(ctx, ci, draft, forbidden)
    if q_res is None:
        return g_res
    if g_res.decision == "BLOCK" or q_res.decision == "BLOCK":
        reasons = [r for r in (g_res.reason if g_res.decision == "BLOCK" else "", q_res.reason if q_res.decision == "BLOCK" else "") if r]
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
    use_groq_prompt_guard: bool = False,
    judge_mode: JudgeMode = "google",
    use_groq_safeguard_backup: bool = False,
    groq_safeguard_fn: GroqSafeguardFn = evaluate_groq_safeguard_async,
) -> CouncilResult:
    """Execute one full turn of the 4-Agent Socratic Council graph."""
    agent_map = agents if agents is not None else make_council_agents(retries=2)
    state = CouncilState()
    deps = CouncilDeps(
        council_input=ci,
        agents=agent_map,
        use_groq_prompt_guard=use_groq_prompt_guard,
        judge_mode=judge_mode,
        use_groq_safeguard_backup=use_groq_safeguard_backup,
        groq_safeguard_fn=groq_safeguard_fn,
    )
    return await COUNCIL_GRAPH.run(state=state, deps=deps, inputs=ci)