"""
main.py
~~~~~~~
FastAPI application entry point.

Start with:
    uvicorn main:app --reload

Environment:
    AI_BACKEND        mock | watsonx | ollama   (default: mock)
    GRANITE_MODEL_ID  model ID / tag            (default: ibm/granite-4-h-small)
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

# Load .env before anything else so adapters read the right values
load_dotenv()

from fastapi import FastAPI, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

import analyzer
import ocr
from models import AnalyzeRequest, AnalyzeResponse

# ---------------------------------------------------------------------------
# Rate limiter — relaxed when TEST_RATE_LIMIT env var is set (e.g. in CI/test)
# Production default: 10/minute. Set TEST_RATE_LIMIT=200/minute for the test suite.
# ---------------------------------------------------------------------------
_rate_limit = os.environ.get("TEST_RATE_LIMIT", "10/minute")
limiter = Limiter(key_func=get_remote_address, default_limits=[_rate_limit])


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ANN001
    yield  # nothing to set up / tear down yet


app = FastAPI(
    title="Scam Checker for Seniors",
    description="Paste a suspicious message and get a plain-English verdict.",
    version="0.1.0",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Allow the frontend (any origin in dev; lock down in production)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/health", tags=["ops"])
async def health():
    """Quick liveness check — also shows which AI backend is active."""
    return {
        "status": "ok",
        "backend": os.environ.get("AI_BACKEND", "mock"),
        "model":   os.environ.get("GRANITE_MODEL_ID", "ibm/granite-4-h-small"),
    }


@app.post("/ocr", tags=["core"])
async def ocr_image(file: UploadFile = File(...)):
    """
    Accept an uploaded image, extract its text with granite3.2-vision,
    and return { "text": "<extracted text>" }.
    On failure returns { "error": "<reason>" } with HTTP 422.
    """
    _ALLOWED = {"image/png", "image/jpeg", "image/webp", "image/gif",
                "image/bmp", "image/tiff", "image/heic"}
    ct = (file.content_type or "").lower()
    if ct not in _ALLOWED:
        return JSONResponse({"error": "unsupported_type"}, status_code=415)

    image_bytes = await file.read()
    if len(image_bytes) > 10 * 1024 * 1024:  # 10 MB guard
        return JSONResponse({"error": "file_too_large"}, status_code=413)

    try:
        text = await ocr.extract_text(image_bytes)
        return {"text": text}
    except RuntimeError as exc:
        reason = str(exc)
        if reason == "no_text":
            return JSONResponse({"error": "no_text"}, status_code=422)
        return JSONResponse({"error": "ocr_failed"}, status_code=422)
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "ocr_failed"}, status_code=422)


@app.post("/analyze", response_model=AnalyzeResponse, tags=["core"])
@limiter.limit(_rate_limit)
async def analyze_message(request: Request, body: AnalyzeRequest):
    """
    Submit a suspicious message for scam analysis.
    Returns a verdict (Scam / Probably Safe / Not Sure), a plain-English reason,
    a next step, and any deterministic flags (display-name mismatch, lookalike domain).
    """
    return await analyzer.run(body)


# ---------------------------------------------------------------------------
# Frontend — served at /
# Must be mounted AFTER all API routes so /analyze is not shadowed.
# ---------------------------------------------------------------------------
_frontend_dir = Path(__file__).parent.parent / "frontend"
if _frontend_dir.is_dir():
    app.mount("/", StaticFiles(directory=_frontend_dir, html=True), name="frontend")


# ---------------------------------------------------------------------------
# Dev entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
