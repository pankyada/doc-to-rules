"""LLM client factory — ChatOpenAI compatible with LiteLLM endpoint."""

from __future__ import annotations

from langchain_openai import ChatOpenAI

from policy_analyzer.config import Settings


def get_llm(settings: Settings | None = None) -> ChatOpenAI:
    """Return a ChatOpenAI instance configured from settings."""
    settings = settings or Settings()
    return ChatOpenAI(
        model=settings.model_name,
        temperature=settings.temperature,
        api_key=settings.api_key,
        base_url=settings.api_base,
        max_tokens=settings.max_tokens,
    )


def get_structured_llm(schema, settings: Settings | None = None):
    """Return an LLM bound to a Pydantic schema for structured output."""
    llm = get_llm(settings)
    return llm.with_structured_output(schema)
