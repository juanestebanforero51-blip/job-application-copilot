from __future__ import annotations

import time
from typing import TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class StructuredGeminiClient:
    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        request_delay_sec: float = 4.5,
    ) -> None:
        if not api_key or api_key.startswith("PEGA_AQUI"):
            raise ValueError(
                "GEMINI_API_KEY no configurada. Edita tu archivo .env con tu API key de Google AI Studio."
            )
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.request_delay_sec = request_delay_sec
        self._last_call_ts = 0.0

    def _pace_requests(self) -> None:
        elapsed = time.monotonic() - self._last_call_ts
        if self._last_call_ts > 0 and elapsed < self.request_delay_sec:
            time.sleep(self.request_delay_sec - elapsed)

    def generate_structured(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        response_model: type[T],
        temperature: float = 0.1,
        max_retries: int = 3,
    ) -> T:
        last_error: Exception | None = None
        for attempt in range(1, max_retries + 1):
            self._pace_requests()
            try:
                self._last_call_ts = time.monotonic()
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        temperature=temperature,
                        response_mime_type="application/json",
                        response_schema=response_model,
                    ),
                )
                raw_text = response.text
                if not raw_text:
                    raise RuntimeError("Gemini devolvió una respuesta vacía.")
                return response_model.model_validate_json(raw_text)
            except Exception as exc:
                last_error = exc
                backoff = min(30.0, 2.0**attempt * 2.5)
                print(
                    f"[WARN] Intento {attempt}/{max_retries} falló ({type(exc).__name__}): {exc}. "
                    f"Reintentando en {backoff:.1f}s..."
                )
                time.sleep(backoff)

        raise RuntimeError(f"Error persistente llamando a Gemini: {last_error}")
