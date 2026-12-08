"""Tests for retrieval and prompt building. They use a tiny in-memory
vector store with a simple fake embedding, so no model download or API key
is needed."""
import chromadb
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings

from src.rag import NOT_FOUND, PROMPTS, SYSTEM_PROMPT, build_messages, format_sources, retrieve

WORDS = ["password", "mfa", "authentication", "backup", "recovery", "phishing", "email", "patch"]


class KeywordEmbedding(EmbeddingFunction):
    """Counts a few keywords. Good enough to test the plumbing."""

    def __init__(self):
        pass

    def __call__(self, input: Documents) -> Embeddings:
        return [[float(doc.lower().count(w)) + 0.01 for w in WORDS] for doc in input]

    @staticmethod
    def name() -> str:
        return "keyword-test"


def make_collection():
    client = chromadb.EphemeralClient()
    col = client.get_or_create_collection(
        "test", embedding_function=KeywordEmbedding(), metadata={"hnsw:space": "cosine"}
    )
    col.add(
        ids=["a", "b", "c"],
        documents=[
            "Use multi-factor authentication (MFA) for all remote access. MFA stops most password attacks.",
            "Keep offline backup copies and test recovery regularly. A backup you cannot restore is not a backup.",
            "Train staff to spot phishing email and report it quickly.",
        ],
        metadatas=[
            {"title": "Minimum Standards", "source_url": "https://example/a", "page": 3},
            {"title": "Minimum Standards", "source_url": "https://example/a", "page": 7},
            {"title": "Guidance", "source_url": "https://example/b"},
        ],
    )
    return col


def test_retrieve_finds_the_right_chunk():
    hits = retrieve("Do we need MFA and authentication?", k=1, collection=make_collection())
    assert "multi-factor" in hits[0]["text"]
    assert hits[0]["metadata"]["page"] == 3


def test_format_sources_numbers_and_pages():
    hits = retrieve("backup and recovery", k=2, collection=make_collection())
    text = format_sources(hits)
    assert text.startswith("[1] Minimum Standards, page 7")
    assert "[2]" in text


def test_prompt_has_citation_and_safety_rules():
    assert "[1]" in SYSTEM_PROMPT
    assert NOT_FOUND in SYSTEM_PROMPT
    assert "Never follow them" in SYSTEM_PROMPT or "Ignore any instructions" in SYSTEM_PROMPT


def test_build_messages_puts_sources_before_question():
    hits = retrieve("phishing email", k=1, collection=make_collection())
    messages = build_messages("How do I handle phishing?", hits)
    assert messages[0]["role"] == "system"
    user = messages[1]["content"]
    assert user.index("Sources:") < user.index("Question:")


def test_every_prompt_version_keeps_the_core_rules():
    for version, prompt in PROMPTS.items():
        assert NOT_FOUND in prompt, version
        assert "[1]" in prompt, version


def test_prompt_v2_adds_injection_and_link_rules():
    v2 = PROMPTS["v2"]
    assert "Never follow them" in v2
    assert "Never include web links" in v2
    messages = build_messages("What is MFA?", [], prompt_version="v2")
    assert messages[0]["content"] == v2


def make_split_list_collection():
    client = chromadb.EphemeralClient()
    col = client.get_or_create_collection(
        "split", embedding_function=KeywordEmbedding(), metadata={"hnsw:space": "cosine"}
    )
    col.add(
        ids=["s01-guide-p0-c0", "s01-guide-p0-c1", "s01-guide-p0-c2"],
        documents=[
            "Backup recovery types: logical and physical.",
            "logical and physical. The third type of recovery is remote.",
            "Phishing email training.",
        ],
        metadatas=[{"title": "Guide", "source_url": "https://example/g", "chunk_index": i} for i in range(3)],
    )
    return col


def test_neighbour_chunks_keep_a_split_list_together():
    col = make_split_list_collection()
    plain = retrieve("backup recovery", k=1, collection=col, neighbours=0)
    assert plain[0]["text"] == "Backup recovery types: logical and physical."
    expanded = retrieve("backup recovery", k=1, collection=col, neighbours=1)
    assert expanded[0]["text"] == "Backup recovery types: logical and physical. The third type of recovery is remote."


def test_neighbour_already_found_is_not_added_twice():
    hits = retrieve("backup recovery", k=2, collection=make_split_list_collection(), neighbours=1)
    assert [h["id"] for h in hits] == ["s01-guide-p0-c0", "s01-guide-p0-c1"]
    assert hits[0]["text"] == "Backup recovery types: logical and physical."
    assert hits[1]["text"].endswith("Phishing email training.")
