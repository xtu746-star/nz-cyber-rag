"""Simple web page for the assistant.

Run:  streamlit run app.py
"""
import streamlit as st
from openai import APIConnectionError, BadRequestError, NotFoundError, OpenAIError

from src import config
from src.limits import DailyLimit
from src.rag import answer
from src.scoring import is_exact_refusal, is_refusal
from src.telemetry import log_event

st.set_page_config(page_title="NZ Cyber Security Guidance Assistant", page_icon="🔐")
st.title("NZ Cyber Security Guidance Assistant")
st.caption(
    "Answers questions using public guidance from New Zealand's National Cyber Security Centre (NCSC). "
    "A personal portfolio project, not an official NCSC service."
)


@st.cache_resource
def daily_limit() -> DailyLimit:
    """One counter shared by every user of this app instance."""
    return DailyLimit(config.MAX_QUESTIONS_PER_DAY)


with st.sidebar:
    st.subheader("Settings")
    st.write(f"Provider: `{config.LLM_PROVIDER}`")
    st.write(f"Prompt version: `{config.PROMPT_VERSION}`")
    k = st.slider("Sources to retrieve", 2, 10, config.TOP_K)
    st.markdown("---")
    st.caption(
        "Source content: © Crown copyright, National Cyber Security Centre, "
        "licensed under CC BY 4.0."
    )

question = st.text_input(
    "Ask a question",
    max_chars=config.MAX_QUESTION_CHARS or None,
    placeholder="e.g. What does the NCSC say about multi-factor authentication?",
)
st.caption("Please don't type personal information. Questions are not stored.")

question = question.strip()
if question:
    key = (question, k)
    out = st.session_state.get("answers", {}).get(key)  # reruns reuse the last answer

    if out is None:
        if config.MAX_QUESTION_CHARS and len(question) > config.MAX_QUESTION_CHARS:
            log_event("limit", kind="length")
            st.warning(f"Please keep questions under {config.MAX_QUESTION_CHARS} characters.")
            st.stop()
        asked = st.session_state.get("asked", 0)
        if config.MAX_QUESTIONS_PER_SESSION and asked >= config.MAX_QUESTIONS_PER_SESSION:
            log_event("limit", kind="session")
            st.warning("You have reached the question limit for this session. Please try again later.")
            st.stop()
        if not daily_limit().allow():
            log_event("limit", kind="daily")
            st.warning("This demo has reached its daily question limit. Please try again tomorrow.")
            st.stop()

        try:
            with st.spinner("Finding sources and writing the answer..."):
                out = answer(question, k=k)
        except APIConnectionError:
            log_event("error", error="APIConnectionError")
            st.error(
                f"Can't reach the language model (provider: `{config.LLM_PROVIDER}`). "
                "If you use Ollama, check that the Ollama app is running, then ask again."
            )
            st.stop()
        except NotFoundError:
            log_event("error", error="NotFoundError")
            st.error(
                "The model was not found. Check the model name in `.env`. "
                f"If you use Ollama, run `ollama pull {config.OLLAMA_MODEL}` first."
            )
            st.stop()
        except ValueError as exc:  # a setting is missing, for example the model name
            log_event("error", error="ValueError")
            st.error(f"The app is not set up correctly. {exc}")
            st.stop()
        except BadRequestError as exc:
            # Azure OpenAI's content filter rejects some requests, for example prompt attacks.
            blocked = exc.code == "content_filter"
            log_event("blocked" if blocked else "error", error=type(exc).__name__)
            if blocked:
                st.warning("The model provider's safety filter blocked this question. Please ask it in different words.")
            else:
                st.error("The language model is not available right now. Please try again later.")
            st.stop()
        except OpenAIError as exc:  # for example a wrong API key or a rate limit
            log_event("error", error=type(exc).__name__)
            st.error("The language model is not available right now. Please try again later.")
            st.stop()

        st.session_state["asked"] = asked + 1
        st.session_state["answers"] = {key: out}
        log_event(
            "answer",
            question_chars=len(question),
            refused=is_refusal(out["answer"]),
            sources=[hit.get("id") for hit in out["sources"]],
            k=k,
            model=out["model"],
            prompt_version=config.PROMPT_VERSION,
            seconds=out["seconds"],
            prompt_tokens=out.get("prompt_tokens"),
            completion_tokens=out.get("completion_tokens"),
        )

    st.markdown(out["answer"])
    st.caption(f"{out['model']} · {out['seconds']} s")

    if is_exact_refusal(out["answer"]):
        # The closest passages did not answer the question, so listing them would only confuse.
        st.caption("No sources are shown, because none of the passages found answers this question.")
    else:
        st.subheader("Sources")
        for n, hit in enumerate(out["sources"], start=1):
            meta = hit["metadata"]
            page = f", page {meta['page']}" if meta.get("page") else ""
            with st.expander(f"[{n}] {meta['title']}{page}  (distance {hit['distance']})"):
                st.write(hit["text"])
                st.markdown(f"[Open source]({meta['source_url']})")
