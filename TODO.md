# Mongolian AI Tutor - Todo

## Current agenda

### Completed

- [x] Downloader: all 12 selected non-Informatics books were downloaded.
- [x] Select 12 books.
- [x] Page audit.
- [x] SaT processing and checks for all 12 books.
- [x] One-page output.
- [x] Source code committed.
- [x] Working splitter moved to `ingestion/stages/make_sections.py`.
- [x] Splitter stage committed as `ddbf108`.
- [x] Boundary detection, chunk building, and text-embedding stages exist.
- [x] Tutor API and both UI implementations exist: Streamlit `app.py` and
  React/Vite `frontend/` backed by FastAPI `tutor_api/`.
- [x] Latest verified checks: 19 chunk tests; 24 API/UI Python tests; 13
  frontend tests; Vite no-write build. All passed.
- [x] Chunk repair inventory: 9,522 JSON files, 9,463 text chunks, 59
  image-only chunks, 64 referenced source images, and 104 removed blanks.
- [x] Eleven deterministic-fallback pages produce 220 chunks; semantic review
  remains pending and those boundaries are not model-approved.
- [x] `git diff --check` passed on 2026-11-28.

### Active

- [x] All-12-book SaT production has been run and checked.
- [x] Boundary AI implementation and chunk repair are complete; 11 fallback
  pages produce 220 chunks, and 246 existing chunk texts were corrected.
- [x] Independently verify the primary full-corpus text collection as current:
  9,463 IDs with exact source/document/metadata/input digests and
  digest-verified 3,072-D vectors.
- [x] Sync and verify
  `books timeline/Embedded files/chroma_full_corpus_gemini_embedding_2`:
  equal to the primary across its six-file tree, 9,463 IDs/documents/digests,
  and 3,072-D vectors. The primary was unchanged during the sync.

### Next

- [x] All-12-book SaT verification: 1,649 available pages, 1,579 text pages,
  70 skipped, 27,266 sections, 2,911,995 characters, 0 text-loss failures.
- [x] Create production per-page SaT-filtered JSON under
  `books timeline/SaT filtered files/`.

### Later

- [x] Boundary AI and chunking code.
- [x] Text embedding code and ChromaDB storage.
- [ ] Verify current-index retrieval and answer quality with real Mongolian
  questions against the verified primary collection; index integrity alone
  does not establish quality.
- [x] Tutor API implementation; live end-to-end quality remains unverified.
- [x] Local Streamlit UI shell; the separate React/Vite browser frontend is
  also implemented.
- [ ] Keep original textbook page files on the user's local device; do not publish
  them or upload them to GitHub or Cloud Storage.
- [ ] Store embedded textbook data/vectors and safe metadata only according to
  the lawyer-confirmed non-commercial decision.
- [ ] Keep original textbook text and full page manifests out of any public
  database when they reproduce copyrighted textbook passages.
- [ ] Record the user's report that a lawyer said use may be acceptable if the
  full book is not distributed and no financial profit is made; this is a
  reported legal assumption, not legal advice or an assistant finding.
- [ ] Confirm with the lawyer the exact lawful uses, sources, excerpts, images,
  and jurisdiction before any public release; this does not authorize all
  public data sharing or redistribution.
- [ ] Ensure a public textbook-answer demo does not publish original pages or
  full book text.
- [ ] Use derived embeddings in a public database only if the lawyer confirms
  this form of use and no original copyrighted text is stored; embeddings are
  not private or copyright-safe by themselves.
- [ ] Store the public source URL on the original owner/Medle/econtent website
  with embedded metadata and send it directly to users.
- [ ] Treat the source URL as public metadata, not a secret or private URL.
- [ ] Until the exact scope is confirmed, keep original page text, original
  images, and page manifests out of public hosting; embedded vectors and safe
  metadata may be public under the confirmed non-commercial use.
- [ ] Keep the project non-commercial unless the user adds a source of profit.
- [ ] Save and disclose the lawyer's exact written answer or qualification if
  available.

### Required hackathon services

- [ ] Gemini API key.
- [ ] Gemini API billing/quota status checked.
- [ ] Streamlit installed and running locally.
- [ ] Confirm the required provider key and billing/quota are available before
  any authorized live API run.
- [x] Secret handling is implemented through `GEMINI_API_KEY` environment
  configuration and the local/Streamlit secrets helper. The API process uses
  its server environment; there is no Secret Manager integration.
- [x] Public GitHub repository: `eutdy2412/STEM2CONNECTAI`; current branch
  `boundary-ai`, commit `c83428c`.
- [ ] Original textbook files kept only on the local device.
- [ ] Hosted Streamlit deployment only if needed for the demo.
- [x] No Secret Manager integration is present or required by the current
  local setup.
- [ ] No Cloud Storage, Firebase, GKE, Cloud SQL, Cloud Build, Artifact
  Registry, Groq, Voyage, or Cohere setup required.
- [ ] If using a public vector database or hosted Chroma, send only permitted
  vectors, chunk IDs, and safe metadata (grade, subject, page number, and the
  public source URL).
