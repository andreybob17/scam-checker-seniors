"""
adapters/watsonx_adapter.py
~~~~~~~~~~~~~~~~~~~~~~~~~~~
Calls the IBM watsonx.ai Inference API to get a scam verdict from Granite.

Required .env keys:
    WATSONX_API_KEY   — IAM API key
    WATSONX_PROJECT_ID — watsonx.ai project ID
    WATSONX_URL       — regional endpoint (default: https://us-south.ml.cloud.ibm.com)
    GRANITE_MODEL_ID  — model ID (default: ibm/granite-4-h-small)
"""
from __future__ import annotations

import json
import os
import re
import sys

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from models import AIResult

# ---------------------------------------------------------------------------
# Config (read once at import time; adapter is imported after dotenv is loaded)
# ---------------------------------------------------------------------------
API_KEY       = os.environ.get("WATSONX_API_KEY", "")
PROJECT_ID    = os.environ.get("WATSONX_PROJECT_ID", "")
BASE_URL      = os.environ.get("WATSONX_URL", "https://us-south.ml.cloud.ibm.com")
MODEL_NAME    = os.environ.get("GRANITE_MODEL_ID", "ibm/granite-4-h-small")

IAM_TOKEN_URL = "https://iam.cloud.ibm.com/identity/token"
GENERATE_URL  = f"{BASE_URL}/ml/v1/text/generation?version=2023-05-29"

FALLBACK_RESULT = AIResult(
    verdict="Not Sure",
    confidence="Low",
    reason="The AI checker could not analyse this message right now.",
    next_step=(
        "If in doubt, do not click any links. Contact the company directly "
        "using a phone number or website you already know."
    ),
)


async def _get_iam_token() -> str:
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            IAM_TOKEN_URL,
            data={
                "grant_type":    "urn:ibm:params:oauth:grant-type:apikey",
                "apikey":        API_KEY,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        resp.raise_for_status()
        return resp.json()["access_token"]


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
    """Extract JSON from the model output; fall back gracefully."""
    # Try direct parse
    try:
        data = json.loads(raw.strip())
        return AIResult(**data)
    except (json.JSONDecodeError, ValueError):
        pass

    # Try to find a JSON block within prose
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if match:
        try:
            data = json.loads(match.group())
            return AIResult(**data)
        except (json.JSONDecodeError, ValueError):
            pass

    return FALLBACK_RESULT


async def analyze(message: str, flags_summary: str) -> AIResult:
    try:
        token = await _get_iam_token()
        prompt = _build_prompt(message, flags_summary)

        payload = {
            "model_id": MODEL_NAME,
            "input": prompt,
            "parameters": {
                "decoding_method": "greedy",
                "max_new_tokens": 300,
                "stop_sequences": ["\n\n"],
            },
            "project_id": PROJECT_ID,
        }

        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                GENERATE_URL,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
            )
            resp.raise_for_status()
            generated = resp.json()["results"][0]["generated_text"]
            return _parse_response(generated)

    except Exception:  # noqa: BLE001
        return FALLBACK_RESULT
