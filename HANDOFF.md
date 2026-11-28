# Mongolian AI Tutor Handoff

## Current checkpoint — 2026-11-28

Use this section for current status. Earlier workflow notes below are
historical context and do not override these facts.

- Chunk repair produced 9,522 JSON files: 9,463 with non-empty text and 59
  image-only; no blank/no-image generated artifacts remain. The image-only
  chunks reference 64 source images; the text-only collection has 0 image
  vectors.
- The repair removed 104 previously generated blank chunks.
- Eleven pages use deterministic boundary fallbacks, producing 220 chunks.
  The fallback records preserve the page content and images but are not
  model-approved semantic boundaries.
- 246 previously generated chunk texts were corrected.
- Latest verified checks: 19 chunk tests passed; 24 API/UI Python tests
  passed; 13 frontend tests passed; the Vite no-write build passed.
- `git diff --check` passed for the project changes on 2026-11-28.
- A Streamlit local UI, a separate React/Vite browser frontend, and a
  FastAPI backend are present. Their code presence does not establish a
  current, quality-validated live tutor flow.
- The primary `full_corpus_text_chunks_embedding_2` collection is verified
  current: 9,463 text IDs have exact source/document/metadata/input digests;
  all 3,072-D vectors are finite and digest-verified. Its effective records
  include 8,972 persisted IDs and 491 queue-only IDs (including 240 queued
  replacements).
- The saved copy at
  `books timeline/Embedded files/chroma_full_corpus_gemini_embedding_2` has
  been verified equal to the primary across its six-file tree, including
  9,463 IDs/documents/digests and 3,072-D vectors. The primary was unchanged
  during the sync.
- Historical Gemini boundary requests were made. The index-repair attempt
  made no provider calls and no writes.

## Project

Mongolian-language AI tutor for Grades 10–11 using Mongolia’s national
textbooks. The project includes a page downloader, text splitting, boundary
detection, chunk building, text embedding and retrieval code, a local
Streamlit UI, and separate React/Vite plus FastAPI browser/API components.
Public deployment and live quality validation remain future work.

The project referenced a public deadline of November 21, 2026, which has
passed. The user is a beginner/early-intermediate Python learner and wants to
write the code themselves. The coding assistant should explain short core
logic, not replace the user's coding work.

## Environment

- Mac M1
- Project:
  `/Users/Robot/Desktop/Hackathons/STEM2CONNECTAI`
- Public repository:
  `eutdy2412/STEM2CONNECTAI`
- Verified worktree: branch `boundary-ai`, commit `c83428c`
- Private source data:
  `books timeline/`
- Original text and page images:
  `books timeline/Extracted raw files/`
- Generated SaT sections:
  `books timeline/SaT filtered files/`
- Chunk data:
  `books timeline/Chunked files/`
- Embedding data:
  `books timeline/Embedded files/`

## Completed work

### Downloader

- Medle GraphQL extractor supports Grades 10 and 11.
- It retrieves 12 selected non-Informatics books.
- It groups topic records by physical page number.
- It downloads/reuses PNG and JPEG images.
- It records image counts, status, URLs, paths, and errors.
- A separate missing-page recovery script was created.
- The missing Grade 10 pages returned no data from Medle.
- Grade 10 Social Studies `page_500.json` is false and must be skipped.

### Page validation

- `ingestion/stages/validate_pages.py` audits raw page manifests.
- It validates fields, types, image counts, relationships, image signatures,
  filenames, UTF-8, JSON structure, and source values.
- It collects audit errors and writes `ingestion/logs/validation_errors.json`.
- Its current audit checked 1,650 page manifests with 0 errors.
- Do not confuse this downloader audit with later-stage test suites.

### SaT splitting

- `ingestion/stages/make_sections.py` is in the `ingestion/stages` folder.
- It uses `wtpsplit.SaT("sat-3l-sm")`.
- It uses UTF-8 and preserves exact source text.
- It uses 300 characters as the maximum section size.
- It splits only sentences longer than 300 characters.
- A 40-character overlap is used only for long-sentence chunks.
- Fragments shorter than 40 characters are merged forward.
- A final short fragment is merged backward.
- It writes a test JSON with sections, original text, offsets, and overlap
  metadata.
- Raw `sat_sentences` is not stored in the final production section JSON.

Verified:

- complete Physics subject tests passed;
- text-only, mixed text/image, random, and question-only page tests passed;
- staged one-page/chapter/book tests passed;
- all-12-book SaT production processed:
  - 1,649 available pages;
  - 1,579 text pages;
  - 70 image-only/empty pages skipped;
  - 27,266 sections;
  - 2,911,995 characters;
  - 0 text-loss failures.

