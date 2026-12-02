#!/usr/bin/env python3
"""
run_holdout_test.py
~~~~~~~~~~~~~~~~~~~
Runs holdout_cases.json directly through the Ollama adapter.
These cases were never seen during prompt tuning.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "backend"))

os.environ.setdefault("OLLAMA_MODEL", "granite4:micro")
os.environ.setdefault("GRANITE_MODEL_ID", "granite4:micro")

import adapters.ollama_adapter as oa
importlib.reload(oa)

from display_name_check import run_checks

GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
RESET  = "\033[0m"
BOLD   = "\033[1m"


async def main() -> int:
    holdout_file = Path(__file__).parent / "holdout_cases.json"
    cases = json.loads(holdout_file.read_text(encoding="utf-8"))
    passed = failed = 0

    print(f"\n{BOLD}Holdout test ({len(cases)} cases — prompt never tuned on these){RESET}\n")
    print(f"{'ID':<10} {'Description':<42} {'Got':<15} {'Expected':<15} Result")
    print("-" * 92)

    for c in cases:
        flags = run_checks(c.get("sender_display_name"), c.get("sender_email"))
        flags_summary = "  ".join(f.detail for f in flags)
        sender_known = c.get("sender_known")  # None if not present in test case
        result = await oa.analyze(c["message"], flags_summary, sender_known)

        ev = c["expected_verdict"]
        ef = c.get("expected_flags", [])
        v_ok = result.verdict == ev
        f_ok = set(ef).issubset({f.type for f in flags})
        ok = v_ok and f_ok
        status = f"{GREEN}PASS{RESET}" if ok else f"{RED}FAIL{RESET}"

        desc = c["description"][:42]
        print(f"{c['id']:<10} {desc:<42} {result.verdict:<15} {ev:<15} {status}")
        if not v_ok:
            print(f"           {YELLOW}> verdict: got {result.verdict!r}, expected {ev!r}{RESET}")
            print(f"           {YELLOW}> reason:  {result.reason}{RESET}")
        if not f_ok:
            missing = set(ef) - {f.type for f in flags}
            print(f"           {YELLOW}> flags: missing {missing}{RESET}")

        if ok:
            passed += 1
        else:
            failed += 1

    print("-" * 92)
    print(f"\n{BOLD}Results: {GREEN}{passed} passed{RESET}{BOLD}, {RED}{failed} failed{RESET}{BOLD} / {passed + failed} total{RESET}\n")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
