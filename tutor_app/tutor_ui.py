"""Streamlit rendering components for tutor responses."""

import streamlit as st

from .tutor_contract import TutorResponse, TutorSource
from .ui_text import MONGOLIAN, subject_label, text


def render_source_card(source: TutorSource, language: str = MONGOLIAN) -> None:
    with st.container(border=True):
        st.markdown(
            "**"
            + text(
                language,
                "source_caption",
                grade=source.grade,
                subject=subject_label(language, source.subject),
                page=source.page,
            )
            + "**"
        )
        if source.source_url:
            st.link_button(
                text(language, "source_link"),
                source.source_url,
                use_container_width=True,
            )
        else:
            st.caption(text(language, "source_link_unavailable"))

        if source.image_url:
            with st.expander(text(language, "image_expander")):
                try:
                    st.image(
                        source.image_url,
                        caption=text(language, "image_caption", page=source.page),
                        use_container_width=True,
                    )
                except Exception:
                    st.warning(text(language, "image_load_error"))
        else:
            st.caption(text(language, "no_image"))


def render_tutor_response(
    response: TutorResponse, language: str = MONGOLIAN
) -> None:
    if response.status == "no_source":
        st.info(text(language, "no_source"))
        return

    st.markdown(f"#### {text(language, 'answer_heading')}")
    st.markdown(response.answer or "")
    st.markdown(f"#### {text(language, 'sources_heading')}")
    for source in response.sources:
        render_source_card(source, language)
