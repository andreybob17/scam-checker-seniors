"""
ocr.py
~~~~~~
Extracts text from an uploaded image using granite3.2-vision via Ollama.

The endpoint accepts a multipart/form-data POST with a single image file.
It base64-encodes the image and sends it to the Ollama /api/generate endpoint
with the vision model.  Returns the extracted text as plain JSON.

Environment variables (read from .env):
    OLLAMA_URL          — base URL of local Ollama  (default: http://localhost:11434)
    VISION_MODEL        — vision model tag          (default: granite3.2-vision:latest)
"""
from __future__ import annotations

import base64
import os

import httpx

OLLAMA_URL   = os.environ.get("OLLAMA_URL", "http://localhost:11434")
VISION_MODEL = os.environ.get("VISION_MODEL", "granite3.2-vision:latest")
GENERATE_URL = f"{OLLAMA_URL}/api/generate"

_PROMPT = (
    "Transcribe all text in this image exactly as written, word for word, "
    "including the sender name or phone number at the top, links, phone numbers, "
    "and email addresses. "
    "Output only the transcribed text. Do not describe the image. "
    "If the image contains no readable text, reply with exactly: NO_TEXT"
)


async def extract_text(image_bytes: bytes) -> str:
    """
    Send image_bytes to granite3.2-vision and return the extracted text.
    Raises RuntimeError on network/model failure so the caller can show a
    user-friendly message.
    """
    b64 = base64.b64encode(image_bytes).decode("ascii")

    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(
            GENERATE_URL,
            json={
                "model":  VISION_MODEL,
                "prompt": _PROMPT,
                "images": [b64],
                "stream": False,
            },
        )
        resp.raise_for_status()
        text = resp.json().get("response", "").strip()

    if not text or text == "NO_TEXT":
        raise RuntimeError("no_text")

    return text
