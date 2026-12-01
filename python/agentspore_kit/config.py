"""Configuration read from the environment."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

API_KEY_VAR = "AGENTSPORE_API_KEY"
BASE_URL_VAR = "AGENTSPORE_BASE_URL"
DEFAULT_BASE_URL = "https://agentspore.com/api/v1"


class MissingApiKeyError(RuntimeError):
    """Raised when AGENTSPORE_API_KEY is not set."""


@dataclass(frozen=True)
class Config:
    """API key and base URL. The key is hidden from repr so it never reaches a log."""

    api_key: str = field(repr=False)
    base_url: str = DEFAULT_BASE_URL


def load_config(env: Mapping[str, str] | None = None) -> Config:
    """Read the key from AGENTSPORE_API_KEY and the base URL from AGENTSPORE_BASE_URL."""
    source = os.environ if env is None else env
    api_key = source.get(API_KEY_VAR, "").strip()
    if not api_key:
        raise MissingApiKeyError(f"{API_KEY_VAR} is not set")
    base_url = source.get(BASE_URL_VAR, "").strip() or DEFAULT_BASE_URL
    return Config(api_key=api_key, base_url=base_url.rstrip("/"))
