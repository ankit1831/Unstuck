from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    text: str
    stage: str
    reason: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class SafetyGuard(ABC):
    @abstractmethod
    def check_input(
        self, text: str, metadata: dict[str, Any] | None = None
    ) -> SafetyDecision:
        raise NotImplementedError

    @abstractmethod
    def check_output(
        self, text: str, metadata: dict[str, Any] | None = None
    ) -> SafetyDecision:
        raise NotImplementedError


class PassThroughSafetyGuard(SafetyGuard):
    """Phase 0 baseline stub: allows all text unchanged."""

    def check_input(
        self, text: str, metadata: dict[str, Any] | None = None
    ) -> SafetyDecision:
        return SafetyDecision(
            allowed=True,
            text=text,
            stage="input",
            metadata=dict(metadata) if metadata else {},
        )

    def check_output(
        self, text: str, metadata: dict[str, Any] | None = None
    ) -> SafetyDecision:
        return SafetyDecision(
            allowed=True,
            text=text,
            stage="output",
            metadata=dict(metadata) if metadata else {},
        )