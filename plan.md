# Mongolian Tutor Ingestion Pipeline — Historical Plan and Current Architecture

> **Status note (2026-11-28):** The sections below preserve the original
> planning artifact; proposed/future wording is not a statement of current
> status. Current implementation uses Gemini for boundary detection, a
> text-only default embedding/index path, and an opt-in multimodal embedding
> mode. The primary full-corpus text collection is verified current: 9,463
> text IDs, exact source/document/metadata/input digests, and finite,
> digest-verified 3,072-dimensional vectors. Its effective set includes 8,972
> persisted IDs and 491 queue-only IDs (including 240 queued replacements).
> The saved copy at
> `books timeline/Embedded files/chroma_full_corpus_gemini_embedding_2` has
> been verified equal to the primary across its six-file tree, including
> 9,463 IDs/documents/digests and 3,072-D vectors; the primary was unchanged
> during the sync. No multimodal vectors exist. The chunk source has 9,522
> JSON files: 9,463 non-empty text chunks and 59 image-only chunks referencing
> 64 source images. No blank chunks remain; 104 blanks were removed.
>
> The project has a local Streamlit UI (`app.py`/`tutor_app/`), a separate
> React/Vite browser frontend (`frontend/`), and a FastAPI service
> (`tutor_api/`). The Streamlit adapter is disconnected; the React/API code
> exists, but live retrieval/answer quality is not verified. Historical
> Gemini boundary requests were made; the index-repair attempt made no
> provider calls and no writes.

## Scope and choices

- Build only the ingestion pipeline. No user-facing retrieval or tutor-answer generation.
- Read the existing `books/` folder and skip Informatics. Support PNG and JPEG.
- Preserve pages with images but no extracted text. Do not invent text or run OCR/image extraction.
- Send the actual original image files and page text to a multimodal boundary AI. It returns IDs and boundary/image grouping information only, never textbook wording.
- Use a multimodal embedding model for finalized text/image chunks.
- Store chunk vectors in ChromaDB. Keep source images and generated data in a separate private GitHub data repository, not the public code repository. The web backend will load that private data using a server-only read credential; browser code gets neither that credential nor direct database access.
- Preserve original source image URLs with each image. The web app should return selected source URLs to the user, not local paths into the private data directory. This exposes only the selected source URL, not direct access to the private database.
- Add Stage 5 test-only Chroma queries for four real-page cases. This is an evaluation check, not a retrieval application or RAG feature.
- User writes and learns the code. Before each coding stage, explain the concepts simply, link official documentation and a YouTube tutorial, then guide the user. Ask before changing project files. Stop after each verified stage for user review and a Git checkpoint.

## Original model choices and operational limits (historical)

- **Pre-splitting:** SaT (`segment-any-text/sat-3l-sm`) may find Mongolian sentence boundaries before grouping text into small sections. Its model card lists Mongolian (`mn`), but it is a sentence segmenter, not a semantic topic-boundary model. Test Mongolian punctuation and STEM formula pages before scaling.
- **Multimodal boundary model:** The original plan proposed GroqCloud's vision-capable `qwen/qwen3.8-27b`. That proposal was superseded: the current `detect_boundaries.py` uses Gemini 3.5 Flash-Lite through the Interactions `v1beta` REST endpoint with inline image input.
- **Estimated volume:** The existing image set has 4,099 files. Removing 272 Grade 10 Informatics images leaves about 3,827. Sending each image once requires at least 1,276 image-bearing requests when packed three per request; page-aligned requests, overlap, more-than-three-image pages, and retries increase this.
- **Rough historical image-input estimate:** 3,827 × 2,048 = about 7.84 million image input tokens. The estimate used the pricing and limits quoted for the original Groq candidate; it is not a current estimate for Gemini.
- **Embedding (current implementation):** `ingestion/stages/embed_store.py` defaults to resumable text-only Gemini Embedding 2 indexing and skips empty-text/image-only chunks. An explicit opt-in multimodal mode is implemented for a separately named collection, but no multimodal vectors exist. The primary text collection and saved `Embedded files` copy are integrity-verified equal. Index integrity alone does not establish retrieval quality.
- **Privacy:** Boundary processing has sent textbook text and image payloads to Gemini. Default embedding mode sends chunk text; the optional multimodal embedding mode sends image bytes as well. Confirm that any further API processing is covered by the user's permissions and data-handling expectations. Keep API keys in environment variables or the existing secrets helper.

## Folder structure

```text
ingestion/
  stages/
    validate_pages.py
    make_sections.py
    detect_boundaries.py
    build_chunks.py
    embed_store.py
    make_book_manifests.py
  prompts/
    boundary_detection.txt
    tutor_system_template.txt
  tests/
    test_page_cases.py
    test_embed_store.py
  logs/
  data/
    pages/
    sections/
    boundaries/
    chunks/
    chroma/
    manifests/
```

Folder names have no numeric prefixes. The existing ignored `books/` folder is read-only input. Generated data lives under `ingestion/data/` and is kept out of the public repo. Use paths relative to a configured data root, not absolute paths tied to one computer, so the private data bundle can be loaded on a web server.

ChromaDB's `PersistentClient` saves a local database folder and reloads it when the application starts. Chroma stores vectors and records, not the original image files. The original book images must remain available alongside the private data bundle. The chunk JSON keeps the image-to-chunk path mapping; Chroma metadata is not used to decide image semantics or chunk boundaries. Test search results by chunk ID, then resolve the original images from the chunk JSON.

