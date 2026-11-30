<p align="center"><img src="frontend/public/logo.png" width="120" alt="Сурах Бичиг AI logo"></p>
<h1 align="center">Сурах Бичиг AI</h1>
<p align="center">Helps Mongolian Grade 10–11 learners ask questions and check answers against selected textbooks.</p>
<p align="center"><em>Learn from your own textbook.</em></p>

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

<p align="center">
  <a href="https://stem2connectai-1.onrender.com/">Live Demo</a> ·
  Demo video: recorded, link not published ·
  Devpost: not published ·
  Slides: not published
</p>

[GitHub repository](https://github.com/eutdy2412/STEM2CONNECTAI)

> **Screenshot:** A verified capture of the main screen still needs to be added
> before submission.

## The problem

Students asking questions in Mongolian may need explanations tied to the
textbook used for their grade, with a source they can inspect. General AI
answers may not make that connection. The current local corpus contains 9,522
chunk records across 12 selected books; this is a corpus inventory, not a
measure of student need or learning impact ([inventory notes](API.md)).

## Our solution

Сурах Бичиг AI is a prototype for asking questions about selected Mongolian
Grade 10–11 textbooks. In Textbook mode, the API retrieves text for the chosen
grade and subject, sends retrieved context to the configured Gemini chat model,
and streams the answer and source information to the browser. Learners can also
attach a PDF worksheet and ask the model to answer its questions. By default,
the PDF is the answer source and citations identify physical PDF pages. Learners
can opt into a worksheet-plus-textbook mode: the PDF supplies questions and
diagrams, while retrieval searches the selected book and citations identify
textbook pages. Uploaded PDFs are processed temporarily and sent to the
configured Gemini provider; they are not stored as server-side chat history.
The current textbook catalog is limited to 12 selected books, not the full
curriculum.

## Key features

- ✅ Choose a represented grade and subject from 12 selected books.
- ✅ Textbook mode synthesizes relevant retrieved passages into a direct answer
  in its own words, with exact `[n]` citations, source excerpts, and Medle page
  labels—not a reordered list of raw chunks.
- ✅ Textbook mode can separate up to 10 questions pasted together and answer
  each with its own textbook retrieval and citations.
- ✅ Attach a PDF worksheet (up to 10 MB and 60 pages) and ask for every
  question or activity in a named section, answered individually in order.
  Optional PDF page ranges restrict the pages sent to the model. The default
  PDF-only option cites worksheet pages; opt-in textbook mode retrieves from the
  selected grade and subject and cites only supported textbook pages.
- ✅ Set a persistent response prompt and add one-time instructions that are
  applied to every question in a multi-question submission.
- ✅ General mode is separate and does not provide textbook search or
  citations.
- ✅ The server can attach associated local page images after text retrieval;
  image context is optional and the index has no image vectors.
- 🚧 Broader book coverage, independent citation review, and student/teacher
  feedback.

## How it works

![Architecture diagram](docs/images/architecture.svg)

1. The learner selects a grade and subject for Textbook mode, or attaches a PDF
   worksheet and asks about its contents.
2. For Textbook mode, the configured Gemini model separates distinct questions
   when needed; each question is then sent through the normal answer flow.
3. In Textbook mode, FastAPI retrieves relevant passages from Chroma and can
   add related local page images before sending context to Gemini.
4. In PDF-only mode, FastAPI extracts page text and sends the PDF so Gemini can
   inspect diagrams and photos. In worksheet-plus-textbook mode, the model
   extracts each task, the API embeds each task and retrieves evidence from the
   selected book, then Gemini composes answers using the PDF for task context
   and textbook evidence for factual claims.
5. The API streams the answer and citations to the browser. Hybrid citations
   refer only to retrieved textbook pages; PDF-only citations refer to
   worksheet pages.

## Tech stack

| Layer | Tool | Why |
|---|---|---|
| Frontend | React, Vite | Browser UI and development/build tooling |
| API | FastAPI, Uvicorn | Request validation and streamed responses |
| Text retrieval | Chroma | Local vector index for textbook text |
| Embeddings | Gemini Embedding 2 | Text vectors for indexed passages and queries |
| Answer generation | Configured Gemini chat model | Generates an answer from retrieved context |
| PDF processing | pypdf, Gemini PDF input | Extracts searchable text and lets the model inspect page images |
| Hosting | Render | Hosts the public frontend and API services |

## Getting started

### Prerequisites

- Python 3.10+ and Node.js 20.19+ or 22.12+ with npm
- A server-side Gemini API key and a chat-model ID enabled for that account
- The compatible local chunk catalog and Chroma index
- Permissioned textbook manifests and images if image context is needed

The public repository does **not** contain the textbook corpus or matching
index. A fresh clone alone cannot answer real textbook questions. The default
catalog is `books timeline/Chunked files/complete_corpus`; the default Chroma
path is `ingestion/data/chroma_full_corpus_gemini_embedding_2`.

### Install

From the repository root:

```sh
git clone --branch experiments/tutor-capabilities https://github.com/eutdy2412/STEM2CONNECTAI.git
cd STEM2CONNECTAI
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci --prefix frontend
```

### Configure and run

In Terminal 1, set server-side values and start the API. Replace the example
values with credentials and a chat-model ID enabled for your account:

```sh
export GEMINI_API_KEY="your-server-side-key"
export GEMINI_CHAT_MODEL="your-enabled-chat-model-id"
export TEXTBOOK_IMAGE_ROOT="books timeline/Extracted raw files"
.venv/bin/uvicorn tutor_api.main:app --host 127.0.0.1 --port 8000
```

The key belongs only in the API environment, never in the browser or a
`VITE_*` variable. The API does not automatically load `.env.example`; use the
deployment secret store or export variables in the server terminal. Set
`CHUNK_CATALOG_DIR`, `CHROMA_PERSIST_PATH`, or
`CHROMA_COLLECTION_NAME` only if your local data uses paths/names other than
the documented defaults.

In Terminal 2:

```sh
npm run dev --prefix frontend
```

Open the address printed by Vite, normally `http://localhost:5173`. Check the
API at `http://127.0.0.1:8000/api/health`.

### Checks

These offline checks do not contact Google or establish live answer quality:

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m unittest ingestion.tests.test_embed_store -v
npm test --prefix frontend
npm run build --prefix frontend
```

## Usage

1. Open the app and choose a grade and represented subject.
2. Select Textbook mode and enter a question in Mongolian, or attach a PDF and
   ask for its questions in Mongolian. PDF mode does not require a textbook
   grade or subject selection.
   Open **AI instructions** to save a response preference or add instructions
   for this submission (for example, ask for one concise sentence per question).
   Saved prompts stay in this browser; submission instructions clear after send.
3. Review the answer, expand Sources, and compare the excerpt with its Medle
   reader page label. PDF answers cite the physical page numbers of the upload.
4. Treat the generated answer as something to check, not as guaranteed
   authoritative.

The previously measured live exact-page input was
`nomnii 54r huudsiig tailbarla` in Grade 11 Social Studies. Recheck the live
site and source excerpts before using it in a recording; live availability and
answer quality are not guaranteed. The full recording walkthrough is in the
[demo script](docs/demo-script.md).

## Project structure

```text
docs/          Architecture, API, demo, and decision notes
frontend/      React/Vite browser app
ingestion/     Local extraction, chunking, and indexing pipeline
tests/         Python API and UI-contract tests
tutor_api/     Browser-facing FastAPI application
app.py         Separate legacy Streamlit entry point
```

The API remains in `tutor_api/` rather than `backend/src/` to preserve the
current import and deployment paths. The browser-facing app is React/Vite;
the root Streamlit app is separate.

## Challenges we ran into

- The public repository does not include the local corpus, index, or raw
  textbook files needed for a fresh-clone live demo.
- Mongolian retrieval and answer quality need broader independent review.
- Eleven pages currently use deterministic fallback boundaries for 220 chunks;
  those boundaries await semantic review ([details](API.md)).

## What we learned

- In a curated live pilot, the expected page appeared among the sources for
  50/50 questions. The first factual claim was supported by its cited excerpt
  in 48/48 completed answers; two requests failed before citation review.
- For 25 ambiguous prompts, 22 received a clarification and 3 ended in service
  errors. For 25 clearly out-of-scope prompts, 24 explicitly abstained and
  one asked for more context.
- These targeted results are not a random benchmark or a general accuracy
  rate; see the [evaluation notes](docs/evaluation.md). Page labels are Medle
  reader labels, not verified printed folios.

## What's next

- Add a verified main-screen screenshot, demo-video URL, Devpost URL, and slide
  link when available. The demo recording exists; its public link is not
  available yet.
- Independently evaluate retrieval relevance and citation support across
  Mongolian questions.
- Review the 220 fallback-boundary chunks and verify live model/image behavior.
- Confirm source and provider permissions before broader hosting or image
  transmission.
- Improve data persistence and cold-start behavior, then test with students
  and teachers.

## Team

| Name | Role | GitHub |
|---|---|---|
| Enkh-Uchral | Not available | Not available |
| Ankhzaya | Not available | Not available |
| Chinguun | Not available | Not available |
| Enkhjin | Not available | Not available |
| Khuslen | Not available | Not available |
| Munkhkhuslen | Not available | Not available |

## Acknowledgments

The project uses the React, Vite, FastAPI, Uvicorn, Chroma, and Google Gemini
ecosystems. Textbook source material explored in the project is associated
with [Medle](https://medle.mn/); this is not a claim of partnership or
endorsement. An older exploratory script also references econtent.edu.mn.
GitHub Copilot assisted with code development and documentation; see
[AI disclosure](AI_DISCLOSURE.md). No mentor names or contributions have been
provided.

## License

MIT for original project code and materials; see [LICENSE](LICENSE).
Third-party textbook content is excluded and remains subject to its rights
holders' terms.
