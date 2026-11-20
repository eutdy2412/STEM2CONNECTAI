# Libraries Used by This Project

This is an inventory of imports and call sites, not an installation guide.
No dependency manifest (`requirements.txt`, `pyproject.toml`, `Pipfile`,
`setup.py`, `setup.cfg`, or similar) was found in the repository, so package
names below are not accompanied by pinned versions.

## 1. Third-party packages used now

| Package / import name | Exact symbols and call sites | Role |
|---|---|---|
| `wtpsplit` / `wtpsplit` | [`SaT`](ingestion/stages/make_sections.py): `SaT(MODEL_NAME)`; `sat.split(original_text)` | Sentence segmentation for SaT-filtered text sections. |
| `requests` / `requests` | [`medle_extractor.py`](Extracting%20the%20files/Runs/medle_extractor.py): `requests.post(...)`, `requests.get(...)`, `Response.raise_for_status()`, `Response.json()`, `Response.content`, `requests.RequestException`. It is also used by the downloader scripts and learning/experimental scripts. | Calls the Medle GraphQL API and downloads textbook images. |
| `beautifulsoup4` / `bs4` | [`medle_extractor.py`](Extracting%20the%20files/Runs/medle_extractor.py) and experimental download scripts import `BeautifulSoup as bs`. Call sites use `bs(..., "html.parser")`, plus `.find(...)`, `.find_all(...)`, `.get(...)`, and `.text` for HTML parsing. | Parses HTML pages and extracts links/text in the extraction experiments. The maintained Medle extractor currently obtains data through GraphQL rather than BeautifulSoup. |
| `streamlit` / `streamlit` | [`gemini_secrets.py`](ingestion/stages/gemini_secrets.py) dynamically loads it with `importlib.import_module("streamlit")`; if available, `_read_streamlit_secret()` calls `st.secrets.get("GEMINI_API_KEY")`. | Optional secret lookup for a local or hosted Streamlit environment. This is **not** a Streamlit app entry point or currently implemented UI. |
| `tomli` / `tomli` | [`gemini_secrets.py`](ingestion/stages/gemini_secrets.py) uses `importlib.import_module("tomli")` only if Python's stdlib `tomllib` is unavailable. | Optional TOML fallback for reading the secrets file on older Python versions. |

### Gemini and Streamlit distinction

- The active Gemini boundary call in
  [`detect_boundaries.py`](ingestion/stages/detect_boundaries.py) does **not**
  import or call a Gemini third-party SDK. It builds JSON with `json`, uses
  `base64` for inline images, and sends an HTTP `POST` with
  `urllib.request.Request` and `urllib.request.urlopen` to the Gemini
  Generative Language interactions endpoint.
- Streamlit currently provides only a secret lookup fallback in
  [`gemini_secrets.py`](ingestion/stages/gemini_secrets.py). There is no
  Streamlit app entry point or tutor interface in the source inventory.
  Streamlit is therefore future UI infrastructure, not a library used to run
  the existing ingestion stages.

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
| `groq` | Not imported by the active source; no Groq call currently found. | Planned/alternative boundary-model vision calls and JSON Schema response handling. Older TODO/HANDOFF text mentions a Groq branch, while [`detect_boundaries.py`](ingestion/stages/detect_boundaries.py) now uses Gemini over stdlib HTTP. |
| `google-genai` | Not imported or used. | Planned client library for Gemini Embedding 2 multimodal vectors. |
| `chromadb` | Not imported or used. | Planned persistent local vector storage. [`plan.md`](plan.md) mentions `PersistentClient`, but no project call to that API exists yet. |
| Streamlit UI package | Secret lookup is active as described above; an application UI is unimplemented. | Future local/hosted tutor interface, documented in [`FRONTEND_PLAN.md`](FRONTEND_PLAN.md). |
| OCR packages | No OCR package is identified or implemented. | Project plans explicitly say to preserve image-only pages and not to run OCR, captioning, or image extraction. There is no import or call for an OCR package such as Tesseract or EasyOCR. |

## Scope and uncertainty

- The package status is based on repository-wide Python imports and call sites,
  plus the project Markdown plans.
- `wtpsplit` is active, even though older handoff text also describes it as a
  library dependency. The handoff/TODO wording for Groq is inconsistent with
  the current Gemini HTTP implementation; the Gemini implementation is the
  source of truth for current behavior.
