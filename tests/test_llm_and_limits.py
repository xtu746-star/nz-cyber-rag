"""Tests for the model client set-up, the temperature fallback and the daily limit."""
from datetime import date
from types import SimpleNamespace

import pytest
from openai import BadRequestError

from src import config, llm
from src.limits import DailyLimit

try:  # newer openai versions use httpx2, older ones use httpx
    import httpx2 as httpx
except ImportError:
    import httpx


def test_azure_base_url_accepts_common_forms():
    expected = "https://demo.openai.azure.com/openai/v1/"
    assert llm.azure_base_url("https://demo.openai.azure.com/") == expected
    assert llm.azure_base_url("https://demo.openai.azure.com") == expected
    assert llm.azure_base_url("https://demo.openai.azure.com/openai/v1/") == expected


def test_missing_settings_give_a_clear_message(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "azure")
    monkeypatch.setattr(config, "AZURE_OPENAI_DEPLOYMENT", "")
    with pytest.raises(ValueError, match="AZURE_OPENAI_DEPLOYMENT"):
        llm.model_name()
    monkeypatch.setattr(config, "AZURE_OPENAI_DEPLOYMENT", "chat")
    monkeypatch.setattr(config, "AZURE_OPENAI_ENDPOINT", "https://demo.openai.azure.com/")
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="AZURE_OPENAI_API_KEY"):
        llm.get_client()


def test_temperature_is_dropped_for_models_that_refuse_it(monkeypatch):
    calls = []
    request = httpx.Request("POST", "https://demo.openai.azure.com/openai/v1/chat/completions")

    def create(**kwargs):
        calls.append(kwargs)
        if "temperature" in kwargs:
            raise BadRequestError("Unsupported value: 'temperature' does not support 0.0",
                                  response=httpx.Response(400, request=request), body=None)
        message = SimpleNamespace(content="Answer [1].")
        usage = SimpleNamespace(prompt_tokens=100, completion_tokens=5)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(llm, "get_client", lambda: (client, "chat"))
    monkeypatch.setattr(llm, "_accepts_temperature", True)

    first = llm.chat([{"role": "user", "content": "hi"}])
    second = llm.chat([{"role": "user", "content": "hi"}])
    assert first.text == second.text == "Answer [1]."
    assert ["temperature" in c for c in calls] == [True, False, False]


def test_daily_limit():
    limit = DailyLimit(2)
    day = date(2026, 12, 9)
    assert limit.allow(day) and limit.allow(day)
    assert not limit.allow(day)
    assert limit.allow(date(2026, 12, 10))  # a new day starts again
    unlimited = DailyLimit(0)
    assert all(unlimited.allow(day) for _ in range(100))
