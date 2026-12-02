"""
display_name_check.py
~~~~~~~~~~~~~~~~~~~~~
Deterministic pre-AI checks:

1. display_name_mismatch  — the sender claims to be a known brand, but their
   domain is not on that brand's official allowlist.
2. lookalike_domain       — the domain *contains* the brand keyword yet is not
   on the official list (e.g. chase-secure-verify.com).

No AI call required; runs synchronously before the model is invoked.
"""
from __future__ import annotations

import re
from typing import Optional

from models import Flag

# ---------------------------------------------------------------------------
# Official domain allowlist
# Format:  brand_keyword (lowercase, single word)  →  set of official domains
# ---------------------------------------------------------------------------
BRAND_ALLOWLIST: dict[str, set[str]] = {
    "chase":        {"chase.com", "jpmorgan.com", "jpmorganchase.com"},
    "amazon":       {"amazon.com", "amazon.co.uk", "amazon.ca", "amazon.de",
                     "amazon.fr", "amazon.co.jp", "amazon.in", "amazon.com.au",
                     "amazon.com.br", "amazon.it", "amazon.es",
                     "amazonses.com", "amazon-corp.com"},
    "usps":         {"usps.com", "usps.gov"},
    "irs":          {"irs.gov", "irs.treasury.gov"},
    "microsoft":    {"microsoft.com", "outlook.com", "hotmail.com",
                     "live.com", "xbox.com", "msn.com"},
    "apple":        {"apple.com", "icloud.com", "me.com", "mac.com"},
    "paypal":       {"paypal.com", "paypal.me", "paypal.cn"},
    "netflix":      {"netflix.com", "netflix.net"},
    "fedex":        {"fedex.com"},
    "ups":          {"ups.com"},
    "dhl":          {"dhl.com", "dhl.de", "dhl.co.uk"},
    "wellsfargo":   {"wellsfargo.com"},
    "bankofamerica":{"bankofamerica.com", "bac.com"},
    "citibank":     {"citibank.com", "citi.com"},
    "google":       {"google.com", "gmail.com", "google.co.uk",
                     "accounts.google.com"},
    "facebook":     {"facebook.com", "meta.com", "fb.com", "instagram.com"},
    "twitter":      {"twitter.com", "x.com"},
    "linkedin":     {"linkedin.com", "lnkd.in"},
    "venmo":        {"venmo.com"},
    "zelle":        {"zellepay.com"},
    "socialsecurity": {"ssa.gov"},
    "medicare":     {"medicare.gov", "cms.gov"},
    "dmv":          {"dmv.ca.gov", "dmv.ny.gov"},   # extend per state as needed
}

# Map multi-word brand phrases to their keyword
# e.g. "Chase Bank" → keyword "chase"
BRAND_PHRASE_MAP: dict[str, str] = {
    "chase bank":          "chase",
    "bank of america":     "bankofamerica",
    "wells fargo":         "wellsfargo",
    "citi bank":           "citibank",
    "social security":     "socialsecurity",
    "social security administration": "socialsecurity",
    "internal revenue service": "irs",
    "united states postal service": "usps",
    "united parcel service": "ups",
}


def _extract_domain(email: str) -> str:
    """Return the lowercase domain part of an e-mail address."""
    return email.strip().split("@")[-1].lower()


def _find_brand_keyword(display_name: str) -> Optional[str]:
    """
    Return the BRAND_ALLOWLIST keyword that best matches the display name,
    or None if no known brand is detected.
    Checks multi-word phrases first, then individual tokens.
    """
    name_lower = display_name.lower().strip()

    # Try multi-word phrases first (longest match wins)
    for phrase, keyword in sorted(BRAND_PHRASE_MAP.items(), key=lambda x: -len(x[0])):
        if phrase in name_lower:
            return keyword

    # Tokenise and check each word
    tokens = re.split(r"[\s\-_/]+", name_lower)
    for token in tokens:
        if token in BRAND_ALLOWLIST:
            return token

    return None


def run_checks(
    display_name: Optional[str],
    sender_email: Optional[str],
) -> list[Flag]:
    """
    Run all deterministic checks and return a (possibly empty) list of Flags.
    """
    flags: list[Flag] = []

    if not display_name or not sender_email:
        return flags

    keyword = _find_brand_keyword(display_name)
    if keyword is None:
        return flags  # unknown brand — no deterministic check possible

    domain = _extract_domain(sender_email)
    official_domains = BRAND_ALLOWLIST[keyword]

    if domain in official_domains:
        return flags  # all good

    # Domain contains the brand keyword but is not official → lookalike
    if keyword in domain:
        flags.append(Flag(
            type="lookalike_domain",
            detail=(
                f"The email came from '{domain}', which uses the word '{keyword}' "
                f"but is NOT an official {display_name} domain. "
                f"Scammers create fake domains like this on purpose."
            ),
        ))
    else:
        # Completely different domain — plain mismatch
        flags.append(Flag(
            type="display_name_mismatch",
            detail=(
                f"The sender claims to be '{display_name}' but their email came from "
                f"'{domain}', which has nothing to do with {display_name.title()}. "
                f"Official {display_name.title()} emails only come from: "
                f"{', '.join(sorted(official_domains))}."
            ),
        ))

    return flags
