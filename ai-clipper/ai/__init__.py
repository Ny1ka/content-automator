"""AI layer: one entry point, `Router.run(task, inputs)`, over Tier 0-3 (master prompt §5)."""

from .backends import AppleFoundationBackend, Backend, BackendUnavailable, CloudBackend, MlxVlmBackend, RecordedBackend
from .router import AiCache, AIConfig, Budget, Router
from .task import Result, Task, Tier, estimate_tokens

__all__ = [
    "AIConfig",
    "AiCache",
    "AppleFoundationBackend",
    "Backend",
    "BackendUnavailable",
    "Budget",
    "CloudBackend",
    "MlxVlmBackend",
    "RecordedBackend",
    "Result",
    "Router",
    "Task",
    "Tier",
    "estimate_tokens",
]
