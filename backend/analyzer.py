"""
analyzer.py
~~~~~~~~~~~
Orchestrator: runs deterministic checks first, then calls the active AI adapter.
Isolates main.py from adapter-selection logic.
"""
from __future__ import annotations

import os
import re

from models import AnalyzeRequest, AnalyzeResponse, Verdict

# ---------------------------------------------------------------------------
# Safety: clean scam contact details out of next_step
# ---------------------------------------------------------------------------
_SAFE_NEXT_STEP = (
    "Contact the company using a number or website you already trust, "
    "like the one on your card or their official website."
)

# Patterns to extract from the original message or scan next_step
_RE_PHONE = re.compile(r'\b\d[\d\s\-().]{6,}\d\b')
_RE_EMAIL = re.compile(r'\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b')
_RE_URL   = re.compile(r'https?://\S+|www\.\S+|\b[a-z0-9\-]+\.[a-z]{2,}(?:/\S*)?', re.IGNORECASE)


def _sanitize_next_step(next_step: str, message: str) -> str:
    """
    Replace next_step with a safe generic instruction if it contains any phone
    number or URL — whether copied from the scam message or invented by the AI.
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

    # Also catch phone numbers or URLs the AI invented (not in the original message)
    if _RE_PHONE.search(next_step) or _RE_URL.search(next_step):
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


# Patterns that indicate a payment/login/verify action via a link in the message.
_RE_ACTION_LINK = re.compile(
    r'(?:update.*?payment|verify.*?account|log\s*in|sign\s*in|confirm.*?billing'
    r'|billing.*?detail|click.*?(?:here|link)|tap.*?(?:here|link))',
    re.IGNORECASE,
)
# A URL or bare domain is present in the message text.
_RE_HAS_LINK = re.compile(
    r'https?://\S+'                                        # explicit URL
    r'|www\.[A-Za-z0-9\-]+\.[A-Za-z]{2,}'                 # www.domain
    r'|(?<![A-Za-z0-9.\-@/])[A-Za-z0-9][A-Za-z0-9\-]*'   # bare domain first label
    r'(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}'                # rest of bare domain
    r'(?=[/?#\s,.:;!?)"\']|$)',
    re.IGNORECASE,
)


def _has_unofficial_link(message: str, sender_email: str | None) -> bool:
    """
    Return True if the message (or sender) contains at least one link/domain
    that is NOT on the official brand allowlist — i.e. there is a reason to
    be suspicious about the links present.

    Returns False when every brand-keyed domain found is official (e.g. the
    message just says "sign in at chase.com" and chase.com is in the allowlist).
    """
    from display_name_check import _iter_message_domains, BRAND_ALLOWLIST

    # Check sender domain
    if sender_email:
        sender_domain = sender_email.strip().split("@")[-1].lower()
        for keyword, official_domains in BRAND_ALLOWLIST.items():
            if keyword in sender_domain and sender_domain not in official_domains:
                return True

    # Check every domain found in the message body
    found_any = False
    for domain in _iter_message_domains(message):
        found_any = True
        for keyword, official_domains in BRAND_ALLOWLIST.items():
            if keyword in domain and domain not in official_domains:
                return True  # at least one unofficial brand domain

    # If no domains at all were found in the message, treat as suspicious
    # (the link matched _RE_HAS_LINK but _iter_message_domains found nothing —
    #  possible non-brand domain; keep the cap in that case)
    return not found_any


async def run(request: AnalyzeRequest) -> AnalyzeResponse:
    from display_name_check import run_checks, check_message_domains, check_message_brand_sender

    # 1a. Deterministic display-name / domain checks (email sender field)
    if request.sender_email and not request.sender_phone:
        flags = run_checks(request.sender_display_name, request.sender_email)
    else:
        flags = []

    # 1b. Scan every URL/domain in the message text for lookalike domains
    # 1c. Check brand claimed in message body vs sender email
    extra_flags = (
        check_message_domains(request.message)
        + check_message_brand_sender(request.message, request.sender_email)
    )
    # Merge, avoiding duplicates (same type+detail)
    existing_details = {f.detail for f in flags}
    for tf in extra_flags:
        if tf.detail not in existing_details:
            flags.append(tf)
            existing_details.add(tf.detail)

    # 2. Build a plain-English summary of flags to inject into the prompt
    flags_summary = "  ".join(f.detail for f in flags) if flags else ""

    # 3. Delegate to the active AI adapter
    ai_result = await _ai_analyze(
        request.message, flags_summary, request.sender_known, request.sender_phone
    )

    # 4. Post-process verdict based on deterministic rules
    verdict: Verdict = ai_result.verdict

    has_lookalike = any(f.type == "lookalike_domain" for f in flags)
    has_mismatch  = any(f.type == "display_name_mismatch" for f in flags)
    if has_lookalike or has_mismatch:
        # Any domain flag overrides the AI — always Scam
        verdict = "Scam"
    elif verdict == "Probably Safe":
        # If the message asks to update payment / verify / log in via a link,
        # and at least one link/sender domain is NOT on the official allowlist,
        # cap the verdict at Not Sure.  Skip the cap when every domain in the
        # message is official (e.g. "sign in at chase.com" from chase.com).
        if (
            _RE_ACTION_LINK.search(request.message)
            and _RE_HAS_LINK.search(request.message)
            and _has_unofficial_link(request.message, request.sender_email)
        ):
            verdict = "Not Sure"

    # 5. Safety: strip any scam contact details the model echoed back
    safe_next_step = _sanitize_next_step(ai_result.next_step, request.message)

    return AnalyzeResponse(
        verdict=verdict,
        confidence=ai_result.confidence,
        reason=ai_result.reason,
        next_step=safe_next_step,
        flags=flags,
        model_used=_MODEL_NAME,
    )
