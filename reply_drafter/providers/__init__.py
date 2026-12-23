from __future__ import annotations

import os

from .base import Provider
from .claude import ClaudeProvider
from .demo import DemoProvider
from .ollama_local import OllamaProvider

PROVIDERS = {"ollama": OllamaProvider, "claude": ClaudeProvider, "demo": DemoProvider}


def available_providers() -> list[str]:
    """Claude appears only when a key exists, so nobody meets a choice that cannot work."""
    has_key = bool((os.getenv("ANTHROPIC_API_KEY") or "").strip())
    return ["ollama", "claude", "demo"] if has_key else ["ollama", "demo"]


__all__ = ["PROVIDERS", "Provider", "available_providers"]
