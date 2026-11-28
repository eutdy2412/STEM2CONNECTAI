# STEM2Connect AI

**STEM2Connect AI Hackathon — Education track**

An early student-facing prototype for asking questions about selected Mongolian
grades 10–11 STEM and social science textbooks.

## Demo

- Frontend: [STEM2Connect AI tutor](https://stem2connectai-1.onrender.com/)
- API health: [API health check](https://stem2connectai.onrender.com/api/health)

> TODO: Add a demo video or recording.

## Screenshots

- Catalog and question screen: [TODO: add screenshot]
- Answer with textbook sources: [TODO: add screenshot]
- Image-context example: [TODO: add screenshot or GIF]

## Inspiration

> TODO: Add the student's personal motivation and the specific problem they
> observed. Explain why Mongolian-language, textbook-grounded help matters.

## What it does

STEM2Connect AI lets a learner choose a represented grade and subject, ask a
question, and receive an answer generated from retrieved local textbook chunks.
The browser-facing React app streams status and answer updates from FastAPI.
Sources show the retrieved excerpt and Medle reader page labels when available.

For each question, learners can choose **Textbook** mode or **General** mode.
Textbook mode searches the selected book and lets the learner choose 3, 5, 8,
10, 13, or 15 source results (default: 5); General mode does not search the book
or provide textbook citations and does not require a grade or subject selection.
A short, skippable first-use guide can be reopened with **How to use**. Source
cards can open the associated Medle book reader; this is a book-level link, not
a guaranteed deep link to the cited page. **Legal & sources** in the sidebar
summarizes content attribution, the limits of the project's current permission,
AI answer accuracy, and how chat context is handled.

The catalog contains 12 selected books: six subjects for grade 10 and six
subjects for grade 11. This is selected coverage, not a complete catalog.

The system can use associated local textbook page images as image context:

1. FastAPI retrieves relevant text chunks from Chroma.
2. It resolves images associated with those chunks from local page manifests.
3. The backend sends valid local PNG/JPEG images together with the retrieved
   text to the configured Gemini chat model.

The images are sent server-to-provider, not sent to the browser. There are no
image embeddings and no image-vector search; Gemini Embedding 2 creates the
text embeddings in the current local Chroma index.

Chat history is stored in browser `localStorage`. It survives refresh in the
same browser, but it is not server-stored and is not synchronized across
devices. The API receives only a limited recent chat context.

## How it is built

- **Frontend:** React and Vite in `frontend/`
- **API:** FastAPI and Uvicorn in `tutor_api/`
- **Index:** a local Chroma text index
- **Text embeddings:** Gemini Embedding 2
- **Chat generation:** a configurable `GEMINI_CHAT_MODEL`
- **Streaming:** server-sent events for status, sources, image status, and text
- **Data preparation:** local ingestion scripts in `ingestion/`

The existing Streamlit `app.py` is separate. The implemented browser
experience is the React frontend with the FastAPI backend.

## Architecture

```mermaid
flowchart LR
    Student[Student browser] -->|Question and recent history| React[React / Vite UI]
    React -->|HTTP and SSE| API[FastAPI]
    API -->|Text query| Chroma[Local Chroma text index]
    Chroma -->|Relevant text chunks| API
    API -->|Resolve page images| Pages[Local page manifests and images]
    Pages -->|Associated PNG/JPEG context| API
    API -->|Retrieved text and optional images| Gemini[Gemini chat model]
    Gemini -->|Streamed answer| API
    API -->|SSE status, sources, answer| React
    React -->|Save chat history| Storage[(Browser localStorage)]
```

The Gemini chat model is environment-configurable. `.env.example` uses
`gemini-3.5-flash-lite` as a template value, but the API requires
`GEMINI_CHAT_MODEL` and has no code default. Account authorization and quota
for that model have not been broadly verified.

## Scalability

### Honest bottlenecks

- The chunk catalog and Chroma index are local files and are not in Git.
- Raw textbook manifests and images are local files and are not in Git.
- Persistent availability of both data sets is required at deployment time.
- Chroma and catalog reads share the API process and disk/filesystem path.
- Gemini chat latency and provider availability depend on the external service.
- Text retrieval happens before optional local image-context assembly.
- SSE responses need a proxy with suitable timeouts.
- Browser history grows locally; the server does not provide durable or
  cross-device history.
- No production load testing or live provider test is documented.

### Cost model

A public prototype is hosted on Render. No hosting bill or production load test
has been measured. Local and hosted Gemini requests may incur provider charges.
At the same average request size, model usage costs generally grow with the
number of requests: roughly 10× the variable request cost at 10× the requests,
and 1,000× at 1,000×. Actual costs depend on the model, prompt and answer sizes,
image use, and current provider pricing.

A future estimate should also add:

1. Chat-generation cost per request, including input and output tokens.
2. Embedding cost for indexing or re-embedding, if rebuilding the index.
3. Optional image-input cost for requests that send page images.
4. Hosting cost for the API, frontend, persistent catalog/index storage, and
   bandwidth.
5. Abuse controls, monitoring, authentication, backups, and operational
   support.

Measure cost by provider usage plus actual host invoices. The application does
not currently include hosted usage meters or a production billing estimate.

### Scaling plan

- **At about 10× usage:** Measure latency and provider usage; add request and
  cost limits, cache catalog and safe retrieval results, and provide reliable
  persistent access to the index and page assets.
- **At much larger scale:** Move the index and assets to storage that can be
  shared by multiple API instances, then scale the API horizontally. Put the
  static frontend behind a CDN. Use a queue and batching for background
  ingestion and re-embedding jobs.
- **To manage model cost:** Compare smaller or cheaper models on a reviewed
  question set before switching. Do not trade answer quality for lower cost
  without testing.

These are future options, not features already deployed or load-tested.

## Impact and measurement ideas

Potential impact is helping a student reach a textbook-grounded explanation
instead of a general answer, particularly for Mongolian questions about the
covered grades and subjects.

Without claiming outcomes that were not measured, future evaluation could
track:

- Answered versus rejected or unsupported questions
- Citation and page-label correctness
- Learner-rated usefulness and clarity
- Whether retrieval matched the selected grade and subject
- Image-context success, partial success, and text-only fallback
- Prompt/category coverage across grades and subjects
- Time to a first answer
- Provider and hosting cost per measured session

These are proposed measurements, not current usage statistics.

## Challenges

- The public repository does not include the textbook files or matching index,
  so cloning alone cannot run the full tutor.
- Mongolian retrieval, relevance, and answer quality need broader evaluation.
- Eleven pages currently use deterministic fallback boundaries for 220 chunks;
  they await semantic review and are not model-approved boundaries.
- Some retrieval or citation details still need independent verification.
- Image context depends on preserving the local manifest and image layout.
- A live image-provider request has not been verified, and project-account
  authorization/quota are not broadly verified.
- The public prototype uses HTTPS and has an API CORS allowlist. The Render Free
  API uses an ephemeral filesystem and restores data at startup, so cold-start
  behavior and recovery after inactivity still need monitoring.
- SSE proxy behavior, abuse controls, and cost limits still need verification.
- Source permissions must be checked before hosting or transmitting material.

## Proud accomplishments

- Built a React/Vite interface for a Mongolian textbook tutor.
- Connected it to a FastAPI retrieval and answer API.
- Added a local Chroma text-index pipeline using Gemini Embedding 2 text
  embeddings.
- Added server-side associated-image context while keeping image search
  text-only.
- Added streaming answer states and visible image-context fallbacks.
- Prepared a catalog covering 12 selected books across grades 10 and 11.
- The previous offline verification passed 37 Python tests, 14 frontend tests,
  and the Vite production build. It did not make a live provider request or
  verify deployment.

## What I learned

Overall, learning this new thing woke the curious part of me back up. This
hackathon made me want to keep exploring how retrieval, chat interfaces, and
textbook data can support learning, not just finish a project and move on.

I also learned that a working demo needs more than model integration: data
availability, source review, transparent limitations, browser behavior, tests,
and deployment safeguards all matter.

## What's next

- Add the demo URL, demo video, screenshots, and final personal/team details.
- Expand and independently verify source relevance and citation accuracy.
- Semantically review the 11 pages currently using fallback chunk boundaries.
- Add a systematic Mongolian-question and unsupported-question test set.
- Verify live chat-model authorization, quota, and image-input behavior.
- As a future feature, add sign-in and a database for cross-device chat history
  if funding and hosting allow it. The current browser storage is enough for
  keeping chats after a refresh on the same device.
- Improve data persistence and cold-start behavior for the Render API.
- Verify SSE handling, abuse limits, cost limits, and monitoring; add
  authentication if the demo's exposure requires it.
- Measure answer usefulness and retrieval quality with informed student and
  teacher feedback.
- Continue only with textbook material for which permission is confirmed.

## Getting started

### Local prerequisites

- Python 3
- Node.js and npm
- A Gemini API key
- The compatible chunk catalog
- The matching local Chroma text index
- Permissioned local textbook manifests and images, where image context is needed

The `CHUNK_CATALOG_DIR`, `CHROMA_PERSIST_PATH`, and
`CHROMA_COLLECTION_NAME` variables can override the repository defaults. The
default catalog is `books timeline/Chunked files/complete_corpus`. The default
Chroma path is `ingestion/data/chroma_full_corpus_gemini_embedding_2`, and the
default collection is `full_corpus_text_chunks_embedding_2`.

Cloning the repository alone does not provide a working tutor. Image/chunk/index
data are local and are not included in Git.

### Install

From the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci --prefix frontend
```

### Configure the server

The API key and chat-model settings belong to the server process. Do not put
the API key in React or in a `VITE_*` variable.

```sh
export GEMINI_API_KEY="your-server-side-key"
export GEMINI_CHAT_MODEL="gemini-3.5-flash-lite"
export TEXTBOOK_IMAGE_ROOT="books timeline/Extracted raw files"
```

Optional overrides:

```sh
export CHUNK_CATALOG_DIR="books timeline/Chunked files/complete_corpus"
export CHROMA_PERSIST_PATH="ingestion/data/chroma_full_corpus_gemini_embedding_2"
export CHROMA_COLLECTION_NAME="full_corpus_text_chunks_embedding_2"
```

`.env.example` is a server-variable template, not an automatically loaded
`.env` file. Supply values through the shell or a deployment secret store.
The key is server-only. `frontend/.env.example` is only a template for the
public frontend API origin.

For image context, preserve
`<TEXTBOOK_IMAGE_ROOT>/<grade>rangi/<subject>/page_NNN.json` and keep the
manifest-referenced PNG/JPEG files alongside it. Missing manifests or images
leave image context unavailable and the answer may be text-only.

### Start locally

Terminal 1, from the repository root:

```sh
.venv/bin/uvicorn tutor_api.main:app --host 127.0.0.1 --port 8000
```

Terminal 2:

```sh
npm run dev --prefix frontend
```

Open the address printed by Vite, normally `http://localhost:5173`. Vite proxies
`/api` to `http://127.0.0.1:8000`.

### Run checks

Offline Python checks do not make Google API requests or access Chroma:

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m unittest ingestion.tests.test_embed_store -v
```

Frontend tests and build:

```sh
npm test --prefix frontend
npm run build --prefix frontend
```

## Ethics and limitations

- The project team reports consulting a lawyer and understands that its limited
  public-education use is lawful for the intended purpose. This describes the
  team's understanding, not a blanket legal determination or legal advice.
- The tutor retrieves question-relevant text chunks rather than returning an
  entire textbook in an answer. The internal index may contain chunks from the
  ingested books. Associated page images may be sent to Gemini as stored; the
  current app does not crop question regions from page images.
- Textbook content remains the property of its respective rights holders.
- Do not present retrieved passages or generated answers as guaranteed
  authoritative.
- AI answers can be wrong, incomplete, or poorly matched to the question.
- Retrieval can select the wrong passage or an incomplete passage.
- The one previously checked measurement-error example matched core rules, but
  duplicate text and citation-number mapping remain concerns; it does not
  establish general quality.
- The current catalog is limited to 12 selected books.
- Eleven pages use 220 chunks with fallback boundaries awaiting semantic
  review.
- Textbook images should be sent only to a provider and account whose use and
  provider permissions have been confirmed.
- Browser history is local and may expose chat text to anyone with browser
  access to that profile.
- There is no sign-in/account system or server-side chat-history or feedback
  storage in the current implementation. Model instructions and request
  validation are not a substitute for teacher review.
- The hosted prototype is available at the frontend and API health links above;
  no demo video is currently available.

## Team

> TODO: Add team member names and roles.

## Acknowledgments

> TODO: Add mentors and their contributions.

The project has explored and used textbook source material associated with
Medle. An older repository script also references econtent.edu.mn. This is
exploration and development, not a claim of partnership or endorsement.
GitHub Copilot assisted with code development and documentation.

## License

> TODO: The team must review permissions and choose a license.

There is currently no `LICENSE` file in the repository.
