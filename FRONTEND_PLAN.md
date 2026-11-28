# Mongolian AI Tutor — Frontend UX/UI Pipeline

## Goal

Maintain a simple tutor interface for Mongolian Grade 10–11 students.
The app should make it easy to ask a question, receive a clear Mongolian
explanation, and verify it against the selected textbook source and any related
diagram. The student should not need to understand ingestion, embeddings,
models, or retrieval.

The user writes the code. Work through one step at a time, explain the core
logic before each coding stage, run the listed checks, and stop for review
before moving to the next stage.

## Implementation status

Use these labels consistently:

- **Implemented** — present and verified in the current code.
- **In progress** — part of the UI or contract exists, but the complete behavior
  is not usable yet.
- **Future** — planned work that is not present in verified code.

Current verified state:

- The Streamlit UI shell is implemented and localized: grade and subject
  selectors, English/Mongolian UI switching, chat layout, clear-conversation
  confirmation, question validation, loading text, retry controls, and source
  cards are present in `app.py`, `tutor_app/ui_text.py`, and
  `tutor_app/tutor_ui.py`.
- The subject selector contains exactly six subjects: Physics, Chemistry,
  Biology, Social Studies, Geography, and History. It contains no Mathematics
  subject.
- Switching UI language changes labels and UI messages, but the tutor-answer
  body is not passed through translation and remains Mongolian.
- The UI includes localized student-friendly validation and service errors.
  The source/image labels and no-source message also translate by UI language.
- The public answer-source contract exists and rejects answers without sources.
- It safely removes private or unsafe URLs rather than displaying local paths.
- The Streamlit backend adapter intentionally returns no answer and reports
  that its tutor service is not connected.
- A separate React/Vite browser frontend exists in `frontend/`; it calls the
  separate FastAPI service in `tutor_api/`.
- The FastAPI backend includes index-backed retrieval and tutor-generation
  code. The primary text collection and saved
  `books timeline/Embedded files/chroma_full_corpus_gemini_embedding_2` copy
  are integrity-verified equal. Live retrieval and answer quality remain
  unverified.
- Contract tests exist; the full fake-data UI matrix and real-user demo flow
  remain future validation work.
- As of 2026-11-28, 19 chunk tests, 24 API/UI Python tests, 13 frontend tests,
  and the Vite no-write build pass. This verifies code behavior and index
  integrity, not live RAG quality.

## Current documentation status

The project has a local Streamlit UI (`app.py`, `tutor_app/`), a separate
React/Vite browser frontend (`frontend/`), and a FastAPI API service
(`tutor_api/`). The Streamlit service adapter remains disconnected. The API
contains retrieval and generation implementation, and its primary text
collection and saved `Embedded files` copy are verified equal; code and index
integrity are not live quality validation.

The ingestion pipeline carries grade, subject, page, source URL, and image
metadata. Treat Streamlit source cards as contract/UI components and the
React/API path as implemented code whose current-index and live-answer behavior
still need validation.

## MVP boundaries

### Include

- **Implemented:** Grade 10 or Grade 11 selector.
- **Implemented:** Subject selector with exactly these six subjects:
  Physics, Chemistry, Biology, Social Studies, Geography, and History.
  Do not include Mathematics.
- **Implemented:** English/Mongolian UI-language toggle. The labels, prompts,
  validation, loading text, errors, and source controls translate with the UI.
  Tutor answers always remain in Mongolian, regardless of selected UI language.
- **Implemented:** Mongolian question input and a visible send action.
- **Future Streamlit integration:** Answer area with a readable, step-by-step
  Mongolian explanation grounded in retrieved sources. The separate
  React/FastAPI path has retrieval/generation code, but current-index answer
  quality is not verified.
- **In progress:** Source cards with grade, subject, page number, and public
  source link. Source metadata and URL rendering exist in the contract/UI,
  but the Streamlit adapter is disconnected. The primary API collection and
  saved `Embedded files` copy are integrity-verified equal; live retrieval
  quality remains unverified.
- **Future:** Original diagram/image preview from a verified retrieved source.
- **Implemented UI states:** Loading, no-source, missing-image, validation, and
  retryable disconnected-service/error messages use localized presentation text.
  Live retrieval/API behavior still requires integration and validation.
- **Implemented:** Clear the current conversation with an explicit confirmation.
- **Implemented:** API keys remain server-side in the tutor-service design.
- **Future integration:** Setup, network, provider, and quota wording beyond
  the current service-disconnected and generic error states, using student-friendly
  text without stack traces or technical provider details.

