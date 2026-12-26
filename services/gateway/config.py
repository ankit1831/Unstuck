from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

GatewayMode = Literal["direct", "gateway"]

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_PATH = ROOT / "experiments" / "gateway_cache.db"
DEFAULT_MAX_LLM_CALLS_PER_SESSION = int(os.environ.get("UNSTUCK_MAX_LLM_CALLS_PER_SESSION", "60"))


@dataclass(frozen=True)
class RoleRoute:
    primary: str
    fallbacks: tuple[str, ...]
    description: str = ""


ROLE_ROUTING_TABLE: dict[str, RoleRoute] = {
    "infer_problem": RoleRoute(
        primary="groq:openai/gpt-oss-120b",
        fallbacks=(
            "google:gemini-3.5-flash-lite",
            "google:gemini-3.6-flash",
        ),
        description="Infer classic LeetCode problem statements when the Problem tab is blank.",
    ),
    "oracle": RoleRoute(
        primary="groq:openai/gpt-oss-120b",
        fallbacks=(
            "google:gemini-3.5-flash-lite",
            "google:gemini-3.6-flash",
            "google:gemini-3.8-flash",
            "google:gemini-helium",
        ),
        description="Blind reference oracle generator.",
    ),
    "oracle_secondary": RoleRoute(
        primary="google:gemini-3.5-flash-lite",
        fallbacks=(
            "groq:openai/gpt-oss-120b",
            "google:gemini-3.6-flash",
            "google:gemini-helium",
        ),
        description="Secondary retry oracle generator.",
    ),
    "fuzzer": RoleRoute(
        primary="google:gemini-3.5-flash-lite",
        fallbacks=(
            "groq:openai/gpt-oss-120b",
            "google:gemini-3.6-flash",
            "google:gemini-3.8-flash",
            "groq:openai/gpt-oss-20b",
            "groq:qwen/qwen3.8-27b",
        ),
        description="Grey-box test fuzzer generator.",
    ),
    "fuzzer_secondary": RoleRoute(
        primary="groq:openai/gpt-oss-120b",
        fallbacks=(
            "google:gemini-3.5-flash-lite",
            "google:gemini-3.6-flash",
            "groq:openai/gpt-oss-20b",
        ),
        description="Secondary retry fuzzer generator.",
    ),
    "ocr": RoleRoute(
        primary="google:gemini-3.5-flash-lite",
        fallbacks=(
            "google:gemini-3.6-flash",
            "google:gemini-3.8-flash",
            "google:gemini-helium",
        ),
        description="Vision OCR extraction for code and problem screenshots.",
    ),
    "diagnostician_deep": RoleRoute(
        primary="google:gemini-helium",
        fallbacks=(
            "google:gemini-3.6-flash",
            "google:gemini-3.8-flash",
            "google:gemini-4-hydrogen",
            "groq:openai/gpt-oss-120b",
            "google:gemini-3.5-flash-lite",
        ),
        description="Deep mode private root-cause diagnostician.",
    ),
    "strategist_deep": RoleRoute(
        primary="google:gemini-3.6-flash",
        fallbacks=(
            "google:gemini-helium",
            "google:gemini-3.8-flash",
            "google:gemini-3.5-flash-lite",
            "groq:openai/gpt-oss-120b",
        ),
        description="Deep mode hint strategist.",
    ),
    "tutor_deep": RoleRoute(
        primary="google:gemini-3.5-flash-lite",
        fallbacks=(
            "google:gemini-3.6-flash",
            "google:gemini-helium",
            "groq:openai/gpt-oss-120b",
        ),
        description="Deep mode Socratic tutor.",
    ),
    "diagnostician_fast": RoleRoute(
        primary="groq:openai/gpt-oss-120b",
        fallbacks=(
            "google:gemini-3.5-flash-lite",
            "google:gemini-3.6-flash",
            "google:gemini-helium",
        ),
        description="Fast mode private root-cause diagnostician.",
    ),
    "strategist_fast": RoleRoute(
        primary="google:gemini-3.5-flash-lite",
        fallbacks=(
            "groq:openai/gpt-oss-120b",
            "google:gemini-3.6-flash",
            "google:gemini-helium",
        ),
        description="Fast mode hint strategist.",
    ),
    "tutor_fast": RoleRoute(
        primary="groq:openai/gpt-oss-120b",
        fallbacks=(
            "google:gemini-3.5-flash-lite",
            "google:gemini-3.6-flash",
            "google:gemini-helium",
        ),
        description="Fast mode Socratic tutor.",
    ),
    "judge": RoleRoute(
        primary="google:gemini-3.5-flash-lite",
        fallbacks=(
            "google:gemini-helium",
            "google:gemini-3.6-flash",
            "google:gemini-3.8-flash",
        ),
        description="Layer 2 adversarial spoiler judge.",
    ),
    "hypothesis_gen": RoleRoute(
        primary="groq:openai/gpt-oss-120b",
        fallbacks=(
            "google:gemini-3.5-flash-lite",
            "google:gemini-3.6-flash",
            "google:gemini-3.8-flash",
        ),
        description="Generates deterministic Hypothesis @st.composite stdin strategies for deep verification.",
    ),
    "oracle_solver_a": RoleRoute(
        primary="groq:openai/gpt-oss-120b",
        fallbacks=("groq:llama-3.3-70b-versatile",),
        description="Independent Groq oracle solver for multi-solver consensus.",
    ),
    "oracle_solver_b": RoleRoute(
        primary="google:gemini-3.5-flash-lite",
        fallbacks=("google:gemini-3.6-flash", "google:gemini-3.8-flash"),
        description="Independent Gemini oracle solver for multi-solver consensus.",
    ),
}


