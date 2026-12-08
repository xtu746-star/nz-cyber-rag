"""Split long text into overlapping chunks for retrieval."""
import re


def clean_text(text: str) -> str:
    """Normalise whitespace but keep paragraph breaks."""
    text = text.replace("\r", "\n")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def chunk_text(text: str, size: int = 900, overlap: int = 150) -> list[str]:
    """Split text into chunks of about `size` characters.

    Paragraphs are kept together where possible. A paragraph longer than
    `size` is cut into pieces. Each new chunk starts with the last
    `overlap` characters of the previous chunk, so an idea that crosses a
    boundary is not lost.
    """
    if size <= 0:
        raise ValueError("size must be positive")
    if overlap < 0 or overlap >= size:
        raise ValueError("overlap must be between 0 and size - 1")

    text = clean_text(text)
    if not text:
        return []

    pieces: list[str] = []
    for para in text.split("\n\n"):
        para = para.strip()
        if not para:
            continue
        while len(para) > size:
            pieces.append(para[:size])
            para = para[size:]
        if para:
            pieces.append(para)

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        candidate = f"{current}\n\n{piece}" if current else piece
        if len(candidate) <= size:
            current = candidate
            continue
        if current:
            chunks.append(current)
            tail = current[-overlap:] if overlap else ""
            current = f"{tail}\n\n{piece}" if tail else piece
            if len(current) > size:
                current = piece
        else:
            current = piece
    if current:
        chunks.append(current)
    return chunks
