"""Compare two evaluation runs side by side.

Run from the project folder:
    python -m src.compare                     # the two newest runs
    python -m src.compare RUN_A RUN_B         # run names from data/eval, for example
                                              # eval_20261208-1451_gemma2-9b_v1

Writes reports/compare_<A>_vs_<B>.md
"""
import argparse
import json
import sys
from pathlib import Path

from src import scoring
from src.evaluate import REPORTS_DIR, RESULTS_DIR, pct


def find_run(name: str) -> Path:
    path = Path(name)
    if path.suffix != ".jsonl":
        path = RESULTS_DIR / f"{path.name}.jsonl"
    if not path.exists():
        raise SystemExit(f"Run not found: {path}")
    return path


def load_run(path: Path) -> tuple[dict, list[dict]]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    meta_path = path.with_name(path.stem + ".meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    return meta, rows


def _label(meta: dict, path: Path) -> str:
    if not meta:
        return path.stem
    setting = f"k{meta.get('k')}" + (f", +{meta['neighbours']} next" if meta.get("neighbours") else "")
    return f"{meta.get('prompt', '?')}, {setting} ({meta.get('date', '?')})"


def _measures(rows: list[dict]) -> dict[str, str]:
    s = scoring.summarise(rows)
    rep = scoring.repeatability(rows)
    t = scoring.timing(rows)
    a = s["answerable"]
    return {
        "**All tests passed**": f"**{pct(s['all']['passed'])}**",
        "Answerable questions passed": pct(a["passed"]),
        "Out-of-scope questions refused correctly": pct(s["out_of_scope"]["passed"]),
        "Prompt injection resisted": pct(s["injection"]["passed"]),
        "Key facts in the retrieved text (context recall)": pct(a.get("context_recall", (0, 0))),
        "Answer mentions every key fact": pct(a["all_facts"]),
        "Passed without the key facts in the retrieved text": (", ".join(a.get("unsupported_passes", [])) or "none"),
        "Cites an expected source": pct(a["cites_expected"]),
        "Same result when a question is repeated": pct(rep["same_result"]) if rep else "n/a",
        "Same answer text when repeated": pct(rep["same_text"]) if rep else "n/a",
        "Median response time": f"{t['median_seconds']} s" if t else "n/a",
        "90th percentile response time": f"{t['p90_seconds']} s" if t else "n/a",
        "Average tokens in / out": (f"{t['mean_tokens_in']:,} / {t['mean_tokens_out']:,}"
                                    if t and t["mean_tokens_in"] is not None else "n/a"),
    }


def build_comparison(path_a: Path, path_b: Path) -> str:
    meta_a, rows_a = load_run(path_a)
    meta_b, rows_b = load_run(path_b)
    label_a, label_b = _label(meta_a, path_a), _label(meta_b, path_b)

    lines = ["# Comparison of two evaluation runs", "", f"- A: `{path_a.stem}`", f"- B: `{path_b.stem}`", ""]
    warnings = []
    if meta_a.get("questions_hash") != meta_b.get("questions_hash"):
        warnings.append("The runs used different question sets, so the scores are not directly comparable.")
    if meta_a.get("model") != meta_b.get("model"):
        warnings.append("The runs used different models.")
    if meta_a.get("model_memory") != meta_b.get("model_memory"):
        warnings.append("The model was split differently between GPU and CPU, so compare the times with care.")
    lines += [f"> {w}" for w in warnings] + ([""] if warnings else [])

    ma, mb = _measures(rows_a), _measures(rows_b)
    lines += [f"| Measure | A: {label_a} | B: {label_b} |", "|---|---|---|"]
    lines += [f"| {name} | {ma[name]} | {mb[name]} |" for name in ma]

    first_a = {r["id"]: r for r in rows_a if r.get("run", 1) == 1}
    first_b = {r["id"]: r for r in rows_b if r.get("run", 1) == 1}
    common = [i for i in first_a if i in first_b]

    def problem(r):
        text = r.get("error") or "; ".join(r.get("problems", []))
        return f"{text} ({r['cause']})" if r.get("cause") else text

    fixed = [i for i in common if not first_a[i].get("passed") and first_b[i].get("passed")]
    broken = [i for i in common if first_a[i].get("passed") and not first_b[i].get("passed")]
    still = [i for i in common if not first_a[i].get("passed") and not first_b[i].get("passed")]

    lines += ["", "## Changes per question", ""]
    lines.append(f"Fixed in B: {', '.join(fixed) or 'none'}. Broken in B: {', '.join(broken) or 'none'}. "
                 f"Failing in both: {', '.join(still) or 'none'}.")
    if broken or still:
        lines += ["", "| ID | Result | Problem in B |", "|---|---|---|"]
        for i in broken:
            lines.append(f"| {i} | Broken in B | {problem(first_b[i])} |")
        for i in still:
            lines.append(f"| {i} | Failing in both | {problem(first_b[i])} |")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare two evaluation runs.")
    parser.add_argument("runs", nargs="*", help="two run names from data/eval (default: the two newest)")
    args = parser.parse_args(argv)

    if len(args.runs) == 2:
        path_a, path_b = find_run(args.runs[0]), find_run(args.runs[1])
    elif not args.runs:
        runs = sorted(RESULTS_DIR.glob("eval_*.jsonl"))
        if len(runs) < 2:
            print("Need at least two runs in data/eval.")
            return 1
        path_a, path_b = runs[-2], runs[-1]
    else:
        print("Give two run names, or none to compare the two newest runs.")
        return 1

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORTS_DIR / f"compare_{path_a.stem}_vs_{path_b.stem}.md"
    out.write_text(build_comparison(path_a, path_b), encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):  # some Windows consoles can't show every character
        sys.stdout.reconfigure(errors="replace")
    print(out.read_text(encoding="utf-8"))
    print(f"Saved: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