### Defer unless the working MVP needs them

- Accounts, stored conversation history, and teacher/admin dashboards.
- Custom analytics and a multi-page settings area.
- Hosted deployment before retrieval, data-sharing rules, and secrets are
  confirmed.
- OCR or generated textbook text/captions.
- Advanced animations or visual effects.

## Step-by-step pipeline

### 1. Inventory the actual app contract

**Status: Streamlit shell implemented; its service integration remains future**

The UI entry point is `app.py`. It sends `TutorRequest(question, grade, subject)`
through `tutor_app/tutor_service.py`. The response contract requires:
answer text, source ID, grade, subject, page, source URL, and optional image URL.

The contract rejects an answered result with no source and rejects private or
unsafe URLs. The Streamlit adapter does not retrieve sources or call a model.
A separate FastAPI backend contains retrieval and generation code, and its
primary text collection and saved `Embedded files` copy are integrity-verified
equal; live quality is unverified.

**Checkpoint:** The backend response shape and security rules are agreed; the
remaining work for Streamlit is service integration; the separate React/API
path needs current-index and live-answer validation.

### 2. Define the three core student journeys

**Status: Implemented UI journey shell; source-backed result future**

Write one short example for each flow:

1. A student chooses Grade 10 or 11 and one of the six subjects, asks a
   Mongolian question, and receives a Mongolian explanation grounded in a
   textbook source.
2. The student opens a cited source and inspects its page or diagram.
3. Retrieval or provider access fails. The app uses the selected UI language
   to give a plain, actionable message instead of inventing an answer.

Keep the explanation educational and distinguish a source-backed answer from
missing-source and service-error states.

**Checkpoint:** Review Mongolian and English UI wording, answer/citation
behavior, and the rule that tutor answers never switch language.

### 3. Sketch the single-screen layout

**Status: Implemented layout and UI language control; polish future**

The current app is a centered single page with:

- **Header:** STEM2CONNECT title and short description.
- **Question setup:** Grade 10/11 and subject selectors.
- **Conversation:** Student question followed by the tutor response.
- **Sources:** Contract/UI source cards may show page metadata, public links,
  and an image expander.
- **Composer:** Mongolian text area and primary send button.
- **Conversation control:** Clear with confirmation.

The verified UI has an English/Mongolian radio control and one centered page.
Responsive layout and further visual polish remain future work. Do not place
important citations or errors only in a sidebar.

**Checkpoint:** Review the text wireframe or rendered page at phone and desktop
widths after subject and language updates.

### 4. Choose a small visual system

**Status: Streamlit defaults and basic consistency implemented; full visual
polish future**

- Prefer a calm, focused classroom feel.
- Check text contrast in normal and error states.
- Use a Mongolian/Cyrillic-readable font and comfortable line spacing.
- Keep answer text and formulas readable.
- Use consistent spacing, headings, button styles, and source cards.
- Do not rely on color alone to communicate status.
- The UI-language toggle only changes interface text; tutor answer content stays
  Mongolian.

**Checkpoint:** Confirm colors, typography, label sizes, and one answer/source
card in both languages.

### 5. Build the app shell and state

**Status: Implemented**

The page structure, grade/subject selections, in-memory message list, and clear
conversation behavior are in place. The UI keeps request state separate from the
service adapter.

The subject tuple is complete and contains all six required subjects. The UI
also preserves separate grade and subject selections. UI language is separate
from `TutorRequest`, so tutor responses do not switch language. Subject
availability per grade and any later grade-specific filtering should be based
only on confirmed book coverage.

**Acceptance checks:** page loads without an API key; selectors work; clearing
only removes visible messages; no secret appears in the browser.

### 6. Build and validate the question composer

**Status: Implemented with localized validation and errors; final UI matrix future**

The Mongolian input, send action, blank and length validation, loading spinner,
preserved question on generic failures, and retry button are present.
`ui_text.py` provides separate English and Mongolian labels and messages.

Use student-friendly wording for visible validation and errors:

- Empty: “Асуултаа бичнэ үү.” in Mongolian UI or “Please enter a question.”
  in English UI.
- Too long: explain that the question may not exceed 2,000 characters.
- Service unavailable: explain that the answer service is not available and
  that the question was saved for another attempt.
- Retryable failure: explain that the answer could not be obtained and suggest
  retrying or rephrasing the question.

