"""LLM factory for unified Agent."""
from __future__ import annotations

from langchain_openai import ChatOpenAI

from config.settings import get_settings


def get_llm():
    """Get LLM based on config.settings."""
    settings = get_settings()
    provider = settings.llm_provider.lower()
    model = settings.llm_model or "gpt-4o"

    if provider == "openai":
        return ChatOpenAI(
            model=model,
            temperature=settings.llm_temperature,
            api_key=settings.openai_api_key or None,
        )
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(
            model=model,
            temperature=settings.llm_temperature,
            api_key=settings.anthropic_api_key or None,
        )
    if provider == "deepseek":
        return ChatOpenAI(
            model=model or "deepseek-chat",
            temperature=settings.llm_temperature,
            base_url="https://api.deepseek.com",
            api_key=settings.deepseek_api_key,
        )
    return ChatOpenAI(model=model, temperature=settings.llm_temperature)
