# Website Requirements — Mongolian Textbook Tutor

## Scope and status key

- **Done**: verified in the current project.
- **Partial**: partially verified; implementation or validation remains.
- **Not started**: verified absent.
- If status cannot be verified, the item is written as **Proposed acceptance criteria** and is not assigned a status.

The project has a local Streamlit UI (`app.py`/`tutor_app/`), a separate
React/Vite browser frontend (`frontend/`), and a FastAPI service (`tutor_api/`).
The Streamlit adapter is disconnected. The FastAPI code implements retrieval
and generation, and the primary full-corpus text collection is
integrity-verified current. The saved copy at
`books timeline/Embedded files/chroma_full_corpus_gemini_embedding_2` has been
verified equal to the primary across its six-file tree. Current-corpus answer
quality is not verified; local health/catalog checks and index integrity do
not establish live provider or retrieval quality.

Verified project checks as of 2026-11-28 include 19 chunk tests, 24 API/UI
Python tests, 13 frontend tests, a Vite no-write build, and `git diff --check`.
Real end-to-end retrieval and source/citation/answer-grounding checks remain
future. The 11 deterministic-fallback pages require semantic review. A
separate multimodal index is optional, does not exist, and should be created
only if image retrieval is authorized and evaluated.

## Must-have MVP

### Student flow

- [ ] **Proposed acceptance:** one-screen flow: select grade and subject, enter a question, send it, read a Mongolian explanation, then inspect textbook evidence.
- [x] **Partial — Grade support:** Grade 10 and Grade 11 are exposed as `10-р анги` and `11-р анги`.
- [x] **Implemented — Subject support:** the UI/catalog contain exactly these six subjects for both grades: Physics, Chemistry, Biology, Social Studies, Geography, History. The UI contains no Mathematics (`Математик`).
- [ ] **Partial — Composer:** provide a labeled, Mongolian-friendly question field, visible send action, blank/oversized-input validation, and predictable Enter/send behavior. Preserve the question after a failed request.
- [ ] **Partial — Answers:** return an educational, step-by-step Mongolian answer even when the surrounding UI is in English. Do not give unsupported or fabricated claims.
- [ ] **Partial — Context:** every request and visible student message must keep the selected grade and subject; changing a selector must affect the next request explicitly.
- [ ] **Partial — Clear:** offer clear conversation with confirmation and preserve source/catalog data while clearing only visible session state.

### Sources and evidence

- [ ] **Partial — Answer/source separation:** render the Mongolian explanation separately from source cards.
- [ ] **Partial — Citation card:** show grade, subject, and exact page for every source; use the public textbook URL when available.
- [ ] **Partial — Images:** open an expandable source image/diagram preview only for a valid public image URL; label it with the same source page.
- [ ] **Partial — No private paths:** never expose server filesystem paths or private URLs in links or browser content.
- [ ] **Partial — Live source grounding:** the FastAPI service implements retrieval and answer generation, and both the primary collection and saved copy are integrity-verified current. Validate live textbook-backed answers before claiming this requirement complete; the separate Streamlit adapter remains disconnected.
- [ ] **Partial — No-source behavior:** a no-source response must show a Mongolian explanation that no reliable source was found and suggest rephrasing or changing grade/subject; it must not include a fabricated answer or citation.

### Required UI states

- [x] **Partial — Loading:** show Mongolian progress feedback while preparing an answer.
- [x] **Partial — Invalid input:** reject blank questions and display validation for questions longer than 2000 characters.
- [x] **Partial — No source:** render a dedicated no-source state.
- [x] **Partial — API/service error:** preserve the question and show a recoverable Mongolian error for service-unavailable and unexpected failures.
- [x] **Partial — Retry:** offer to retry the same question after an error.
- [x] **Partial — Clear:** offer a confirmed clear/reset action.
- [ ] **Proposed acceptance — Missing configuration:** with no API key or misconfiguration, show a safe setup/message state and make no provider call.
- [ ] **Proposed acceptance — Quota/network/provider errors:** distinguish retryable failure from invalid input without exposing stack traces or private provider details.
- [ ] **Proposed acceptance — Missing image:** keep the answer and text citation usable and show an explicit Mongolian image-unavailable message.
- [ ] **Proposed acceptance — Initial state:** show concise directions and a Mongolian sample question.

