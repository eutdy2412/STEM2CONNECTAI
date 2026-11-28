# Backend readiness audit

## Current implementation and index status — 2026-11-28

The React/Vite frontend and FastAPI backend are present in the repository. The
primary text collection is integrity-verified current: 9,463 IDs, exact
source/document/metadata/input digests, and finite, digest-verified
3,072-dimensional vectors. Its effective records include 8,972 persisted IDs
and 491 queue-only IDs, including 240 queued replacements. This does not
validate live retrieval or answer quality. The saved copy at
`books timeline/Embedded files/chroma_full_corpus_gemini_embedding_2` has been
verified equal to the primary across its six-file tree, including 9,463
IDs/documents/digests and 3,072-D vectors; the primary was unchanged during
the sync. The 59 image-only chunks reference 64 source images, with zero image
vectors. The Streamlit UI is a separate implementation whose tutor-service
adapter remains disconnected.

As of 2026-11-28, 24 API/UI Python tests and 13 frontend tests pass, and the
Vite no-write build passes. These checks do not establish live retrieval,
source citation, or answer-grounding quality; real end-to-end API calls remain
pending.

The optional multimodal index does not exist. Image retrieval should be
considered only after authorization and evaluation; the current text-only
index has zero image vectors.

Historical runtime audit on 2026-11-26, before the React frontend was implemented. Backend routes and behavior were inspected in `tutor_api/main.py`, `tutor_api/catalog.py`, and `tutor_api/backend.py`, along with `API.md` and the backend API/contract tests. The default local port 8000 was not serving; an isolated API process bound to 127.0.0.1:18765 was used for read-only health/catalog checks, a CORS preflight-origin check, and a chat request that stopped after its first status because no model was configured. No provider API or shared server was used. The first chat status arrived in 0.016 seconds. This historical check does not validate the current full-corpus index or answer quality.

The project metadata override applies: a source page is a **Medle reader page label**, not a verified printed folio. A usable citation needs its Medle label (or `Page unknown`), subject, grade, and exact excerpt. An official book title, edition, or chapter is not required.

| ID | Status | Evidence / qualification |
|---|---|---|
| B-01 | PRESENT | `GET /api/catalog` returns the represented grades and their subjects. The live local response contained grades 10 and 11, six subjects per grade. |
| B-02 | PRESENT (override) | Catalog subjects have bilingual `name.en`/`name.mn` and a bilingual `book_label`; `book_label_kind:"catalog"` and `book_label_is_official:false` prevent it being mistaken for an official title. No title/edition is required by the project override. |
| B-03 | PRESENT (SHOULD) | Catalog includes three bilingual starter questions for each book entry. |
| B-04 | PRESENT | `POST /api/chat` validates and accepts `chat_id`, `grade`, `subject_id`, `question`, `history`, and `ui_language`; history is capped to ten messages. A valid local request returned an SSE `searching` event. |
| B-05 | PRESENT | Retrieval filters on the selected grade, source subject, and book ID, then rechecks those fields on returned records (`TutorBackend._retrieve`). API tests exercise that selection filter. |
| B-06 | PRESENT | Prior history is forwarded to the service; retrieval incorporates recent user context and generation includes the latest ten messages. |
| B-07 | PRESENT | `/api/chat` streams SSE. The generated answer is buffered/validated and emitted as one `delta`, satisfying the minimum complete-response mode (not word-by-word streaming). |
| B-08 | PRESENT | SSE emits `searching` before retrieval and `writing` before generation. The local no-provider request confirmed the `searching` event. |
| B-09 | PRESENT (override) | Each source includes `n`, `page_known`, nullable `page`/`page_end`, `page_kind:"medle_reader_label"`, `page_label`, `grade`, `subject`, and exact chunk `excerpt`. Chapter/title/edition are not required here. Full generated source payload was not exercised because that requires a provider-backed retrieval. |
| B-10 | PRESENT | `chat_events` emits `sources` before `writing`/`delta`; source event shape is covered by API tests. |
| B-11 | PRESENT | Answer validation removes citation markers without a matching source number and ensures an answer with sources has a citation. The frontend contract tests exercise returned source numbers. |
| B-12 | PRESENT | Empty retrieval and an explicit model `NOT_FOUND` response produce `done` with `status:"not_found"` rather than a fabricated textbook answer. |
| B-13 | PRESENT | The model instruction requires Markdown/LaTeX and forbids HTML; `clean_answer` strips HTML before returning generated text. |
| B-14 | PRESENT | Validation errors use `code:"invalid"`; provider rate limiting emits `rate_limited` and `retry_after`; other failures emit `server`. A local invalid-catalog request returned a machine-readable `invalid` code. Rate-limit/provider-failure paths were verified from code and tests, not by calling a provider. |
| B-15 | PRESENT | Disconnect cancellation propagates through the async stream and closes the model stream/client. `test_cancellation_closes_provider_stream_and_client` passed. |
| B-16 | PRESENT (SHOULD) | `done` includes a short title based on the first question. |
| B-17 | MISSING (SHOULD) | No feedback route is implemented; the API documentation explicitly says feedback persistence is not provided. |
| B-18 | PRESENT (configuration available) | Frontend base URL is configurable with `VITE_API_BASE_URL`; backend CORS is allowlisted via `API_CORS_ORIGINS`, and the default local frontend origin was confirmed by a request. `API.md` documents TLS termination and HTTPS-origin configuration for deployment. No HTTPS demo deployment exists in this worktree, so deployment TLS is not claimed as runtime-tested. |
| B-19 | PRESENT | A valid local chat request emitted its first status event in 0.016 seconds, well inside 30 seconds; the request was configured not to reach a provider. |

## Section 8 → existing API mapping

| Section 8 example | Existing route/field |
|---|---|
| `GET /api/catalog` | `GET /api/catalog` → `{grades:[{grade, subjects:[…]}]}` |
| Subject `id` | `subject_id` (also present as `id`); stable per grade/book |
| Subject bilingual `name` | `name.en`, `name.mn` |
| `book_title` | Do not map to an official title. Use `book_label[ui_language]` as a clearly non-official `Subject · Grade` catalog label; the API marks it `book_label_kind:"catalog"` and `book_label_is_official:false`. |
| `edition` / chapter | Not supplied; hide these optional fields. |
| `starter_questions` | `starter_questions.en` / `.mn` |
| `POST /api/chat` request | Same route and fields: `chat_id`, `grade`, `subject_id`, `question`, `history`, `ui_language` |
| Streaming status/answer | SSE `status` (`searching`/`writing`), `sources`, `delta`, `done` (`done`/`not_found`), or `error` |
| Source number / excerpt | `n` / `excerpt` |
| Source page | `page_label` is the authoritative UI label (`Medle page N` or `Medle pages N–M`); `page_kind` identifies the label semantics. If `page_known` is false or the label is absent, show `Page unknown`. Never call `page` a printed page. |
| Source book/subject/grade | `book_id`, `subject`, and `grade`; resolve catalog display using the grade/book entry and its non-official `book_label`. |
| Page range | Nullable `page_end`; include only when present and valid. |
| Errors | JSON/SSE `code` values `invalid`, `rate_limited` (+ `retry_after`), and `server`. |
| Stop | Abort the request; server cancellation closes active generation resources. |

Readiness permits local frontend work. The live response represents **12 books only** (six each in grades 10 and 11); no grade 7/8 catalog entries are present or to be synthesized.
