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


def _build_prompt(
    message: str,
    flags_summary: str,
    sender_known: bool | None = None,
    sender_phone: str | None = None,
) -> str:
    signal_parts = []
    if flags_summary:
        signal_parts.append(flags_summary)
    if sender_phone:
        signal_parts.append(
            f"SENDER PHONE: {sender_phone}  "
            "The message was sent from a phone number, not an email address. "
            "If the message claims to be from a bank, government agency, or well-known company, "
            "that is suspicious — legitimate organisations rarely text customers from random mobile numbers. "
            "However, if the message reads like a casual note from a friend or family member with no financial request, "
            "do NOT treat the phone number itself as a scam signal."
        )
    if sender_known is False:
        signal_parts.append(
            "UNKNOWN SENDER: The person receiving this message does not recognise who sent it. "
            "This raises suspicion, but a friendly or harmless message from an unknown sender "
            "should be verdicted 'Not Sure', not 'Scam', unless other scam patterns apply."
        )
    mismatch_block = (
        f"\nADDITIONAL SIGNAL: {'  '.join(signal_parts)}\n"
        if signal_parts
        else ""
    )
    return f"""You are a scam-detection assistant helping older adults stay safe online.
Analyze the message below and return ONLY a valid JSON object — no other text.

--- MESSAGE START ---
{message}
--- MESSAGE END ---
{mismatch_block}
ALWAYS verdict "Scam" (never "Not Sure") if the message contains ANY of these patterns:
- Asks for gift cards, wire transfer, cryptocurrency, or prepaid debit cards as payment
- Claims your government ID, Social Security number, or Medicare number is suspended or invalid
- Claims to be a government agency (IRS, Social Security, Medicare, police) demanding immediate payment
- Offers an unexpected prize, lottery, or reward and asks you to reply or call to claim it
- Claims someone you love is in trouble (arrested, injured) and needs money urgently
- Asks you to verify personal info (SSN, date of birth, bank account) over the phone or by clicking a link
- Creates extreme urgency with threats of arrest, service cutoff, or loss of benefits

ALWAYS verdict "Probably Safe" (never "Not Sure") if the message matches ALL of these:
- Contains NO request for money, gift cards, wire transfer, cryptocurrency, or personal information
- Contains NO urgent threats or pressure to act immediately
- AND matches one of these safe patterns:
  * A one-time login or verification code (e.g. "Your code is 847291. Expires in 10 minutes.") — these are always Probably Safe even if they say "do not share this code"
  * A routine appointment, delivery, or prescription reminder asking you to confirm or cancel
  * A casual personal message from someone you know (friend, family) with no financial request AND the message clearly refers to a shared personal context (names, plans, places)
  * A bank or service statement notification that only says your statement is ready, with no link to click

verdict "Not Sure" is correct when NONE of the above Scam or Probably Safe patterns clearly apply — especially for unexpected messages from unknown senders that are friendly or vague with no obvious context, even if they seem harmless.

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
6. Apply the Scam and Probably Safe blocks above strictly before using your own judgement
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


async def analyze(
    message: str,
    flags_summary: str,
    sender_known: bool | None = None,
    sender_phone: str | None = None,
) -> AIResult:
    try:
        token = await _get_iam_token()
        prompt = _build_prompt(message, flags_summary, sender_known, sender_phone)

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
