from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic_ai import Agent
from pydantic_ai.capabilities import ModelFallback

from services.gateway.cache import GatewayCache
from services.gateway.config import (
    DEFAULT_CACHE_PATH,
    DEFAULT_MAX_LLM_CALLS_PER_SESSION,
    ROLE_ROUTING_TABLE,
    GatewayMode,
    get_gateway_mode,
    get_gateway_providers,
    is_gateway_key_present,
    resolve_route,
)


class BudgetExceededError(RuntimeError):
    pass


@dataclass
class SessionCallBudget:
    max_calls: int = DEFAULT_MAX_LLM_CALLS_PER_SESSION
    max_tokens: int | None = None
    calls_used: int = 0
    tokens_used: int = 0

    @property
    def remaining_calls(self) -> int:
        return max(0, self.max_calls - self.calls_used)

    def consume(self, calls: int = 1, tokens: int = 0) -> None:
        if calls < 0 or tokens < 0:
            raise ValueError("Budget increments must be non-negative.")
        if self.calls_used + calls > self.max_calls:
            raise BudgetExceededError(
                f"Session LLM call budget exceeded ({self.calls_used + calls}/{self.max_calls})."
            )
        if self.max_tokens is not None and self.tokens_used + tokens > self.max_tokens:
            raise BudgetExceededError(
                f"Session token budget exceeded ({self.tokens_used + tokens}/{self.max_tokens})."
            )
        self.calls_used += calls
        self.tokens_used += tokens

    def record(self, calls: int = 1, tokens: int = 0) -> None:
        if calls > 0:
            self.calls_used += calls
        if tokens > 0:
            self.tokens_used += tokens

    def snapshot(self) -> dict[str, Any]:
        return {
            "max_calls": self.max_calls,
            "calls_used": self.calls_used,
            "remaining_calls": self.remaining_calls,
            "max_tokens": self.max_tokens,
            "tokens_used": self.tokens_used,
        }


@contextmanager
def gateway_span(name: str, **attrs: Any) -> Iterator[Any]:
    if os.environ.get("LOGFIRE_IGNORE_NO_CONFIG") == "1":
        yield None
        return
    try:
        import logfire
    except Exception:
        yield None
        return
    with logfire.span(name, **attrs) as span:
        yield span


def extract_fallback_meta(response: Any, usage: Any = None) -> dict[str, Any]:
    model_name = str(getattr(response, "model_name", "") or "")
    failed_raw = getattr(response, "failed_attempts", None) or []
    failed_models = [str(getattr(a, "model_name", "") or "") for a in failed_raw]
    input_tokens = getattr(usage, "input_tokens", None) if usage is not None else None
    output_tokens = getattr(usage, "output_tokens", None) if usage is not None else None
    return {
        "model_name": model_name,
        "failed_models": failed_models,
        "fallback_count": len(failed_models),
        "input_tokens": int(input_tokens) if isinstance(input_tokens, int) else None,
        "output_tokens": int(output_tokens) if isinstance(output_tokens, int) else None,
    }


def create_routed_agent(
    role: str,
    *,
    output_type: Any,
    instructions: str,
    retries: int = 2,
    mode: GatewayMode | None = None,
    gateway_key_present: bool | None = None,
    gateway_providers: frozenset[str] | None = None,
) -> Agent[Any, Any]:
    primary, fallbacks, _route_label = resolve_route(
        role,
        mode=mode,
        gateway_key_present=gateway_key_present,
        gateway_providers=gateway_providers,
    )
    caps = [ModelFallback(*fallbacks)] if fallbacks else []
    return Agent(
        primary,
        output_type=output_type,
        instructions=instructions,
        retries=retries,
        capabilities=caps,
    )


_DEFAULT_CACHE: GatewayCache | None = None
_DEFAULT_CACHE_PATH: str | None = None


def get_default_cache() -> GatewayCache:
    global _DEFAULT_CACHE, _DEFAULT_CACHE_PATH
    configured = os.environ.get("UNSTUCK_GATEWAY_CACHE_DB", "").strip()
    target = str(Path(configured) if configured else DEFAULT_CACHE_PATH)
    if _DEFAULT_CACHE is None or _DEFAULT_CACHE_PATH != target:
        if _DEFAULT_CACHE is not None:
            _DEFAULT_CACHE.close()
        _DEFAULT_CACHE = GatewayCache(target)
        _DEFAULT_CACHE_PATH = target
    return _DEFAULT_CACHE


def reset_default_cache() -> None:
    global _DEFAULT_CACHE, _DEFAULT_CACHE_PATH
    if _DEFAULT_CACHE is not None:
        _DEFAULT_CACHE.close()
    _DEFAULT_CACHE = None
    _DEFAULT_CACHE_PATH = None


def get_gateway_status() -> dict[str, Any]:
    req_mode = get_gateway_mode()
    has_key = is_gateway_key_present()
    providers = sorted(get_gateway_providers())
    eff_mode = "gateway" if (req_mode == "gateway" and has_key and providers) else "direct"
    cache_stats = _DEFAULT_CACHE.stats() if _DEFAULT_CACHE is not None else {"initialized": False}
    return {
        "requested_mode": req_mode,
        "effective_mode": eff_mode,
        "gateway_key_present": has_key,
        "gateway_providers": providers,
        "roles_count": len(ROLE_ROUTING_TABLE),
        "cache": cache_stats,
    }