Generated output is under `books timeline/SaT filtered files/`.

  A size audit of the saved sections found a maximum of 300 characters; no source
  section exceeds the 1,500-character RAG chunk limit. The largest observed
  4,145-character chunk contained 50 sections, so that issue was boundary grouping,
  not SaT producing an oversized section. No SaT code change was needed.

### Boundary demo

The `boundary-ai` workspace contains:

- `ingestion/stages/detect_boundaries.py`
- `ingestion/tests/test_boundaries.py`
- `ingestion/prompts/boundary_detection.txt`

It:

- requests RAG-focused boundaries and image assignments with a structured JSON
  response;
- targets 600-1,200 characters and caps multi-section chunks at 1,500 characters;
- adds local boundaries between existing sections when Gemini groups text beyond
  the cap;
- keeps a single source section over the cap intact and warns during chunk building;
- sends image IDs and attached image bytes to Gemini, not local image paths;
- checks section IDs and boundaries;
- checks image IDs and assignments;
- supports shared images and standalone image sections;
- retries invalid output twice;
- writes fallback failures to JSONL;
- uses a deterministic fallback;
- calls Gemini 3.5 Flash-Lite through the Interactions `v1beta` REST endpoint
  because this request includes inline image input;
- sends page text and inline image bytes, with JSON-schema output;
- disables server-side interaction storage;
- reads the API key without printing or logging it;
- has a one-page runner at `ingestion/stages/run_boundaries.py`;
- maps the source manifest's `books/...` image paths to the private raw-files
  folder when needed;
- An earlier boundary/chunk/runner test run reported 40 passes; that is a
  historical milestone. Use the latest verified test results in the current
  checkpoint above for current status.

Batch status:

- 11 pages are currently recorded as deterministic fallbacks; their 220
  chunks include 186 non-empty text chunks and 34 image-only chunks.
- A controlled retry of the formerly problematic page succeeded. Older
  partial-batch counts below this section are historical and are superseded
  by the current fallback/chunk inventory above.

### Chunk builder demo

The chunk-building implementation is present in the current project:

- `ingestion/stages/build_chunks.py`
- `ingestion/tests/test_chunks.py`

It:

- joins sections according to boundary specifications;
- applies the 1,500-character cap at section boundaries for Gemini boundary
  documents;
- creates deterministic chunk IDs;
- preserves source text slices;
- validates duplicate/missing/extra sections;
- supports shared image IDs;
- supports image-only chunks;
- warns rather than truncating when one source section itself exceeds the cap;
- had prior synthetic and real-page assembly checks; see the current test
  report above for the latest suite summary.

## Git and branch state

Verified commits:

- `61945930` source improvements and page validation.
- `ddbf108` SaT section production stage.

Local branches:

- `main`
- `sat-section-splitting`
- `grade-test`
- `li-test`
- `boundary-ai`
- `chunk-builder`

`boundary-ai`, `chunk-builder`, and `sat-section-splitting` currently point to
the same commit. Earlier branch/commit notes are a historical snapshot; inspect current Git
status before relying on them.

Before more work:

1. Decide whether to keep the demo files.
2. Commit boundary work only to `boundary-ai`.
3. Commit chunk work only to `chunk-builder`.
4. Merge or rewrite the current demo code to use one final format.
5. Do not merge without tests and user review.

## Selected architecture

### AI roles

- Boundary detection: Gemini 3.5 Flash-Lite through the Interactions REST API.
- Default embeddings: Gemini Embedding 2 text mode; multimodal embedding is
  opt-in and has not produced vectors.
- Tutor: FastAPI generation code uses a configured chat-model setting; live
  exact chat model ID and live model quality remain unverified.
- Voyage is excluded.
- The chosen models need real Mongolian retrieval and STEM tests.

### UI

- Streamlit for the existing local app (`app.py`).
- React/Vite for the separate browser frontend (`frontend/`), which uses the
  FastAPI service in `tutor_api/`.
- Streamlit Community Cloud or Cloud Run are candidates for hosting.
- GKE and Firebase are deferred/not required.
- Cloud Storage is not required in the simplest design.
- A public custom/domain service may be used later if provided by the
  hackathon.

### Deployment and data

- Original page images stay on the user's local machine.
- Original page text and full manifests stay out of public storage unless
  permitted.
- Public GitHub may contain embeddings, chunk IDs, grade/subject/page metadata,
  permitted safe text, and public source URLs.
