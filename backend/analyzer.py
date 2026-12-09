"""
analyzer.py
~~~~~~~~~~~
Orchestrator: runs deterministic checks first, then calls the active AI adapter.
Isolates main.py from adapter-selection logic.
"""
from __future__ import annotations

import os
import re

from models import AnalyzeRequest, AnalyzeResponse

# ---------------------------------------------------------------------------
# Safety: clean scam contact details out of next_step
# ---------------------------------------------------------------------------
_SAFE_NEXT_STEP = (
    "Don't use any number or link in this message. "
    "Contact the company using a number you already trust, "
    "like the one on your card or their official website."
)

# Patterns to extract from the original message
_RE_PHONE = re.compile(r'\b\d[\d\s\-().]{6,}\d\b')
_RE_EMAIL = re.compile(r'\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b')
_RE_URL   = re.compile(r'https?://\S+|www\.\S+|\b[a-z0-9\-]+\.[a-z]{2,}(?:/\S*)?', re.IGNORECASE)


def _sanitize_next_step(next_step: str, message: str) -> str:
    """
    If next_step repeats any phone number, email, or URL that appears in the
    original scam message, replace it with a safe generic instruction.
    """
    # Collect all contact tokens from the original message
    tokens: list[str] = []
    tokens += _RE_PHONE.findall(message)
    tokens += _RE_EMAIL.findall(message)
    tokens += _RE_URL.findall(message)

    for token in tokens:
        # Normalise whitespace/dashes for phone comparison
        t = re.sub(r'[\s\-().]+', '', token).lower()
        ns = re.sub(r'[\s\-().]+', '', next_step).lower()
        if t and t in ns:
            return _SAFE_NEXT_STEP

    return next_step

# ---------------------------------------------------------------------------
# Adapter selection (resolved once at import time)
# ---------------------------------------------------------------------------
_BACKEND = os.environ.get("AI_BACKEND", "mock").lower()

if _BACKEND == "watsonx":
    from adapters.watsonx_adapter import analyze as _ai_analyze, MODEL_NAME as _MODEL_NAME
elif _BACKEND == "ollama":
    from adapters.ollama_adapter import analyze as _ai_analyze, MODEL_NAME as _MODEL_NAME
else:
    from adapters.mock_adapter import analyze as _ai_analyze, MODEL_NAME as _MODEL_NAME


async def run(request: AnalyzeRequest) -> AnalyzeResponse:
    # 1. Deterministic display-name / domain checks (email only; skip for phone senders)
    from display_name_check import run_checks
    if request.sender_email and not request.sender_phone:
        flags = run_checks(request.sender_display_name, request.sender_email)
    else:
        flags = []

    # 2. Build a plain-English summary of flags to inject into the prompt
    flags_summary = "  ".join(f.detail for f in flags) if flags else ""

    # 3. Delegate to the active AI adapter
    ai_result = await _ai_analyze(
        request.message, flags_summary, request.sender_known, request.sender_phone
    )

    # 4. Safety: strip any scam contact details the model echoed back
    safe_next_step = _sanitize_next_step(ai_result.next_step, request.message)

    return AnalyzeResponse(
        verdict=ai_result.verdict,
        confidence=ai_result.confidence,
        reason=ai_result.reason,
        next_step=safe_next_step,
        flags=flags,
        model_used=_MODEL_NAME,
    )
