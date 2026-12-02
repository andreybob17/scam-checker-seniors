"""
analyzer.py
~~~~~~~~~~~
Orchestrator: runs deterministic checks first, then calls the active AI adapter.
Isolates main.py from adapter-selection logic.
"""
from __future__ import annotations

import os

from models import AnalyzeRequest, AnalyzeResponse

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
    # 1. Deterministic display-name / domain checks (no AI call, always fast)
    from display_name_check import run_checks
    flags = run_checks(request.sender_display_name, request.sender_email)

    # 2. Build a plain-English summary of flags to inject into the prompt
    flags_summary = "  ".join(f.detail for f in flags) if flags else ""

    # 3. Delegate to the active AI adapter
    ai_result = await _ai_analyze(request.message, flags_summary, request.sender_known)

    return AnalyzeResponse(
        verdict=ai_result.verdict,
        confidence=ai_result.confidence,
        reason=ai_result.reason,
        next_step=ai_result.next_step,
        flags=flags,
        model_used=_MODEL_NAME,
    )