- [ ] Restrict backend image access and answer citations.
- [x] Keep API keys in server-side environment/Streamlit secrets, never in
  browser code or public database configuration.
- [ ] Keep legal/copyright uncertainty visible until the user confirms
  permission.
- [ ] Choose a temporary host for access through “next Sunday” only; keep that
  wording until the local timezone and the possible 22/23 November 2026 date
  are clarified.
- [ ] Try Streamlit Cloud or the hackathon domain first if the confirmed
  data-sharing terms allow it.
- [ ] Use Cloud Run as the GCP fallback if the other hosts cannot safely host
  the app; use scale-to-zero, no minimum instances, and a low
  maximum instance count.
- [ ] Configure budgets and spend alerts before any Cloud Run or API deployment.
- [ ] Do not build GKE, Firebase, or a managed database for this short-term
  prototype unless they
  are already ready.
- [ ] Keep private credentials and database credentials out of the browser.
- [ ] Use no Cloud Storage bucket in the simplest architecture.
- [ ] Record that Artifact Registry stores the packaged container image and
  Cloud Build builds that image.
- [ ] Keep original textbook source files out of the container image.
- [ ] Cloud Run may deploy directly from source or a prebuilt image; official
  deployment documentation is sufficient.
- [ ] Treat Artifact Registry and Cloud Build as deployment-only tools, not
  AI/data APIs or requirements for local Streamlit development.
- [ ] For a one-week Cloud Run demo, use the container image only if deployment
  is outside the Mac; users need not know deployment tools exist.
- [ ] Demo.

### Recorded prototype decisions

- [x] Select Streamlit for the local UI. A separate React/Vite frontend also
  exists; hosting either UI has not been confirmed.
- [x] Allow Streamlit secrets to hold `GEMINI_API_KEY` locally or on
  Streamlit Community Cloud.
- [x] Use `~/.streamlit/secrets.toml` as the local secret file.
- [x] Allow `.streamlit/secrets.toml` as a project secret file only when it is
  gitignored.
- [x] Keep the Gemini API key away from the judge/user.
- [x] Keep original textbook pages local and off GitHub.
- [x] Allow public embedding data to contain safe vectors, IDs, metadata, and
  public source URLs only within the lawyer-confirmed scope.
- [x] Record that Cloud Storage, Firebase, GKE, Groq, Voyage, and Cohere are
  not required for the current prototype.
- [x] Keep Artifact Registry and Cloud Build only for later Cloud Run
  deployment; they are not needed for the hackathon when Streamlit Community
  Cloud or local use is selected.
- [x] Select Gemini 3.5 Flash-Lite for boundaries.
- [x] Select Gemini Embedding 2 for embeddings.
- [ ] Verify the exact Gemini tutor chat model ID and select it for FastAPI
  generation; model selection remains pending, separately from boundary and
  embedding choices.
- [x] Record that one Gemini API key/billing setup covers boundary and
  embedding calls, with tutor coverage subject to the exact verified chat
  model configuration.

### Branch review status

- [x] Current boundary implementation uses Gemini through the standard-library
  HTTP client and handles page images; it is not Groq-based.
- [x] Chunk building is integrated with boundary output and generated
  SaT-filtered data.
- [ ] Treat branch names/commit separation as historical notes; inspect Git
  status before any branch or commit action.

## Current architecture decision

- [ ] Decide whether post-deadline hosting is needed; no hosted deployment is
  established by this checklist.
- [x] The original deployment target was temporary access through “next
  Sunday”; reconfirm dates before reusing that historical target.
- [ ] Prefer Streamlit Cloud or the hackathon domain when the confirmed terms
  allow;
  otherwise use Cloud Run as the simplest GCP fallback.
- [x] Keep original textbook page files on the user's local device.
- [x] Record that no Cloud Storage bucket is needed in the simplest architecture.
- [x] Read `GEMINI_API_KEY` from the process environment or the existing local
  and Streamlit secrets helper; Secret Manager is not integrated.
- [x] Defer managed database choices and keep them separate from local work.
- [x] Defer GKE, Firebase, and managed database choices.
- [x] Record that local Streamlit is inaccessible when the user's Mac is off.
- [x] Record that Cloud Run scale-to-zero does not require the local computer to
  remain on.
- [ ] Set Cloud Run maximum instances low, minimum instances to zero, and add
  budgets/spend alerts if Cloud Run is selected.
- [x] Serve the temporary public URL from the selected host; never send
  database credentials to the browser.
- [ ] Confirm textbook-hosting permission before deployment.
- [ ] Defer deployment until local ingestion and retrieval work are complete.
- [ ] Remember that the $300 credit and free domain do not guarantee free API
  or billing.

### Selected AI models

- [x] Gemini boundary detection is implemented through the configured
  Gemini 3.5 Flash-Lite Interactions endpoint.
- [x] Gemini Embedding 2 text-only indexing is implemented. Multimodal
  embedding is opt-in in code, but no multimodal vectors currently exist.
