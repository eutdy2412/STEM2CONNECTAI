"""Mongolian student-facing STEM tutor MVP."""

import streamlit as st

from tutor_app.tutor_contract import TutorRequest, response_from_payload, validate_question
from tutor_app.tutor_service import TutorServiceNotConnected, get_tutor_response
from tutor_app.tutor_ui import render_tutor_response
from tutor_app.ui_text import (
    ENGLISH,
    MONGOLIAN,
    SUBJECTS,
    subject_label,
    text,
)


def initialize_state() -> None:
    st.session_state.setdefault("messages", [])
    st.session_state.setdefault("confirm_clear", False)
    st.session_state.setdefault("question_input", "")
    st.session_state.setdefault("ui_language", MONGOLIAN)
    st.session_state.setdefault("selected_grade_value", "10")
    st.session_state.setdefault("selected_subject_value", SUBJECTS[0])


def active_language() -> str:
    return st.session_state.get("ui_language", MONGOLIAN)


def grade_label(language: str, grade: str) -> str:
    return f"{grade}-р анги" if language == MONGOLIAN else f"Grade {grade}"


def remember_selection(state_key: str, widget_key: str) -> None:
    st.session_state[state_key] = st.session_state[widget_key]


def submit_question(
    question: str, grade: str, subject: str, *, append_question: bool = True
) -> None:
    try:
        cleaned_question = validate_question(question)
    except ValueError:
        st.session_state["validation_error"] = (
            "empty_question" if not question.strip() else "question_too_long"
        )
        return

    st.session_state.pop("validation_error", None)
    language = active_language()
    if append_question:
        st.session_state["messages"].append(
            {
                "role": "student",
                "content": cleaned_question,
                "grade": grade,
                "subject": subject,
            }
        )
    request = TutorRequest(question=cleaned_question, grade=grade, subject=subject)
    try:
        with st.spinner(text(language, "preparing_answer")):
            response = response_from_payload(get_tutor_response(request))
    except TutorServiceNotConnected:
        st.session_state["messages"].append(
            {
                "role": "error",
                "question": cleaned_question,
                "grade": grade,
                "subject": subject,
                "error_key": "service_unavailable",
            }
        )
    except Exception:
        st.session_state["messages"].append(
            {
                "role": "error",
                "question": cleaned_question,
                "grade": grade,
                "subject": subject,
                "error_key": "answer_error",
            }
        )
    else:
        st.session_state["messages"].append(
            {"role": "tutor", "response": response, "grade": grade, "subject": subject}
        )


def render_conversation() -> None:
    language = active_language()
    messages = st.session_state["messages"]
    if not messages:
        st.info(text(language, "greeting"))
        return

    for index, message in enumerate(messages):
        if message["role"] == "student":
            with st.chat_message("user"):
                st.markdown(message["content"])
                st.caption(
                    text(
                        language,
                        "message_caption",
                        grade=message["grade"],
                        subject=subject_label(language, message["subject"]),
                    )
                )
        elif message["role"] == "tutor":
            with st.chat_message("assistant"):
                render_tutor_response(message["response"], language)
        else:
            with st.chat_message("assistant"):
                st.error(text(language, message.get("error_key", "answer_error")))
                if st.button(text(language, "retry_question"), key=f"retry-{index}"):
                    st.session_state["messages"] = [
                        item
                        for item in st.session_state["messages"]
                        if item is not message
                    ]
                    submit_question(
                        message["question"],
                        message["grade"],
                        message["subject"],
                        append_question=False,
                    )
                    st.rerun()


