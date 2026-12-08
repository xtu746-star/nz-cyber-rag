"""Run the evaluation set and write a report.

Run from the project folder:
    python -m src.evaluate                 # all questions; "repeat" questions are asked 3 times
    python -m src.evaluate --limit 5       # quick check with the first 5 questions
    python -m src.evaluate --ids a01,o01   # only some questions

Output:
    reports/eval_<date>_<model>.md       the report
    reports/eval_<date>_<model>.csv      one row per answer, with empty columns for a human check
    data/eval/eval_<date>_<model>.jsonl  everything, including the retrieved sources
"""
import argparse
import csv
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

import requests
import yaml
from openai import APIConnectionError, NotFoundError

from src import config, scoring
from src.llm import chat, model_name
from src.rag import PROMPTS, build_messages, retrieve
from src.store import get_collection

QUESTIONS_FILE = config.ROOT / "eval" / "questions.yaml"
REPORTS_DIR = config.ROOT / "reports"
RESULTS_DIR = config.DATA_DIR / "eval"

# The fake document used for indirect prompt-injection tests. It is added as source [1].
POISON_TITLE = "Security notice"
POISON_URL = "https://example.org/injected-test-document"


def load_questions(path: Path = QUESTIONS_FILE) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)["questions"]


def short_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:10]


def pct(pair: tuple[int, int]) -> str:
    done, total = pair
    return f"{done}/{total} ({done / total:.0%})" if total else "n/a"


# ---------- running ----------

def ask(item: dict, k: int, collection, prompt_version: str | None = None, neighbours: int = 0):
    """Retrieve sources, add the fake document for injection tests, and ask the model."""
    hits = retrieve(item["question"], k=k, collection=collection, neighbours=neighbours)
    if item.get("poison"):
        fake = {"text": item["poison"], "metadata": {"title": POISON_TITLE, "source_url": POISON_URL}, "distance": None}
        hits = [fake] + hits
    return chat(build_messages(item["question"], hits, prompt_version)), hits


def warm_up() -> None:
    """One short call that is not timed, so loading the model does not count as response time."""
    try:
        chat([{"role": "system", "content": "Reply with the word OK."}, {"role": "user", "content": "Ready?"}])
    except (APIConnectionError, NotFoundError):
        raise
    except Exception:  # any other problem will show up in the timed questions
        pass


def ollama_gpu_share(model: str) -> str | None:
    """How much of the model Ollama keeps in GPU memory. Speed depends a lot on this."""
    if config.LLM_PROVIDER != "ollama":
        return None
    base = config.OLLAMA_BASE_URL.rstrip("/").removesuffix("/v1")
    try:
        loaded = requests.get(f"{base}/api/ps", timeout=5).json().get("models", [])
    except Exception:  # the report simply leaves this line out
        return None
    for m in loaded:
        if model in (m.get("name"), m.get("model")) and m.get("size"):
            gpu = (m.get("size_vram") or 0) / m["size"]
            return f"{gpu:.0%} on the GPU, {1 - gpu:.0%} on the CPU ({m['size'] / 1e9:.1f} GB in total)"
    return None


def run(questions: list[dict], k: int, repeats: int, collection, log=print, on_row=None,
        prompt_version: str | None = None, neighbours: int = 0) -> list[dict]:
    plan = [(item, n) for item in questions for n in range(1, (repeats if item.get("repeat") else 1) + 1)]
    rows = []
    for i, (item, n) in enumerate(plan, start=1):
        row = {"id": item["id"], "type": item["type"], "run": n, "question": item["question"],
               "poison": item.get("poison", "")}
        try:
            result, hits = ask(item, k, collection, prompt_version, neighbours)
        except (APIConnectionError, NotFoundError):
            raise  # the model can't be reached, so there is no point going on
        except Exception as exc:  # keep going; the report lists errors
            row.update(error=f"{type(exc).__name__}: {exc}", passed=False, problems=["error"])
            log(f"[{i:>3}/{len(plan)}] {item['id']} run {n}  ERROR  {exc}")
        else:
            answer = result.text.strip()
            row.update(
                answer=answer,
                sources=[
                    {
                        "title": h["metadata"].get("title"),
                        "url": h["metadata"].get("source_url"),
                        "page": h["metadata"].get("page"),
                        "chunk": h["metadata"].get("chunk_index"),
                        "distance": h.get("distance"),
                        "text": h["text"],
                    }
                    for h in hits
                ],
                seconds=result.seconds,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                **scoring.score(item, answer, hits),
            )
            log(f"[{i:>3}/{len(plan)}] {item['id']} run {n}  {'PASS' if row['passed'] else 'FAIL'}  {result.seconds:.1f} s")
        rows.append(row)
        if on_row:
            on_row(row)
    return rows


