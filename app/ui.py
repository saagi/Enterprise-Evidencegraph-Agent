"""Streamlit interface for the EvidenceGraph answer API."""

import os

import httpx
import streamlit as st
from pydantic import ValidationError

from app.answering import Citation, GroundedAnswer


def request_answer(question: str) -> GroundedAnswer:
    """Request and validate an answer from the configured API."""
    base_url = os.getenv(
        "EVIDENCEGRAPH_API_URL", "http://127.0.0.1:8000"
    ).rstrip("/")
    with httpx.Client(
        timeout=httpx.Timeout(90.0, connect=5.0),
        follow_redirects=False,
    ) as client:
        response = client.post(
            f"{base_url}/ask",
            json={"question": question, "limit": 5},
        )
        response.raise_for_status()
        return GroundedAnswer.model_validate(response.json())


def render_answer(answer: GroundedAnswer) -> None:
    """Display an answer and grouped source passages as plain text."""
    st.subheader("Answer")
    if answer.insufficient_evidence:
        st.warning("Evidence incomplete")
    st.text(answer.answer)

    grouped: dict[str, list[Citation]] = {}
    for citation in answer.citations:
        grouped.setdefault(citation.artifact_id, []).append(citation)

    st.subheader(f"Sources · {len(grouped)}")
    if not grouped:
        st.caption("No supporting source references were returned.")
        return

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

            with st.expander("View evidence"):
                for index, (text, labels) in enumerate(passages.items()):
                    if index:
                        st.divider()
                    st.caption("References: " + ", ".join(dict.fromkeys(labels)))
                    st.text(text)


def main() -> None:
    """Render the question form and latest answer."""
    st.set_page_config(
        page_title="EvidenceGraph",
        layout="centered",
        initial_sidebar_state="collapsed",
    )
    st.title("EvidenceGraph")
    st.caption("Investigate questions using your Jira and GitHub evidence.")

    with st.form("question_form"):
        question = st.text_area(
            "Your question",
            placeholder="Which PR fixes PAY-1842?",
            max_chars=5000,
            height=120,
        )
        submitted = st.form_submit_button("Ask", type="primary")

    if submitted:
        st.session_state.pop("last_answer", None)
        question = question.strip()
        if not question:
            st.warning("Enter a question to get started.")
        else:
            try:
                with st.spinner("Finding evidence and preparing your answer…"):
                    answer = request_answer(question)
                st.session_state["last_answer"] = answer
            except httpx.HTTPStatusError as exc:
                messages = {
                    422: "The question could not be processed. Try a shorter question.",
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

    answer = st.session_state.get("last_answer")
    if answer is not None:
        render_answer(answer)


if __name__ == "__main__":
    main()
