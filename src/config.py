"""Load Gemini settings from Streamlit secrets or a local .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

import streamlit as st
from dotenv import load_dotenv
from streamlit.errors import StreamlitSecretNotFoundError
from streamlit.runtime import exists as streamlit_runtime_exists


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"


class ConfigError(ValueError):
    """Raised when required LLM settings are missing or unsupported."""


@dataclass(frozen=True)
class Settings:
    llm_provider: str
    llm_model: str
    llm_api_key: str = field(repr=False)


def _is_missing_secrets_file(error: StreamlitSecretNotFoundError) -> bool:
    return getattr(error, "error_id", None) == "no-secrets-found" or str(
        error
    ).startswith("No secrets found.")


def _load_streamlit_secrets() -> Mapping[str, object] | None:
    if not streamlit_runtime_exists():
        return None
    try:
        return st.secrets
    except StreamlitSecretNotFoundError as error:
        if _is_missing_secrets_file(error):
            return None
        raise ConfigError(
            "Streamlit secrets could not be loaded. Check the secrets TOML settings."
        ) from error


def load_config(env_file: Path = DEFAULT_ENV_FILE) -> Settings:
    """Load Gemini settings from Streamlit secrets or the local .env file."""
    load_dotenv(dotenv_path=Path(env_file), override=False, encoding="utf-8")
    streamlit_secrets = _load_streamlit_secrets()

    def setting(name: str) -> str:
        nonlocal streamlit_secrets
        try:
            secret_value = streamlit_secrets.get(name) if streamlit_secrets else None
        except StreamlitSecretNotFoundError as error:
            if not _is_missing_secrets_file(error):
                raise ConfigError(
                    "Streamlit secrets could not be loaded. Check the secrets TOML settings."
                ) from error
            streamlit_secrets = None
            secret_value = None
        if secret_value is not None:
            if not isinstance(secret_value, str):
                raise ConfigError(f"{name} in Streamlit secrets must be a string.")
            if secret_value.strip():
                return secret_value.strip()
        return os.getenv(name, "").strip()

    provider = setting("LLM_PROVIDER").casefold()
    model = setting("LLM_MODEL")
    api_key = setting("LLM_API_KEY")

    if provider != "gemini":
        raise ConfigError(
            "Set LLM_PROVIDER=gemini in .env or Streamlit secrets."
        )
    if not model:
        raise ConfigError("Set LLM_MODEL in .env or Streamlit secrets.")
    if not api_key:
        raise ConfigError("Set LLM_API_KEY in .env or Streamlit secrets.")
    return Settings(llm_provider=provider, llm_model=model, llm_api_key=api_key)
