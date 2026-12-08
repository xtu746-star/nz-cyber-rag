"""Download public NCSC guidance and store it in a local vector database.

Run from the project folder:
    python -m src.ingest
"""
import io
import json
import re
import sys

import requests
import yaml
from bs4 import BeautifulSoup
from pypdf import PdfReader

from src import config
from src.chunking import chunk_text, clean_text
from src.store import get_collection

HEADERS = {"User-Agent": "nz-cyber-rag portfolio project (personal, non-commercial)"}


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def fetch(url: str) -> requests.Response:
    resp = requests.get(url, headers=HEADERS, timeout=60)
    resp.raise_for_status()
    return resp


def read_pdf(content: bytes) -> list[tuple[int, str]]:
    """Return (page_number, text) for every page with text."""
    reader = PdfReader(io.BytesIO(content))
    pages = []
    for number, page in enumerate(reader.pages, start=1):
        text = clean_text(page.extract_text() or "")
        if text:
            pages.append((number, text))
    return pages


def read_html(content: bytes) -> str:
    """Return the readable article text of a web page.

    NCSC guidance pages keep the article body in <article class="main">,
    and a short summary in <div class="content-intro__info">. Menus,
    breadcrumbs and filter buttons are left out.
    """
    soup = BeautifulSoup(content, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "button"]):
        tag.decompose()

    parts = []
    intro = soup.select_one("div.content-intro__info")
    if intro:
        parts.append(intro.get_text("\n"))
    body = soup.select_one("article.main") or soup.find("main") or soup.find("article") or soup.body or soup
    parts.append(body.get_text("\n"))
    return clean_text("\n\n".join(parts))


def load_sources() -> list[dict]:
    with open(config.SOURCES_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f)["sources"]


def build_records(source: dict) -> list[dict]:
    """Fetch one source and turn it into chunk records with metadata."""
    url, title = source["url"], source["title"]
    resp = fetch(url)
    is_pdf = url.lower().endswith(".pdf") or "pdf" in resp.headers.get("Content-Type", "")

    if is_pdf:
        sections = read_pdf(resp.content)
    else:
        sections = [(None, read_html(resp.content))]

    records = []
    for page, text in sections:
        for i, chunk in enumerate(chunk_text(text, config.CHUNK_SIZE, config.CHUNK_OVERLAP)):
            meta = {"source_url": url, "title": title, "chunk_index": i}
            if page is not None:
                meta["page"] = page
            chunk_id = f"{slugify(title)}-p{page or 0}-c{i}"
            records.append({"id": chunk_id, "text": chunk, "metadata": meta})
    return records


def main() -> int:
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    collection = get_collection(reset=True)

    total = 0
    for n, source in enumerate(load_sources(), start=1):
        try:
            records = build_records(source)
        except Exception as exc:  # keep going if one source fails
            print(f"[skip] {source['title']}: {exc}")
            continue

        for record in records:  # make IDs unique even if two titles look alike
            record["id"] = f"s{n:02d}-{record['id']}"

        raw_file = config.RAW_DIR / f"{n:02d}-{slugify(source['title'])}.json"
        raw_file.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

        if records:
            collection.add(
                ids=[r["id"] for r in records],
                documents=[r["text"] for r in records],
                metadatas=[r["metadata"] for r in records],
            )
        total += len(records)
        print(f"[ok]   {source['title']}: {len(records)} chunks")

    print(f"\nDone. {total} chunks stored in {config.CHROMA_DIR}")
    return 0 if total else 1


if __name__ == "__main__":
    sys.exit(main())
