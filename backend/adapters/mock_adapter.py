"""
adapters/mock_adapter.py
~~~~~~~~~~~~~~~~~~~~~~~~
Returns a hardcoded AIResult so the entire backend and frontend can be built
and tested without a live model or API key.

Swap this out by setting AI_BACKEND=watsonx or AI_BACKEND=ollama in .env.
"""
from __future__ import annotations

import sys
import os

# Allow running from the backend/ directory directly
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from models import AIResult

MODEL_NAME = "mock-adapter-v1"


async def analyze(
    message: str,
    flags_summary: str,
    sender_known: bool | None = None,
    sender_phone: str | None = None,
) -> AIResult:
    """
    Always returns a 'Not Sure' verdict so it's visually obvious when the
    real model hasn't been wired up yet.
    """
    return AIResult(
        verdict="Not Sure",
        confidence="Low",
        reason=(
            "This is the mock adapter — no real AI analysis was performed. "
            "Connect a Granite model to get a real verdict."
        ),
        next_step=(
            "To enable real analysis, set AI_BACKEND=watsonx or AI_BACKEND=ollama "
            "in your .env file and restart the server."
        ),
    )