### Responsive and accessibility

- [ ] **Proposed acceptance:** pass phone and desktop widths without horizontal scrolling; keep send, answer, sources, retry, and clear controls reachable after reflow.
- [ ] **Proposed acceptance:** use a Cyrillic-readable font, comfortable type size/line height, and text contrast that meets WCAG 2.1 AA for normal and error states.
- [ ] **Proposed acceptance:** provide labels for grade, subject, question, send, retry, clear, and source/image actions; do not rely on color alone.
- [ ] **Proposed acceptance:** support keyboard-only use and visible focus indicators; image previews need meaningful Mongolian alt text.
- [ ] **Proposed acceptance:** verify text remains readable at 200% browser zoom and source citations remain close to and visible beside their answer.

### Student safety and privacy

- [ ] **Partial — Secrets:** keep Gemini/API credentials only in Streamlit secrets or a server environment variable; the real secrets file and example template exist, and the real file is gitignored.
- [ ] **Partial — Public output:** validate every answer response and allow only public HTTP/HTTPS source URLs; reject local, private, loopback, or credential-bearing URLs.
- [ ] **Proposed acceptance:** collect no account details or unnecessary student data in MVP; make clear in UI copy that conversation content goes to the configured AI provider.
- [ ] **Proposed acceptance:** avoid shaming, exam cheating instructions, or unsafe claims; encourage understanding and explain that the tutor supports—not replaces—teachers and textbook study.
- [ ] **Proposed acceptance:** log only operational diagnostics, never API keys, private page paths, secrets, or full user questions in public logs/screenshots.

### Reliability and performance

- [ ] **Proposed acceptance:** disable duplicate submission while one request is active and use a bounded request timeout.
- [ ] **Proposed acceptance:** reject malformed backend payloads and render safe fallbacks instead of crashing.
- [ ] **Proposed acceptance:** serve first interaction quickly on low-bandwidth mobile devices; avoid large bundled assets and lazy-load only images explicitly selected.
- [ ] **Proposed acceptance:** handle provider rate limits and transient failures with retry without automatically resubmitting on page refresh.
- [ ] **Proposed acceptance:** do not cache or expose private source text/images beyond the approved demo distribution scope.

### Validation and demo readiness

- [ ] **Partial — Contract tests:** the existing tutor contract tests verify source-required answers, no-source payloads, URL safety, question limits, and the disconnected-backend guard.
- [ ] **Proposed acceptance:** run deterministic fake-backend tests for answered, no-source, missing-image, missing-key, network/quota, invalid-input, clear, retry, and grade/subject-change cases before live API calls.
- [ ] **Proposed acceptance:** verify at least one real Grade 10 and Grade 11 question for each of the six subjects, using known textbook pages and visible, correct evidence.
- [ ] **Proposed acceptance:** rehearse a 6-minute demo: select grade/subject, ask in Mongolian, receive a Mongolian explanation, open the citation and diagram, then demonstrate no-source/retry behavior.
- [ ] **Proposed acceptance:** show no secrets, private local paths, unsupported answers, or raw provider errors in the demo or browser.

## Later enhancements

- User accounts and persistent conversation history
- Teacher/admin dashboards and usage analytics
- OCR, AI-generated textbook captions, or broad feature search beyond textbooks
- Multi-page settings, elaborate animations, and theme customization
- Hosted deployment before RAG quality, copyright/data-sharing scope, and secrets are confirmed
- Cloud databases, object storage, Firebase, GKE, or other infrastructure until simple MVP scale requires it
- Additional subjects or Mathematics content; the MVP scope is limited to the exact six subjects above