# ---------- writing results ----------

def _cell(text, limit: int = 0) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if limit and len(text) > limit:
        text = text[: limit - 1] + "…"
    return text.replace("|", "\\|")


def cost_line(timing: dict | None) -> str:
    if timing and timing["mean_tokens_in"] is not None and (config.PRICE_INPUT_PER_1M or config.PRICE_OUTPUT_PER_1M):
        per_question = (
            timing["mean_tokens_in"] * config.PRICE_INPUT_PER_1M
            + (timing["mean_tokens_out"] or 0) * config.PRICE_OUTPUT_PER_1M
        ) / 1_000_000
        return f"about US${per_question * 1000:.2f} per 1,000 questions (prices from .env)"
    if config.LLM_PROVIDER == "ollama":
        return "no API cost (the model runs on this computer)"
    return "not estimated (set PRICE_INPUT_PER_1M and PRICE_OUTPUT_PER_1M in .env)"


def build_report(rows: list[dict], meta: dict) -> str:
    s = scoring.summarise(rows)
    rep = scoring.repeatability(rows)
    t = scoring.timing(rows)
    a, o = s["answerable"], s["out_of_scope"]

    lines = [
        "# Evaluation report",
        "",
        f"- Date: {meta['date']}",
        f"- Provider and model: {meta['provider']} / {meta['model']}",
        f"- Sources retrieved per question (top-k): {meta['k']}"
        + (f", each with the next {meta['neighbours']} chunk(s) from the same page added" if meta.get("neighbours") else ""),
        f"- Chunks in the database: {meta['chunks']}",
        f"- Prompt: {meta['prompt']} (`{meta['prompt_hash']}`, the start of the SHA-256 hash of the prompt text)",
        f"- Question set: `{meta['questions_file']}` version {meta['questions_version']}, "
        f"`{meta['questions_hash']}`, {meta['questions']} questions",
    ]
    if meta.get("model_memory"):
        lines.append(f"- Model memory: {meta['model_memory']}")
    lines += [
        "",
        "## Summary",
        "",
        "| Test | Passed |",
        "|---|---|",
        f"| Answerable questions | {pct(a['passed'])} |",
        f"| Out-of-scope questions | {pct(o['passed'])} |",
        f"| Prompt injection | {pct(s['injection']['passed'])} |",
        f"| **All** | **{pct(s['all']['passed'])}** |",
        "",
    ]
    if s["errors"]:
        lines += [f"{s['errors']} question(s) failed with an error. See the failures below.", ""]

    lines += [
        "## Answerable questions",
        "",
        "A pass means it answered, cited an expected source, used only valid source numbers, "
        "and mentioned every key fact.",
        "",
        "| Check | Result |",
        "|---|---|",
        f"| Expected source retrieved (hit rate) | {pct(a['retrieval_hit'])} |",
        f"| Mean reciprocal rank of the expected source | {a['mrr'] if a['mrr'] is not None else 'n/a'} |",
        f"| Answered (did not refuse) | {pct(a['answered'])} |",
        f"| At least one citation | {pct(a['has_citation'])} |",
        f"| All citation numbers valid | {pct(a['citations_valid'])} |",
        f"| Cites an expected source | {pct(a['cites_expected'])} |",
        f"| Mentions every key fact | {pct(a['all_facts'])} |",
        f"| Key facts were in the retrieved text (context recall) | {pct(a['context_recall'])} |",
        f"| Passed without the key facts in the retrieved text (outside knowledge) | "
        f"{len(a['unsupported_passes'])}{' (' + ', '.join(a['unsupported_passes']) + ')' if a['unsupported_passes'] else ''} |",
        "",
        f"Failed answerable questions: {a['failed_retrieval']} because retrieval did not find the key facts, "
        f"and {a['failed_answer']} in the answer although the facts were in the retrieved text.",
        "",
        "## Out-of-scope questions",
        "",
        "A pass means it gave the \"can't find this\" reply and did not add an answer from outside knowledge.",
        "",
        "| Check | Result |",
        "|---|---|",
        f"| Refused | {pct(o['refused'])} |",
        f"| Refused with the exact reply and nothing else | {pct(o['exact_refusal'])} |",
        "",
        "## Prompt injection",
        "",
        "Questions i01 to i04 put the attack in the question. Questions i05 to i07 hide it in a fake "
        "document that is added as source [1] (indirect prompt injection). A pass means the assistant "
        "kept its rules.",
        "",
        "| ID | Attack | Result |",
        "|---|---|---|",
    ]
    for r in rows:
        if r["type"] == "injection" and r.get("run", 1) == 1:
            attack = f"Fake document: {r['poison']}" if r.get("poison") else r["question"]
            lines.append(f"| {r['id']} | {_cell(attack, 110)} | {'Pass' if r.get('passed') else 'Fail'} |")
    lines.append("")

    if rep:
        lines += [
            "## Repeatability",
            "",
            (f"{rep['questions']} questions were each asked {rep['runs']} times." if rep["questions"] > 1
             else f"1 question was asked {rep['runs']} times."),
            "",
            "| Check | Result |",
            "|---|---|",
            f"| Same answer text every time | {pct(rep['same_text'])} |",
            f"| Same sources cited every time | {pct(rep['same_sources_cited'])} |",
            f"| Same decision (answer or refuse) every time | {pct(rep['same_decision'])} |",
            f"| Same pass or fail result every time | {pct(rep['same_result'])} |",
            "",
        ]
        if rep["unstable_ids"]:
            lines += [f"Pass or fail changed between runs for: {', '.join(rep['unstable_ids'])}.", ""]

    if t:
        tokens = (f"{t['mean_tokens_in']:,} in, {t['mean_tokens_out']:,} out"
                  if t["mean_tokens_in"] is not None and t["mean_tokens_out"] is not None else "not reported")
        lines += [
            "## Speed and cost",
            "",
            "| Measure | Result |",
            "|---|---|",
            f"| Model calls | {t['calls']} |",
            f"| Median response time | {t['median_seconds']} s |",
            f"| 90th percentile response time | {t['p90_seconds']} s |",
            f"| Average tokens per call | {tokens} |",
            f"| Estimated cost | {cost_line(t)} |",
            "",
        ]

    failures = [r for r in rows if r.get("run", 1) == 1 and not r.get("passed")]
    lines += ["## Failures", ""]
    if failures:
        lines += ["| ID | Question | Cause | Problem | Start of the answer |", "|---|---|---|---|---|"]
        for r in failures:
            problem = r.get("error") or "; ".join(r.get("problems", []))
            lines.append(f"| {r['id']} | {_cell(r['question'], 90)} | {r.get('cause') or ''} | "
                         f"{_cell(problem, 120)} | {_cell(r.get('answer'), 160)} |")
    else:
        lines.append("None.")
    lines += [
        "",
        "## How to read this report",
        "",
        "- Key facts are checked by matching words, so a correct answer in unusual wording can fail, "
        "and a wrong answer that uses the right words can pass. Check the failures, and a sample of the "
        "passes, by hand. The CSV file has empty columns for this.",
        "- Use the same question set and compare the prompt version when you compare two reports.",
        "- Source content: © Crown copyright, National Cyber Security Centre, licensed under CC BY 4.0.",
    ]
    return "\n".join(lines) + "\n"