GitHub is version control/file storage, not a live database host. GitHub warns on individual files above 50 MiB and blocks files above 100 MiB; it recommends repositories remain small (ideally under 1 GB). Store the Chroma folder, chunk records, and original image files in the separate private data repo if they fit. At deployment, the web backend downloads/clones that repository with a read-only credential stored as a hosting-platform secret, then opens Chroma from a private server-side path. The browser never receives the credential or a direct Chroma connection. If the private data repo exceeds GitHub limits or becomes inconvenient to clone, use a private persistent server disk or hosted Chroma instead.

## Stage inputs and outputs

1. **Validate pages**
   - Input: existing per-page JSON files under `books/{grade}rangi/{subject}/`.
   - Output: one UTF-8 JSON file per page under `ingestion/data/pages/{grade}rangi/{subject}/`, mirroring the source folders and retaining all original fields, including text, book ID, grade, subject, page number, source link, and image paths/URLs. This makes page-by-page inspection and resume straightforward.
   - Verify image existence and PNG/JPEG format. Empty text is valid on image-only pages.

2. **Make sections**
   - Input: `data/pages/`.
   - Use SaT sentence boundaries and group sentences into bounded sections, preserving exact source text/order. Tune section size on a real textbook page.
   - Output: ordered text sections with stable IDs plus page image IDs. Record actual image order/page only; current manifests do not contain captions or layout positions.

   Example section:
   ```json
   {"section_id":"b258_p012_s03","text":"...","book_id":"258","grade":"10","subject":"Физик","page":12}
   ```

3. **Detect boundaries and image groups**
   - Input: ordered sections plus the original image bytes associated with their pages, in overlapping windows sized for model limits.
   - The multimodal AI examines the original images and text. Do not call OCR, captioning, image-cropping, or other image-extraction tools to classify images.
   - Output strict JSON containing text boundary section IDs and image assignments to chunk groups, including standalone image-only groups. It may return IDs/markers, not source text or generated captions. One image may be assigned to multiple chunk groups.
   - Validate schema/JSON, IDs, boundary order, image references, and exact section coverage. Retry invalid/transient responses a bounded number of times, then use a deterministic fallback that preserves all original sections and images. Save each successful window so restart does not resend it.

   Example response:
   ```json
   {
     "text_boundaries_after": ["b258_p012_s03"],
     "chunk_groups": [
       {"section_ids": ["b258_p012_s01", "b258_p012_s02", "b258_p012_s03"], "image_ids": ["b258_p012_i01"], "image_only": false},
       {"section_ids": [], "image_ids": ["b258_p012_i02"], "image_only": true}
     ]
   }
   ```

4. **Build chunks**
   - Input: original sections and validated boundary/group IDs.
   - Python joins the original text sections, creates chunk IDs, and attaches the original image paths indicated by the AI. No AI-generated book text is used. Image-only groups get an empty text field and a source image.
   - Output: UTF-8 JSONL under `data/chunks/`, with chunk ID, source text, book ID, grade, subject, page range, original local image paths for processing, and original source URLs for later display.

   Example:
   ```json
   {"chunk_id":"b258_p012_c02","text":"...","book_id":"258","grade":"10","subject":"Физик","page_start":12,"page_end":13,"image_paths":["books/10rangi/Физик/012_01.png"],"image_urls":["https://cdn.esis.edu.mn/econtent/.../012_01.png"]}
   ```

5. **Embed and store chunks**
   - Input: individual JSON files in `ingestion/data/chunks/`.
   - Default text mode embeds each non-empty chunk `text` with the explicitly configured Google Gen AI provider, model, and API version; image-only chunks are skipped. The implemented multimodal mode is opt-in and must use its own collection. The current corpus has no multimodal vectors. Store vectors, stable chunk IDs, chunk documents, and useful source metadata in persistent Chroma. Local image paths are not copied to Chroma.
   - Existing chunks with matching text and metadata are resumed; changed chunks are re-embedded and upserted. Collection metadata records the exact provider/model/version to use for future text question embeddings.
   - Offline tests use fake embedding and collection implementations. Before any real embedding run, verify the selected model/API version and permissions. This stage does not implement retrieval evaluation or a user-facing RAG feature.

6. **Create each book manifest**
   - Input: validated pages/chunks, source links, and the tutor prompt template.
   - Output: one UTF-8 JSON file per book under `data/manifests/`, including book ID, grade, subject, page source links, original image URLs to return when selected, private local image paths for server-side processing, and the tutor system-prompt template text.
   - Validate required fields, UTF-8, relative paths, and that prompt text is included. Store the template only; do not call a tutor model.

## Libraries

- Python standard library: `json`, `pathlib`, `logging`, `os`, `base64`.
- `wtpsplit`: SaT sentence segmentation.
- `groq`: historical proposal only; it is not used by the current boundary implementation.
- `google-genai`: Gemini Embedding 2 text vectors for the current indexing stage.
- `chromadb`: persistent vector storage.
- Add each dependency only at the stage that needs it. Store Groq and Gemini keys in environment variables, never in source or committed data.

## Test order and checkpoints

- Use real files from `books/`, starting with one text+image page and one image-only page; the Stage 5 evaluation also finds text-only, related-image, and unrelated-image pages if present.
- Run one page, one chapter, one book, then all included books. Use test results to inspect text preservation, chunk/image assignment, embedding creation, Chroma persistence, test-query results, and image path resolution.
- Log per-item failures, skip completed work on restart, and do not resend successful images/windows unnecessarily.
- Before each coding stage, teach the concepts, link an official doc and a YouTube tutorial, explain the logic, and guide the user to write the code.
- Stop after each verified stage for review and a Git checkpoint; do not commit automatically.
