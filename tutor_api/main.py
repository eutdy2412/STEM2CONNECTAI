"""FastAPI application exposing the textbook tutor to browser clients."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from typing import Any, Literal, Union

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, root_validator, validator

from .backend import TutorBackend
from .data_bootstrap import prepare_external_data


logger = logging.getLogger(__name__)


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    chat_id: str = Field(min_length=1, max_length=128)
    mode: Literal["textbook", "general"] = "textbook"
    grade: Union[int, str, None] = None
    subject_id: Union[str, None] = Field(default=None, min_length=1, max_length=128)
    question: str = Field(min_length=1, max_length=2000)
    history: list[HistoryMessage] = Field(default_factory=list)
    ui_language: Literal["en", "mn"] = "mn"
    source_limit: int = Field(default=5, ge=3, le=15)

    @validator("grade", pre=True)
    def valid_grade(cls, value: Any) -> Any:
        if value is None:
            return value
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            raise ValueError("Choose a valid grade.")
        if not str(value).strip():
            raise ValueError("Choose a valid grade.")
        return value

    @root_validator(skip_on_failure=True)
    def textbook_requires_grade_and_subject(cls, values: dict[str, Any]) -> dict[str, Any]:
        if values.get("mode", "textbook") == "textbook":
            if values.get("grade") is None:
                raise ValueError("Choose a valid grade.")
            if values.get("subject_id") is None:
                raise ValueError("Choose a valid subject.")
        return values

    @validator("question")
    def non_blank_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Please enter a question.")
        return value.strip()

    @validator("history", pre=True)
    def cap_history_before_validation(cls, value: Any) -> Any:
        if isinstance(value, list):
            return value[-10:]
        return value


def _error(code: str, message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"code": code, "message": message},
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

    @app.post("/api/chat")
    async def chat(payload: ChatRequest) -> Any:
        subject = None
        if payload.mode == "textbook":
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

    return app


app = create_app()
