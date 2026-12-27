"""Streamlit interface for the EvidenceGraph answer API."""

import os

import httpx
import streamlit as st
from pydantic import ValidationError

from app.answering import Citation, GroundedAnswer
from app.config import get_settings
from app.conversation import ConversationContext, ConversationTurn, build_context


def request_answer(
    question: str,
    context: ConversationContext | None = None,
) -> GroundedAnswer:
    """Request and validate an answer from the configured API."""
    payload: dict[str, object] = {"question": question}
    if context is not None:
        payload["context"] = context.model_dump(mode="json")
    base_url = os.getenv(
        "EVIDENCEGRAPH_API_URL", "http://127.0.0.1:8000"
    ).rstrip("/")
    with httpx.Client(
        timeout=httpx.Timeout(90.0, connect=5.0),
        follow_redirects=False,
    ) as client:
        response = client.post(
            f"{base_url}/ask",
            json=payload,
        )
        response.raise_for_status()
        return GroundedAnswer.model_validate(response.json())


def render_answer(answer: GroundedAnswer) -> None:
    """Display a conversational answer with optional supporting evidence."""
    if answer.insufficient_evidence and answer.citations:
        st.warning("Evidence incomplete")
    st.text(answer.answer)

    if not answer.citations:
        return

    grouped: dict[str, list[Citation]] = {}
    for citation in answer.citations:
        grouped.setdefault(citation.artifact_id, []).append(citation)

    with st.expander(
        f"View supporting evidence ({len(grouped)})",
        expanded=False,
    ):
        for citations in grouped.values():
            first = citations[0]
            source_name = {"jira": "Jira", "github": "GitHub"}.get(
                first.source.value, first.source.value
            )
            with st.container(border=True):
                st.caption(source_name)
                st.text(first.title or "Untitled source")

                passages: dict[str, list[str]] = {}
                for citation in citations:
                    passages.setdefault(citation.text, []).append(citation.label)

                for index, (text, labels) in enumerate(passages.items()):
                    if index:
                        st.divider()
                    st.caption("References: " + ", ".join(dict.fromkeys(labels)))
                    st.text(text)


def main() -> None:
    """Render the current conversation and accept a follow-up question."""
    st.set_page_config(
        page_title="EvidenceGraph",
        layout="centered",
        initial_sidebar_state="collapsed",
    )
    st.title("EvidenceGraph")
    st.caption("Investigate questions using your Jira and GitHub evidence.")

    if st.button("New chat"):
        st.session_state.pop("conversation", None)
        st.rerun()

    history: list[tuple[str, GroundedAnswer]] = st.session_state.setdefault(
        "conversation", []
    )
    for previous_question, previous_answer in history:
        with st.chat_message("user"):
            st.text(previous_question)
        with st.chat_message("assistant"):
            render_answer(previous_answer)

    question = st.chat_input(
        "Ask about your Jira or GitHub evidence",
        max_chars=5000,
        key="chat_question",
    )
    if not isinstance(question, str):
        return
    question = question.strip()
    if not question:
        st.warning("Enter a question to get started.")
        return

    with st.chat_message("user"):
        st.text(question)

    try:
        max_tokens = get_settings().conversation_context_max_tokens
    except (OSError, ValueError):
        st.error("Unable to load conversation settings.")
        return

    turns = [
        ConversationTurn(
            question=previous_question,
            answer=previous_answer.answer,
            source_identifiers=list(dict.fromkeys(
                citation.artifact_id for citation in previous_answer.citations
            )),
        )
        for previous_question, previous_answer in history
        if previous_answer.citations or previous_answer.insufficient_evidence
    ]
    try:
        context = build_context(question, turns, max_tokens=max_tokens)
    except ValueError:
        st.warning(
            "The question and investigation context exceed the budget. "
            "Shorten your question or start a new chat."
        )
        return

    with st.chat_message("assistant"):
        try:
            with st.spinner("Thinking…"):
                answer = request_answer(question, context)
            history.append((question, answer))
            render_answer(answer)
        except httpx.HTTPStatusError as exc:
            messages = {
                422: (
                    "The question or context could not be processed. "
                    "Try a shorter question or New chat."
                ),
                502: "An answer could not be generated. Please try again.",
                503: "The answer service is temporarily unavailable.",
            }
            st.error(messages.get(
                exc.response.status_code,
                "The request could not be completed. Please try again.",
            ))
        except httpx.TimeoutException:
            st.error("The answer took too long. Please try again.")
        except httpx.HTTPError:
            st.error("Unable to reach the answer service.")
        except (OSError, ValueError, ValidationError):
            st.error("The answer service returned an invalid response or configuration.")


if __name__ == "__main__":
    main()
