from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Request
# ---------------------------------------------------------------------------

class AnalyzeRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="The suspicious message text (truncated client-side to 2 000 chars).",
    )
    sender_email: Optional[str] = Field(
        None,
        description="Optional sender e-mail address (e.g. support@triviaconnect.com).",
    )
    sender_phone: Optional[str] = Field(
        None,
        description="Optional sender phone number (e.g. 8005551234). Domain checks are skipped; number is passed to the AI prompt.",
    )
    sender_display_name: Optional[str] = Field(
        None,
        description="Optional display name shown in the e-mail client (e.g. Chase Bank).",
    )
    sender_known: Optional[bool] = Field(
        None,
        description="Whether the user recognises the sender. False raises suspicion; None means unknown.",
    )


# ---------------------------------------------------------------------------
# Response fragments
# ---------------------------------------------------------------------------

FlagType = Literal[
    "display_name_mismatch",
    "lookalike_domain",
    "unknown_sender",
]

Verdict = Literal["Scam", "Probably Safe", "Not Sure"]
Confidence = Literal["High", "Medium", "Low"]


class Flag(BaseModel):
    type: FlagType
    detail: str


class AnalyzeResponse(BaseModel):
    verdict: Verdict
    confidence: Confidence
    reason: str
    next_step: str
    flags: list[Flag] = Field(default_factory=list)
    model_used: str


# ---------------------------------------------------------------------------
# Internal type shared between analyzer and adapters
# ---------------------------------------------------------------------------

class AIResult(BaseModel):
    """Raw structured result returned by an AI adapter."""

    verdict: Verdict
    confidence: Confidence
    reason: str
    next_step: str
