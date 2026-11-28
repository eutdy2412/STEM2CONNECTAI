# Libraries Used by This Project

This is an inventory of imports and call sites, not an installation guide.
The repository includes `requirements.txt`, which specifies pinned versions
and version constraints for project packages.

## 1. Third-party packages used now

| Package / import name | Exact symbols and call sites | Role |
|---|---|---|
| `wtpsplit` / `wtpsplit` | [`SaT`](ingestion/stages/make_sections.py): `SaT(MODEL_NAME)`; `sat.split(original_text)` | Sentence segmentation for SaT-filtered text sections. |
| `requests` / `requests` | [`medle_extractor.py`](Extracting%20the%20files/Runs/medle_extractor.py): `requests.post(...)`, `requests.get(...)`, `Response.raise_for_status()`, `Response.json()`, `Response.content`, `requests.RequestException`. It is also used by the downloader scripts and learning/experimental scripts. | Calls the Medle GraphQL API and downloads textbook images. |
| `beautifulsoup4` / `bs4` | [`medle_extractor.py`](Extracting%20the%20files/Runs/medle_extractor.py) and experimental download scripts import `BeautifulSoup as bs`. Call sites use `bs(..., "html.parser")`, plus `.find(...)`, `.find_all(...)`, `.get(...)`, and `.text` for HTML parsing. | Parses HTML pages and extracts links/text in the extraction experiments. The maintained Medle extractor currently obtains data through GraphQL rather than BeautifulSoup. |
| `streamlit` / `streamlit` | [`app.py`](app.py) and `tutor_app/` implement the local Streamlit tutor UI; [`gemini_secrets.py`](ingestion/stages/gemini_secrets.py) also optionally reads `st.secrets.get("GEMINI_API_KEY")`. | Streamlit UI plus optional server-side secret lookup. This UI is separate from the React/Vite browser frontend and FastAPI API. |
| `tomli` / `tomli` | [`gemini_secrets.py`](ingestion/stages/gemini_secrets.py) uses `importlib.import_module("tomli")` only if Python's stdlib `tomllib` is unavailable. | Optional TOML fallback for reading the secrets file on older Python versions. |
| `google-genai` / `google.genai` | [`embed_store.py`](ingestion/stages/embed_store.py): `genai.Client(...)`, `client.models.embed_content(...)`, and `types.Part.from_bytes(...)`, imported lazily at runtime. | Pinned dependency for explicitly configured text and multimodal Gemini embeddings. |
| `chromadb` / `chromadb` | [`embed_store.py`](ingestion/stages/embed_store.py): `PersistentClient`, `get_or_create_collection`, and `upsert`, imported lazily at runtime. | Pinned dependency for persistent local embedding storage. |
| `Pillow` / `PIL` | [`embed_store.py`](ingestion/stages/embed_store.py): `Image.open(...)`, imported lazily for multimodal image validation. | Pinned dependency used to verify and fully decode local PNG/JPEG images before embedding. |
| `fastapi` / `fastapi` | [`tutor_api/main.py`](tutor_api/main.py): `FastAPI`, request/response, CORS, and streaming response APIs. | Browser-facing tutor API implementation. Code presence does not establish a current index or live answer quality. |
| `uvicorn` / `uvicorn` | Used to run `tutor_api.main:app` as an ASGI server. | Local API server runtime. |
| `pydantic` / `pydantic` | [`tutor_api/main.py`](tutor_api/main.py): `BaseModel`, `Field`, and request validation. | Request-schema validation used by FastAPI. |

### Gemini and Streamlit distinction

- The active Gemini boundary call in
  [`detect_boundaries.py`](ingestion/stages/detect_boundaries.py) does **not**
  import or call a Gemini third-party SDK. It builds JSON with `json`, uses
  `base64` for inline images, and sends an HTTP `POST` with
  `urllib.request.Request` and `urllib.request.urlopen` to the Gemini
  Generative Language interactions endpoint.
- Streamlit provides the local UI in `app.py`/`tutor_app/` and an optional
  secret lookup through `gemini_secrets.py`. A separate React/Vite app in
  `frontend/` calls the FastAPI service in `tutor_api/`; neither frontend is
  proof of live retrieval quality.

## 2. Python standard library in the active ingestion pipeline

These modules ship with Python and need no pip install.

| Module / symbols | Where and what it does |
|---|---|
| `json` — `loads`, `load`, `dump`, `dumps`, `JSONDecodeError` | Reads/writes page, section, boundary, and chunk JSON in the ingestion stages and tests. |
| `pathlib` — `Path`, `PurePosixPath` | Resolves project paths, finds input/output files, creates folders, and reads/writes UTF-8 text and JSON. |
| `argparse` — `ArgumentParser`, `.add_argument()`, `.parse_args()`, `.exit()` | Defines command-line options for boundary and section-processing scripts. |
| `hashlib` — `sha256` | Creates deterministic chunk IDs from canonicalized JSON in [`build_chunks.py`](ingestion/stages/build_chunks.py). |
| `base64` — `b64encode` | Encodes textbook images for the inline HTTP Gemini request. |
| `urllib.request` — `Request`, `urlopen` | Sends the Gemini HTTP POST request and reads its response. |
| `urllib.error` — `HTTPError`, `URLError` | Classifies Gemini HTTP and transport failures. |
| `os` — `environ`, `environ.get` | Reads environment configuration, including API keys and model name. |
| `socket` — `socket.timeout` | Recognizes socket timeout failures from the Gemini HTTP call. |
| `sys` — `exit`, `argv` | Exits command-line runners and supplies argument defaults. |
| `re` — `fullmatch`, `search`, `findall` where used | Validates one-line TOML secret values and matches text patterns in processing/tests. |
| `datetime` — `datetime`, `timezone` | Records timestamps in boundary API failure records. |
| `importlib` — `import_module` | Loads `tomllib`, optional `tomli`, or optional `streamlit` at runtime. |
| `tomllib` — `loads` (Python 3.11+) | Parses TOML secrets directly when available. |
| `time` — `monotonic`, `sleep` | Measures section-processing runs and throttles image/topic requests. |
| `warnings` | Suppresses or controls warnings while generating chunks. |

## 3. Planned or not-yet-used libraries

| Package | Status | Intended role from project docs |
|---|---|---|
| `groq` | Not imported by the active source; no Groq call currently found. | Historical proposal only; [`detect_boundaries.py`](ingestion/stages/detect_boundaries.py) uses Gemini over standard-library HTTP. |
| React/Vite | Used by `frontend/` with React, Vite, and related frontend packages in `frontend/package.json`. | Separate browser UI for the FastAPI service; it is not the Streamlit app. |
| OCR packages | No OCR package is identified or implemented. | Project plans explicitly say to preserve image-only pages and not to run OCR, captioning, or image extraction. There is no import or call for an OCR package such as Tesseract or EasyOCR. |

## Scope and uncertainty

- The package status is based on repository-wide Python imports and call sites,
  plus the project Markdown plans.
- `wtpsplit` is active. The current boundary implementation uses Gemini over
  standard-library HTTP, not Groq. The primary full-corpus text collection is
  integrity-verified current, and the saved `Embedded files` copy is verified
  equal. Multimodal embedding is opt-in and no multimodal vectors currently
  exist.
