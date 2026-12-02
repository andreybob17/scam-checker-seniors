"""
adapters/ollama_adapter.py
~~~~~~~~~~~~~~~~~~~~~~~~~~
Calls a locally-running Ollama instance to get a scam verdict from Granite.

Required .env keys:
    OLLAMA_URL       — base URL (default: http://localhost:11434)
    GRANITE_MODEL_ID — model tag pulled in Ollama (default: granite3-dense:8b)
                       Run:  ollama pull granite3-dense:8b
"""
from __future__ import annotations

import json
import os
import re
import sys

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from models import AIResult

OLLAMA_URL  = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL_NAME  = os.environ.get("GRANITE_MODEL_ID", "granite3-dense:8b")
GENERATE_URL = f"{OLLAMA_URL}/api/generate"

FALLBACK_RESULT = AIResult(
    verdict="Not Sure",
    confidence="Low",
    reason="The AI checker could not analyse this message right now.",
    next_step=(
        "If in doubt, do not click any links. Contact the company directly "
        "using a phone number or website you already know."
    ),
)


def _build_prompt(message: str, flags_summary: str) -> str:
    mismatch_block = (
        f"\nADDITIONAL SIGNAL: {flags_summary}\n"
        if flags_summary
        else ""
    )
    return f"""You are a scam-detection assistant helping older adults stay safe online.
Analyze the message below and return ONLY a valid JSON object — no other text.

--- MESSAGE START ---
{message}
--- MESSAGE END ---
{mismatch_block}
Return this exact JSON structure:
{{
  "verdict": "<Scam | Probably Safe | Not Sure>",
  "confidence": "<High | Medium | Low>",
  "reason": "<One or two plain sentences. No jargon. Write as if speaking to someone's grandparent.>",
  "next_step": "<One concrete action the person should take right now.>"
}}

Rules:
1. verdict must be exactly one of: Scam, Probably Safe, Not Sure
2. reason must be under 50 words
3. next_step must be under 25 words
4. In next_step, you may tell the user to contact the real company using a phone number or website they already know, never one from the message.
5. If the message is in a language other than English, still reply in English
6. When in doubt, choose "Not Sure" rather than "Probably Safe"
"""


def _parse_response(raw: str) -> AIResult:
    try:
        data = json.loads(raw.strip())
        return AIResult(**data)
    except (json.JSONDecodeError, ValueError):
        pass

    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if match:
        try:
            data = json.loads(match.group())
            return AIResult(**data)
        except (json.JSONDecodeError, ValueError):
            pass

    return FALLBACK_RESULT


async def analyze(message: str, flags_summary: str) -> AIResult:
    prompt = _build_prompt(message, flags_summary)
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                GENERATE_URL,
                json={
                    "model":  MODEL_NAME,
                    "prompt": prompt,
                    "stream": False,
                },
            )
            resp.raise_for_status()
            return _parse_response(resp.json()["response"])
    except Exception:  # noqa: BLE001
        return FALLBACK_RESULT
