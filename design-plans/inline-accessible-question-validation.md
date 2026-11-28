# Inline Accessible Question Validation

Written against: `0e3ef6a`

> **Status note (2026-11-28):** This is a historical implementation design.
> It remains focused on preserving the existing native Streamlit validation
> placement and leaves accessible invalid-state semantics under runtime
> verification.

## Evidence chain

- Surface: `app.py`, the `question_form` state on the single centered Streamlit page
- Problem: The localized warning is already rendered directly below the question field inside the form. It is not verified that the text area exposes an invalid state or a programmatic relationship to that warning.
- Design evidence: `app.py` defines the text area inside `st.form("question_form", clear_on_submit=False)` and immediately renders `st.warning(text(language, st.session_state["validation_error"]))` below it; `tutor_app/tutor_contract.py` provides deterministic blank and 2,000-character limits; `tutor_app/ui_text.py` already supplies localized empty and oversized-question copy. The source code does not establish accessible invalid-state or described-by semantics.
- Owner: `app.py` owns the form placement and `st.session_state["validation_error"]`; `tutor_app/ui_text.py` owns the existing localized validation copy.
- Scope and affected surfaces: `app.py` question composer and both `MONGOLIAN`/`ENGLISH` UI states; no answer, source, selector, or clear-conversation surfaces should change.
- Uncertainty: Streamlit's runtime layout and generated HTML may require a screenshot/runtime check to confirm the exact field-adjacent position and visible focus styling without relying on assumptions.

## Design decision

Keep native Streamlit form controls and existing validation behavior. The localized warning is already directly below the question field; preserve that placement. Verify whether Streamlit exposes an invalid state and programmatic relationship to the message before claiming either is implemented. Preserve the existing 2,000-character limit and localized copy; do not add a new form library, custom widget, Tailwind, React, or dark mode.

## Reuse

- Existing primitive: the native `st.text_area` in `st.form("question_form", clear_on_submit=False)`.
- Existing state: `st.session_state["validation_error"]`.
- Existing copy: `empty_question` and `question_too_long` in `tutor_app/ui_text.py`.
- Exemplar: `app.py` already uses direct `st.warning` text for validation; reuse its localized copy without changing the wording.

No new primitive is required. Reuse the existing field, state, and copy. Accessible invalid-state and message-association support remains an acceptance criterion, not a verified implementation fact.

## Changes

1. `app.py`
   - Existing behavior: The `st.warning` is already rendered below the question field inside the form; no placement change is needed.
   - Pending acceptance: Verify that the field exposes invalid state and that assistive technology can programmatically associate the visible warning with it. Do not claim this is implemented until verified.
   - Preserve: Blank and over-2,000-character submissions remain blocked in `submit_question`; the existing validation keys and localized strings remain unchanged; successful submissions continue to preserve and send the cleaned question.
   - Verify: At submission, empty and oversized questions show one concise, field-adjacent localized warning, leave focus or scroll position usable, and do not call the backend. Accessible field state/association remains pending runtime verification.

2. `tutor_app/ui_text.py`
   - Change: No text change is required unless runtime review identifies that the existing copy is ambiguous. Preserve `empty_question` and `question_too_long`.
   - Preserve: Mongolian/English localization and the requirement that tutor answer text remains Mongolian.
   - Verify: Both UI languages show the existing matching message and no technical backend detail.

## Scope

- Inherit: The question composer in both Mongolian and English UI states.
- Verify: Initial empty form, blank submission, oversized submission, corrected submission, successful submission, browser zoom, keyboard focus, and phone/desktop widths.
- Exclude: Source-card layout, grade/subject controls, language-pill restyling, clear-conversation behavior, answer rendering, backend integration, Tailwind, React, dark mode, and unrelated documentation.

## Validation

- Product: Submit a blank question and a 2,001-character question. Verify that each is blocked and its existing localized message appears next to the question field.
- Interface: Reopen both Mongolian and English states; verify field/feedback readability, visible keyboard focus, no horizontal scrolling at narrow widths, and recovery after correcting the field.
- System: Confirm no new UI primitive or parallel validation pattern is introduced; reuse `validation_error`, `empty_question`, and `question_too_long`.
- Repository: `python -m unittest tests.test_tutor_ui tests.test_tutor_contract` → all existing UI and contract tests pass.

## Stop conditions

- Stop if Streamlit does not expose a native invalid-state or described-by mechanism; document the exact runtime limitation and choose an existing app-supported presentation rather than adding a custom input.
- Stop if the existing copy or validation limit is changed as part of the work; this plan must preserve the source-proven contract.
- Stop if screenshot/runtime review reveals a separate root cause, such as form reruns moving focus unexpectedly; return a revised plan rather than widening implementation scope.

## Design documentation

- After acceptance and validation: no design-document update. Recording implementation details outside product source is unnecessary.
