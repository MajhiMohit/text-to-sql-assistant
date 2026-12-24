"""Google Gemini client for Pydantic-validated structured SQL responses."""

from __future__ import annotations

from typing import Protocol

from google import genai
from google.genai.errors import APIError
from pydantic import ValidationError

from .config import ConfigError, Settings, load_config
from .prompt import QueryResponse


class _InteractionResponse(Protocol):
    output_text: str | None


class _Interactions(Protocol):
    def create(
        self,
        *,
        model: str,
        input: str,
        response_format: dict[str, object],
    ) -> _InteractionResponse: ...


class _GeminiClient(Protocol):
    interactions: _Interactions


class GeminiRequestError(RuntimeError):
    """Raised when Gemini cannot complete a request."""


class GeminiResponseError(ValueError):
    """Raised when Gemini's response is empty or fails the required schema."""


class GeminiLLM:
    def __init__(
        self,
        settings: Settings | None = None,
        client: _GeminiClient | None = None,
    ) -> None:
        self._settings = settings or load_config()
        if self._settings.llm_provider != "gemini":
            raise ConfigError("Only LLM_PROVIDER=gemini is supported.")
        self._client = (
            client
            if client is not None
            else genai.Client(api_key=self._settings.llm_api_key)
        )

    def generate(self, prompt: str) -> QueryResponse:
        """Ask Gemini for JSON matching QueryResponse, then validate it locally."""
        try:
            response = self._client.interactions.create(
                model=self._settings.llm_model,
                input=prompt,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": QueryResponse.model_json_schema(),
                },
            )
        except APIError as error:
            raise GeminiRequestError(
                "Gemini request failed. Check the model, API key, service limits, "
                "and network connection."
            ) from error

        output_text = response.output_text
        if not output_text or not output_text.strip():
            raise GeminiResponseError("Gemini returned an empty structured response.")
        try:
            return QueryResponse.model_validate_json(output_text)
        except ValidationError as error:
            raise GeminiResponseError(
                "Gemini's response did not match the required JSON fields."
            ) from error