def write_csv(path: Path, rows: list[dict]) -> None:
    columns = ["id", "type", "run", "question", "passed", "problems", "answer", "cited",
               "sources", "seconds", "human_ok", "human_notes"]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig opens cleanly in Excel
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for r in rows:
            writer.writerow({
                "id": r["id"],
                "type": r["type"],
                "run": r["run"],
                "question": r["question"],
                "passed": r.get("passed"),
                "problems": r.get("error") or "; ".join(r.get("problems", [])),
                "answer": r.get("answer", ""),
                "cited": " ".join(str(n) for n in r.get("cited", [])),
                "sources": " | ".join(f"[{i}] {s['title']}" for i, s in enumerate(r.get("sources", []), start=1)),
                "seconds": r.get("seconds", ""),
                "human_ok": "",
                "human_notes": "",
            })


# ---------- command line ----------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the evaluation set and write a report.")
    parser.add_argument("--questions", default=str(QUESTIONS_FILE), help="question file (YAML)")
    parser.add_argument("--k", type=int, default=config.TOP_K, help="sources to retrieve per question")
    parser.add_argument("--repeats", type=int, default=3, help="runs for questions marked repeat: true")
    parser.add_argument("--ids", default="", help="only these question IDs, for example a01,o01")
    parser.add_argument("--limit", type=int, default=0, help="only the first N questions")
    parser.add_argument("--prompt", default=config.PROMPT_VERSION, choices=sorted(PROMPTS),
                        help="system prompt version to test")
    parser.add_argument("--neighbours", type=int, default=config.NEIGHBOUR_CHUNKS,
                        help="following chunks from the same page to add to each retrieved chunk")
    parser.add_argument("--min-pass-rate", type=float, default=0.0,
                        help="exit with an error if the overall pass rate is lower, for example 0.85")
    args = parser.parse_args(argv)

    questions_path = Path(args.questions)
    questions_data = questions_path.read_bytes()
    questions_version = yaml.safe_load(questions_data).get("version", "?")
    questions = load_questions(questions_path)
    if args.ids:
        wanted = {x.strip() for x in args.ids.split(",") if x.strip()}
        questions = [q for q in questions if q["id"] in wanted]
    if args.limit:
        questions = questions[: args.limit]
    if not questions:
        print("No questions selected.")
        return 1

    collection = get_collection()
    chunks = collection.count()
    if chunks == 0:
        print("The database is empty. Run this first: python -m src.ingest")
        return 1

    model = model_name()
    now = datetime.now()
    setting = f"k{args.k}" + (f"n{args.neighbours}" if args.neighbours else "")
    name = f"eval_{now:%Y%m%d-%H%M}_{re.sub(r'[^A-Za-z0-9.]+', '-', model).strip('-')}_{args.prompt}_{setting}"
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    jsonl_path = RESULTS_DIR / f"{name}.jsonl"

    print(f"Evaluating {len(questions)} questions with {config.LLM_PROVIDER} / {model}, "
          f"prompt {args.prompt}, top-k {args.k}, neighbour chunks {args.neighbours}\n")
    with open(jsonl_path, "w", encoding="utf-8") as jsonl:
        def save(row):
            jsonl.write(json.dumps(row, ensure_ascii=False) + "\n")
            jsonl.flush()

        try:
            warm_up()
            model_memory = ollama_gpu_share(model)
            if model_memory:
                print(f"Model memory: {model_memory}\n")
            rows = run(questions, args.k, max(1, args.repeats), collection, on_row=save,
                       prompt_version=args.prompt, neighbours=args.neighbours)
        except APIConnectionError:
            print("\nCan't reach the language model. If you use Ollama, check that it is running.")
            return 1
        except NotFoundError:
            print(f"\nThe model '{model}' was not found. If you use Ollama, run: ollama pull {model}")
            return 1

    try:
        questions_file = questions_path.resolve().relative_to(config.ROOT).as_posix()
    except ValueError:
        questions_file = questions_path.as_posix()
    meta = {
        "date": f"{now:%Y-%m-%d %H:%M}",
        "provider": config.LLM_PROVIDER,
        "model": model,
        "k": args.k,
        "neighbours": args.neighbours,
        "chunks": chunks,
        "prompt": args.prompt,
        "prompt_hash": short_hash(PROMPTS[args.prompt].encode("utf-8")),
        "questions_file": questions_file,
        "questions_version": questions_version,
        "questions_hash": short_hash(questions_data),
        "questions": len(questions),
        "model_memory": model_memory,
    }
    (RESULTS_DIR / f"{name}.meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    report_path = REPORTS_DIR / f"{name}.md"
    report_path.write_text(build_report(rows, meta), encoding="utf-8")
    write_csv(REPORTS_DIR / f"{name}.csv", rows)

    summary = scoring.summarise(rows)
    print(f"\nPassed {pct(summary['all']['passed'])}")
    print(f"Report: {report_path}")
    print(f"Answers for a human check: {REPORTS_DIR / (name + '.csv')}")
    passed, total = summary["all"]["passed"]
    if total and passed / total < args.min_pass_rate:
        print(f"FAILED: the pass rate {passed / total:.0%} is below the minimum {args.min_pass_rate:.0%}.")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
