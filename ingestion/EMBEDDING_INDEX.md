# Text and multimodal embedding

`stages/embed_store.py` reads the finalized, individual chunk JSON files written
by `stages/build_chunks.py`. The default `text` mode sends a formatted input
containing title context and chunk text to the configured Google Gen AI
embedding model. It retains existing text-only behavior: local image files are
not read or sent, and empty-text chunks are skipped.

The explicit opt-in `multimodal` mode reads each chunk's local images and sends
their bytes together with available title/text context in one Gemini Embedding 2
request. Image-only chunks are supported. Only PNG and JPEG data are accepted,
and each request may contain at most six images. Pillow validates the actual
image format and fully decodes each image locally; corrupt or truncated files,
as well as unavailable, unreadable, or unsupported images, fail with the
affected chunk identified rather than being dropped. Paths are resolved
relative to the project root (or the explicit `image_root` argument for Python
callers), checked to remain within that root, and are never stored in Chroma
metadata. Safe image IDs and image-content digests are stored so image changes
invalidate resume checks.
Filesystem failures identify the chunk file and stable chunk ID without
echoing the local image path in CLI errors.

## Configuration and dependencies

The repository plan selects Gemini Embedding 2 (`gemini-embedding-2`) and the
Google Gen AI Python SDK, but does not establish an API version for embedding
requests. Therefore the provider, exact model ID, and API version are required
CLI options rather than implicit defaults. The selected settings are recorded
on the Chroma collection, including its mode and document/query input formats.

Text-mode documents use `title: ... | text: ...`; the title uses subject and
grade when available and falls back to `none`. The original chunk text, rather
than the formatted input, is stored as the Chroma document. Text-mode questions
use `task: question answering | query: ...`.

Multimodal document requests use a single text part (when available) and the
actual image parts; document text does not receive a task instruction. Queries
for that collection use the documented `task: search result | query: ...`
format. Both modes use the same configured model and dimension, but their
collection metadata records different `embedding_mode`, document-format, and
query-format values. A collection configured in one mode cannot be opened in
the other mode. Keep multimodal vectors in a separately named collection; do
not point multimodal indexing at the existing text-only collection
`full_corpus_text_chunks_embedding_2` or its persist directory. This feature
does not modify or reindex that existing index. Performing any actual
re-embedding remains a separate, explicitly authorized operation.

Gemini Embedding 2 does not use a `task_type` config field; query task
instructions belong in the query text input.

The runtime packages `google-genai`, `chromadb`, and Pillow are pinned in
`requirements.txt`. Pillow 11.3.0's package metadata supports Python 3.9 and
newer; it validates and decodes local multimodal images. Install the declared
dependencies in the project's chosen Python environment before persistent
indexing. The Gemini key is read with the existing `GEMINI_API_KEY` secret
helper; it is never printed. Tests use an in-memory Chroma substitute and fake
embedding responses, so they require neither a key, a Chroma database, nor
network access.

## Text-only usage

From the project root, after reviewing the selected model ID and API version:

```sh
.venv/bin/python -m ingestion.stages.embed_store \
  --chunks "books timeline/Chunked files/complete_corpus" \
  --persist ingestion/data/chroma_full_corpus_gemini_embedding_2 \
  --collection full_corpus_text_chunks_embedding_2 \
  --workers 4 \
  --requests-per-minute 60 \
  --provider google-genai \
  --model gemini-embedding-2 \
  --api-version v1beta
```

The current source contains 9,463 non-empty text chunks and 59 image-only
chunks (9,522 JSON files total). There are no empty chunks without images.
Image-only chunks are skipped in text mode. Use `.venv/bin/python`; do not
start a second indexing process against the existing collection. The
configured limit is a rolling-window cap; `--workers` bounds simultaneous
chunk requests, while each request still embeds exactly one chunk. Use
`--request-interval-seconds` only when extra spacing below the RPM cap is
desired.

### Current full-corpus index status

The primary `full_corpus_text_chunks_embedding_2` collection is independently
verified current: all 9,463 text IDs match exact source, document, metadata,
and input digests. Its 3,072-dimensional vectors are finite and
digest-verified. The effective collection includes 8,972 persisted IDs and
491 queue-only IDs, including 240 queued replacements. It is text-only and
contains zero image embeddings. The 59 image-only chunks reference 64 source
images.

The saved copy at
`books timeline/Embedded files/chroma_full_corpus_gemini_embedding_2` has been
verified equal to the primary across its six-file tree, including 9,463
IDs/documents/digests and 3,072-D vectors. The primary was unchanged during
the sync. The index-repair attempt made no provider calls and no writes. The
primary index integrity check does not establish retrieval or answer quality.

The repaired chunk inventory is 9,522 JSON files: 9,463 text chunks and 59
image-only chunks referencing 64 source images. It contains no blank chunks
and no image embeddings. The repair removed 104 blank chunks. Eleven pages use
deterministic fallbacks for 220 chunks; review those semantic boundaries
before changing their fallback status. A multimodal index is not needed unless
image-based retrieval is separately authorized and evaluated.

## Multimodal usage

Multimodal indexing is deliberately opt-in and should use a new collection and
persist directory, for example:

```sh
.venv/bin/python -m ingestion.stages.embed_store \
  --mode multimodal \
  --chunks "books timeline/Chunked files/complete_corpus" \
  --persist ingestion/data/chroma_full_corpus_gemini_embedding_2_multimodal \
  --collection full_corpus_multimodal_chunks_embedding_2 \
  --provider google-genai \
  --model gemini-embedding-2 \
  --api-version v1beta
```

Review the inputs and obtain authorization before running this command: it
performs real provider calls and writes a new Chroma index.

## Resume and safety

The index is resumable: an existing ID is skipped only when its source
metadata, stored document, and stored vector all validate. Changed content,
metadata, a missing/invalid vector, or a vector digest mismatch causes the
chunk to be re-embedded and upserted under the same stable `chunk_id`. In
multimodal mode, image-content digests and the combined input digest are also
validated, so changed image bytes trigger re-embedding. The collection records
its validated embedding dimension; it is inferred from existing valid vectors
for legacy collections and checked for every new or resumed record. New vectors
receive a digest. A legacy record without a vector digest is validated for
shape and finite, non-zero values, then its digest is backfilled without
re-embedding. A same-dimension corruption in a legacy vector cannot be detected
retroactively without a previous digest.

Each chunk is stored immediately by the coordinator thread, so completed work
survives a later failure; embedding workers never write to Chroma. Requests use
a true rolling-window RPM limiter and at most three attempts for transient
429/5xx/network failures. Retry-After hints are honored up to 60 seconds, and a
recognized daily-quota exhaustion stops without retrying. On failure, new work
stops, active requests are collected safely, and all failed chunk IDs are
reported. CLI diagnostics include only a sanitized exception class, numeric
provider status/code when available, and chunk/file/count context; raw provider
messages, URLs, response bodies, credentials, and local image paths are not
printed. Progress reports processed files, indexed/resumed vectors, digest
backfills, empty-text files, API requests, retries, and rate-limiter waits.
Text, grade, subject, book/page identifiers, section/image IDs, source URLs,
and content/input/vector digests are stored as metadata. Local image paths are
deliberately excluded.

No live API request or Chroma access is made by the offline tests.
