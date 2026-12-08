"""Evaluate retrieval on its own, without the language model.

For each setting it checks the answerable questions in the evaluation set:
- context recall: does the retrieved text contain every key fact?
- hit rate: is a page from the expected sources retrieved?
- mean reciprocal rank (MRR): how high is the first expected page?
It also shows how much text goes to the model, because more text costs more tokens.
It runs in seconds, so you can compare many settings before a full evaluation.

Run from the project folder:
    python -m src.retrieval_eval
    python -m src.retrieval_eval --settings 4:0 6:0 6:1
A setting is top-k:neighbour-chunks, so 6:1 means 6 chunks, each with the next chunk added.
"""
import argparse
from datetime import datetime
from pathlib import Path

from src import config, scoring
from src.evaluate import QUESTIONS_FILE, REPORTS_DIR, load_questions, pct
from src.rag import retrieve
from src.store import get_collection

DEFAULT_SETTINGS = ["4:0", "6:0", "8:0", "4:1", "6:1"]


def parse_setting(text: str) -> tuple[int, int]:
    k, _, neighbours = text.partition(":")
    return int(k), int(neighbours or 0)


def evaluate_setting(questions: list[dict], collection, k: int, neighbours: int) -> dict:
    rows = []
    for q in questions:
        hits = retrieve(q["question"], k=k, collection=collection, neighbours=neighbours)
        text = " ".join(h["text"] for h in hits)
        rows.append({
            "id": q["id"],
            "rank": scoring.retrieval_rank(hits, q["sources"]),
            "recall": all(scoring.facts_found(text, q["facts"])),
            "chars": len(text),
        })
    n = len(rows)
    return {
        "k": k,
        "neighbours": neighbours,
        "recall": (sum(r["recall"] for r in rows), n),
        "hit": (sum(r["rank"] is not None for r in rows), n),
        "mrr": round(sum(1 / r["rank"] for r in rows if r["rank"]) / n, 3) if n else None,
        "chars": round(sum(r["chars"] for r in rows) / n) if n else 0,
        "missed": [r["id"] for r in rows if not r["recall"]],
    }


def build_report(results: list[dict], questions_file: str, chunks: int) -> str:
    lines = [
        "# Retrieval evaluation",
        "",
        f"- Date: {datetime.now():%Y-%m-%d %H:%M}",
        f"- Question set: `{questions_file}`, answerable questions only",
        f"- Chunks in the database: {chunks}",
        "",
        "| Top-k | Next chunks added | Context recall | Hit rate | MRR | Text sent to the model (about) | Key facts missing for |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        missing = ", ".join(r["missed"]) or "none"
        lines.append(
            f"| {r['k']} | {r['neighbours']} | {pct(r['recall'])} | {pct(r['hit'])} | {r['mrr']} | "
            f"{r['chars']:,} characters (~{r['chars'] // 4:,} tokens) | {missing} |"
        )
    lines += [
        "",
        "Context recall is the share of questions where the retrieved text contains every key fact. "
        "A question cannot pass the full evaluation if its key facts were never retrieved.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate retrieval without the language model.")
    parser.add_argument("--questions", default=str(QUESTIONS_FILE), help="question file (YAML)")
    parser.add_argument("--settings", nargs="+", default=DEFAULT_SETTINGS,
                        help="settings as top-k:neighbour-chunks, for example 4:0 6:1")
    args = parser.parse_args(argv)

    questions = [q for q in load_questions(args.questions) if q["type"] == "answerable"]
    collection = get_collection()
    chunks = collection.count()
    if chunks == 0:
        print("The database is empty. Run this first: python -m src.ingest")
        return 1

    results = []
    for setting in args.settings:
        k, neighbours = parse_setting(setting)
        results.append(evaluate_setting(questions, collection, k, neighbours))
        r = results[-1]
        print(f"top-k {k}, next chunks {neighbours}: context recall {pct(r['recall'])}, "
              f"hit rate {pct(r['hit'])}, MRR {r['mrr']}, about {r['chars'] // 4:,} tokens")

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"retrieval_{datetime.now():%Y%m%d-%H%M}.md"
    try:
        questions_file = Path(args.questions).resolve().relative_to(config.ROOT).as_posix()
    except ValueError:
        questions_file = args.questions
    path.write_text(build_report(results, questions_file, chunks), encoding="utf-8")
    print(f"\nReport: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
