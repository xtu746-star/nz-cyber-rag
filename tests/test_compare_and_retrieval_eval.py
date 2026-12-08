"""Tests for comparing runs and for the retrieval-only evaluation."""
import json

from src import compare, retrieval_eval
from tests.test_rag import make_split_list_collection


def write_run(folder, name, prompt, passed_a1, passed_o1):
    rows = [
        {"id": "a1", "type": "answerable", "run": 1, "passed": passed_a1, "answer": "x [1]", "cited": [1],
         "refused": False, "sources": [{"url": "u"}], "seconds": 2.0, "prompt_tokens": 800,
         "completion_tokens": 30, "retrieval_hit": True, "retrieval_rank": 1, "answered": True,
         "has_citation": True, "citations_valid": True, "cites_expected": True, "facts_found": 1,
         "facts_total": 1, "context_has_facts": passed_a1,
         "problems": [] if passed_a1 else ["missing: remote"], "cause": None if passed_a1 else "retrieval"},
        {"id": "o1", "type": "out_of_scope", "run": 1, "passed": passed_o1, "answer": "...", "cited": [],
         "refused": passed_o1, "exact_refusal": passed_o1, "sources": [], "seconds": 3.0,
         "prompt_tokens": 700, "completion_tokens": 10, "problems": [] if passed_o1 else ["answered instead of refusing"]},
    ]
    (folder / f"{name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    meta = {"prompt": prompt, "k": 4, "neighbours": 0, "date": "2026-12-08", "model": "m",
            "questions_hash": "abc", "model_memory": None}
    (folder / f"{name}.meta.json").write_text(json.dumps(meta), encoding="utf-8")


def test_compare_lists_fixed_and_broken_questions(tmp_path, monkeypatch):
    monkeypatch.setattr(compare, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(compare, "REPORTS_DIR", tmp_path / "reports")
    write_run(tmp_path, "eval_1_m_v1_k4", "v1", passed_a1=True, passed_o1=False)
    write_run(tmp_path, "eval_2_m_v2_k4", "v2", passed_a1=False, passed_o1=True)

    assert compare.main([]) == 0  # the two newest runs
    report = (tmp_path / "reports" / "compare_eval_1_m_v1_k4_vs_eval_2_m_v2_k4.md").read_text(encoding="utf-8")
    assert "| **All tests passed** | **1/2 (50%)** | **1/2 (50%)** |" in report
    assert "Fixed in B: o1. Broken in B: a1." in report
    assert "| a1 | Broken in B | missing: remote (retrieval) |" in report
    assert "different question sets" not in report


def test_retrieval_eval_reports_context_recall(tmp_path, monkeypatch):
    questions = [{"id": "a1", "type": "answerable", "question": "backup recovery",
                  "sources": ["example/g"], "facts": [["remote"]]}]
    qfile = tmp_path / "q.yaml"
    qfile.write_text(json.dumps({"version": 1, "questions": questions}), encoding="utf-8")  # JSON is valid YAML
    monkeypatch.setattr(retrieval_eval, "get_collection", make_split_list_collection)
    monkeypatch.setattr(retrieval_eval, "REPORTS_DIR", tmp_path / "reports")

    assert retrieval_eval.main(["--questions", str(qfile), "--settings", "1:0", "1:1"]) == 0
    report = next((tmp_path / "reports").glob("retrieval_*.md")).read_text(encoding="utf-8")
    assert "| 1 | 0 | 0/1 (0%) | 1/1 (100%) | 1.0 |" in report  # "remote" is only in the next chunk
    assert "| 1 | 1 | 1/1 (100%) | 1/1 (100%) | 1.0 |" in report
