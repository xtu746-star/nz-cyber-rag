import pytest

from src.chunking import chunk_text, clean_text


def test_empty_text_gives_no_chunks():
    assert chunk_text("   \n\n  ") == []


def test_short_text_is_one_chunk():
    assert chunk_text("Use multi-factor authentication.", size=100, overlap=10) == [
        "Use multi-factor authentication."
    ]


def test_chunks_respect_size_limit():
    text = "\n\n".join(f"Paragraph {i} " + "word " * 40 for i in range(20))
    chunks = chunk_text(text, size=300, overlap=50)
    assert len(chunks) > 1
    assert all(len(c) <= 300 for c in chunks)


def test_long_paragraph_is_split():
    chunks = chunk_text("x" * 1000, size=300, overlap=50)
    assert all(len(c) <= 300 for c in chunks)
    assert "".join(c.replace("\n", "") for c in chunks).count("x") >= 1000


def test_overlap_carries_text_forward():
    paras = [f"Para{i} " + "a" * 120 for i in range(6)]
    chunks = chunk_text("\n\n".join(paras), size=300, overlap=40)
    for prev, nxt in zip(chunks, chunks[1:], strict=False):
        assert prev[-40:] in nxt


def test_bad_settings_raise():
    with pytest.raises(ValueError):
        chunk_text("hello", size=0)
    with pytest.raises(ValueError):
        chunk_text("hello", size=100, overlap=100)


def test_clean_text_keeps_paragraphs():
    assert clean_text("a  b\r\n\r\n\r\nc") == "a b\n\nc"
