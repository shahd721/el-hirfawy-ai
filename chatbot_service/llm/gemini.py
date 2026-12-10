"""Gemini provider (google-genai, native async client)."""

import asyncio
import logging

from google import genai
from google.genai import errors, types

from app.core.logging import log_ctx
from app.llm.base import LLMUnavailableError

logger = logging.getLogger(__name__)

TRANSIENT_CODES = {408, 429, 500, 502, 503, 504}


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout: float = 25.0, max_retries: int = 1):
        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._timeout = timeout
        self._max_retries = max_retries

    async def generate_json(self, *, system: str, user: str) -> str:
        attempt = 0
        while True:
            try:
                response = await asyncio.wait_for(
                    self._client.aio.models.generate_content(
                        model=self._model,
                        contents=user,
                        config=types.GenerateContentConfig(
                            system_instruction=system,
                            response_mime_type="application/json",
                            temperature=0.2,
                        ),
                    ),
                    timeout=self._timeout,
                )
                text = response.text
                if not text or not text.strip():
                    raise LLMUnavailableError("gemini returned an empty response")
                return text

            except LLMUnavailableError:
                raise
            except asyncio.TimeoutError:
                transient, reason = True, "timeout"
            except errors.APIError as exc:
                code = getattr(exc, "code", None)
                transient, reason = code in TRANSIENT_CODES, f"api_error_{code}"
            except Exception:  # network errors, SDK errors...
                logger.exception("unexpected gemini error")
                transient, reason = False, "unexpected_error"

            if transient and attempt < self._max_retries:
                attempt += 1
                log_ctx(logger, logging.WARNING, "gemini transient failure, retrying",
                        reason=reason, attempt=attempt)
                await asyncio.sleep(0.5 * attempt)
                continue

            raise LLMUnavailableError(f"gemini failed: {reason}")