**Acceptance checks:** blank input is blocked; send/Enter behavior is
predictable; failed requests preserve the question; technical details stay out
of visible text.

### 7. Build answer, citation, and image components

**Status: In progress**

The UI can render an answer only when the contract has at least one source. It
can show source cards, public source links, an image expander, and a missing-
image notice. Real source-grounded answers and live images are not connected.

Future integration should render answers separately from source cards, place
citations near supported claims where possible, and keep sources visible on
narrow screens. A preview may render only for a valid public image URL tied to
the cited page. Never render a private local path.

**Acceptance checks:** multiple sources have stable order; missing or failed
images do not break the answer; source text remains visible at narrow widths.

### 8. Connect the UI to the backend

**Status: React/Vite and FastAPI implementations exist; Streamlit integration
and live full-corpus validation remain outstanding**

The FastAPI service retrieves chunks, calls generation, and validates its
response; the React/Vite client calls this API. The Streamlit adapter remains
disconnected. The primary collection's integrity is verified, but retrieval
and answer quality still require live checks. Keep API credentials in
Streamlit secrets or a server environment variable.

Do not invent an answer for retrieval, generation, quota, network, or provider
failures. Add specific retryable or no-source behavior with simple Mongolian
wording.

**Acceptance checks:** fake requests are inspected first; the key cannot reach
the browser; no-source and provider failures are never shown as normal answers.

### 9. Add all visible states

**Status: Implemented UI presentation shell; live service states need integration**

Implement and test each state:

- Initial/empty conversation with a sample question hint.
- Loading response.
- Answer with one or several sources.
- No sufficiently relevant source.
- Missing or misconfigured API setup.
- Quota, network, or provider error.
- Source image unavailable.
- Invalid question or missing grade/subject.
- Retry and clear conversation.

Keep messages short and actionable. The current implementation uses localized
student-friendly wording for empty input, oversized input, unavailable service,
generic answer failure, no source, missing source link, missing image, and image
load failure.

### 10. Check accessibility and responsive behavior

**Status: Future**

Test keyboard-only use, clear focus indicators, readable text at browser zoom,
labels for selectors/buttons, meaningful image descriptions, and visible error
text. Check the full question-to-citation flow at phone and desktop widths.
Include the English/Mongolian UI toggle in accessibility checks.

**Acceptance checks:** controls are labeled and keyboard reachable; answer,
source, and error text remain readable without horizontal scrolling.

### 11. Run the frontend test matrix

**Status: Contract tests implemented; fake-data UI/end-to-end matrix future**

Contract tests already verify safe URL handling, no-source behavior, answer-
source requirements, and the disconnected service state. The UI fake-data and
end-to-end matrix is future work:

| Case | Expected UI behavior |
| --- | --- |
| Valid question with one text source | Mongolian answer and citation render |
| Question with a related diagram | Answer and correct source image render |
| No relevant chunks | No-source message; no unsupported answer |
| Missing image file | Answer remains readable; image failure is explicit |
| Missing API setup | Safe setup message; no request is sent |
| API/quota/network failure | Retryable student-friendly error; question remains |
| Empty or oversized question | Plain validation message; backend is not called |
| Grade or subject changed | Request uses the currently selected values |
| UI language switched | Controls translate; tutor answer stays Mongolian |
| Clear conversation | Messages clear without changing source data |

After fake-data checks, run a small set of real Mongolian questions against
known pages. Review source correctness, explanation clarity, image correctness,
and weak-retrieval behavior. Do not claim quality from one successful answer.

### 12. Prepare the demo and deployment

**Status: Future**

Only after local fake-data and real-page tests pass, rehearse a short demo:
switch UI language, select grade/subject, ask a real textbook question, show
the Mongolian explanation, open a citation, and inspect a diagram. Keep the
recorded demo at six minutes or less.

Verify local demo behavior, Mac/host availability, permissions, secrets, and
the permitted scope of private data before considering hosting.

## Definition of done

- A student can ask a Mongolian question with grade and one of the six subject
  choices: Physics, Chemistry, Biology, Social Studies, Geography, or History.
- UI labels can switch between English and Mongolian while answers remain
  Mongolian.
- Answers show traceable textbook sources and relevant images when available.
- Empty, no-source, loading, setup, and service-error states are understandable
  and recoverable.
- The UI does not expose API keys, private local paths, or unsupported answers.
- The core flow is keyboard-usable and readable on phone and desktop.
- The fake-data test matrix passes, followed by a small, reviewed real-page
  demo.
