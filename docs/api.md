# API quick reference

The API is served by FastAPI from `tutor_api/`. The full configuration,
retrieval, image-context, and deployment notes are in [API.md](../API.md).

| Method | Path | Input | Output | Errors |
|---|---|---|---|---|
| `GET` | `/api/health` | None | `{"status":"ok"}` | None expected |
| `GET` | `/api/catalog` | None | JSON catalog grouped by grade and subject; entries include stable IDs and bilingual labels | `503` JSON with `code: "server"` if the catalog cannot load |
| `POST` | `/api/questions/split` | `{"question":"...","ui_language":"mn"}` | JSON `{"questions":[...]}`; preserves a single input as one question and separates multi-question text | `400` with `code: "too_many_questions"` above 10; `429` or `502` for provider/split failures |
| `POST` | `/api/chat` | JSON request below | `text/event-stream` events: `status`, `sources`, optional `image_status`, `delta`, then `done`; an `error` event can report a stream error | Validation/selection errors use JSON; rate limits and provider/server errors are reported as documented in [API.md](../API.md) |

## Chat request

```json
{
  "chat_id": "demo-chat",
  "mode": "textbook",
  "grade": 10,
  "subject_id": "catalog-subject-id",
  "question": "Enter a textbook question",
  "history": [],
  "ui_language": "mn",
  "source_limit": 5
}
```

`mode` can be `textbook`, `general`, or `page_explain`. Textbook and page
explanation requests require a grade and subject. `page_explain` also requires
`page_start`; `page_end` is optional and the inclusive range is capped at 20
pages. Questions must contain 1–2,000 non-whitespace characters. Only the
latest ten history messages are forwarded. `source_limit` must be between 3
and 15.

The browser calls `/api/questions/split` for new Textbook-mode submissions.
The configured Gemini model returns the original input as one item or separates
it into up to 10 questions. The browser then submits each question separately,
so retrieval and citations are independent; the same prior chat history is
used for every item. The splitter does not answer questions, rephrase extracted
questions, or silently truncate an oversized worksheet. This additional model
call adds latency and provider usage to Textbook-mode submissions.

## SSE example

```text
event: status
data: {"stage":"searching"}

event: sources
data: {"sources":[...]}

event: status
data: {"stage":"writing"}

event: delta
data: {"text":"..."}

event: done
data: {"status":"done"}
```

The exact source fields, page-label semantics, image limits, and error codes
are described in [API.md](../API.md). Page labels are Medle reader labels when
available, not verified printed folio numbers.