- [x] The FastAPI tutor service is implemented with a configurable chat-model
  setting; the model choice and live answer quality still require verification.
- [ ] Verify boundary, embedding/retrieval, and tutor quality with real
  Mongolian page and question tests.
- [ ] Recheck Gemini prices, quotas, privacy terms, and API availability before
  each paid run.

## SaT and pre-split stage

All-12-book SaT processing and verification are complete. The remaining items
below distinguish completed implementation from optional or historical
follow-up.

- [x] Find and verify a real question-only Physics page.
- [x] Show the split result for one question-only page.
- [x] Verify a real text-only Physics page.
- [x] Verify a real text-and-image Physics page.
- [x] Verify a deterministic random Physics page.
- [x] Expand the SaT test to one page, a chapter range, and the complete Physics book.
- [x] Cover question-only pages in the verified staged page/category checks;
  no separate scan script is required for the current pipeline.
- [x] Run real question-only SaT tests as part of the verified staged
  page/category checks.
- [x] Create a one-page SaT JSON test output and let the user review it.
- [x] Merge SaT fragments below 40 characters forward or backward.
- [x] Choose the section JSON format.
- [x] Save one SaT-filtered JSON file per page under
  `books timeline/SaT filtered files/{grade}rangi/{subject}/`.
- [x] Preserve original text, section IDs, and order; resume valid outputs and
  report processing failures.

## Separate stage test programs

The stage test programs are present; the following is their current status:

- [x] Splitting, chunking, and embedding tests exist.
- [x] `validate_pages.py` remains focused on raw page manifests.

## Page validation

- [ ] Confirm whether the audit validator replaces the old raise-based behavior.
- [ ] Add batch validation tests for text-only, image-only, mixed, and invalid pages.
- [x] Skip Grade 10 Social Studies `page_500.json`; it is a false page number.
- [ ] Record Grade 10 Social Studies as a 148-page textbook.
- [ ] Recheck these historically missing Grade 10 pages against the source
  before changing manifests:
  Biology 21, 37, 108; Geography 44; Mongolian History 4; Chemistry 107.

## Multimodal boundary stage

- [x] Implement Gemini boundary detection, schema/ID/coverage validation,
  bounded retries, and deterministic fallbacks.
- [x] Support text-only, mixed, and image-only source pages, including image
  preservation on fallback pages.
- [ ] Review the 11 deterministic-fallback pages' semantic quality before
  treating their boundaries as model-approved.
- [ ] Record live-call cost, latency, runtime, and quality if further paid
  model runs are authorized.

## Chunk-building stage

- [x] Build chunks in Python from original text and validated boundaries.
- [x] Preserve image-only chunks and shared image assignments.
- [x] Generate deterministic chunk IDs and save outputs under
  `books timeline/Chunked files/`.
- [x] Repair 246 stale chunk texts and preserve fallback-page images.
- [x] Current inventory: 9,522 JSON files, including 9,463 non-empty text
  chunks and 59 image-only chunks. The image-only chunks reference 64 source
  images; there are 0 image vectors.

## Embedding stage

- [x] Primary text collection is current: 9,463 effective IDs comprise
  8,972 persisted IDs plus 491 queue-only IDs, including 240 queued
  replacements.
- [ ] Run real-page text retrieval checks; integrity verification does not
  establish retrieval or answer quality.
- [x] Saved `Embedded files` copy synchronized and independently verified
  against the primary collection.
- [ ] Image-only retrieval is optional and would require an explicitly
  authorized/evaluated multimodal index; no multimodal vectors currently exist.
- [ ] Run the text-with-related-image retrieval test.
- [ ] Run the text-with-unrelated-image retrieval test.
- [x] Use Gemini Embedding 2 and ChromaDB for the current text index.
- [ ] Record verified live-index cost, latency, dimensions, and retrieval
  quality; do not infer quality from code presence.

## Tutor LLM stage

- [x] Implement a FastAPI tutor service with a configurable chat-model setting.
- [ ] Verify current official tutor-model documentation and configured model.
- [ ] Test Mongolian explanation quality for Grade 10–11 subjects.
- [ ] Test graph, diagram, and citation grounding later.
- [ ] Record tutor cost, latency, total runtime, and privacy terms.

## Specialized AI combinations

- [ ] Rank boundary, embedding, and tutor combinations separately.
- [ ] Do not combine three unrelated roles into one model choice.
- [ ] Include total cost, cost per 1M tokens, latency, runtime, quality, and limits.
- [ ] Give one overall recommendation and alternatives by ranking.

## Project files and merge

- [ ] Merge the SaT branch only after question, category, and real-page checks pass.
- [ ] Update all remaining programs for `books timeline/`.
- [ ] Confirm `SaT filtered files/`, `Chunked files/`, and `Embedded files/` output structures.
- [ ] Keep all generated textbook data out of the public repository.
- [ ] Continue using `mistakes.log` and `learning.log`.
