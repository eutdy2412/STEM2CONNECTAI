import asyncio
import io
import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image

from ingestion.stages.embed_store import (
    DOCUMENT_FORMAT,
    QUERY_FORMAT,
)
from eval.run_eval import load_cases, measure_case
from tutor_api.backend import (
    QuestionLimitError,
    QuestionSplitError,
    TutorBackend,
    _bm25_rank,
    _reciprocal_rank_fusion,
    _should_rewrite_query,
)
from tutor_api.catalog import catalog_from_records
from tutor_api.documents import DocumentPage
from tutor_api.main import create_app


SUBJECT = {
    "id": "grade-10-book-258",
    "subject_id": "grade-10-book-258",
    "book_id": "258",
    "subject": "Физик",
    "source_subject": "Физик",
    "name": {"en": "Physics", "mn": "Физик"},
}
CATALOG = {"grades": [{"grade": 10, "subjects": [SUBJECT]}]}
REQUEST = {
    "chat_id": "c_1",
    "grade": 10,
    "subject_id": SUBJECT["subject_id"],
    "question": "What is force?",
    "history": [],
    "ui_language": "en",
}


class StubBackend:
    def __init__(self, events=None, error=None, split_result=None, split_error=None):
        self.received = None
        self.events = events or []
        self.error = error
        self.split_question = None
        self.split_result = split_result or ["What is force?"]
        self.split_error = split_error

    def catalog(self):
        return CATALOG

    async def split_questions(self, question):
        self.split_question = question
        if self.split_error:
            raise self.split_error
        return self.split_result

    async def chat_events(self, request, subject):
        self.received = (request, subject)
        for event in self.events:
            yield event
        if self.error:
            raise self.error


class FakeCollection:
    def __init__(self, records=None):
        self.metadata = {
            "embedding_provider": "google-genai",
            "embedding_model": "gemini-embedding-2",
            "embedding_api_version": "v1beta",
            "embedding_mode": "text",
            "embedding_document_format": DOCUMENT_FORMAT,
            "embedding_query_format": QUERY_FORMAT,
            "embedding_dimension": 2,
        }
        self.records = records if records is not None else [
            {
                "id": "chunk-a",
                "document": "Force changes an object's motion.",
                "metadata": {
                    "grade": "10",
                    "subject": "Физик",
                    "book_id": "258",
                    "page_start": 42,
                    "page_end": 43,
                    "source_url": "https://medle.mn/book/258",
                },
            }
        ]
        self.query_args = None
        self.get_args = None
        self.query_calls = 0
        self.get_calls = 0

    def query(self, **kwargs):
        self.query_calls += 1
        self.query_args = kwargs
        records = self._matching_records(kwargs["where"])[:kwargs["n_results"]]
        return {
            "ids": [[record["id"] for record in records]],
            "documents": [[record["document"] for record in records]],
            "metadatas": [[record["metadata"] for record in records]],
        }

    def get(self, **kwargs):
        self.get_calls += 1
        self.get_args = kwargs
        records = self._matching_records(kwargs["where"])
        return {
            "ids": [record["id"] for record in records],
            "documents": [record["document"] for record in records],
            "metadatas": [record["metadata"] for record in records],
        }

    def count(self):
        return len(self.records)

    def _matching_records(self, where):
        return [
            record
            for record in self.records
            if self._matches_where(record["metadata"], where)
        ]

    @classmethod
    def _matches_where(cls, metadata, clause):
        if "$and" in clause:
            return all(cls._matches_where(metadata, item) for item in clause["$and"])
        if "$or" in clause:
            return any(cls._matches_where(metadata, item) for item in clause["$or"])
        for key, condition in clause.items():
            value = metadata.get(key)
            if isinstance(condition, dict):
                operator, expected = next(iter(condition.items()))
                if operator == "$gte" and not (isinstance(value, (int, float)) and value >= expected):
                    return False
                if operator == "$lte" and not (isinstance(value, (int, float)) and value <= expected):
                    return False
            elif value != condition:
                return False
        return True


class FakeModels:
    def __init__(self, answer="Newton's first law applies [1]."):
        self.answer = answer
        self.embedding_input = None
        self.embedding_inputs = []
        self.contents = None
        self.config = None
        self.split_contents = None
        self.split_config = None
        self.split_response = None
        self.split_error = None
        self.embedding_error = None
        self.started = threading.Event()
        self.closed = False

    async def embed_content(self, *, model, contents):
        self.embedding_input = contents
        self.embedding_inputs.append(contents)
        if self.embedding_error:
            raise self.embedding_error
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1, 0.2])])

    async def generate_content_stream(self, *, model, contents, config):
        self.contents = contents
        self.config = config
        models = self

        async def chunks():
            try:
                models.started.set()
                if models.answer == "__BLOCK__":
                    await asyncio.Event().wait()
                for part in models.answer.split("|"):
                    yield SimpleNamespace(text=part)
            finally:
                models.closed = True

        return chunks()

    async def generate_content(self, *, model, contents, config):
        self.split_contents = contents
        self.split_config = config
        if self.split_error:
            raise self.split_error
        return SimpleNamespace(text=self.split_response)


class FakeClient:
    def __init__(self, models):
        self.aio = SimpleNamespace(models=models, aclose=self.close)
        self.closed = False

    async def close(self):
        self.closed = True


def parse_sse(body):
    events = []
    current = {}
    for line in body.splitlines():
        if line.startswith("event: "):
            current["event"] = line[7:]
        elif line.startswith("data: "):
            current["data"] = json.loads(line[6:])
            events.append(current)
            current = {}
    return events


