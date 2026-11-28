# STEM2CONNECT

STEM2CONNECT is an early prototype for a Mongolian-language textbook tutor for
students in grades 10–11. It is designed to answer questions using relevant
textbook passages, rather than present itself as a general-purpose tutor.

## What is in this repository

- **React and Vite frontend** in `frontend/`.
- **FastAPI backend** in `tutor_api/`, which retrieves text chunks from a
  Chroma index and generates answers with a configured Gemini chat model.
- **Ingestion pipeline** in `ingestion/` for preparing textbook pages, chunks,
  and text embeddings.
- **Separate Streamlit UI** in `app.py`. Its adapter in `tutor_app/` is not
  connected to the retrieval backend; use the React/FastAPI path for the
  implemented browser tutor.

The local source inventory and catalog currently represent **12 selected
books**—six subjects in each of grades 10 and 11. This is not complete coverage
of all textbooks or subjects.

## Requirements and local data

You need Python, Node.js/npm, a Gemini API key, the prepared chunk catalog, and
the matching Chroma text index to run the real tutor. The textbook data and
index are local, ignored by Git, and **not included in the public repository**.
The expected defaults are:

- Chunk catalog: `books timeline/Chunked files/complete_corpus`
- Chroma index: `ingestion/data/chroma_full_corpus_gemini_embedding_2`
- Collection: `full_corpus_text_chunks_embedding_2`

Consequently, cloning this repository alone does **not** start a working tutor.
You must obtain or prepare the compatible data and index separately. The API
also requires a Gemini chat model configured in the environment. Never put
provider credentials in frontend code or commit them to Git.

## Run locally

From the repository root, create a Python environment and install dependencies:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

In the first terminal, set the server-side Gemini key and chat model, then run
the API:

```sh
export GEMINI_API_KEY="your-key"
export GEMINI_CHAT_MODEL="your-verified-Gemini-chat-model-ID"
.venv/bin/uvicorn tutor_api.main:app --host 127.0.0.1 --port 8000
```

The key is read by the backend and is never needed in the browser. The model
setting is required, has no code default, and its exact ID has not been
verified for this project. Check the model ID supported by your Gemini API
account before setting this variable; do not copy the placeholder literally.
If your local catalog or index is stored elsewhere, set `CHUNK_CATALOG_DIR`,
`CHROMA_PERSIST_PATH`, and, if needed, `CHROMA_COLLECTION_NAME` in the same
environment before starting the API.

In a second terminal, start the frontend:

```sh
cd frontend
npm ci
npm run dev
```

Open the local address printed by Vite (normally `http://localhost:5173`).
Vite's development proxy sends `/api` requests to `http://127.0.0.1:8000`.
This is a local development setup, not a hosted application.

## AI tools and current limits

Gemini 3.5 Flash-Lite was used for selected chunk-boundary detection work, and
Gemini Embedding 2 was used to create the text embeddings in the local index.
Eleven pages (220 chunks) currently use deterministic fallback boundaries and
are awaiting semantic review. These are not model-approved boundaries. The API
reads the required `GEMINI_CHAT_MODEL` from the environment, but the tutor chat
model ID has not been verified. GitHub Copilot assisted with code development
and documentation.

The current index is text-only: **there are zero image embeddings**. Index
integrity checks and offline tests do not demonstrate that retrieved passages
or generated answers are accurate. There is no live end-to-end answer-quality
validation, hosted app, or demo video yet. The project needs live testing of
Mongolian questions, source relevance, citations, and unsupported-question
behavior.

## Data attribution

The current extraction code queries textbook content from Medle
([medle.mn](https://medle.mn/)). An older exploratory script in the repository
references econtent.edu.mn; the public repository does not include the local
textbook files or index needed to audit the provenance of each indexed item.
No official partnership or endorsement is implied. Confirm applicable
permissions before redistributing source material or hosting the tutor.

## Offline checks

The repository documents offline Python checks that do not make Google API
requests or access Chroma:

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m unittest ingestion.tests.test_embed_store -v
```
