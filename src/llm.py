"""One small wrapper so the app can use Ollama, OpenAI or Azure OpenAI.

All three speak the same "chat completions" API, so only the client
set-up changes. Switch provider with LLM_PROVIDER in .env.
"""
import os
import time
from dataclasses import dataclass

from openai import BadRequestError, OpenAI

from src import config


@dataclass
class LLMResult:
    text: str
    model: str
    seconds: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


def model_name() -> str:
    """The model (or Azure deployment) used by the current provider."""
    names = {
        "ollama": ("OLLAMA_MODEL", config.OLLAMA_MODEL),
        "openai": ("OPENAI_MODEL", config.OPENAI_MODEL),
        "azure": ("AZURE_OPENAI_DEPLOYMENT", config.AZURE_OPENAI_DEPLOYMENT),
    }
    if config.LLM_PROVIDER not in names:
        raise ValueError(f"Unknown LLM_PROVIDER: {config.LLM_PROVIDER}")
    setting, name = names[config.LLM_PROVIDER]
    if not name:
        raise ValueError(f"Set {setting} in .env (or as an environment variable).")
    return name


def azure_base_url(endpoint: str) -> str:
    """Azure OpenAI v1 API address: https://<resource>.openai.azure.com/openai/v1/"""
    endpoint = endpoint.strip().rstrip("/")
    if not endpoint:
        raise ValueError("Set AZURE_OPENAI_ENDPOINT in .env (or as an environment variable).")
    if not endpoint.endswith("/openai/v1"):
        endpoint += "/openai/v1"
    return endpoint + "/"


def get_client() -> tuple[OpenAI, str]:
    provider, model = config.LLM_PROVIDER, model_name()
    if provider == "ollama":
        return OpenAI(base_url=config.OLLAMA_BASE_URL, api_key="ollama"), model
    if provider == "openai":
        return OpenAI(), model  # reads OPENAI_API_KEY from the environment
    key = os.getenv("AZURE_OPENAI_API_KEY", "")
    if not key:
        raise ValueError("Set AZURE_OPENAI_API_KEY in .env (or as an environment variable).")
    # The Azure OpenAI v1 API works with the normal OpenAI client.
    return OpenAI(base_url=azure_base_url(config.AZURE_OPENAI_ENDPOINT), api_key=key), model


# Some newer models (for example reasoning models) only accept their default
# temperature. After the first refusal, calls leave the setting out.
_accepts_temperature = True


def chat(messages: list[dict], temperature: float = 0.0) -> LLMResult:
    global _accepts_temperature
    client, model = get_client()
    options = {"temperature": temperature} if _accepts_temperature else {}
    start = time.perf_counter()
    try:
        resp = client.chat.completions.create(model=model, messages=messages, **options)
    except BadRequestError as exc:
        if not options or "temperature" not in str(exc).lower():
            raise
        _accepts_temperature = False
        start = time.perf_counter()
        resp = client.chat.completions.create(model=model, messages=messages)
    seconds = time.perf_counter() - start
    usage = getattr(resp, "usage", None)
    return LLMResult(
        text=resp.choices[0].message.content or "",
        model=model,
        seconds=round(seconds, 2),
        prompt_tokens=getattr(usage, "prompt_tokens", None),
        completion_tokens=getattr(usage, "completion_tokens", None),
    )
