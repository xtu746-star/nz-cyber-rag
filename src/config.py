"""Settings for the NZ Cyber Security Guidance Assistant.

All settings come from environment variables (or a local .env file).
Secrets such as API keys live only in .env, which git ignores.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
CHROMA_DIR = DATA_DIR / "chroma"
SOURCES_FILE = ROOT / "sources.yaml"

COLLECTION_NAME = "ncsc_guidance"

# Chunking
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "900"))        # characters
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))  # characters

# Retrieval
# 8 replaced 4 on 8 December 2026: the evaluation went from 44/50 to 46/50 (see README)
TOP_K = int(os.getenv("TOP_K", "8"))
# Following chunks from the same page to add to each retrieved chunk (0 = none)
NEIGHBOUR_CHUNKS = int(os.getenv("NEIGHBOUR_CHUNKS", "0"))

# System prompt version (see PROMPTS in src/rag.py). v2 replaced v1 on 8 December 2026
# after it scored higher on the evaluation (see README).
PROMPT_VERSION = os.getenv("PROMPT_VERSION", "v2")

# LLM provider: "ollama" (free, local), "openai" or "azure"
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").lower()

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma2:9b")

# Cloud models change often, so there is no default model name. Set it in .env.
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "")

# Azure OpenAI uses the v1 API, so no api-version is needed. The endpoint looks like
# https://<resource>.openai.azure.com/ and the deployment is the name you gave the model.
AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT", "")
AZURE_OPENAI_DEPLOYMENT = os.getenv("AZURE_OPENAI_DEPLOYMENT", "")

# Limits for a public demo (0 = no limit). They protect against abuse and cost.
MAX_QUESTION_CHARS = int(os.getenv("MAX_QUESTION_CHARS", "500"))
MAX_QUESTIONS_PER_SESSION = int(os.getenv("MAX_QUESTIONS_PER_SESSION", "0"))
MAX_QUESTIONS_PER_DAY = int(os.getenv("MAX_QUESTIONS_PER_DAY", "0"))

# Prices in US dollars per 1 million tokens, used only to estimate cost in
# evaluation reports. Copy them from the provider's pricing page (they change).
PRICE_INPUT_PER_1M = float(os.getenv("PRICE_INPUT_PER_1M", "0"))
PRICE_OUTPUT_PER_1M = float(os.getenv("PRICE_OUTPUT_PER_1M", "0"))
