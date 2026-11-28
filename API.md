# Textbook Tutor API

The browser-facing backend is a separate FastAPI service; the existing
Streamlit `app.py` remains unchanged.

## Local run

From the project root, configure the server-side Gemini key and required chat
model. The backend has no chat-model default:

Latest verification passes 37 Python API/UI tests, 14 frontend tests, and the
Vite production build. These offline checks do not establish provider
authorization, retrieval relevance, or general answer quality. One sample
answer about measurement error was checked against Grade 10 Physics Medle
pages 113–114: the core rules matched, but duplicated example text was
observed and citation-number mapping was not independently confirmed.

```sh
export GEMINI_API_KEY="your-server-side-key"
export GEMINI_CHAT_MODEL="gemini-3.5-flash-lite"
export TEXTBOOK_IMAGE_ROOT="books timeline/Extracted raw files"
.venv/bin/uvicorn tutor_api.main:app --host 127.0.0.1 --port 8000
```

`GEMINI_CHAT_MODEL` is required from the process environment. The currently
verified model ID is `gemini-3.5-flash-lite`; [Google's model
documentation](https://ai.google.dev/gemini-api/docs/models) lists image input
support. No project-account API call has been made, so authorization and quota
remain unverified. `.env.example` is a committed template only: the
API does not load it automatically. Never commit actual credentials. The API
reads the existing index metadata and query-embedding format from the Chroma
collection.
Defaults are `ingestion/data/chroma_full_corpus_gemini_embedding_2` and
`full_corpus_text_chunks_embedding_2`; override with `CHROMA_PERSIST_PATH` and
`CHROMA_COLLECTION_NAME` if the deployed index uses other names. The catalog
is derived from `books timeline/Chunked files/complete_corpus`; override with
`CHUNK_CATALOG_DIR`.
`TEXTBOOK_IMAGE_ROOT` must point to the raw textbook tree. The local example is
`books timeline/Extracted raw files` (quoted in `.env.example` because it
contains spaces). On a host, mount the authorized tree and set this variable to
the mounted root. Preserve manifests at
`<root>/<grade>rangi/<subject>/page_NNN.json` and keep each manifest's
referenced image files alongside it; missing raw files make image context
unavailable and may result in text-only answers.

## Image context contract

Text retrieval selects the relevant Chroma chunks first. The backend then uses
their associated image IDs and the raw page manifests to load local PNG/JPEG
files. When available, these images are sent with the retrieved text from the
server to Gemini; they are not sent to the browser. There is no image-vector
search or image index.

The SSE `image_status` event reports `used`, `partial`, or `text_only` when
image context is present. Missing, invalid, or over-limit images cause a visible
UI warning. Successfully loaded images may still be used with a `partial`
warning; if none load, the request continues text-only. Backend safety caps are
6 images per request, 5 MiB per image, 20 MiB total image bytes, 8,192 pixels
per dimension, and 20 megapixels per image. Only PNG/JPEG files are accepted.
Confirm legal and provider permissions before configuring image context,
because source images are transmitted to Gemini.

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
  optional `image_status`, `delta`, and `done` (`done` or `not_found`), or a
  machine-readable `error`.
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

## Render deployment

Render is the selected host, but the service is not deployed yet. Create a
Python Web Service from the `image-feature-web-dev` branch with:

```text
Build command: pip install -r requirements.txt
Start command: uvicorn tutor_api.main:app --host 0.0.0.0 --port $PORT
Health check path: /api/health
```

The private R2 bucket must contain these ZIP objects:

- `chroma_full_corpus_gemini_embedding_2.zip`
- `complete_corpus.zip`
- `Extracted raw files.zip`

At startup, the API downloads and safely unpacks them into the default Chroma,
catalog, and image paths. R2 object keys can be overridden with
`R2_CHROMA_OBJECT_KEY`, `R2_CATALOG_OBJECT_KEY`, and `R2_IMAGES_OBJECT_KEY`.
On Render, set `R2_DATA_REQUIRED=true` and add `R2_ACCOUNT_ID`,
`R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, and `R2_BUCKET_NAME` as environment
variables. Keep the access key and secret out of GitHub and browser code. Local
development skips this step when R2 is not configured.

Also set `GEMINI_API_KEY` and `GEMINI_CHAT_MODEL`. After deploying the frontend,
set `API_CORS_ORIGINS` to its exact HTTPS origin and set the frontend's
`VITE_API_BASE_URL` to the API service URL. Serve both over HTTPS. The local run
command is HTTP-only and is not an HTTPS deployment. `.env.example` and
`frontend/.env.example` are templates, not host configuration.

Render free services have limited memory and ephemeral storage. The index must
be downloaded after each fresh instance/deployment; cold-start time, Chroma
memory use, SSE proxy behavior, Gemini access, and overall cost still require
live verification. Do not claim a working deployment until `/api/health`,
`/api/catalog`, and a live cited chat have been checked.

Feedback persistence and server-side chat-history storage are not provided;
the browser sends prior messages with each follow-up request.

Offline checks (no Google requests and no Chroma access):

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m unittest ingestion.tests.test_embed_store -v
```
