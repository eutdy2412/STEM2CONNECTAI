"""FastAPI application exposing the textbook tutor to browser clients."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from typing import Any, Literal, Union

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, PrivateAttr, ValidationError, root_validator, validator

from .backend import QuestionLimitError, TutorBackend, error_event
from .data_bootstrap import prepare_external_data
from .documents import (
    MAX_DOCUMENT_BYTES,
    DocumentUploadError,
    extract_pdf_pages,
    select_pdf_page_range,
)


logger = logging.getLogger(__name__)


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


def create_app(backend: Any | None = None) -> FastAPI:
    tutor = backend or TutorBackend()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if backend is None:
            await asyncio.to_thread(prepare_external_data)
        yield

    app = FastAPI(title="Textbook Tutor API", version="1.0.0", lifespan=lifespan)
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
    async def validation_error(_request: Request, _error: RequestValidationError) -> JSONResponse:
        return _error_response(
            "invalid",
            "Enter a question of 1–2,000 characters, choose valid options for the selected mode, and select en or mn.",
            422,
        )

    def _error_response(code: str, message: str, status_code: int) -> JSONResponse:
        return _error(code, message, status_code)

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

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
    async def chat(payload: ChatRequest) -> Any:
        if payload.mode == "document":
            return _error(
                "invalid",
                "Upload a PDF through /api/document-chat.",
                400,
            )
        subject = None
        if payload.mode in {"textbook", "page_explain"}:
            grade = str(payload.grade).strip()
            if not grade.isdecimal():
                return _error("invalid", "Choose a grade available in the catalog.", 400)
            try:
                catalog_data = tutor.catalog()
            except Exception:
                logger.exception("Could not load textbook catalog for chat")
                return _error("server", "The textbook catalog is temporarily unavailable.", 503)
            subject = _subject_for_request(catalog_data, grade, payload.subject_id)
            if subject is None or subject.get("source_subject") is None or not subject.get("book_id"):
                return _error("invalid", "Choose a subject available for this grade.", 400)

        # The browser may retain an older transcript; only the last ten messages
        # are forwarded to retrieval/generation.
        payload.history = payload.history[-10:]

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
