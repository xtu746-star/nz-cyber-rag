"""Local vector database (Chroma) for the guidance chunks.

Chroma's default embedding model (all-MiniLM-L6-v2) runs on your own
computer and is downloaded once on first use. No API key is needed.
"""
import chromadb
from chromadb.config import Settings

from src import config


def get_collection(reset: bool = False, embedding_function=None):
    config.CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    # Chroma sends anonymous usage data by default. This project turns it off.
    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR), settings=Settings(anonymized_telemetry=False))
    if reset:
        try:
            client.delete_collection(config.COLLECTION_NAME)
        except Exception:
            pass
    kwargs = {"name": config.COLLECTION_NAME, "metadata": {"hnsw:space": "cosine"}}
    if embedding_function is not None:
        kwargs["embedding_function"] = embedding_function
    return client.get_or_create_collection(**kwargs)
