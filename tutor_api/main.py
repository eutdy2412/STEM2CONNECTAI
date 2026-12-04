"""FastAPI application exposing the textbook tutor to browser clients."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import threading
import time
import uuid
from collections import OrderedDict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal, Union

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, PrivateAttr, ValidationError, root_validator, validator

from .backend import (
    QuestionLimitError,
    RagRequestTelemetry,
    TutorBackend,
    append_feedback_event,
    error_event,
)
from .data_bootstrap import prepare_external_data
from .documents import (
    MAX_DOCUMENT_BYTES,
    DocumentUploadError,
    extract_pdf_pages,
    select_pdf_page_range,
)


logger = logging.getLogger(__name__)


class _SlidingWindowRateLimiter:
    def __init__(self, max_requests: int, window_seconds: float) -> None:
        if max_requests < 1 or window_seconds <= 0:
            raise ValueError("Rate-limit count and window must be positive.")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def consume(self, client_ip: str) -> int | None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            requests = self._requests.setdefault(client_ip, deque())
            self._requests.move_to_end(client_ip)
            while requests and requests[0] <= cutoff:
                requests.popleft()
            if not requests:
                self._requests.pop(client_ip, None)
                requests = self._requests.setdefault(client_ip, deque())
            if len(requests) >= self.max_requests:
                return max(1, math.ceil(self.window_seconds - (now - requests[0])))
            requests.append(now)
            while len(self._requests) > 10_000:
                self._requests.popitem(last=False)
            return None


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=8000)


class DocumentPage(BaseModel):
    page_number: int = Field(ge=1, le=60)
    text: str = Field(max_length=120_000)


class ChatRequest(BaseModel):
    chat_id: str = Field(min_length=1, max_length=128)
    mode: Literal["textbook", "general", "page_explain", "document"] = "textbook"
    grade: Union[int, str, None] = None
    subject_id: Union[str, None] = Field(default=None, min_length=1, max_length=128)
    question: str = Field(min_length=1, max_length=2000)
    system_prompt: str = Field(default="", max_length=2000)
    answer_instructions: str = Field(default="", max_length=1000)
    history: list[HistoryMessage] = Field(default_factory=list)
    ui_language: Literal["en", "mn"] = "mn"
    source_limit: int = Field(default=5, ge=3, le=15)
    page_start: Union[int, None] = None
    page_end: Union[int, None] = None
    document_page_start: Union[int, None] = None
    document_page_end: Union[int, None] = None
    document_use_textbook: bool = False
    document_pages: list[DocumentPage] = Field(default_factory=list, exclude=True)
    document_name: str = Field(default="Uploaded PDF", max_length=128, exclude=True)
    _document_pdf: bytes | None = PrivateAttr(default=None)
    _telemetry: Any = PrivateAttr(default=None)

    @validator("grade", pre=True)
    def valid_grade(cls, value: Any) -> Any:
        if value is None:
            return value
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            raise ValueError("Choose a valid grade.")
        if not str(value).strip():
            raise ValueError("Choose a valid grade.")
        return value

    @validator("page_start", "page_end", pre=True)
    def valid_page(cls, value: Any) -> Any:
        if value is None:
            return value
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError("Choose a valid textbook page.")
        return value

    @validator("document_page_start", "document_page_end", pre=True)
    def valid_document_page(cls, value: Any) -> Any:
        if value is None:
            return value
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError("Choose a valid PDF page.")
        return value

    @root_validator(skip_on_failure=True)
    def textbook_requires_grade_and_subject(cls, values: dict[str, Any]) -> dict[str, Any]:
        mode = values.get("mode", "textbook")
        if mode in {"textbook", "page_explain"}:
            if values.get("grade") is None:
                raise ValueError("Choose a valid grade.")
            if values.get("subject_id") is None:
                raise ValueError("Choose a valid subject.")
        if values.get("document_use_textbook"):
            if mode != "document":
                raise ValueError("Textbook-backed PDF answers require document mode.")
            if values.get("grade") is None:
                raise ValueError("Choose a valid grade.")
            if values.get("subject_id") is None:
                raise ValueError("Choose a valid subject.")
        page_start = values.get("page_start")
        page_end = values.get("page_end")
        if mode == "page_explain":
            if page_start is None:
                raise ValueError("A known textbook page is required.")
            if page_end is None:
                values["page_end"] = page_start
            elif page_end < page_start or page_end - page_start > 19:
                raise ValueError("Choose a valid textbook page range.")
        elif page_start is not None or page_end is not None:
            raise ValueError("Page targets are only valid for page explanations.")
        document_page_start = values.get("document_page_start")
        document_page_end = values.get("document_page_end")
        if mode == "document":
            if document_page_end is not None and document_page_start is None:
                raise ValueError("A PDF page range must have a start page.")
            if document_page_start is not None and document_page_end is None:
                values["document_page_end"] = document_page_start
            elif (
                document_page_start is not None
                and document_page_end is not None
                and document_page_end < document_page_start
            ):
                raise ValueError("Choose a valid PDF page range.")
        elif document_page_start is not None or document_page_end is not None:
            raise ValueError("PDF page targets are only valid for document requests.")
        return values

    @validator("question")
    def non_blank_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Please enter a question.")
        return value.strip()

    @validator("system_prompt", "answer_instructions")
    def trim_optional_instructions(cls, value: str) -> str:
        return value.strip()

    @validator("history", pre=True)
    def cap_history_before_validation(cls, value: Any) -> Any:
        if isinstance(value, list):
            return value[-10:]
        return value


class SplitQuestionsRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    ui_language: Literal["en", "mn"] = "mn"

    @validator("question")
    def non_blank_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Please enter a question.")
        return value.strip()


class FeedbackRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)
    rating: Literal["up", "down"]
    reason: Union[str, None] = Field(default=None, max_length=500)

    @validator("request_id")
    def non_blank_request_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A request ID is required.")
        return value

    @validator("reason", pre=True)
    def normalize_reason(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Feedback reason must be text.")
        return value.strip() or None


def _error(
    code: str,
    message: str,
    status_code: int,
    retry_after: int | None = None,
) -> JSONResponse:
    content: dict[str, Any] = {"code": code, "message": message}
    if retry_after is not None:
        content["retry_after"] = retry_after
    return JSONResponse(
        status_code=status_code,
        content=content,
    )


def _sse(event: dict[str, Any]) -> str:
    name = event["event"]
    data = json.dumps(event["data"], ensure_ascii=False, separators=(",", ":"))
    return f"event: {name}\ndata: {data}\n\n"


def _subject_for_request(catalog: dict[str, Any], grade: str, subject_id: str) -> dict[str, Any] | None:
    for grade_entry in catalog.get("grades", []):
        if str(grade_entry.get("grade")) != grade:
            continue
        for item in grade_entry.get("subjects", []):
            if item.get("subject_id", item.get("id")) == subject_id:
                subject = item.copy()
                subject["source_subject"] = item.get("source_subject", item.get("name", {}).get("mn"))
                return subject
    return None


def create_app(
    backend: Any | None = None,
    *,
    chat_rate_limit: int = 20,
    chat_rate_window_seconds: float = 60,
    rate_limit_enabled: bool = True,
    telemetry_path: str | Path | None = None,
    feedback_path: str | Path | None = None,
) -> FastAPI:
    tutor = backend or TutorBackend()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if backend is None:
            await asyncio.to_thread(prepare_external_data)
        yield

    app = FastAPI(title="Textbook Tutor API", version="1.0.0", lifespan=lifespan)
    app.state.chat_rate_limiter = (
        _SlidingWindowRateLimiter(chat_rate_limit, chat_rate_window_seconds)
        if rate_limit_enabled
        else None
    )
    app.state.telemetry_path = Path(telemetry_path) if telemetry_path is not None else None
    app.state.feedback_path = Path(feedback_path) if feedback_path is not None else None
    origins = [
        origin.strip()
        for origin in os.environ.get(
            "API_CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, _error: RequestValidationError) -> JSONResponse:
        request_id = str(uuid.uuid4())
        if request.url.path == "/api/chat":
            try:
                body = json.loads(await request.body())
            except (json.JSONDecodeError, UnicodeDecodeError):
                body = {}
            if not isinstance(body, dict):
                body = {}
            RagRequestTelemetry(
                request_id=request_id,
                mode=str(body.get("mode", "textbook")),
                grade=body.get("grade"),
                subject=body.get("subject_id"),
                book_id=None,
                raw_query=body.get("question", "") if isinstance(body.get("question"), str) else "",
                top_k=body.get("source_limit"),
                log_path=app.state.telemetry_path,
            ).finish("error")
        response = _error_response(
            "invalid",
            "Enter a question of 1–2,000 characters, choose valid options for the selected mode, and select en or mn.",
            422,
        )
        if request.url.path == "/api/chat":
            response.headers["X-Request-ID"] = request_id
        return response

    def _error_response(code: str, message: str, status_code: int) -> JSONResponse:
        return _error(code, message, status_code)

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/ready")
    async def readiness() -> JSONResponse:
        health_check = getattr(tutor, "health_status", None)
        if not callable(health_check):
            details = {
                "status": "unhealthy",
                "checks": {
                    "chroma": {"status": "unavailable", "indexed_chunks": None},
                    "gemini_api_key": {"status": "unavailable", "configured": False},
                },
            }
        else:
            try:
                details = await asyncio.to_thread(health_check)
            except Exception:
                logger.exception("Could not run backend health checks")
                details = {
                    "status": "unhealthy",
                    "checks": {
                        "chroma": {"status": "error", "indexed_chunks": None},
                        "gemini_api_key": {"status": "error", "configured": False},
                    },
                }
        return JSONResponse(
            status_code=200 if details.get("status") == "ok" else 503,
            content=details,
        )

    @app.post("/api/feedback")
    async def feedback(payload: FeedbackRequest) -> Any:
        try:
            append_feedback_event(
                request_id=payload.request_id,
                rating=payload.rating,
                reason=payload.reason,
                log_path=app.state.feedback_path,
            )
        except RuntimeError:
            return _error(
                "server",
                "Feedback could not be saved. Please try again.",
                503,
            )
        return {"status": "accepted"}

    @app.get("/api/catalog")
    async def catalog() -> Any:
        try:
            return tutor.catalog()
        except Exception:
            logger.exception("Could not load textbook catalog")
            return _error("server", "The textbook catalog is temporarily unavailable.", 503)

    @app.post("/api/questions/split")
    async def split_questions(payload: SplitQuestionsRequest) -> Any:
        try:
            questions = await tutor.split_questions(payload.question)
        except QuestionLimitError:
            message = (
                "Нэг удаад 10 хүртэл асуулт оруулна уу."
                if payload.ui_language == "mn"
                else "Please submit no more than 10 questions at a time."
            )
            return _error("too_many_questions", message, 400)
        except Exception as error:
            logger.exception("Could not split a multi-question submission")
            failure = error_event(error, payload.ui_language)["data"]
            status_code = 429 if failure["code"] == "rate_limited" else 502
            return _error(
                failure["code"],
                failure["message"],
                status_code,
                retry_after=failure.get("retry_after"),
            )
        return {"questions": questions}

    @app.post("/api/chat")
    async def chat(request: Request, payload: ChatRequest) -> Any:
        request_id = str(uuid.uuid4())
        client_ip = request.client.host if request.client else "unknown"
        telemetry = RagRequestTelemetry(
            request_id=request_id,
            mode=payload.mode,
            grade=payload.grade,
            subject=payload.subject_id,
            raw_query=payload.question,
            top_k=payload.source_limit,
            log_path=app.state.telemetry_path,
        )

        def chat_error(
            code: str,
            message: str,
            status_code: int,
            retry_after: int | None = None,
        ) -> JSONResponse:
            telemetry.finish("error")
            response = _error(code, message, status_code, retry_after=retry_after)
            response.headers["X-Request-ID"] = request_id
            if retry_after is not None:
                response.headers["Retry-After"] = str(retry_after)
            return response

        limiter = app.state.chat_rate_limiter
        if limiter is not None:
            retry_after = limiter.consume(client_ip)
            if retry_after is not None:
                return chat_error(
                    "rate_limited",
                    "Too many chat requests. Please try again shortly.",
                    429,
                    retry_after=retry_after,
                )

        if payload.mode == "document":
            return chat_error(
                "invalid",
                "Upload a PDF through /api/document-chat.",
                400,
            )
        subject = None
        if payload.mode in {"textbook", "page_explain"}:
            grade = str(payload.grade).strip()
            if not grade.isdecimal():
                return chat_error("invalid", "Choose a grade available in the catalog.", 400)
            try:
                catalog_data = tutor.catalog()
            except Exception:
                logger.exception("Could not load textbook catalog for chat")
                return chat_error(
                    "server",
                    "The textbook catalog is temporarily unavailable.",
                    503,
                )
            subject = _subject_for_request(catalog_data, grade, payload.subject_id)
            if subject is None or subject.get("source_subject") is None or not subject.get("book_id"):
                return chat_error(
                    "invalid",
                    "Choose a subject available for this grade.",
                    400,
                )
            telemetry.subject = subject.get("source_subject")
            telemetry.book_id = str(subject.get("book_id"))

        # The browser may retain an older transcript; only the last ten messages
        # are forwarded to retrieval/generation.
        payload.history = payload.history[-10:]
        payload._telemetry = telemetry

        async def event_stream():
            outcome = "error"
            try:
                async for event in tutor.chat_events(payload, subject):
                    outgoing = {**event, "data": dict(event.get("data") or {})}
                    if outgoing.get("event") == "done":
                        data = outgoing["data"]
                        data["request_id"] = request_id
                        outcome = data.get("outcome")
                        if outcome not in {
                            "answered",
                            "clarification",
                            "not_found",
                            "error",
                        }:
                            outcome = (
                                "not_found"
                                if data.get("status") == "not_found"
                                else "answered"
                            )
                            data["outcome"] = outcome
                    elif outgoing.get("event") == "error":
                        outcome = "error"
                    yield _sse(outgoing)
            finally:
                telemetry.finish(outcome)

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
                "X-Request-ID": request_id,
            },
        )

    @app.post("/api/document-chat")
    async def document_chat(
        file: UploadFile = File(...),
        chat_id: str = Form(...),
        question: str = Form(...),
        history: str = Form(default="[]"),
        ui_language: str = Form(default="mn"),
        system_prompt: str = Form(default=""),
        answer_instructions: str = Form(default=""),
        document_use_textbook: bool = Form(default=False),
        grade: Union[int, str, None] = Form(default=None),
        subject_id: Union[str, None] = Form(default=None),
        source_limit: int = Form(default=5, ge=3, le=15),
        document_page_start: Union[int, None] = Form(default=None),
        document_page_end: Union[int, None] = Form(default=None),
    ) -> Any:
        subject = None
        if document_use_textbook:
            if grade is None or subject_id is None:
                await file.close()
                return _error(
                    "invalid",
                    "Choose a grade and subject for textbook-backed PDF answers.",
                    422,
                )
            try:
                catalog_data = await asyncio.to_thread(tutor.catalog)
            except Exception:
                logger.exception("Could not load textbook catalog for document chat")
                await file.close()
                return _error("server", "The textbook catalog is temporarily unavailable.", 503)
            subject = _subject_for_request(catalog_data, str(grade), subject_id)
            if subject is None or subject.get("source_subject") is None or not subject.get("book_id"):
                await file.close()
                return _error("invalid", "Choose a subject available for this grade.", 422)

        file_name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not file_name.lower().endswith(".pdf"):
            await file.close()
            return _error("document_invalid", "Choose a PDF file.", 422)

        try:
            data = await file.read(MAX_DOCUMENT_BYTES + 1)
            if len(data) > MAX_DOCUMENT_BYTES:
                raise DocumentUploadError(
                    "document_too_large",
                    "The PDF must be 10 MB or smaller.",
                )
            pages = await asyncio.to_thread(extract_pdf_pages, data)
            pages, data = await asyncio.to_thread(
                select_pdf_page_range,
                data,
                pages,
                document_page_start,
                document_page_end,
            )
        except DocumentUploadError as error:
            return _error(error.code, str(error), 422)
        finally:
            await file.close()

        try:
            parsed_history = json.loads(history)
            if not isinstance(parsed_history, list):
                raise ValueError("Chat history must be a list.")
            payload = ChatRequest(
                chat_id=chat_id,
                mode="document",
                grade=grade if document_use_textbook else None,
                subject_id=subject_id if document_use_textbook else None,
                question=question,
                history=parsed_history,
                ui_language=ui_language,
                system_prompt=system_prompt,
                answer_instructions=answer_instructions,
                source_limit=source_limit,
                document_use_textbook=document_use_textbook,
                document_page_start=document_page_start,
                document_page_end=document_page_end,
                document_pages=[
                    DocumentPage(page_number=page.page_number, text=page.text)
                    for page in pages
                ],
                document_name=file_name[:128],
            )
        except (json.JSONDecodeError, ValidationError, ValueError):
            return _error(
                "invalid",
                "Enter a valid question, chat history, language, and prompt.",
                422,
            )
        payload._document_pdf = data

        async def event_stream():
            async for event in tutor.chat_events(payload, subject):
                yield _sse(event)

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
            },
        )

    return app


app = create_app()