- Public source URLs point to Medle/econtent and may be sent to users.
- The Gemini API key stays in Streamlit secrets or a server secret.
- `.streamlit/secrets.toml` must be gitignored.

## Legal/copyright assumption

The user reported that they consulted a lawyer. The lawyer reportedly said use
may be acceptable if:

- no full book is distributed; and
- use is non-commercial/no financial profit.

This is reported advice, not an independent legal determination. The exact
scope, sources, text excerpts, images, public embeddings, jurisdiction, and
commercialization status should be confirmed in writing by the lawyer before
public release.

## API setup

One Gemini API key may be sufficient for:

- Gemini 3.5 Flash-Lite boundary/chunk calls;
- Gemini Embedding 2 calls;
- Tutor calls after the exact chat model ID is verified and set.

Local secrets:

```toml
GEMINI_API_KEY = "your-key"
```

For local use, add the key to `~/.streamlit/secrets.toml` or the project
`.streamlit/secrets.toml`; `.streamlit/secrets.toml.example` is a safe template,
and the real project file is gitignored. The boundary stage also accepts the
`GEMINI_API_KEY` environment variable.

For Streamlit Community Cloud, enter the key in that app's Secrets settings.
Local secret files are not uploaded to Cloud. The key stays server-side; never
put it in source, browser code, logs, GitHub, or screenshots.

The boundary API currently uses Python's standard-library HTTP client, so it
does not add an SDK dependency. The active Pylance interpreter is Python 3.9.6.
The Streamlit app exists. The browser-facing React/Vite frontend and FastAPI
service are separate implementations; neither code presence nor local API
checks establish current full-corpus retrieval quality. No hosted deployment
is established by this handoff.

To test one image-bearing Physics page after setting the local key, run from
the project root:

```shell
python3 -m ingestion.stages.run_boundaries \
  "books timeline/SaT filtered files/10rangi/Физик/page_005.json" \
  "books timeline/Extracted raw files/10rangi/Физик/page_005.json"
```

By default this writes to the corresponding page under
`books timeline/Boundary files/`. It refuses to overwrite an existing output
unless `--overwrite` is supplied.

No other API is required for the hackathon prototype.

No Secret Manager, Cloud Storage, Firebase, GKE, Cloud SQL, Cloud Build,
Artifact Registry, Groq, Voyage, or Cohere setup is required.

Streamlit Community Cloud or another free Streamlit host may be used to keep
the app accessible after the local machine is inactive, subject to the hosting
provider's free limits and the project data rules.

## Cost estimates

Historical Gemini 3.5 Flash-Lite boundary/chunk pricing:

- $0.30 per million input tokens;
- $2.50 per million output tokens;
- Batch input $0.15;
- Batch output $1.25.

Gemini Embedding 2:

- $0.20 per million text tokens;
- $0.00012 per image;
- Batch text $0.10 per million;
- Batch image $0.00006 per image.

Complete 12-book estimates:

- boundary/chunking: about $0.78–$1.72;
- embedding: about $0.30–$0.61;
- tutor testing: about $1–$5;
- practical complete API budget: about $3–$10;
- safe budget: about $15.

## Known user preferences

- The user writes the code.
- The assistant should explain core logic in short concrete paragraphs.
- The assistant should not provide complete fixes without being asked.
- Ask before changing or creating project files.
- Use simple Python structures and basic loops.
- Prefer existing style and variable naming.
- Copy the user's writing style for beginner explanations.
- Use `# ! Stage` comments in execution order.
- Use `# ?` for explanatory comments.
- Keep mistakes and learning logs.
- Commit only after working, reviewed stages.

## Current next actions

1. Before live validation, confirm the server-side Gemini key, configured chat
   model, and billing/quota; historical Gemini boundary calls have already
   occurred.
2. Run real Mongolian end-to-end questions through the React/Vite and FastAPI
   path using the current synced text index. Review retrieved source
   correctness, answer grounding, citations, and no-source behavior; retrieval
   and answer quality remain unverified until these checks pass.
3. Review the semantic quality of the 11 deterministic-fallback pages; their
   content and images are preserved, but their boundaries are not
   model-approved.
4. Decide whether to connect the separate Streamlit UI adapter, which
   currently remains disconnected.
5. Decide separately whether image-based retrieval is needed. A multimodal
   index is optional: none exists, and it should be authorized and evaluated
   only if image retrieval is required; the 59 image-only chunks reference 64
   source images, but the current text collection has zero image vectors.
6. Confirm the permitted data-sharing scope before any hosting or public
   deployment.