def main() -> None:
    page_language = (
        ENGLISH
        if st.session_state.get("ui_language_option") == "English"
        else MONGOLIAN
    )
    st.set_page_config(
        page_title=(
            "STEM2CONNECT · Tutor"
            if page_language == ENGLISH
            else "STEM2CONNECT · Суралцах туслах"
        ),
        page_icon="📘",
        layout="centered",
    )
    initialize_state()
    st.markdown(
        """
        <style>
        .block-container {
            max-width: 48rem;
            padding-top: 2rem;
            padding-bottom: 2.25rem;
        }
        [data-testid="stHeading"]:first-of-type {
            margin-bottom: 0.2rem;
        }
        .block-container h1 {
            font-size: clamp(2.125rem, 5vw, 2.625rem);
            line-height: 1.1;
        }
        .st-key-ui_language_option {
            margin-bottom: 0;
        }
        .st-key-ui_language_option [role="radiogroup"] {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 0.25rem 0.75rem;
        }
        .st-key-ui_language_option [role="radiogroup"] label {
            margin: 0;
        }
        .st-key-ui_language_option [role="radiogroup"] label:focus-within {
            outline: 2px solid currentColor;
            outline-offset: 3px;
            border-radius: 0.25rem;
        }
        .st-key-question_input textarea:focus-visible {
            outline: 2px solid currentColor;
            outline-offset: 2px;
        }
        @media (max-width: 40rem) {
            .block-container {
                padding: 1.5rem 1rem;
            }
            .block-container [data-testid="stHeading"]:first-of-type {
                margin-top: 0;
            }
            .block-container h1 {
                font-size: 2.125rem;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    language_option = st.radio(
        "Хэл / Language",
        ("Монгол", "English"),
        horizontal=True,
        key="ui_language_option",
    )
    st.session_state["ui_language"] = (
        ENGLISH if language_option == "English" else MONGOLIAN
    )
    language = active_language()
    st.title("STEM2CONNECT")
    st.caption(
        "Сурах бичигт тулгуурласан STEM асуулт, хариулт"
        if language == MONGOLIAN
        else "Textbook-based STEM questions and answers"
    )
    st.info(text(language, "service_status"))

    left, right = st.columns(2)
    with left:
        grade_widget_key = f"grade_selector_{language}"
        grade = st.selectbox(
            text(language, "grade"),
            ("10", "11"),
            index=("10", "11").index(st.session_state["selected_grade_value"]),
            format_func=lambda value: grade_label(language, value),
            key=grade_widget_key,
            on_change=remember_selection,
            args=("selected_grade_value", grade_widget_key),
        )
    with right:
        subject_widget_key = f"subject_selector_{language}"
        subject = st.selectbox(
            text(language, "subject"),
            SUBJECTS,
            index=SUBJECTS.index(st.session_state["selected_subject_value"]),
            format_func=lambda value: subject_label(language, value),
            key=subject_widget_key,
            on_change=remember_selection,
            args=("selected_subject_value", subject_widget_key),
        )
    st.caption(text(language, "selection_hint"))

    if st.session_state["messages"]:
        if st.button(text(language, "clear_conversation"), type="secondary"):
            st.session_state["confirm_clear"] = True
        if st.session_state["confirm_clear"]:
            st.warning(text(language, "confirm_clear"))
            confirm, cancel = st.columns(2)
            with confirm:
                if st.button(text(language, "confirm_clear_yes"), type="primary"):
                    st.session_state["messages"] = []
                    st.session_state["confirm_clear"] = False
                    st.session_state.pop("validation_error", None)
                    st.rerun()
            with cancel:
                if st.button(text(language, "cancel")):
                    st.session_state["confirm_clear"] = False
                    st.rerun()

    if st.session_state["messages"]:
        st.divider()
        st.header(text(language, "conversation"))
        render_conversation()
    else:
        st.caption(text(language, "greeting"))

    with st.form("question_form", clear_on_submit=False, border=True):
        st.text_area(
            text(language, "question"),
            key="question_input",
            height=96,
            max_chars=2000,
            placeholder=text(language, "question_placeholder"),
            help=text(language, "question_help"),
        )
        if st.session_state.get("validation_error"):
            st.warning(text(language, st.session_state["validation_error"]))
        submitted = st.form_submit_button(
            text(language, "submit_question"), type="primary"
        )
    if submitted:
        submit_question(
            st.session_state.get("question_input", ""),
            grade,
            subject,
        )
        st.rerun()


if __name__ == "__main__":
    main()
