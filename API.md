# Textbook Tutor API

The browser-facing backend is a separate FastAPI service; the existing
Streamlit `app.py` remains unchanged.

## Local run

From the project root, configure the server-side Gemini key and the exact
chat model ID you have verified for the current provider/API. The backend has
no chat-model default:

Latest verified suites pass 19 chunk tests and 24 API/UI Python tests. The
separate frontend suite passes 13 tests and has a passing Vite no-write build.
These results do not establish live retrieval or answer quality.

```sh
export GEMINI_API_KEY="..."
export GEMINI_CHAT_MODEL="<officially-verified-chat-model-id>"
.venv/bin/uvicorn tutor_api.main:app --host 127.0.0.1 --port 8000
```

`GEMINI_CHAT_MODEL` is required from the process environment. Replace the
placeholder with an exact chat model ID after verifying it against the
provider's current model documentation; no chat model ID is currently recorded
as verified. The API reads the existing index metadata and query-embedding
format from the Chroma collection.
Defaults are `ingestion/data/chroma_full_corpus_gemini_embedding_2` and
`full_corpus_text_chunks_embedding_2`; override with `CHROMA_PERSIST_PATH` and
`CHROMA_COLLECTION_NAME` if the deployed index uses other names. The catalog
is derived from `books timeline/Chunked files/complete_corpus`; override with
`CHUNK_CATALOG_DIR`.

The answer service opens the configured index only when `/api/chat` is called.
It requires the validated `embedding_dimension` metadata produced by the
indexer. It does not create an index or fabricate a substitute answer when
configuration, retrieval, or model generation fails.

## Current index status and limitation

The primary `full_corpus_text_chunks_embedding_2` collection is verified
current: it has 9,463 text IDs with exact source, document, metadata, and input
digests; all 3,072-dimensional vectors are finite and digest-verified. Its
effective set includes 8,972 persisted IDs and 491 queue-only IDs, including
240 queued replacements. The collection is text-only and has no image
embeddings. The 59 image-only chunks reference 64 source images; image-vector
count remains zero.

The saved copy at
`books timeline/Embedded files/chroma_full_corpus_gemini_embedding_2` has been
verified equal to the primary across its six-file tree, including 9,463
IDs/documents/digests and 3,072-D vectors. The primary was unchanged during the
sync. The index-repair attempt made no provider calls and no writes. Index
integrity verification does not establish live retrieval or answer quality.

The full chunk corpus contains 9,522 JSON files: 9,463 text chunks and 59
image-only chunks referencing 64 images. It has no blank chunk files and no
image vectors. The repair removed 104 previously generated blank chunks.
Eleven pages currently use deterministic boundary fallbacks for 220 chunks;
those boundaries remain separate from model-approved boundaries and need
semantic review.

## Routes

- `GET /api/health` — returns `{"status":"ok"}` without contacting providers.
- `GET /api/catalog` — grades/books actually represented in chunk data, with
  stable `subject_id`/`book_id`, English and Mongolian subject names, bilingual
  starter questions, and a distinct bilingual `book_label`. Each fallback label
  is explicitly marked with `book_label_kind:"catalog"` and
  `book_label_is_official:false`; it is a UI label (for example
  `Physics · Grade 10`), not an official book title. If multiple book IDs share
  a grade and subject, the label appends the stable book ID to distinguish them.
  The local chunk folders
  and `all_books_summary.json` currently identify 12 books (six subjects for
  each of grades 10 and 11), not 14. The API does not invent the two missing
  books. Official titles/editions are omitted because no authoritative local
  title/edition artifact was found.
- `POST /api/chat` — accepts `chat_id`, `grade`, `subject_id`, `question`,
  `history` (only the latest ten messages are forwarded), and `ui_language`.
  The response is SSE: `status` (`searching`, then `writing`), `sources`,
  `delta`, and `done` (`done` or `not_found`), or a machine-readable `error`.
  The provider stream is buffered until citation/HTML validation finishes, then
  emitted as one complete `delta`; disconnecting the browser closes the active
  provider stream.
  Sources carry `n`, `source_id`, `grade`, `subject`, `book_id`, exact
  `excerpt`, `page_known`, `page_kind:"medle_reader_label"`, nullable
  `page`/`page_end`, `page_label`, and source URL when available. Page values
  come from indexed `page_start`/`page_end` and represent the Medle reader's
  `ХУУДАС N` label, not a physical printed folio. The display label is `Medle
  page N` (or `Medle pages N–M` for a range); missing/invalid `page_start`
  remains unknown with `page_known:false`.

Errors use `invalid`, `rate_limited` (with `retry_after` seconds), or `server`.
`API_CORS_ORIGINS` is a comma-separated allowlist; by default it permits the
Vite development origins `http://localhost:5173` and
`http://127.0.0.1:5173`. Configure the frontend's `VITE_API_BASE_URL` for the
API origin in its environment; do not bake credentials into browser code.
For deployment, serve the frontend and API over HTTPS (normally by terminating
TLS at the deployment reverse proxy) and set the CORS allowlist to the exact
HTTPS frontend origin. The local run command is HTTP-only and is not an HTTPS
deployment.

Feedback persistence and server-side chat-history storage are not provided;
the browser sends prior messages with each follow-up request.

Offline checks (no Google requests and no Chroma access):

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m unittest ingestion.tests.test_embed_store -v
```
