# Scam Checker for Seniors

> **IBM AI Builders Challenge — AI for Good**

A web application that helps older adults identify scam messages before they lose money or personal information. Paste any suspicious text message, email, or phone script and get a plain-English verdict: **Scam**, **Probably Safe**, or **Not Sure** — plus a simple next step.

---

## Problem statement

Older adults lose billions of dollars each year to phone, text, and email scams. The messages are designed to feel urgent and legitimate — fake IRS notices, Medicare calls, grandparent emergencies, package delivery fraud. Many seniors don't have a quick, easy way to get a second opinion before they act. This tool is that second opinion.

---

## Solution

A single-page web app served by a FastAPI backend. The user pastes a suspicious message, optionally adds the sender's email address, and optionally answers whether they know the sender. Within seconds they receive:

- A **verdict** in large, high-contrast text (🚨 red Scam · ✅ green Probably Safe · ⚠️ yellow Not Sure)
- A **plain-English reason** written to be understood by a non-technical senior
- A **concrete next step** they can take right now

The interface uses large fonts, simple wording, and no technical jargon. The footer reads: *"This tool is a helper, not a guarantee. When in doubt, ask someone you trust."*

---

## AI approach and architecture

```
User message
     │
     ▼
┌─────────────────────────────┐
│  Deterministic checks       │  (always runs — no AI, no network)
│  display_name_check.py      │
│  • Brand allowlist (20+ brands)
│  • Lookalike domain detection
│  • Display-name ≠ email domain mismatch
└────────────┬────────────────┘
             │ flags summary injected into prompt
             ▼
┌─────────────────────────────┐
│  AI adapter (swappable)     │
│  ollama_adapter.py  ◄──── default: granite4:micro via Ollama
│  watsonx_adapter.py ◄──── production: ibm/granite-4-h-small via watsonx.ai
│  mock_adapter.py    ◄──── dev / CI: no network required
└────────────┬────────────────┘
             │ structured JSON verdict
             ▼
┌─────────────────────────────┐
│  FastAPI /analyze endpoint  │
│  → AnalyzeResponse          │
└─────────────────────────────┘
             │
             ▼
     Frontend verdict display
```

### Granite via Ollama (local development)

The default adapter calls a locally-running [Ollama](https://ollama.com) instance with the `granite4:micro` model — IBM Granite, small enough to run on a laptop, fast enough for a demo.

The prompt follows a strict rules-first structure:

1. **ALWAYS Scam** — seven explicit patterns (gift-card requests, government-agency threats, prize claims, grandparent scams, etc.) that must override model judgment
2. **ALWAYS Probably Safe** — four patterns (OTP codes, appointment reminders, casual personal messages, statement notifications) that must not be over-flagged
3. **Not Sure** — residual for genuinely ambiguous messages from unknown senders

The model is asked to return a fixed JSON schema (`verdict`, `confidence`, `reason`, `next_step`). A regex fallback extracts the JSON block even if the model adds surrounding text.

### Swappable watsonx adapter

Setting `AI_BACKEND=watsonx` in `.env` switches to IBM watsonx.ai using `ibm/granite-4-h-small`. The adapter interface is identical — same prompt, same JSON schema — so swapping is a one-line config change. This design allows the demo to run locally on Ollama and deploy on watsonx with no code changes.

### Deterministic domain checks

Before the AI is called, `display_name_check.py` runs synchronously:

- **Lookalike domain** — domain contains the brand keyword but is not on the official allowlist (e.g. `chase-secure-verify.com` triggers `lookalike_domain`)
- **Display-name mismatch** — sender claims to be a known brand but the domain is completely unrelated (e.g. Amazon display name + `totalshopnow.biz` triggers `display_name_mismatch`)

Findings are injected as plain text into the AI prompt, so the model receives evidence it may not have detected from the message text alone.

---

## Selected theme

**AI for Good** — Protecting vulnerable adults from financial fraud using AI as an accessible, easy-to-use safety net.

---

## How IBM Bob was used

Bob (IBM's AI coding assistant) was the primary development tool throughout this project. See [`BOB_USAGE.md`](BOB_USAGE.md) for the full session-by-session log. In summary:

- **Session 1:** Bob produced the full project plan — tech stack, milestone schedule, API schema, Granite prompt draft, and risk register — from a single planning prompt.
- **Session 2:** Bob scaffolded the entire backend in one session: Pydantic models, deterministic domain checker, all three adapters (mock, Ollama, watsonx), the FastAPI app with rate limiting, and the initial test cases.
- **Session 3:** Bob expanded the test suite from 10 to 21 cases, fixed flag-type mismatches, added the `TEST_RATE_LIMIT` env var to prevent false 429s during testing, and created `.gitignore`.
- **Session 4:** Bob diagnosed and fixed a dual rate-limit bug (route decorator was hardcoded to `10/minute` regardless of env var), rewrote the prompt with explicit Scam and Probably Safe rule blocks, added `--delay` and auto-retry to the test runner, and introduced `run_adapter_test.py` for server-free testing.
- **Session 5 (this session):** Bob built the senior-friendly frontend (large fonts, high-contrast verdict colours, optional sender email field, plain-language labels, footer disclaimer), fixed the test runner to pass `sender_known` from test cases (the root cause of tc-017 failing), rewrote this README, updated BOB_USAGE.md, and ran the full 21-case suite to 21/21 pass.

---

## Running locally

### Prerequisites

- Python 3.11+
- [Ollama](https://ollama.com) installed and running
- `granite4:micro` pulled: `ollama pull granite4:micro`

### Setup

```bash
git clone https://github.com/your-username/scam-checker-seniors.git
cd scam-checker-seniors

python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r backend/requirements.txt
```

### Configure

Copy `.env.example` to `.env` and edit:

```
AI_BACKEND=ollama
OLLAMA_MODEL=granite4:micro
OLLAMA_URL=http://localhost:11434
TEST_RATE_LIMIT=200/minute
```

### Start the server

```bash
cd backend
uvicorn main:app --reload
```

Open **http://localhost:8000** in your browser.

### Run the test suite

```bash
# From the repo root, with the server running:
python run_tests.py
```

Expected output: **21/21 pass** against `granite4:micro`.

### Switch to watsonx.ai

```
AI_BACKEND=watsonx
WATSONX_API_KEY=<your key>
WATSONX_PROJECT_ID=<your project id>
GRANITE_MODEL_ID=ibm/granite-4-h-small
```

---

## Project structure

```
scam-checker-seniors/
├── backend/
│   ├── main.py                  # FastAPI app, routes, static-file serving
│   ├── analyzer.py              # Orchestrator: deterministic checks → AI adapter
│   ├── models.py                # Pydantic request/response models
│   ├── display_name_check.py    # Brand allowlist + lookalike domain checker
│   └── adapters/
│       ├── ollama_adapter.py    # Granite via local Ollama
│       ├── watsonx_adapter.py   # Granite via IBM watsonx.ai
│       └── mock_adapter.py      # Always returns "Not Sure" — for dev/CI
├── frontend/
│   └── index.html               # Single-page UI served at /
├── scam_test_cases.json         # 21 labelled test cases
├── run_tests.py                 # CLI test runner (calls live backend)
├── run_adapter_test.py          # Server-free adapter-level test runner
├── BOB_USAGE.md                 # IBM Bob usage log (required by challenge)
└── .env.example                 # All configurable keys documented
```

---

## License

MIT
