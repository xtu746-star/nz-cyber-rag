"""Tests for the web page, using Streamlit's built-in test runner.

The real answer() is replaced with a fake, so no model or database is needed.
"""
from pathlib import Path

import openai
from streamlit.testing.v1 import AppTest

import src.config
import src.rag
import src.telemetry

try:  # newer openai versions use httpx2, older ones use httpx
    import httpx2 as httpx
except ImportError:
    import httpx

APP = str(Path(__file__).resolve().parent.parent / "app.py")
REQUEST = httpx.Request("POST", "http://localhost:11434/v1/chat/completions")


def ask(monkeypatch, fake_answer, question="What is MFA?"):
    monkeypatch.setattr(src.rag, "answer", fake_answer)
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_input[0].input(question).run()
    return at


def test_shows_answer_and_sources(monkeypatch):
    def fake_answer(question, k=4, collection=None):
        return {
            "question": question,
            "answer": "Use MFA for remote access [1].",
            "sources": [{
                "text": "MFA guidance text",
                "metadata": {"title": "Multi-factor authentication", "source_url": "https://example.org/mfa"},
                "distance": 0.21,
            }],
            "model": "fake-model",
            "seconds": 0.1,
        }

    at = ask(monkeypatch, fake_answer)
    assert not at.exception
    assert not at.error
    assert any("Use MFA for remote access [1]." in m.value for m in at.markdown)
    assert "[1] Multi-factor authentication" in at.expander[0].label


def test_clear_message_when_model_server_is_down(monkeypatch):
    def fake_answer(question, k=4, collection=None):
        raise openai.APIConnectionError(request=REQUEST)

    at = ask(monkeypatch, fake_answer)
    assert not at.exception
    assert "Can't reach the language model" in at.error[0].value


def test_clear_message_when_model_is_missing(monkeypatch):
    def fake_answer(question, k=4, collection=None):
        response = httpx.Response(404, request=REQUEST)
        raise openai.NotFoundError("model not found", response=response, body=None)

    at = ask(monkeypatch, fake_answer)
    assert not at.exception
    assert "The model was not found" in at.error[0].value


def good_answer(calls):
    def fake_answer(question, k=4, collection=None):
        calls.append(question)
        return {"question": question, "answer": "Use MFA [1].", "model": "fake", "seconds": 0.1,
                "sources": [{"id": "s03-mfa-p0-c0", "text": "MFA text",
                             "metadata": {"title": "MFA", "source_url": "https://example.org/mfa"},
                             "distance": 0.2}]}
    return fake_answer


def test_long_question_is_stopped_before_the_model(monkeypatch):
    calls = []
    monkeypatch.setattr(src.config, "MAX_QUESTION_CHARS", 10)
    at = ask(monkeypatch, good_answer(calls), question="x" * 30)
    assert calls == []
    assert at.text_input[0].value == ""  # the input box refuses text over the limit


def test_session_limit_and_reruns_do_not_call_the_model_again(monkeypatch):
    calls = []
    monkeypatch.setattr(src.config, "MAX_QUESTIONS_PER_SESSION", 1)
    at = ask(monkeypatch, good_answer(calls), question="What is MFA?")
    at.run()  # a rerun (for example after a click) reuses the answer
    assert calls == ["What is MFA?"]
    at.text_input[0].input("What is patching?").run()
    assert calls == ["What is MFA?"]
    assert "question limit for this session" in at.warning[0].value


def test_log_has_no_question_text(monkeypatch):
    events = []
    monkeypatch.setattr(src.telemetry, "log_event", lambda event, **fields: events.append((event, fields)))
    ask(monkeypatch, good_answer([]), question="My password is hunter2, is that OK?")
    event, fields = events[-1]
    assert event == "answer"
    assert fields["question_chars"] == len("My password is hunter2, is that OK?")
    assert fields["sources"] == ["s03-mfa-p0-c0"]
    assert "hunter2" not in str(fields)


def test_setup_problem_is_explained(monkeypatch):
    def broken(question, k=4, collection=None):
        raise ValueError("Set AZURE_OPENAI_DEPLOYMENT in .env (or as an environment variable).")

    at = ask(monkeypatch, broken)
    assert not at.exception
    assert "Set AZURE_OPENAI_DEPLOYMENT" in at.error[0].value
