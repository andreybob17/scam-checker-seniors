#!/usr/bin/env python3
"""
run_tests.py
~~~~~~~~~~~~
Loads test cases from scam_test_cases.json (repo root) and calls the
running backend at http://localhost:8000/analyze for each one.

Usage:
    # From the repo root, with the backend already running:
    python run_tests.py

    # Optional: point at a different backend URL
    python run_tests.py --url http://localhost:8000

Exit code 0 = all pass, 1 = one or more failures.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
RESET  = "\033[0m"
BOLD   = "\033[1m"


def _verdict_pass(actual: str, expected: str) -> bool:
    return actual == expected


def _flags_pass(actual_flags: list[dict], expected_flag_types: list[str]) -> bool:
    actual_types = {f["type"] for f in actual_flags}
    return set(expected_flag_types).issubset(actual_types)


def _next_step_excludes_pass(next_step: str, excluded: list[str]) -> bool:
    """Return True if next_step does NOT contain any of the excluded strings."""
    ns_norm = next_step.lower().replace("-", "").replace(" ", "")
    for ex in excluded:
        if ex.lower().replace("-", "").replace(" ", "") in ns_norm:
            return False
    return True


def _fmt(ok: bool) -> str:
    return f"{GREEN}PASS{RESET}" if ok else f"{RED}FAIL{RESET}"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Run scam-checker test cases.")
    parser.add_argument(
        "--url",
        default="http://localhost:8000",
        help="Base URL of the running backend (default: http://localhost:8000)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.0,
        help="Seconds to wait between requests (default: 0). Use 7 if hitting 429s).",
    )
    args = parser.parse_args()

    # Locate test cases relative to this script
    test_file = Path(__file__).parent / "scam_test_cases.json"
    if not test_file.exists():
        print(f"{RED}ERROR:{RESET} scam_test_cases.json not found at {test_file}")
        return 1

    cases = json.loads(test_file.read_text(encoding="utf-8"))
    endpoint = f"{args.url.rstrip('/')}/analyze"

    total = len(cases)
    passed = 0
    failed = 0

    print(f"\n{BOLD}Running {total} test case(s) against {endpoint}{RESET}\n")
    print(f"{'ID':<10} {'Description':<40} {'Verdict':<8} {'Flags':<6}  Result")
    print("-" * 80)

    for case in cases:
        tc_id         = case["id"]
        desc          = case["description"]
        expected_v    = case["expected_verdict"]
        expected_f    = case.get("expected_flags", [])
        exclude_ns    = case.get("expected_next_step_excludes", [])

        payload = {
            "message":             case["message"],
            "sender_email":        case.get("sender_email"),
            "sender_display_name": case.get("sender_display_name"),
            "sender_phone":        case.get("sender_phone"),
        }
        # Include sender_known only when explicitly set in the test case (bool, not None)
        if "sender_known" in case:
            payload["sender_known"] = case["sender_known"]
        # Remove None values so Pydantic optional fields work correctly
        payload = {k: v for k, v in payload.items() if v is not None}

        try:
            resp = httpx.post(endpoint, json=payload, timeout=150)
            if resp.status_code == 429 and args.delay == 0.0:
                # Rate-limited and no delay set — wait 10 s and retry once
                import time; time.sleep(10)
                resp = httpx.post(endpoint, json=payload, timeout=150)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:  # noqa: BLE001
            print(f"{tc_id:<10} {desc:<40} {'ERROR':<8} {'—':<6}  {RED}FAIL{RESET}  ({exc})")
            failed += 1
            continue

        if args.delay > 0:
            import time; time.sleep(args.delay)

        actual_v  = data.get("verdict", "")
        actual_f  = data.get("flags", [])
        actual_ns = data.get("next_step", "")

        v_ok  = _verdict_pass(actual_v, expected_v)
        f_ok  = _flags_pass(actual_f, expected_f)
        ns_ok = _next_step_excludes_pass(actual_ns, exclude_ns)
        overall = v_ok and f_ok and ns_ok

        v_str = f"{_fmt(v_ok)} ({actual_v})"
        f_str = _fmt(f_ok)
        ns_str = f"  ns:{_fmt(ns_ok)}" if exclude_ns else ""

        if not expected_f:
            f_str = f"{GREEN}N/A{RESET}"

        print(f"{tc_id:<10} {desc:<40} {v_str:<30} {f_str:<20}{ns_str}")

        if not overall:
            if not v_ok:
                print(f"           {YELLOW}> expected verdict: {expected_v}{RESET}")
            if not f_ok:
                missing = set(expected_f) - {fl["type"] for fl in actual_f}
                print(f"           {YELLOW}> missing flag(s):  {', '.join(missing)}{RESET}")
            if not ns_ok:
                print(f"           {YELLOW}> next_step echoes scam contact: {actual_ns[:80]}{RESET}")
            failed += 1
        else:
            passed += 1

    print("-" * 80)
    print(f"\n{BOLD}Results: {GREEN}{passed} passed{RESET}{BOLD}, {RED}{failed} failed{RESET}{BOLD} / {total} total{RESET}\n")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