def get_gateway_mode() -> GatewayMode:
    raw = os.environ.get("UNSTUCK_GATEWAY_MODE", "direct").strip().lower()
    return "gateway" if raw == "gateway" else "direct"


def is_gateway_key_present() -> bool:
    return bool(os.environ.get("PYDANTIC_AI_GATEWAY_API_KEY", "").strip())


def get_gateway_providers() -> frozenset[str]:
    raw = os.environ.get("UNSTUCK_GATEWAY_PROVIDERS", "groq").strip()
    if not raw:
        return frozenset()
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def resolve_model_id(
    model_id: str,
    *,
    mode: GatewayMode | None = None,
    gateway_key_present: bool | None = None,
    gateway_providers: frozenset[str] | None = None,
) -> str:
    if model_id.startswith("gateway/"):
        return model_id
    eff_mode = get_gateway_mode() if mode is None else mode
    has_key = is_gateway_key_present() if gateway_key_present is None else gateway_key_present
    if eff_mode != "gateway" or not has_key or ":" not in model_id:
        return model_id
    providers = get_gateway_providers() if gateway_providers is None else gateway_providers
    provider, _rest = model_id.split(":", 1)
    if provider.lower() in providers:
        return f"gateway/{model_id}"
    return model_id


def resolve_route(
    role: str,
    *,
    mode: GatewayMode | None = None,
    gateway_key_present: bool | None = None,
    gateway_providers: frozenset[str] | None = None,
) -> tuple[str, tuple[str, ...], str]:
    if role not in ROLE_ROUTING_TABLE:
        raise KeyError(f"Unknown gateway role {role!r}. Available: {sorted(ROLE_ROUTING_TABLE)}")
    route = ROLE_ROUTING_TABLE[role]
    primary = resolve_model_id(
        route.primary,
        mode=mode,
        gateway_key_present=gateway_key_present,
        gateway_providers=gateway_providers,
    )
    fallbacks = tuple(
        resolve_model_id(
            m,
            mode=mode,
            gateway_key_present=gateway_key_present,
            gateway_providers=gateway_providers,
        )
        for m in route.fallbacks
    )
    all_models = (primary, *fallbacks)
    gw_count = sum(1 for m in all_models if m.startswith("gateway/"))
    if gw_count == 0:
        label = "direct"
    elif gw_count == len(all_models):
        label = "gateway"
    else:
        label = "gateway_hybrid"
    return primary, fallbacks, label