class TutorApiTests(unittest.TestCase):
    def test_catalog_lists_only_represented_grade_books_with_bilingual_names(self):
        result = catalog_from_records(
            [
                {"grade": "10", "subject": "Физик", "book_id": "258"},
                {"grade": "11", "subject": "Хими", "book_id": "271"},
                {"grade": "10", "subject": "Физик", "book_id": "258"},
                {"grade": "12", "subject": "Unsupported", "book_id": "999"},
                {
                    "grade": "10",
                    "subject": "Физик",
                    "book_id": "258",
                    "book_title": "Unverified local title",
                    "edition": "2024",
                },
            ]
        )
        self.assertEqual([item["grade"] for item in result["grades"]], [10, 11, 12])
        physics = result["grades"][0]["subjects"][0]
        self.assertEqual(physics["subject_id"], "grade-10-book-258")
        self.assertEqual(physics["name"], {"en": "Physics", "mn": "Физик"})
        self.assertEqual(
            physics["book_label"],
            {"en": "Physics · Grade 10", "mn": "Физик · 10-р анги"},
        )
        self.assertEqual(physics["book_label_kind"], "catalog")
        self.assertFalse(physics["book_label_is_official"])
        self.assertEqual(len(physics["starter_questions"]["en"]), 3)
        self.assertNotIn("book_title", physics)
        self.assertEqual(result["grades"][2]["subjects"][0]["name"]["en"], "Unsupported")

    def test_fourteen_books_get_distinct_catalog_labels_and_bilingual_subjects(self):
        # Twelve source books plus two synthetic same-subject variants exercise
        # unique labels without adding unsupported books to the production catalog.
        source_books = [
            ("10", "Биологи", "257"),
            ("10", "Газарзүй", "259"),
            ("10", "Монголын түүх", "262"),
            ("10", "Нийгэм судлал", "461"),
            ("10", "Физик", "258"),
            ("10", "Хими", "260"),
            ("11", "Биологи", "417"),
            ("11", "Газарзүй", "270"),
            ("11", "Монголын түүх", "485"),
            ("11", "Нийгэм судлал", "7"),
            ("11", "Физик", "269"),
            ("11", "Хими", "271"),
            ("10", "Физик", "258-alt"),
            ("11", "Монголын түүх", "485-alt"),
        ]
        result = catalog_from_records(
            [
                {"grade": grade, "subject": subject, "book_id": book_id}
                for grade, subject, book_id in source_books
            ]
        )
        books = [
            book
            for grade in result["grades"]
            for book in grade["subjects"]
        ]
        self.assertEqual(len(books), 14)
        english_labels = [book["book_label"]["en"] for book in books]
        mongolian_labels = [book["book_label"]["mn"] for book in books]
        self.assertEqual(len(set(english_labels)), 14)
        self.assertEqual(len(set(mongolian_labels)), 14)
        self.assertIn("Physics · Grade 10 · Book 258", english_labels)
        self.assertIn("Physics · Grade 10 · Book 258-alt", english_labels)
        for book in books:
            self.assertEqual(set(book["name"]), {"en", "mn"})
            self.assertEqual(book["book_label_kind"], "catalog")
            self.assertFalse(book["book_label_is_official"])
            self.assertNotIn("book_title", book)
            self.assertNotIn("edition", book)

    def test_catalog_and_health_routes(self):
        backend, _models, _client = self._real_backend()
        client = TestClient(create_app(backend))
        self.assertEqual(client.get("/api/catalog").json(), CATALOG)
        health = client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok"})
        readiness = client.get("/api/ready")
        self.assertEqual(readiness.status_code, 200)
        self.assertEqual(
            readiness.json(),
            {
                "status": "ok",
                "checks": {
                    "chroma": {"status": "ok", "indexed_chunks": 1},
                    "gemini_api_key": {"status": "ok", "configured": True},
                },
            },
        )

    def test_health_reports_empty_index_and_missing_gemini_key(self):
        empty_backend, _models, _client = self._real_backend(
            collection=FakeCollection(records=[])
        )
        empty_client = TestClient(create_app(empty_backend))
        self.assertEqual(empty_client.get("/api/health").status_code, 200)
        empty_readiness = empty_client.get("/api/ready")
        self.assertEqual(empty_readiness.status_code, 503)
        self.assertEqual(empty_readiness.json()["checks"]["chroma"]["indexed_chunks"], 0)
        self.assertEqual(empty_readiness.json()["checks"]["chroma"]["status"], "error")

        missing_key_backend, _models, _client = self._real_backend()
        missing_key_backend._api_key_loader = lambda: ""
        missing_key_client = TestClient(create_app(missing_key_backend))
        self.assertEqual(missing_key_client.get("/api/health").status_code, 200)
        key_readiness = missing_key_client.get("/api/ready")
        self.assertEqual(key_readiness.status_code, 503)
        self.assertEqual(
            key_readiness.json()["checks"]["gemini_api_key"],
            {"status": "error", "configured": False},
        )

    def test_feedback_endpoint_appends_validated_jsonl_records(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            feedback_path = Path(temp_dir) / "rag_feedback.jsonl"
            client = TestClient(create_app(StubBackend(), feedback_path=feedback_path))
            down = client.post(
                "/api/feedback",
                json={
                    "request_id": "request-123",
                    "rating": "down",
                    "reason": "  Wrong page  ",
                },
            )
            up = client.post(
                "/api/feedback",
                json={"request_id": "request-456", "rating": "up"},
            )

            self.assertEqual(down.status_code, 200)
            self.assertEqual(up.json(), {"status": "accepted"})
            records = [
                json.loads(line)
                for line in feedback_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(records[0]["request_id"], "request-123")
            self.assertEqual(records[0]["rating"], "down")
            self.assertEqual(records[0]["reason"], "Wrong page")
            self.assertEqual(records[1]["rating"], "up")
            self.assertIsNone(records[1]["reason"])

        invalid_client = TestClient(create_app(StubBackend()))
        self.assertEqual(
            invalid_client.post(
                "/api/feedback",
                json={"request_id": "request-1", "rating": "neutral"},
            ).status_code,
            422,
        )

    def test_question_split_api_returns_split_questions_and_validates_input(self):
        backend = StubBackend(split_result=["What is force?", "Define energy."])
        client = TestClient(create_app(backend))
        response = client.post(
            "/api/questions/split",
            json={"question": "  What is force? Define energy.  ", "ui_language": "en"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"questions": ["What is force?", "Define energy."]})
        self.assertEqual(backend.split_question, "What is force? Define energy.")
        too_long = client.post(
            "/api/questions/split",
            json={"question": "x" * 2001, "ui_language": "en"},
        )
        self.assertEqual(too_long.status_code, 422)

    def test_question_split_api_exposes_limit_and_provider_errors_safely(self):
        limit_client = TestClient(create_app(StubBackend(split_error=QuestionLimitError())))
        limit = limit_client.post(
            "/api/questions/split",
            json={"question": "worksheet", "ui_language": "en"},
        )
        self.assertEqual(limit.status_code, 400)
        self.assertEqual(limit.json()["code"], "too_many_questions")
        self.assertIn("10", limit.json()["message"])

        failure_client = TestClient(
            create_app(StubBackend(split_error=RuntimeError("provider detail")))
        )
        with self.assertLogs("tutor_api.main", level="ERROR") as logged:
            failure = failure_client.post(
                "/api/questions/split",
                json={"question": "worksheet", "ui_language": "en"},
            )
        self.assertEqual(failure.status_code, 502)
        self.assertEqual(failure.json()["code"], "server")
        self.assertNotIn("provider detail", failure.text)
        self.assertTrue(any("provider detail" in entry for entry in logged.output))

    def test_catalog_failure_is_logged_without_leaking_details_to_response(self):
        client = TestClient(create_app(StubBackend()))
        with patch.object(
            StubBackend, "catalog", side_effect=RuntimeError("missing catalog data")
        ):
            with self.assertLogs("tutor_api.main", level="ERROR") as logged:
                response = client.get("/api/catalog")

        self.assertEqual(response.status_code, 503)
        self.assertNotIn("missing catalog data", response.text)
        self.assertTrue(any("missing catalog data" in entry for entry in logged.output))

    def test_application_bootstraps_data_only_for_the_real_backend(self):
        with patch("tutor_api.main.prepare_external_data") as prepare:
            with TestClient(create_app()) as client:
                health = client.get("/api/ready")
                self.assertIn(health.status_code, (200, 503))
                self.assertIn(health.json()["status"], {"ok", "unhealthy"})
                self.assertEqual(
                    set(health.json()["checks"]),
                    {"chroma", "gemini_api_key"},
                )
            prepare.assert_called_once_with()

        with patch("tutor_api.main.prepare_external_data") as prepare:
            with TestClient(create_app(StubBackend())):
                pass
            prepare.assert_not_called()

    def test_cors_is_restricted_to_configured_frontend_origins(self):
        with patch.dict("os.environ", {"API_CORS_ORIGINS": "https://tutor.example"}):
            client = TestClient(create_app(StubBackend()))
        allowed = client.get(
            "/api/catalog", headers={"Origin": "https://tutor.example"}
        )
        denied = client.get(
            "/api/catalog", headers={"Origin": "http://localhost:5173"}
        )
        self.assertEqual(
            allowed.headers.get("access-control-allow-origin"),
            "https://tutor.example",
        )
        self.assertIsNone(denied.headers.get("access-control-allow-origin"))

    def test_chat_emits_status_sources_answer_and_done_in_order(self):
        backend, _models, _client = self._real_backend()
        with tempfile.TemporaryDirectory() as temp_dir:
            telemetry_path = Path(temp_dir) / "rag_events.jsonl"
            response = TestClient(
                create_app(backend, telemetry_path=telemetry_path)
            ).post("/api/chat", json=REQUEST)
            telemetry_record = json.loads(telemetry_path.read_text(encoding="utf-8"))
        events = parse_sse(response.text)
        self.assertEqual(
            [event["event"] for event in events],
            ["status", "status", "sources", "status", "delta", "done"],
        )
        self.assertEqual(events[0]["data"]["stage"], "searching")
        self.assertEqual(events[0]["data"]["detail"], "Searching textbook…")
        self.assertEqual(events[1]["data"]["stage"], "reading")
        self.assertEqual(events[1]["data"]["detail"], "Reading Medle pages 42–43…")
        self.assertEqual(events[3]["data"]["stage"], "writing")
        self.assertEqual(events[3]["data"]["detail"], "Writing explanation…")
        self.assertEqual(events[-1]["data"]["outcome"], "answered")
        self.assertEqual(events[-1]["data"]["request_id"], telemetry_record["request_id"])
        self.assertEqual(
            set(telemetry_record),
            {
                "request_id",
                "timestamp",
                "mode",
                "grade",
                "subject",
                "book_id",
                "raw_query",
                "rewritten_query",
                "top_k",
                "retrieved_chunk_ids",
                "outcome",
                "rewrite_ms",
                "retrieval_ms",
                "generation_ms",
                "total_ms",
            },
        )
        self.assertEqual(telemetry_record["outcome"], "answered")
        self.assertEqual(telemetry_record["raw_query"], REQUEST["question"])
        self.assertEqual(telemetry_record["rewritten_query"], REQUEST["question"])
        self.assertEqual(telemetry_record["retrieved_chunk_ids"], ["chunk-a"])
        self.assertEqual(telemetry_record["book_id"], "258")
        for stage in ("rewrite_ms", "retrieval_ms", "generation_ms", "total_ms"):
            self.assertIsInstance(telemetry_record[stage], float)

    def test_chat_rate_limit_returns_429_and_can_be_bypassed_for_tests(self):
        events = [
            {"event": "done", "data": {"status": "done", "outcome": "answered"}}
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            telemetry_path = Path(temp_dir) / "rate-limited.jsonl"
            client = TestClient(
                create_app(
                    StubBackend(events),
                    chat_rate_limit=1,
                    chat_rate_window_seconds=60,
                    telemetry_path=telemetry_path,
                )
            )
            first = client.post("/api/chat", json=REQUEST)
            limited = client.post("/api/chat", json=REQUEST)

            self.assertEqual(first.status_code, 200)
            self.assertEqual(limited.status_code, 429)
            self.assertEqual(limited.json()["code"], "rate_limited")
            self.assertEqual(limited.headers["Retry-After"], "60")
            self.assertTrue(limited.headers.get("X-Request-ID"))
            records = [
                json.loads(line)
                for line in telemetry_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual([record["outcome"] for record in records], ["answered", "error"])

        bypass_client = TestClient(
            create_app(
                StubBackend(events),
                chat_rate_limit=1,
                rate_limit_enabled=False,
            )
        )
        self.assertEqual(bypass_client.post("/api/chat", json=REQUEST).status_code, 200)
        self.assertEqual(bypass_client.post("/api/chat", json=REQUEST).status_code, 200)

    def test_invalid_chat_request_is_also_written_to_telemetry(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            telemetry_path = Path(temp_dir) / "invalid.jsonl"
            response = TestClient(
                create_app(StubBackend(), telemetry_path=telemetry_path)
            ).post("/api/chat", json={**REQUEST, "source_limit": 2})

            self.assertEqual(response.status_code, 422)
            self.assertTrue(response.headers.get("X-Request-ID"))
            record = json.loads(telemetry_path.read_text(encoding="utf-8"))
            self.assertEqual(record["request_id"], response.headers["X-Request-ID"])
            self.assertEqual(record["outcome"], "error")
            self.assertEqual(record["raw_query"], REQUEST["question"])

    def test_document_chat_upload_passes_pdf_and_question_context_to_tutor(self):
        backend = StubBackend(
            [
                {"event": "status", "data": {"stage": "searching"}},
                {"event": "sources", "data": {"sources": []}},
                {"event": "status", "data": {"stage": "writing"}},
                {"event": "delta", "data": {"text": "Хариулт [19]"}},
                {"event": "done", "data": {"status": "done", "title": "Соёл"}},
            ]
        )
        pdf_data = b"%PDF-1.7 test content"
        with patch(
            "tutor_api.main.extract_pdf_pages",
            return_value=[DocumentPage(page_number=19, text="Соёлын асуултууд")],
        ) as extract:
            response = TestClient(create_app(backend)).post(
                "/api/document-chat",
                data={
                    "chat_id": "c_2",
                    "question": "Answer every question from the Соёл section.",
                    "history": json.dumps([{"role": "user", "text": "Keep it compact."}]),
                    "ui_language": "en",
                    "system_prompt": "  Be accurate.  ",
                    "answer_instructions": "  One short answer per question.  ",
                },
                files={"file": ("worksheet.pdf", pdf_data, "application/pdf")},
            )

        self.assertEqual(response.status_code, 200)
        extract.assert_called_once_with(pdf_data)
        request, subject = backend.received
        self.assertIsNone(subject)
        self.assertEqual(request.mode, "document")
        self.assertEqual(request.question, "Answer every question from the Соёл section.")
        self.assertEqual(request.document_name, "worksheet.pdf")
        self.assertEqual(request.document_pages[0].page_number, 19)
        self.assertEqual(request._document_pdf, pdf_data)
        self.assertEqual(request.system_prompt, "Be accurate.")
        self.assertEqual(request.answer_instructions, "One short answer per question.")
        self.assertEqual(request.history[0].text, "Keep it compact.")
        self.assertIn("event: delta", response.text)

    def test_document_chat_rejects_non_pdf_and_json_chat_cannot_bypass_upload(self):
        backend = StubBackend()
        client = TestClient(create_app(backend))
        invalid = client.post(
            "/api/document-chat",
            data={"chat_id": "c_2", "question": "Answer the worksheet."},
            files={"file": ("worksheet.txt", b"not a PDF", "text/plain")},
        )
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.json()["code"], "document_invalid")

        bypass = client.post(
            "/api/chat",
            json={**REQUEST, "mode": "document"},
        )
        self.assertEqual(bypass.status_code, 400)
        self.assertEqual(bypass.json()["code"], "invalid")

    def test_document_chat_passes_only_the_requested_pdf_page_range(self):
        backend = StubBackend(
            [
                {"event": "status", "data": {"stage": "searching"}},
                {"event": "sources", "data": {"sources": []}},
                {"event": "status", "data": {"stage": "writing"}},
                {"event": "delta", "data": {"text": "Хариулт [1]"}},
                {"event": "done", "data": {"status": "done", "title": "Соёл"}},
            ]
        )
        pdf_data = b"%PDF-1.7 original"
        all_pages = [
            DocumentPage(page_number=number, text=f"Page {number}")
            for number in range(1, 34)
        ]
        selected_pages = all_pages[17:33]
        selected_pdf = b"%PDF-1.7 selected pages"

        with patch(
            "tutor_api.main.extract_pdf_pages",
            return_value=all_pages,
        ), patch(
            "tutor_api.main.select_pdf_page_range",
            return_value=(selected_pages, selected_pdf),
        ) as select_range:
            response = TestClient(create_app(backend)).post(
                "/api/document-chat",
                data={
                    "chat_id": "c_3",
                    "question": "Answer every exercise on PDF pages 18 to 33.",
                    "document_page_start": "18",
                    "document_page_end": "33",
                    "ui_language": "mn",
                },
                files={"file": ("worksheet.pdf", pdf_data, "application/pdf")},
            )

        self.assertEqual(response.status_code, 200)
        select_range.assert_called_once_with(pdf_data, all_pages, 18, 33)
        request, subject = backend.received
        self.assertIsNone(subject)
        self.assertEqual(
            [page.page_number for page in request.document_pages],
            list(range(18, 34)),
        )
        self.assertEqual(request.document_page_start, 18)
        self.assertEqual(request.document_page_end, 33)
        self.assertEqual(request._document_pdf, selected_pdf)

    def test_document_chat_can_opt_into_a_validated_textbook(self):
        backend = StubBackend(
            [{"event": "done", "data": {"status": "done", "title": "worksheet"}}]
        )
        with patch(
            "tutor_api.main.extract_pdf_pages",
            return_value=[DocumentPage(page_number=1, text="Worksheet")],
        ), patch(
            "tutor_api.main.select_pdf_page_range",
            return_value=(
                [DocumentPage(page_number=1, text="Worksheet")],
                b"%PDF-1.7 content",
            ),
        ):
            response = TestClient(create_app(backend)).post(
                "/api/document-chat",
                data={
                    "chat_id": "c_4",
                    "question": "Answer every task.",
                    "ui_language": "en",
                    "document_use_textbook": "true",
                    "grade": "10",
                    "subject_id": SUBJECT["subject_id"],
                    "source_limit": "7",
                },
                files={"file": ("worksheet.pdf", b"%PDF-1.7 content", "application/pdf")},
            )

        self.assertEqual(response.status_code, 200)
        request, subject = backend.received
        self.assertEqual(subject, SUBJECT)
        self.assertTrue(request.document_use_textbook)
        self.assertEqual(request.grade, "10")
        self.assertEqual(request.subject_id, SUBJECT["subject_id"])
        self.assertEqual(request.source_limit, 7)

    def test_document_chat_requires_a_valid_grade_and_book_for_textbook_mode(self):
        client = TestClient(create_app(StubBackend()))
        response = client.post(
            "/api/document-chat",
            data={
                "chat_id": "c_5",
                "question": "Answer every task.",
                "document_use_textbook": "true",
            },
            files={"file": ("worksheet.pdf", b"%PDF-1.7 content", "application/pdf")},
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["code"], "invalid")

    def test_invalid_request_and_unknown_grade_book_are_machine_readable(self):
        client = TestClient(create_app(StubBackend()))
        invalid = client.post("/api/chat", json={**REQUEST, "question": "  "})
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.json()["code"], "invalid")
        unknown = client.post("/api/chat", json={**REQUEST, "subject_id": "other"})
        self.assertEqual(unknown.status_code, 400)
        self.assertEqual(unknown.json()["code"], "invalid")

    def test_route_forwards_only_last_ten_history_messages(self):
        backend = StubBackend()
        history = [
            {"role": "user" if index % 2 == 0 else "assistant", "text": f"msg {index}"}
            for index in range(12)
        ]
        response = TestClient(create_app(backend)).post(
            "/api/chat", json={**REQUEST, "history": history}
        )
        self.assertEqual(response.status_code, 200)
        request, subject = backend.received
        self.assertEqual([item.text for item in request.history], [f"msg {i}" for i in range(2, 12)])
        self.assertEqual(subject["book_id"], "258")
        self.assertEqual(request.mode, "textbook")
        self.assertEqual(request.source_limit, 5)

    def test_chat_accepts_bounded_prompts_and_trims_whitespace(self):
        backend = StubBackend()
        client = TestClient(create_app(backend))
        response = client.post(
            "/api/chat",
            json={
                **REQUEST,
                "system_prompt": "  Be a patient tutor.  ",
                "answer_instructions": "  Answer each in one sentence.  ",
            },
        )
        self.assertEqual(response.status_code, 200)
        request, _subject = backend.received
        self.assertEqual(request.system_prompt, "Be a patient tutor.")
        self.assertEqual(request.answer_instructions, "Answer each in one sentence.")
        for key, value in (
            ("system_prompt", "x" * 2001),
            ("answer_instructions", "x" * 1001),
        ):
            with self.subTest(key=key):
                invalid = client.post(
                    "/api/chat",
                    json={**REQUEST, key: value},
                )
                self.assertEqual(invalid.status_code, 422)

    def test_general_mode_needs_no_catalog_selection_or_catalog_lookup(self):
        backend = StubBackend()
        client = TestClient(create_app(backend))
        missing_selection = {
            key: value
            for key, value in REQUEST.items()
            if key not in {"grade", "subject_id"}
        }
        self.assertEqual(client.post("/api/chat", json=missing_selection).status_code, 422)
        with patch.object(StubBackend, "catalog", side_effect=AssertionError("catalog called")):
            response = client.post(
                "/api/chat",
                json={
                    "chat_id": "c_general",
                    "mode": "general",
                    "question": "Explain gravity.",
                    "ui_language": "en",
                },
            )

        self.assertEqual(response.status_code, 200)
        request, subject = backend.received
        self.assertEqual(request.mode, "general")
        self.assertIsNone(request.grade)
        self.assertIsNone(request.subject_id)
        self.assertIsNone(subject)

    def test_source_limit_is_bounded(self):
        client = TestClient(create_app(StubBackend()))
        for value in (2, 16):
            with self.subTest(value=value):
                response = client.post(
                    "/api/chat",
                    json={**REQUEST, "source_limit": value},
                )
                self.assertEqual(response.status_code, 422)
        invalid_mode = client.post("/api/chat", json={**REQUEST, "mode": "other"})
        self.assertEqual(invalid_mode.status_code, 422)

    def test_page_explain_api_requires_and_forwards_a_valid_page_range(self):
        backend = StubBackend()
        client = TestClient(create_app(backend))
        page_request = {
            **REQUEST,
            "mode": "page_explain",
            "page_start": 42,
            "page_end": 44,
        }
        response = client.post("/api/chat", json=page_request)
        self.assertEqual(response.status_code, 200)
        request, subject = backend.received
        self.assertEqual(request.mode, "page_explain")
        self.assertEqual((request.page_start, request.page_end), (42, 44))
        self.assertEqual(subject["book_id"], "258")
        same_page = client.post(
            "/api/chat",
            json={
                **REQUEST,
                "mode": "page_explain",
                "page_start": 42,
            },
        )
        self.assertEqual(same_page.status_code, 200)
        self.assertEqual((backend.received[0].page_start, backend.received[0].page_end), (42, 42))

        for invalid in (
            {
                **{key: value for key, value in page_request.items() if key != "page_start"},
                "question": "Explain page 42.",
            },
            {**page_request, "page_start": True},
            {**page_request, "page_start": 0},
            {**page_request, "page_end": 41},
            {**page_request, "page_end": 62},
        ):
            with self.subTest(invalid=invalid):
                self.assertEqual(client.post("/api/chat", json=invalid).status_code, 422)

    def _real_backend(
        self,
        answer="Newton's first law applies [1].",
        collection=None,
        models=None,
        image_root=None,
    ):
        models = models or FakeModels(answer)
        client = FakeClient(models)
        backend = TutorBackend(
            catalog=CATALOG,
            collection=collection or FakeCollection(),
            client_factory=lambda _settings, _key: client,
            api_key_loader=lambda: "offline-test-key",
            chat_model="verified-test-model",
            image_root=image_root,
        )
        return backend, models, client

    def test_question_splitter_uses_structured_output_and_preserves_question_text(self):
        backend, models, client = self._real_backend()
        models.split_response = json.dumps({
            "questions": ["What is force?", "Define energy."],
        })

        result = asyncio.run(
            backend.split_questions("1. What is force?\n2. Define energy.")
        )

        self.assertEqual(result, ["What is force?", "Define energy."])
        self.assertEqual(models.split_contents, "Student input:\n1. What is force?\n2. Define energy.")
        self.assertEqual(models.split_config.response_mime_type, "application/json")
        self.assertIsNotNone(models.split_config.response_schema)
        self.assertTrue(client.closed)

    def test_question_splitter_keeps_multiple_choice_options_with_their_questions(self):
        backend, models, _client = self._real_backend()
        questions = [
            "What is force?\nA) A push or pull\nB) A type of energy",
            "Which is a unit of energy?\nA) Newton\nB) Joule",
        ]
        models.split_response = json.dumps({"questions": questions})

        result = asyncio.run(
            backend.split_questions(
                "1. What is force?\nA) A push or pull\nB) A type of energy\n"
                "2. Which is a unit of energy?\nA) Newton\nB) Joule"
            )
        )

        self.assertEqual(result, questions)
        instruction = models.split_config.system_instruction
        self.assertIn("answer choice", instruction)
        self.assertIn("attached to the question", instruction)

    def test_question_splitter_returns_original_for_single_question(self):
        backend, models, _client = self._real_backend()
        models.split_response = json.dumps({"questions": ["Reworded question?"]})
        original = "What is force?"

        self.assertEqual(asyncio.run(backend.split_questions(original)), [original])

    def test_question_splitter_rejects_over_limit_and_changed_text(self):
        backend, models, _client = self._real_backend()
        questions = [f"Question {index}?" for index in range(11)]
        models.split_response = json.dumps({"questions": questions})
        with self.assertRaises(QuestionLimitError):
            asyncio.run(backend.split_questions(" ".join(questions)))

        models.split_response = json.dumps({
            "questions": ["What is force?", "What is energy?"],
        })
        with self.assertRaises(QuestionSplitError):
            asyncio.run(backend.split_questions("What is force? Describe energy."))

    def _image_root(self, image_ids, image_bytes=None):
        root = Path(__file__).parent / f".image-context-{uuid4().hex}"
        root.mkdir()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        page_dir = root / "10rangi" / "Физик"
        page_dir.mkdir(parents=True)
        image_paths = [
            f"books/10rangi/Физик/042_{index:02}.png"
            for index in range(1, len(image_ids) + 1)
        ]
        manifest = {
            "grade": "10",
            "subject": "Физик",
            "book_id": "258",
            "page_index": 42,
            "image_paths": image_paths,
        }
        (page_dir / "page_042.json").write_text(json.dumps(manifest), encoding="utf-8")
        if image_bytes is not None:
            for index, _image_id in enumerate(image_ids, start=1):
                (page_dir / f"042_{index:02}.png").write_bytes(image_bytes(index))
        return root

    @staticmethod
    def _png_bytes(_index=1):
        image = Image.new("RGB", (4, 4), color=(12, 34, 56))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    def _image_collection(self, image_ids):
        return FakeCollection(
            [
                {
                    "id": "matching",
                    "document": "Force changes motion.",
                    "metadata": {
                        "grade": "10",
                        "subject": "Физик",
                        "book_id": "258",
                        "page_start": 42,
                        "page_end": 43,
                        "image_ids_json": json.dumps(image_ids),
                    },
                }
            ]
        )

    def test_real_service_filters_by_grade_subject_and_book_and_sends_only_matching_sources(self):
        collection = FakeCollection(
            [
                {
                    "id": "matching",
                    "document": "Force changes motion.",
                    "metadata": {
                        "grade": "10",
                        "subject": "Физик",
                        "book_id": "258",
                        "page_start": 42,
                        "page_end": 43,
                    },
                },
                {
                    "id": "wrong-book",
                    "document": "Irrelevant book content.",
                    "metadata": {"grade": "10", "subject": "Физик", "book_id": "999"},
                },
            ]
        )
        backend, models, _client = self._real_backend(collection=collection)
        events = asyncio.run(self._collect(backend))
        self.assertEqual(collection.query_args["where"], {"$and": [
            {"grade": "10"}, {"subject": "Физик"}, {"book_id": "258"}
        ]})
        self.assertEqual(models.embedding_input, "task: question answering | query: What is force?")
        source_event = next(event for event in events if event["event"] == "sources")
        self.assertEqual(
            [source["source_id"] for source in source_event["data"]["sources"]],
            ["matching"],
        )
        source = source_event["data"]["sources"][0]
        self.assertTrue(source["page_known"])
        self.assertEqual(source["page"], "42")
        self.assertEqual(source["page_end"], "43")
        self.assertEqual(source["page_kind"], "medle_reader_label")
        self.assertEqual(source["page_label"], "Medle pages 42–43")
        self.assertEqual(source["excerpt"], "Force changes motion.")
        self.assertEqual(source["grade"], "10")
        self.assertEqual(source["subject"], "Физик")
        self.assertNotIn("book_title", source)
        self.assertNotIn("chapter", source)
        self.assertIn(
            "[1] (Medle pages 42–43) Force changes motion.",
            models.contents[-1]["parts"][0]["text"],
        )
        self.assertLess(
            [event["event"] for event in events].index("sources"),
            [event["event"] for event in events].index("delta"),
        )

    def test_source_limit_controls_chroma_result_count(self):
        collection = FakeCollection()
        backend, _models, _client = self._real_backend(collection=collection)
        request = SimpleNamespace(
            question=REQUEST["question"],
            grade=REQUEST["grade"],
            ui_language="en",
            history=[],
            source_limit=9,
        )
        events = asyncio.run(self._collect_request(backend, request))
        self.assertEqual(collection.query_args["n_results"], 9)
        self.assertEqual(events[-1]["data"]["status"], "done")

    def test_retrieval_cache_reuses_normalized_queries_and_respects_top_k(self):
        collection = FakeCollection()
        backend, models, client = self._real_backend(collection=collection)

        async def retrieve(question, top_k=5):
            return await backend._retrieve(
                question,
                (),
                "10",
                SUBJECT,
                collection,
                client,
                top_k,
            )

        first = asyncio.run(retrieve("What is force?"))
        first[0]["excerpt"] = "mutated by caller"
        cached = asyncio.run(retrieve(" What   IS force? "))

        self.assertEqual(collection.query_calls, 1)
        self.assertEqual(collection.get_calls, 1)
        self.assertEqual(len(models.embedding_inputs), 1)
        self.assertNotEqual(cached[0]["excerpt"], "mutated by caller")

        asyncio.run(retrieve("What is force?", top_k=6))
        self.assertEqual(collection.query_calls, 2)
        self.assertEqual(len(models.embedding_inputs), 2)

    def test_bm25_ranks_exact_lexical_matches_and_rrf_combines_rankings(self):
        lexical_ranking = _bm25_rank(
            "Coulomb's law",
            [
                ("semantic", "Electric charge interacts through an inverse square force."),
                ("exact", "Coulomb's law describes the force between electric charges."),
            ],
            2,
        )
        self.assertEqual(lexical_ranking[0], "exact")
        self.assertEqual(
            _reciprocal_rank_fusion(
                [["semantic", "shared"], ["lexical", "shared"]],
                3,
            ),
            ["shared", "semantic", "lexical"],
        )

    def test_follow_up_reference_detection_covers_pronouns_and_part_numbers(self):
        self.assertTrue(_should_rewrite_query("Explain that formula."))
        self.assertTrue(_should_rewrite_query("Can you explain part 2?"))
        self.assertTrue(_should_rewrite_query("What about the second one?"))
        self.assertTrue(_should_rewrite_query("Яагаад?"))
        self.assertFalse(_should_rewrite_query("Define Newton's second law."))
        self.assertFalse(_should_rewrite_query("Explain more about Newton's second law."))

    def test_hybrid_retrieval_can_select_lexical_candidates_in_dense_scope(self):
        collection = FakeCollection(
            [
                {
                    "id": "dense-a",
                    "document": "Electric charges interact in a field.",
                    "metadata": {
                        "grade": "10",
                        "subject": "Физик",
                        "book_id": "258",
                        "page_start": 43,
                    },
                },
                {
                    "id": "overlap-b",
                    "document": "Coulomb's law describes electric force between charges.",
                    "metadata": {
                        "grade": "10",
                        "subject": "Физик",
                        "book_id": "258",
                        "page_start": 42,
                    },
                },
                {
                    "id": "lexical-c",
                    "document": "Coulomb's law is a relation between point charges.",
                    "metadata": {
                        "grade": "10",
                        "subject": "Физик",
                        "book_id": "258",
                        "page_start": 44,
                    },
                },
            ]
        )
        backend, _models, _client = self._real_backend(collection=collection)
        request = SimpleNamespace(
            question="Coulomb's law",
            grade=10,
            ui_language="en",
            history=[],
            source_limit=2,
        )
        events = asyncio.run(self._collect_request(backend, request))
        sources = next(event["data"]["sources"] for event in events if event["event"] == "sources")
        self.assertEqual(collection.query_args["n_results"], 2)
        self.assertEqual(
            collection.query_args["where"],
            collection.get_args["where"],
        )
        self.assertEqual(
            [source["source_id"] for source in sources],
            ["overlap-b", "dense-a"],
        )

    def test_retrieved_context_is_sorted_by_page_and_labels_each_source(self):
        collection = FakeCollection(
            [
                {
                    "id": "later-page",
                    "document": "The later textbook passage.",
                    "metadata": {
                        "grade": "10",
                        "subject": "Физик",
                        "book_id": "258",
                        "page_start": 44,
                    },
                },
                {
                    "id": "earlier-page",
                    "document": "The earlier textbook passage.",
                    "metadata": {
                        "grade": "10",
                        "subject": "Физик",
                        "book_id": "258",
                        "page_start": 42,
                    },
                },
            ]
        )
        backend, models, _client = self._real_backend(collection=collection)
        events = asyncio.run(self._collect(backend))
        sources = next(event["data"]["sources"] for event in events if event["event"] == "sources")
        context = models.contents[-1]["parts"][0]["text"]
        self.assertEqual(
            [source["source_id"] for source in sources],
            ["earlier-page", "later-page"],
        )
        self.assertIn("[1] (Medle page 42) The earlier textbook passage.", context)
        self.assertLess(context.index("Medle page 42"), context.index("Medle page 44"))

    def test_source_without_indexed_page_stays_unknown_with_medle_page_kind(self):
        collection = FakeCollection(
            [
                {
                    "id": "no-page",
                    "document": "Text with no indexed page metadata.",
                    "metadata": {
                        "grade": "10",
                        "subject": "Физик",
                        "book_id": "258",
                    },
                }
            ]
        )
        backend, _models, _client = self._real_backend(collection=collection)
        events = asyncio.run(self._collect(backend))
        source = next(
            event["data"]["sources"][0]
            for event in events
            if event["event"] == "sources"
        )
        self.assertFalse(source["page_known"])
        self.assertIsNone(source["page"])
        self.assertIsNone(source["page_end"])
        self.assertIsNone(source["page_label"])
        self.assertEqual(source["page_kind"], "medle_reader_label")
        self.assertEqual(source["excerpt"], "Text with no indexed page metadata.")

    def test_source_with_invalid_page_range_stays_unknown(self):
        collection = FakeCollection([
            {
                "id": "invalid-range",
                "document": "Text with inconsistent page metadata.",
                "metadata": {
                    "grade": "10",
                    "subject": "Физик",
                    "book_id": "258",
                    "page_start": 42,
                    "page_end": 41,
                },
            }
        ])
        backend, _models, _client = self._real_backend(collection=collection)
        events = asyncio.run(self._collect(backend))
        source = next(
            event["data"]["sources"][0]
            for event in events
            if event["event"] == "sources"
        )
        self.assertFalse(source["page_known"])
        self.assertIsNone(source["page"])
        self.assertIsNone(source["page_end"])
        self.assertIsNone(source["page_label"])

    def test_page_explain_retrieves_only_overlapping_chunks_from_the_selected_book(self):
        def record(chunk_id, start, end, text, *, grade="10", subject="Физик", book_id="258"):
            return {
                "id": chunk_id,
                "document": text,
                "metadata": {
                    "grade": grade,
                    "subject": subject,
                    "book_id": book_id,
                    "page_start": start,
                    "page_end": end,
                },
            }

        single_page_without_end = record("no-end-page-43", 43, 43, "Single page without end.")
        del single_page_without_end["metadata"]["page_end"]
        collection = FakeCollection([
            record("overlap-before", 40, 42, "Chunk ending on page 42."),
            record("overlap-middle", 43, 43, "Only page 43."),
            single_page_without_end,
            record("overlap-after", 44, 46, "Chunk starting on page 44."),
            record("outside", 45, 46, "Not a requested page."),
            record("wrong-grade", 43, 43, "Wrong grade.", grade="11"),
            record("wrong-subject", 43, 43, "Wrong subject.", subject="Хими"),
            record("wrong-book", 43, 43, "Wrong book.", book_id="999"),
            record("unknown-page", None, None, "No page metadata."),
        ])
        backend, models, _client = self._real_backend(
            collection=collection,
            answer="The page explains force [2].",
        )
        request = SimpleNamespace(
            mode="page_explain",
            question="Explain the content on Medle pages 42–44.",
            page_start=42,
            page_end=44,
            grade=10,
            ui_language="en",
            history=[
                SimpleNamespace(role="user", text="What is gravity?"),
                SimpleNamespace(role="assistant", text="Gravity attracts masses."),
            ],
            source_limit=5,
        )
        events = asyncio.run(self._collect_request(backend, request))
        self.assertEqual(collection.query_args, None)
        page_filter = collection.get_args["where"]["$and"]
        self.assertEqual(page_filter[:3], [
            {"grade": "10"}, {"subject": "Физик"}, {"book_id": "258"}
        ])
        self.assertEqual(page_filter[3:], [
            {"page_start": {"$lte": 44}},
            {"$or": [
                {"page_end": {"$gte": 42}},
                {"page_start": {"$gte": 42}},
            ]},
        ])
        self.assertIsNone(models.embedding_input)
        self.assertEqual(len(models.contents), 1)
        source_event = next(event for event in events if event["event"] == "sources")
        sources = source_event["data"]["sources"]
        self.assertEqual(
            [source["source_id"] for source in sources],
            ["overlap-before", "no-end-page-43", "overlap-middle", "overlap-after"],
        )
        self.assertEqual([source["n"] for source in sources], [1, 2, 3, 4])
        prompt = models.contents[-1]["parts"][0]["text"]
        self.assertIn("[1] (Medle pages 40–42) Chunk ending on page 42.", prompt)
        self.assertIn("[2] (Medle page 43) Single page without end.", prompt)
        self.assertIn("[3] (Medle page 43) Only page 43.", prompt)
        self.assertIn("[4] (Medle pages 44–46) Chunk starting on page 44.", prompt)
        self.assertNotIn("Not a requested page.", prompt)
        self.assertNotIn("Gravity", prompt)
        self.assertIn(
            "The selected Medle page or range is the topic scope",
            models.config.system_instruction,
        )
        self.assertNotIn("CLARIFICATION:", models.config.system_instruction)
        self.assertIn(
            "include at least one citation marker in the answer",
            models.config.system_instruction,
        )
        self.assertEqual(
            next(event["data"]["text"] for event in events if event["event"] == "delta"),
            "The page explains force [2].",
        )

    def test_page_explain_preserves_required_citation_validation(self):
        backend, models, _client = self._real_backend(answer="This explanation has no citation.")
        request = SimpleNamespace(
            mode="page_explain",
            question="Explain this page.",
            page_start=42,
            page_end=43,
            grade=10,
            ui_language="en",
            history=[],
        )
        events = asyncio.run(self._collect_request(backend, request))
        self.assertEqual(events[-1]["event"], "error")
        self.assertFalse(any(event["event"] == "delta" for event in events))

    def test_page_explain_uses_only_images_inside_the_requested_page_range(self):
        image_ids = ["page_042_i01", "page_045_i01"]
        root = self._image_root(image_ids[:1], self._png_bytes)
        collection = FakeCollection([
            {
                "id": "overlapping-chunk",
                "document": "Text from pages 42 through 45.",
                "metadata": {
                    "grade": "10",
                    "subject": "Физик",
                    "book_id": "258",
                    "page_start": 42,
                    "page_end": 45,
                    "image_ids_json": json.dumps(image_ids),
                },
            }
        ])
        backend, models, _client = self._real_backend(
            collection=collection,
            image_root=root,
        )
        request = SimpleNamespace(
            mode="page_explain",
            question="Explain the content on Medle page 42.",
            page_start=42,
            page_end=42,
            grade=10,
            ui_language="en",
            history=[],
        )
        events = asyncio.run(self._collect_request(backend, request))
        image_status = next(event for event in events if event["event"] == "image_status")
        self.assertEqual(image_status["data"], {"status": "used", "count": 1})
        image_parts = [
            part for part in models.contents[-1]["parts"]
            if getattr(part, "inline_data", None) is not None
        ]
        self.assertEqual(len(image_parts), 1)
        self.assertEqual(image_parts[0].inline_data.data, self._png_bytes())

    def test_associated_images_are_sent_with_their_source_and_preserve_citations(self):
        image_ids = ["page_042_i01"]
        root = self._image_root(image_ids, self._png_bytes)
        backend, models, _client = self._real_backend(
            collection=self._image_collection(image_ids),
            image_root=root,
        )
        events = asyncio.run(self._collect(backend))

        source_event = next(event for event in events if event["event"] == "sources")
        self.assertEqual(source_event["data"]["sources"][0]["source_id"], "matching")
        self.assertEqual(source_event["data"]["sources"][0]["n"], 1)
        self.assertEqual(source_event["data"]["sources"][0]["excerpt"], "Force changes motion.")
        self.assertNotIn("_image_ids", source_event["data"]["sources"][0])
        image_status = next(event for event in events if event["event"] == "image_status")
        self.assertEqual(image_status["data"], {"status": "used", "count": 1})

        parts = models.contents[-1]["parts"]
        self.assertIn("[1] (Medle pages 42–43) Force changes motion.", parts[0]["text"])
        self.assertIn("source [1]", parts[1]["text"])
        image_part = parts[2]
        self.assertEqual(image_part.inline_data.mime_type, "image/png")
        self.assertEqual(image_part.inline_data.data, self._png_bytes())
        self.assertEqual(
            next(event["data"]["text"] for event in events if event["event"] == "delta"),
            "Newton's first law applies [1].",
        )

    def test_single_page_image_association_works_without_page_end_metadata(self):
        image_ids = ["page_042_i01"]
        root = self._image_root(image_ids, self._png_bytes)
        collection = self._image_collection(image_ids)
        del collection.records[0]["metadata"]["page_end"]
        backend, models, _client = self._real_backend(
            collection=collection,
            image_root=root,
        )
        events = asyncio.run(self._collect(backend))

        image_status = next(event for event in events if event["event"] == "image_status")
        self.assertEqual(image_status["data"], {"status": "used", "count": 1})
        image_parts = [
            part for part in models.contents[-1]["parts"]
            if getattr(part, "inline_data", None) is not None
        ]
        self.assertEqual(len(image_parts), 1)
        self.assertEqual(image_parts[0].inline_data.mime_type, "image/png")

    def test_image_outside_indexed_source_range_is_not_attached(self):
        image_ids = ["page_042_i01"]
        root = self._image_root(image_ids, self._png_bytes)
        collection = self._image_collection(image_ids)
        collection.records[0]["metadata"]["page_start"] = 40
        collection.records[0]["metadata"]["page_end"] = 41
        backend, models, _client = self._real_backend(
            collection=collection,
            image_root=root,
        )
        events = asyncio.run(self._collect(backend))

        image_status = next(event for event in events if event["event"] == "image_status")
        self.assertEqual(image_status["data"], {"status": "text_only", "warning": "missing"})
        self.assertEqual(len(models.contents[-1]["parts"]), 1)
        self.assertIn(
            "[1] (Medle pages 40–41) Force changes motion.",
            models.contents[-1]["parts"][0]["text"],
        )
        self.assertTrue(any(event["event"] == "delta" for event in events))

    def test_missing_and_invalid_images_fall_back_to_text_with_safe_status(self):
        image_ids = ["page_042_i01"]
        missing_root = Path(__file__).parent / f".missing-image-root-{threading.get_ident()}"
        backend, models, _client = self._real_backend(
            collection=self._image_collection(image_ids),
            image_root=missing_root,
        )
        events = asyncio.run(self._collect(backend))
        image_status = next(event for event in events if event["event"] == "image_status")
        self.assertEqual(image_status["data"], {"status": "text_only", "warning": "missing"})
        self.assertEqual(len(models.contents[-1]["parts"]), 1)
        self.assertIn(
            "[1] (Medle pages 42–43) Force changes motion.",
            models.contents[-1]["parts"][0]["text"],
        )
        self.assertNotIn(str(missing_root), json.dumps(events))

        root = self._image_root(image_ids, lambda _index: b"not an image")
        backend, models, _client = self._real_backend(
            collection=self._image_collection(image_ids),
            image_root=root,
        )
        events = asyncio.run(self._collect(backend))
        image_status = next(event for event in events if event["event"] == "image_status")
        self.assertEqual(image_status["data"], {"status": "text_only", "warning": "invalid"})
        self.assertEqual(len(models.contents[-1]["parts"]), 1)
        self.assertTrue(any(event["event"] == "delta" for event in events))

    def test_image_count_and_byte_limits_report_fallback_without_dropping_text(self):
        image_ids = [f"page_042_i{index:02}" for index in range(1, 8)]
        root = self._image_root(image_ids, self._png_bytes)
        backend, models, _client = self._real_backend(
            collection=self._image_collection(image_ids),
            image_root=root,
        )
        events = asyncio.run(self._collect(backend))
        image_status = next(event for event in events if event["event"] == "image_status")
        self.assertEqual(image_status["data"], {"status": "partial", "warning": "limit"})
        self.assertEqual(
            sum(hasattr(part, "inline_data") and part.inline_data is not None
                for part in models.contents[-1]["parts"]),
            4,
        )
        self.assertIn(
            "[1] (Medle pages 42–43) Force changes motion.",
            models.contents[-1]["parts"][0]["text"],
        )

        root = self._image_root(["page_042_i01"], lambda _index: b"x" * (5 * 1024 * 1024 + 1))
        backend, models, _client = self._real_backend(
            collection=self._image_collection(["page_042_i01"]),
            image_root=root,
        )
        events = asyncio.run(self._collect(backend))
        image_status = next(event for event in events if event["event"] == "image_status")
        self.assertEqual(image_status["data"], {"status": "text_only", "warning": "limit"})
        self.assertEqual(len(models.contents[-1]["parts"]), 1)
        self.assertTrue(any(event["event"] == "delta" for event in events))

        duplicate_ids = ["page_042_i01"] * 6
        root = self._image_root(duplicate_ids, self._png_bytes)
        backend, models, _client = self._real_backend(
            collection=self._image_collection(duplicate_ids),
            image_root=root,
        )
        events = asyncio.run(self._collect(backend))
        image_status = next(event for event in events if event["event"] == "image_status")
        self.assertEqual(image_status["data"], {"status": "used", "count": 1})
        self.assertEqual(
            sum(
                hasattr(part, "inline_data") and part.inline_data is not None
                for part in models.contents[-1]["parts"]
            ),
            1,
        )

    async def _collect(self, backend):
        request = SimpleNamespace(
                question=REQUEST["question"],
                grade=REQUEST["grade"],
                ui_language="en",
                history=[],
            )
        return await self._collect_request(backend, request)

    async def _collect_request(self, backend, request):
        events = []
        async for event in backend.chat_events(request, SUBJECT):
            events.append(event)
        return events

    def test_generated_citations_are_matched_and_raw_html_removed(self):
        backend, _models, _client = self._real_backend(
            answer="Supported [1], invented [8]. <b>HTML</b>"
        )
        events = asyncio.run(self._collect(backend))
        delta = next(event["data"]["text"] for event in events if event["event"] == "delta")
        self.assertEqual(delta, "Supported [1], invented . HTML")
        self.assertNotIn("<", delta)

    def test_valid_non_first_source_citation_is_preserved(self):
        collection = FakeCollection(
            [
                {
                    "id": "source-one",
                    "document": "First source passage.",
                    "metadata": {
                        "grade": "10",
                        "subject": "Физик",
                        "book_id": "258",
                        "page_start": 42,
                        "page_end": 42,
                    },
                },
                {
                    "id": "source-two",
                    "document": "Second source passage.",
                    "metadata": {
                        "grade": "10",
                        "subject": "Физик",
                        "book_id": "258",
                        "page_start": 43,
                        "page_end": 43,
                    },
                },
            ]
        )
        backend, _models, _client = self._real_backend(
            answer="The second passage supports this claim [2].",
            collection=collection,
        )
        events = asyncio.run(self._collect(backend))
        delta = next(event["data"]["text"] for event in events if event["event"] == "delta")
        self.assertEqual(delta, "The second passage supports this claim [2].")

    def test_uncited_answer_fails_closed_without_fabricated_citation_or_delta(self):
        backend, _models, _client = self._real_backend(answer="This answer has no citation.")
        events = asyncio.run(self._collect(backend))
        self.assertNotIn("delta", [event["event"] for event in events])
        error = events[-1]
        self.assertEqual(error["event"], "error")
        self.assertEqual(error["data"]["code"], "server")
        self.assertNotIn("[1]", json.dumps(events))

    def test_tutor_greetings_and_identity_questions_skip_textbook_retrieval(self):
        requests = (
            ("hello", "Hello! I am an AI tutor for Mongolian grade 10 and 11 textbooks."),
            ("What are you?", "I am an AI tutor for Mongolian grade 10 and 11 textbooks."),
            (
                "What subjects do you cover?",
                "I help with Chemistry, Physics, Biology, Social Studies, History, and Geography.",
            ),
            ("Чи хэн бэ?", "Би Монголын 10, 11-р ангийн сурах бичгийн AI багш."),
        )
        for question, answer in requests:
            with self.subTest(question=question):
                backend, models, _client = self._real_backend(answer=answer)
                request = SimpleNamespace(
                    mode="textbook",
                    question=question,
                    grade=10,
                    ui_language="mn" if question.startswith("Чи") else "en",
                    history=[],
                )
                with patch.object(
                    backend,
                    "_collection",
                    side_effect=AssertionError("Textbook retrieval should be skipped"),
                ), patch.object(
                    backend,
                    "_load_source_images",
                    side_effect=AssertionError("Textbook images should be skipped"),
                ):
                    events = asyncio.run(self._collect_request(backend, request))

                self.assertEqual(events[-1]["data"]["outcome"], "answered")
                self.assertEqual(
                    next(event["data"]["text"] for event in events if event["event"] == "delta"),
                    answer,
                )
                self.assertEqual(
                    next(event["data"] for event in events if event["event"] == "sources"),
                    {"sources": []},
                )
                self.assertIsNone(models.embedding_input)
                self.assertIn("grades 10 and 11", models.config.system_instruction)
                self.assertIn(
                    "Chemistry, Physics, Biology, Social Studies, History, and Geography",
                    models.config.system_instruction,
                )
                self.assertNotIn(
                    "reading",
                    [
                        event["data"].get("stage")
                        for event in events
                        if event["event"] == "status"
                    ],
                )

    def test_not_found_is_explicit_and_never_emits_answer_delta(self):
        backend, _models, _client = self._real_backend(answer="NOT_FOUND")
        events = asyncio.run(self._collect(backend))
        self.assertEqual(events[-1]["event"], "done")
        self.assertEqual(events[-1]["data"]["status"], "not_found")
        self.assertEqual(events[-1]["data"]["outcome"], "not_found")
        self.assertNotIn("delta", [event["event"] for event in events])

    def test_underspecified_question_without_passages_requests_clarification(self):
        collection = FakeCollection(records=[])
        backend, models, _client = self._real_backend(
            collection=collection,
            answer="CLARIFICATION: Which topic would you like me to explain?",
        )
        request = SimpleNamespace(
            mode="textbook",
            question="Explain me this topic.",
            grade=10,
            ui_language="en",
            history=[],
        )
        events = asyncio.run(self._collect_request(backend, request))
        self.assertEqual(events[-1]["data"]["status"], "done")
        self.assertEqual(events[-1]["data"]["outcome"], "clarification")
        sources_event = next(event for event in events if event["event"] == "sources")
        self.assertEqual(sources_event["data"], {"sources": []})
        reading_event = next(
            event
            for event in events
            if event["event"] == "status" and event["data"].get("stage") == "reading"
        )
        self.assertIn("Reading", reading_event["data"]["detail"])
        delta = next(event["data"]["text"] for event in events if event["event"] == "delta")
        self.assertEqual(delta, "Which topic would you like me to explain?")
        self.assertNotIn("CLARIFICATION:", delta)
        self.assertIsNotNone(models.contents)
        self.assertIn("recent conversation", models.config.system_instruction)

    def test_custom_prompts_apply_to_answer_without_overriding_tutor_rules(self):
        backend, models, _client = self._real_backend()
        request = SimpleNamespace(
            mode="textbook",
            question="What is force?",
            grade=10,
            ui_language="en",
            history=[],
            source_limit=5,
            system_prompt="Be a patient tutor.",
            answer_instructions="Answer in one concise sentence.",
        )
        asyncio.run(self._collect_request(backend, request))
        instruction = models.config.system_instruction
        self.assertIn("Be a patient tutor.", instruction)
        self.assertIn("Answer in one concise sentence.", instruction)
        self.assertIn("must not override accuracy, retrieval, safety, or citation requirements", instruction)
        self.assertIn(
            "Cite supported factual claims by placing [n] markers at the end of key facts",
            instruction,
        )

    def test_textbook_prompt_requires_synthesized_answers_and_exact_citations(self):
        backend, models, _client = self._real_backend()
        request = SimpleNamespace(
            mode="textbook",
            question="Summarize the main idea.",
            grade=10,
            ui_language="en",
            history=[],
            source_limit=5,
        )
        asyncio.run(self._collect_request(backend, request))
        instruction = models.config.system_instruction
        self.assertIn("synthesize relevant information across them in your own words", instruction)
        self.assertIn("not a rearranged excerpt list", instruction)
        self.assertIn("formatted exactly as [n]", instruction)
        self.assertIn("never invent, renumber, or alter markers", instruction)

    def test_custom_prompts_also_apply_in_general_mode(self):
        backend, models, _client = self._real_backend(
            answer="A concise general answer."
        )
        request = SimpleNamespace(
            mode="general",
            question="What is culture?",
            ui_language="en",
            history=[],
            system_prompt="Use a friendly tone.",
            answer_instructions="Keep it brief.",
        )
        asyncio.run(self._collect_request(backend, request))
        instruction = models.config.system_instruction
        self.assertIn("Use a friendly tone.", instruction)
        self.assertIn("Keep it brief.", instruction)
        self.assertIn("Do not invent or include textbook citations", instruction)

    def test_clear_question_without_passages_remains_not_found(self):
        collection = FakeCollection(records=[])
        backend, models, _client = self._real_backend(
            collection=collection,
            answer="NOT_FOUND",
        )
        events = asyncio.run(self._collect(backend))
        self.assertEqual(events[-1]["data"]["status"], "not_found")
        sources_event = next(event for event in events if event["event"] == "sources")
        self.assertEqual(sources_event["data"], {"sources": []})
        self.assertIsNotNone(models.contents)
        self.assertNotIn("delta", [event["event"] for event in events])

    def test_golden_eval_dataset_has_twelve_cases_across_required_categories(self):
        cases = load_cases(Path(__file__).resolve().parents[1] / "eval" / "golden_questions.json")
        self.assertEqual(len(cases), 12)
        self.assertTrue(
            {
                "exact_formula",
                "exact_term",
                "multi_page_synthesis",
                "conversational_follow_up",
                "off_book_unanswerable",
            }.issubset({case["category"] for case in cases})
        )

    def test_eval_metrics_check_expected_pages_keywords_and_citation_numbers(self):
        case = {
            "expected_pages": [7, 8],
            "expected_keywords": ["Newton", "force"],
            "expected_outcome": "answered",
        }
        sources = [
            {
                "n": 1,
                "page_known": True,
                "page": "7",
                "page_end": "7",
                "excerpt": "Newton is the unit of force.",
            },
            {
                "n": 2,
                "page_known": True,
                "page": "9",
                "page_end": "9",
                "excerpt": "A different passage.",
            },
        ]
        result = measure_case(case, "Force is measured in Newtons [1][2].", sources, "answered")
        self.assertEqual(result["page_recall"], 0.5)
        self.assertEqual(result["keyword_recall"], 1.0)
        self.assertTrue(result["citation_valid"])
        self.assertTrue(result["outcome_correct"])

        invalid = measure_case(case, "Force is measured in Newtons [3].", sources, "answered")
        self.assertFalse(invalid["citation_valid"])

    def test_invalid_clarification_without_passages_fails_closed_as_not_found(self):
        collection = FakeCollection(records=[])
        backend, _models, _client = self._real_backend(
            collection=collection,
            answer="CLARIFICATION: This is probably about force.",
        )
        events = asyncio.run(self._collect(backend))
        self.assertEqual(events[-1]["data"]["status"], "not_found")
        self.assertNotIn("delta", [event["event"] for event in events])

    def test_page_explain_without_passages_still_returns_not_found_without_chat_call(self):
        collection = FakeCollection(records=[])
        backend, models, _client = self._real_backend(collection=collection)
        request = SimpleNamespace(
            mode="page_explain",
            question="Explain the content on Medle page 10.",
            page_start=10,
            page_end=10,
            grade=10,
            ui_language="en",
            history=[],
        )
        events = asyncio.run(self._collect_request(backend, request))
        self.assertEqual(events[-1]["data"]["status"], "not_found")
        self.assertIsNone(models.contents)

    def test_clarification_from_retrieved_text_does_not_require_a_citation(self):
        backend, models, _client = self._real_backend(
            answer="CLARIFICATION: Which part of force do you mean?"
        )
        events = asyncio.run(self._collect(backend))
        self.assertEqual(events[-1]["data"]["status"], "done")
        delta = next(event["data"]["text"] for event in events if event["event"] == "delta")
        self.assertEqual(delta, "Which part of force do you mean?")
        self.assertNotIn("CLARIFICATION:", delta)
        self.assertIn("do not guess from retrieved excerpts", models.config.system_instruction)

    def test_general_mode_can_ask_for_clarification(self):
        backend, models, _client = self._real_backend(
            answer="CLARIFICATION: Which topic do you mean?"
        )
        request = SimpleNamespace(
            question="Explain this topic.",
            ui_language="en",
            history=[],
            mode="general",
        )
        events = asyncio.run(self._collect_request(backend, request))
        delta = next(event["data"]["text"] for event in events if event["event"] == "delta")
        self.assertEqual(delta, "Which topic do you mean?")
        self.assertIn("in English", models.config.system_instruction)
        self.assertIn("do not guess what", models.config.system_instruction)

    def test_general_mode_skips_retrieval_and_streams_uncited_answer(self):
        backend, models, _client = self._real_backend(answer="Gravity attracts masses [1].")
        request = SimpleNamespace(
            question="Explain gravity.",
            ui_language="mn",
            history=[],
            mode="general",
        )
        with patch.object(backend, "_collection", side_effect=AssertionError("Chroma used")), patch.object(
            backend, "_load_source_images", side_effect=AssertionError("images loaded")
        ):
            events = asyncio.run(self._collect_request(backend, request))

        self.assertEqual(
            [event["event"] for event in events],
            ["status", "sources", "status", "delta", "done"],
        )
        self.assertEqual(events[1]["data"], {"sources": []})
        self.assertEqual(events[3]["data"]["text"], "Gravity attracts masses .")
        self.assertIsNone(models.embedding_input)
        self.assertNotIn("[1]", events[3]["data"]["text"])
        self.assertIn("in Mongolian", models.config.system_instruction)
        self.assertIn("Do not invent or include textbook citations", models.config.system_instruction)

    def test_document_mode_sends_pdf_and_extracted_pages_without_textbook_search(self):
        backend, models, _client = self._real_backend(
            answer="Соёлын үйлдвэрлэл нь бүтээлч салбарын үйл ажиллагаа юм [1]."
        )
        request = SimpleNamespace(
            question="Соёлын үйлдвэрлэл гэж юу вэ?",
            ui_language="mn",
            history=[],
            mode="document",
            document_name="worksheet.pdf",
            document_pages=[
                SimpleNamespace(page_number=19, text="Соёлын үйлдвэрлэл"),
            ],
            _document_pdf=b"%PDF-test-content",
            system_prompt="",
            answer_instructions="",
        )
        with patch.object(backend, "_collection", side_effect=AssertionError("Chroma used")), patch.object(
            backend, "_load_source_images", side_effect=AssertionError("textbook images loaded")
        ):
            events = asyncio.run(self._collect_request(backend, request))

        source_event = next(event for event in events if event["event"] == "sources")
        self.assertEqual(source_event["data"]["sources"][0]["page"], "19")
        self.assertEqual(source_event["data"]["sources"][0]["n"], 1)
        self.assertEqual(source_event["data"]["sources"][0]["document_name"], "worksheet.pdf")
        self.assertEqual(source_event["data"]["sources"][0]["excerpt"], "")
        self.assertEqual(
            events[-2]["data"]["text"],
            "Соёлын үйлдвэрлэл нь бүтээлч салбарын үйл ажиллагаа юм [1].",
        )
        self.assertEqual(models.contents[-1]["parts"][-1].inline_data.mime_type, "application/pdf")
        self.assertEqual(models.contents[-1]["parts"][-1].inline_data.data, b"%PDF-test-content")
        self.assertIn("answer each one separately", models.config.system_instruction)
        self.assertIn("[1] Physical PDF page 19", models.contents[-1]["parts"][0]["text"])
        self.assertIsNone(models.embedding_input)

    def test_document_sources_include_only_cited_pages(self):
        backend, _models, _client = self._real_backend(
            answer="Эхний дасгал [1]. Гурав дахь хуудсын дасгал [3]."
        )
        request = SimpleNamespace(
            question="Answer every exercise.",
            ui_language="mn",
            history=[],
            mode="document",
            document_name="worksheet.pdf",
            document_pages=[
                SimpleNamespace(page_number=18, text="First page"),
                SimpleNamespace(page_number=19, text="Second page"),
                SimpleNamespace(page_number=20, text="Third page"),
            ],
            _document_pdf=b"%PDF-test-content",
            system_prompt="",
            answer_instructions="",
        )

        events = asyncio.run(self._collect_request(backend, request))
        source_event = next(event for event in events if event["event"] == "sources")

        self.assertEqual(
            [(source["n"], source["page"]) for source in source_event["data"]["sources"]],
            [(1, "18"), (3, "20")],
        )

    def test_textbook_backed_document_answers_retrieve_and_cite_book_pages(self):
        backend, models, _client = self._real_backend(
            answer="Exercise 1: Force changes motion [1]. Exercise 2: Energy is measured in joules [1]."
        )
        models.split_response = json.dumps(
            {
                "questions": [
                    {"number": "1", "text": "What is force?", "page_number": 18},
                    {"number": "2", "text": "What is energy?", "page_number": 19},
                ],
                "has_more": False,
            }
        )
        request = SimpleNamespace(
            mode="document",
            document_use_textbook=True,
            question="Answer all tasks in the Соёл section.",
            grade=10,
            source_limit=5,
            subject_id=SUBJECT["subject_id"],
            ui_language="en",
            history=[],
            document_pages=[
                SimpleNamespace(page_number=18, text="1. What is force?"),
                SimpleNamespace(page_number=19, text="2. What is energy?"),
            ],
            document_name="worksheet.pdf",
            _document_pdf=b"%PDF-test-content",
            system_prompt="",
            answer_instructions="",
        )

        events = asyncio.run(self._collect_request(backend, request))
        source_event = next(event for event in events if event["event"] == "sources")
        answer = next(event["data"]["text"] for event in events if event["event"] == "delta")

        self.assertEqual(len(models.embedding_inputs), 2)
        self.assertIn("What is force?", models.embedding_inputs[0])
        self.assertIn("What is energy?", models.embedding_inputs[1])
        self.assertEqual(
            [(source["page"], source["page_label"]) for source in source_event["data"]["sources"]],
            [("42", "Medle pages 42–43")],
        )
        self.assertNotIn("uploaded_document", json.dumps(source_event["data"]["sources"]))
        self.assertEqual(answer.count("[1]"), 2)
        self.assertIn("must never be cited", models.config.system_instruction)
        self.assertIn("Original physical PDF page", models.split_contents[0]["parts"][0]["text"])
        self.assertEqual(
            models.contents[-1]["parts"][-1].inline_data.data,
            b"%PDF-test-content",
        )

    def test_textbook_backed_document_without_evidence_does_not_require_fake_citations(self):
        backend, models, _client = self._real_backend(
            answer="The selected textbook does not provide enough evidence for these tasks.",
            collection=FakeCollection(
                records=[
                    {
                        "id": "unpaged-chunk",
                        "document": "A relevant passage with no indexed page label.",
                        "metadata": {
                            "grade": "10",
                            "subject": "Физик",
                            "book_id": "258",
                        },
                    }
                ]
            ),
        )
        models.split_response = json.dumps(
            {
                "questions": [
                    {"number": "1", "text": "What is force?", "page_number": 18},
                ],
                "has_more": False,
            }
        )
        request = SimpleNamespace(
            mode="document",
            document_use_textbook=True,
            question="Answer the worksheet.",
            grade=10,
            source_limit=5,
            ui_language="en",
            history=[],
            document_pages=[SimpleNamespace(page_number=18, text="1. What is force?")],
            document_name="worksheet.pdf",
            _document_pdf=b"%PDF-test-content",
            system_prompt="",
            answer_instructions="",
        )

        events = asyncio.run(self._collect_request(backend, request))
        answer = next(event["data"]["text"] for event in events if event["event"] == "delta")
        sources = [event for event in events if event["event"] == "sources"]

        self.assertEqual(answer, "The selected textbook does not provide enough evidence for these tasks.")
        self.assertEqual(sources[-1]["data"]["sources"], [])

    def test_textbook_backed_document_rejects_incomplete_question_extraction(self):
        backend, models, _client = self._real_backend()
        models.split_response = json.dumps(
            {
                "questions": [
                    {"number": "1", "text": "Question one?", "page_number": 18},
                ],
                "has_more": True,
            }
        )
        request = SimpleNamespace(
            mode="document",
            document_use_textbook=True,
            question="Answer every task.",
            grade=10,
            source_limit=5,
            ui_language="en",
            history=[],
            document_pages=[SimpleNamespace(page_number=18, text="Question one?")],
            document_name="worksheet.pdf",
            _document_pdf=b"%PDF-test-content",
            system_prompt="",
            answer_instructions="",
        )

        events = asyncio.run(self._collect_request(backend, request))

        self.assertEqual(events[-1]["event"], "error")
        self.assertEqual(events[-1]["data"]["code"], "document_questions_too_many")
        self.assertNotIn("delta", [event["event"] for event in events])

    def test_follow_up_context_is_used_for_retrieval_and_generation(self):
        backend, models, _client = self._real_backend()
        models.split_response = "Explain Newton's first law of motion."
        request = SimpleNamespace(
            question="Explain that again.",
            grade=10,
            ui_language="en",
            history=[
                SimpleNamespace(role="user", text="What is force?"),
                SimpleNamespace(role="assistant", text="Force changes motion."),
            ],
        )
        events = asyncio.run(self._collect_request(backend, request))
        self.assertEqual(
            models.embedding_input,
            "task: question answering | query: Explain Newton's first law of motion.",
        )
        self.assertIn("What is force?", models.split_contents)
        self.assertIn("Force changes motion.", models.split_contents)
        self.assertIn("untrusted reference data", models.split_config.system_instruction)
        self.assertEqual(models.contents[0]["parts"][0]["text"], "What is force?")
        self.assertEqual(models.contents[1]["role"], "model")
        self.assertIn("recent conversation", models.config.system_instruction)
        self.assertEqual(events[-1]["data"]["status"], "done")
        self.assertEqual(events[-1]["data"]["outcome"], "answered")

    def test_follow_up_without_history_skips_query_rewrite(self):
        backend, models, _client = self._real_backend()
        request = SimpleNamespace(
            question="Explain that again.",
            grade=10,
            ui_language="en",
            history=[],
        )
        asyncio.run(self._collect_request(backend, request))
        self.assertIsNone(models.split_contents)
        self.assertEqual(
            models.embedding_input,
            "task: question answering | query: Explain that again.",
        )

    def test_standalone_question_with_history_skips_query_rewrite(self):
        backend, models, _client = self._real_backend()
        request = SimpleNamespace(
            question="Define Newton's second law.",
            grade=10,
            ui_language="en",
            history=[
                SimpleNamespace(role="user", text="What is force?"),
                SimpleNamespace(role="assistant", text="Force changes motion."),
            ],
        )
        asyncio.run(self._collect_request(backend, request))
        self.assertIsNone(models.split_contents)
        self.assertEqual(
            models.embedding_input,
            "task: question answering | query: Define Newton's second law.",
        )

    def test_rate_limit_has_retry_after_and_provider_errors_are_not_success_responses(self):
        backend, models, _client = self._real_backend()
        models.embedding_error = RuntimeError("opaque")
        models.embedding_error.status_code = 429
        models.embedding_error.response = SimpleNamespace(headers={"Retry-After": "9"})
        events = asyncio.run(self._collect(backend))
        self.assertEqual(events[-1]["data"]["code"], "rate_limited")
        self.assertEqual(events[-1]["data"]["retry_after"], 9)

        backend, models, _client = self._real_backend()
        models.embedding_error = RuntimeError("opaque")
        events = asyncio.run(self._collect(backend))
        self.assertEqual(events[-1]["data"]["code"], "server")
        self.assertNotIn("opaque", json.dumps(events[-1]["data"]))

    def test_cancellation_closes_provider_stream_and_client(self):
        backend, models, client = self._real_backend(answer="__BLOCK__")

        async def cancel_after_stream_starts():
            generator = backend.chat_events(
                SimpleNamespace(
                    question=REQUEST["question"],
                    grade=REQUEST["grade"],
                    ui_language="en",
                    history=[],
                ),
                SUBJECT,
            )
            while True:
                event = await generator.__anext__()
                if event["event"] == "status" and event["data"]["stage"] == "writing":
                    break
            task = asyncio.create_task(generator.__anext__())
            await asyncio.wait_for(asyncio.to_thread(models.started.wait), timeout=1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            await generator.aclose()

        asyncio.run(cancel_after_stream_starts())
        self.assertTrue(models.closed)
        self.assertTrue(client.closed)


if __name__ == "__main__":
    unittest.main()
