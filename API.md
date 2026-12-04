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

- `GET /api/health` — fast liveness check returning `{"status":"ok"}` without
  loading the textbook index or contacting providers. Use this for the Render
  service health-check path.
- `GET /api/ready` — checks whether the Chroma collection is available and
  non-empty and whether the Gemini API key is configured. Returns `200` when
  ready or `503` with individual check details otherwise.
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
- `POST /api/questions/split` — accepts `question` (1–2,000 non-whitespace
  characters) and `ui_language` (`en` or `mn`). The configured Gemini model
  returns the original input as a single item when it identifies one question,
  or separates the text into its original questions in order. More than 10
  questions are rejected with `400` and `code:"too_many_questions"`; malformed
  model output is not treated as a successful split. This extra model call
  adds latency and provider usage to each new Textbook-mode submission.
- `POST /api/chat` — accepts `chat_id`, `grade`, `subject_id`, `question`,
  optional `system_prompt` (up to 2,000 characters) and
  `answer_instructions` (up to 1,000 characters), `history` (only the latest
  ten messages are forwarded), `ui_language`, and
  `mode` (`textbook`, `general`, or `page_explain`; default `textbook`).
  Custom prompts are treated as user preferences subordinate to the tutor's
  accuracy, retrieval, and citation rules. Submission instructions apply to
  each answer generated from a multi-question request.
  Textbook answers are instructed to synthesize relevant excerpts in original
  wording rather than reproduce or reorder chunks, and to use the exact
  supplied `[n]` citation markers for supported claims.
  `page_explain` additionally requires a positive integer `page_start`; optional
  `page_end` defaults to the start page. The inclusive range is limited to 20
  pages. It resolves the same selected grade/subject/book as Textbook mode,
  loads only indexed chunks whose Medle reader page ranges overlap the
  requested range, and attaches only images from those chunks that are inside
  the requested page range. Earlier chat messages are not included in
  page-explanation generation. It does not interpret page numbers in free-form
  question text. Page explanations use the regular source citations
  and answer validation; if no matching page chunks exist, the API returns
  `not_found`.
  When the current question and recent chat history do not identify a topic,
  the tutor returns one concise clarification question instead of guessing.
  In textbook mode, empty retrieval is checked by the chat model to distinguish
  an unclear request from a clear question unsupported by the retrieved book;
  empty page-explanation ranges remain `not_found`.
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
- `POST /api/document-chat` — accepts a multipart `file` (PDF), `chat_id`,
  `question` (1–2,000 characters), optional JSON-encoded `history`,
  `ui_language`, `system_prompt`, and `answer_instructions`. Optional
  `document_page_start` and `document_page_end` select an inclusive range of
  physical PDF pages. The upload is limited to 10 MiB and 60 pages. The API
  extracts selectable text with pypdf and, when a range is selected, sends only
  that page subset and its text to Gemini. Otherwise it sends the original PDF.
  This lets the model inspect diagrams and photos while keeping out-of-range
  pages out of context. It is instructed to answer each question or activity
  separately and in order, keep answers compact unless the worksheet requires
  more, and cite the supplied `[n]` source markers. Returned PDF sources are
  limited to markers actually cited in the answer and identify their original
  physical PDF page with `source_type:"uploaded_document"`.
  This PDF-only behavior remains the default. To answer from a selected
  textbook instead, send `document_use_textbook=true` with `grade`, `subject_id`,
  and optional `source_limit` (3–15). The API extracts individual tasks from the
  selected PDF pages, embeds each task with the corpus-compatible query
  embedding settings, and retrieves passages filtered to that grade, subject,
  and book. Gemini receives the worksheet for its tasks and diagrams plus the
  retrieved textbook passages and associated images. In this opt-in mode, only
  cited textbook sources are returned; worksheet PDF pages are never answer
  citations. If the selected book does not support a task, the model is
  instructed to say so rather than answer from general knowledge.
  The streamed response uses the same `status`, `sources`, `delta`, and `done`
  events as `/api/chat`.
  Uploads are read and processed in memory for the request only; the API does
  not write them to server-side chat history. They are transmitted to the
  configured Gemini provider. Scanned-only PDFs may still be read visually by
  Gemini, but the selectable-text excerpt for those pages will be empty.

Chat errors use `invalid`, `rate_limited` (with `retry_after` seconds), or
`server`. The document upload route additionally returns `document_invalid`,
`document_encrypted`, `document_too_large`, `document_too_many_pages`, or
`document_text_too_large`, or `document_page_range_invalid` for invalid,
password-protected, oversized, over-page-limit, excessive-text, or out-of-range
uploads. The question-splitting route also
uses `too_many_questions` for the 10-question cap and may return `502` if the
provider returns an unusable split.
`API_CORS_ORIGINS` is a comma-separated allowlist; by default it permits the
Vite development origins `http://localhost:5173` and
`http://127.0.0.1:5173`. Configure the frontend's `VITE_API_BASE_URL` for the
API origin in its environment; do not bake credentials into browser code.

## Render deployment

Render is the selected host, but the preview service is not deployed yet.
Create a Python Web Service from the `experiments/tutor-capabilities` branch with:

```text
Build command: pip install -r requirements.txt
Start command: uvicorn tutor_api.main:app --host 0.0.0.0 --port $PORT
Health check path: /api/health
```

Create a Supabase Free project and a private Storage bucket (do not enable
public access). Supabase limits Free-plan files to 50 MB, so the larger ZIPs
must be split before uploading; see [Storage upload
limits](https://supabase.com/docs/guides/storage/uploads/file-limits). From the
project root, run:

```sh
.venv/bin/python upload_supabase_data.py
```

The script uses the existing Chroma ZIP and textbook data directories, creates
temporary ZIPs for the catalog and images, splits all three into 40 MiB parts,
uploads them with S3, then writes a small manifest for each archive. The API
reassembles each archive at startup and checks its SHA-256 digest before
extracting. The script prompts for the endpoint, region, bucket, and access
keys; key input is hidden. It does not write credentials to disk. If the source
directories are elsewhere, pass `--chroma-zip`, `--catalog-dir`, or
`--images-dir`.

On the project's Storage S3 configuration page, generate S3 access keys and
copy the endpoint and region. Supabase documents this under
[S3 authentication](https://supabase.com/docs/guides/storage/s3/authentication).
The uploader uses the direct storage endpoint and path-style S3 requests.

At startup, the API downloads and safely unpacks the archive parts into the
default Chroma, catalog, and image paths. Object keys can be overridden with
`DATA_CHROMA_OBJECT_KEY`, `DATA_CATALOG_OBJECT_KEY`, and `DATA_IMAGES_OBJECT_KEY`.
On Render, set `DATA_STORAGE_REQUIRED=true` and add
`DATA_STORAGE_ENDPOINT_URL`, `DATA_STORAGE_REGION`,
`DATA_STORAGE_ACCESS_KEY_ID`, `DATA_STORAGE_SECRET_ACCESS_KEY`, and
`DATA_STORAGE_BUCKET_NAME` as environment variables. Supabase S3 access keys
grant broad access across buckets and bypass Storage RLS, so keep them only in
Render's server-side environment; never put them in GitHub or browser code.
Local development skips this step when external storage is not configured.
Supabase's [Free plan](https://supabase.com/pricing) currently lists 1 GB of
file storage and 5 GB of egress; the data fits in the storage allowance, but
repeated Render cold starts use egress. The uploader keeps every part below
the 50 MB file limit. Free projects may pause after a week of inactivity.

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
