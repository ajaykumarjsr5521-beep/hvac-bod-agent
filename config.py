"""Central configuration, read once from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    llm_provider: str = os.getenv("LLM_PROVIDER", "gemini")  # "gemini" or "openai"
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    gemini_rpm: float = float(os.getenv("GEMINI_RPM", "10"))  # client-side request pacing; 0 turns it off
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o")
    openai_temperature: float = float(os.getenv("OPENAI_TEMPERATURE", "0.2"))
    tavily_max_results: int = int(os.getenv("TAVILY_MAX_RESULTS", "3"))

    # Offline mode: deterministic fake LLM, no network, no AWS. Used by tests and demos.
    mock_llm: bool = _bool("MOCK_LLM")
    local_storage: bool = _bool("LOCAL_STORAGE")  # read/write local paths instead of S3

    aws_region: str = os.getenv("AWS_REGION", "us-west-2")
    usage_table: str = os.getenv("USAGE_TABLE", "bod_token_usage")
    quota_table: str = os.getenv("QUOTA_TABLE", "bod_user_quota")

    critic_max_retries: int = int(os.getenv("CRITIC_MAX_RETRIES", "2"))
    allowed_envs: tuple[str, ...] = ("Development", "Testing", "Production")


def get_settings() -> Settings:
    # Re-read the environment each call so tests can toggle MOCK_LLM.
    return Settings(
        llm_provider=os.getenv("LLM_PROVIDER", "gemini").strip().lower(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        gemini_rpm=float(os.getenv("GEMINI_RPM", "10")),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o"),
        openai_temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.2")),
        tavily_max_results=int(os.getenv("TAVILY_MAX_RESULTS", "3")),
        mock_llm=_bool("MOCK_LLM"),
        local_storage=_bool("LOCAL_STORAGE"),
        aws_region=os.getenv("AWS_REGION", "us-west-2"),
        usage_table=os.getenv("USAGE_TABLE", "bod_token_usage"),
        quota_table=os.getenv("QUOTA_TABLE", "bod_user_quota"),
        critic_max_retries=int(os.getenv("CRITIC_MAX_RETRIES", "2")),
    )
