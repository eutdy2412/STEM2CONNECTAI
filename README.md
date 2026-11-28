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
export GEMINI_API_KEY="your-server-side-key"
export GEMINI_CHAT_MODEL="gemini-3.5-flash-lite"
export TEXTBOOK_IMAGE_ROOT="books timeline/Extracted raw files"
.venv/bin/uvicorn tutor_api.main:app --host 127.0.0.1 --port 8000
```

The backend template is `.env.example`; it documents the required server-side
settings but is not loaded automatically by the API. Supply its values through
your local shell or deployment environment, and keep the key only in a local
ignored environment file or a host's secret store. The frontend template is
`frontend/.env.example`; Vite reads `VITE_API_BASE_URL` when building/running
the frontend. Never place provider credentials in frontend variables.

The currently verified Gemini model ID is `gemini-3.5-flash-lite`; Google's
[Gemini model documentation](https://ai.google.dev/gemini-api/docs/models) lists
image input support. The chat model setting is
required and has no code default. This documentation check is not an API call:
authorization and quota for the project/account have not been tested. If your
catalog or index is stored elsewhere, configure `CHUNK_CATALOG_DIR`,
`CHROMA_PERSIST_PATH`, and, if needed, `CHROMA_COLLECTION_NAME` in the backend
environment. `TEXTBOOK_IMAGE_ROOT` points to the raw textbook manifests and
images; its local path is shown in `.env.example`. For hosting, mount the
authorized raw tree at that path or set the variable to its mounted root.
Preserve the layout `<root>/<grade>rangi/<subject>/page_NNN.json`, with each
manifest's referenced image files alongside that manifest. Missing manifests
or images can leave image context unavailable and answers text-only. The API
first retrieves text chunks; it then resolves images associated with those
chunks from the local manifests. When configured and valid, those PNG/JPEG
images are sent from the backend to Gemini with the text, never to the browser.
There is no image-vector search or image index.

The SSE `image_status` event can report `used`, `partial`, or `text_only`.
Missing, invalid, or over-limit images produce visible UI warnings; if no
images can be loaded, the answer proceeds with text only (with some valid images
remaining, the status is `partial`). Backend caps are six images per request,
5 MiB per image, 20 MiB total image bytes, 8,192 pixels per dimension, and
20 megapixels per image. Confirm legal and provider permissions before allowing
textbook images to be transmitted to Gemini.

In a second terminal, start the frontend:

```sh
cd frontend
npm ci
npm run dev
```

Open the local address printed by Vite (normally `http://localhost:5173`).
Vite's development proxy sends `/api` requests to `http://127.0.0.1:8000`.
This is a local development setup, not a hosted application. No hosting
provider has been selected or configured. Before deployment, verify project
account authorization and quota for the model; choose a host; provide durable,
compatible catalog and Chroma index storage; confirm legal permissions for
hosting the source material; serve over HTTPS and set CORS to the exact
frontend origin; configure reverse-proxy timeouts for the API's SSE responses;
and add host-level abuse and cost controls. These remain deployment
prerequisites, not completed setup.

## AI tools and current limits

The Gemini model ID `gemini-3.5-flash-lite` is verified in [current Google
documentation](https://ai.google.dev/gemini-api/docs/models), which lists image
input support; no project-account API call has verified authorization or quota.
Gemini Embedding 2 was used to create the text embeddings in the local index.
Eleven pages (220 chunks) currently use deterministic fallback boundaries and
are awaiting semantic review. These are not model-approved boundaries. The API
reads the required `GEMINI_CHAT_MODEL` from the environment. GitHub Copilot
assisted with code development and documentation.

The current vector index is text-only: **there are zero image embeddings**.
One sample answer about measurement error was checked against Grade 10 Physics
Medle pages 113–114: its core rules matched, but duplicated example text was
observed and citation-number mapping was not independently confirmed. This
single check does not establish general retrieval or answer quality. There is
no hosted app or demo video yet; broader tests are still needed for Mongolian
questions, source relevance, image interpretation, citations, and
unsupported-question behavior.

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
