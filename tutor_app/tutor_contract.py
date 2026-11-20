"""Public request and response contract shared by the UI and tutor service."""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import ip_address
from typing import Any, Literal, Mapping
from urllib.parse import urlparse


ResponseStatus = Literal["answered", "no_source"]


@dataclass(frozen=True)
class TutorRequest:
    question: str
    grade: str
    subject: str


@dataclass(frozen=True)
class TutorSource:
    source_id: str
    grade: str
    subject: str
    page: int
    source_url: str | None = None
    image_url: str | None = None


@dataclass(frozen=True)
class TutorResponse:
    status: ResponseStatus
    answer: str | None
    sources: tuple[TutorSource, ...]


def validate_question(question: str) -> str:
    cleaned = question.strip()
    if not cleaned:
        raise ValueError("Асуултаа бичнэ үү.")
    if len(cleaned) > 2000:
        raise ValueError("Асуулт 2000 тэмдэгтээс урт байж болохгүй.")
    return cleaned


def public_web_url(value: Any) -> str | None:
    """Keep only safe web URLs; never turn local paths into displayed links."""
    if not isinstance(value, str) or not value.strip():
        return None

    parsed = urlparse(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    if parsed.username or parsed.password:
        return None

    hostname = parsed.hostname.rstrip(".").lower()
    if hostname == "localhost" or hostname.endswith(".localhost") or hostname.endswith(".local"):
        return None
    try:
        address = ip_address(hostname)
    except ValueError:
        address = None
    if address is not None and (
        address.is_private or address.is_loopback or address.is_link_local or address.is_reserved
    ):
        return None
    return parsed.geturl()


def response_from_payload(payload: Any) -> TutorResponse:
    """Validate the backend contract before any response reaches the UI.

    Expected payload:
      {"status": "answered", "answer": "...", "sources": [
        {"source_id": "...", "grade": "10", "subject": "...", "page": 12,
         "source_url": "https://...", "image_url": "https://..."}
      ]}
      or {"status": "no_source", "answer": null, "sources": []}
    """
    if not isinstance(payload, Mapping):
        raise ValueError("Tutor response must be an object.")

    status = payload.get("status")
    if not isinstance(status, str) or status not in {"answered", "no_source"}:
        raise ValueError("Tutor response has an unsupported status.")

    raw_sources = payload.get("sources")
    if not isinstance(raw_sources, list):
        raise ValueError("Tutor response sources must be a list.")

    sources: list[TutorSource] = []
    for raw in raw_sources:
        if not isinstance(raw, Mapping):
            raise ValueError("Each source must be an object.")
        source_id = raw.get("source_id")
        grade = raw.get("grade")
        subject = raw.get("subject")
        page = raw.get("page")
        if (
            not isinstance(source_id, str)
            or not source_id.strip()
            or not isinstance(grade, str)
            or grade not in {"10", "11"}
            or not isinstance(subject, str)
            or not subject.strip()
            or not isinstance(page, int)
            or isinstance(page, bool)
            or page < 1
        ):
            raise ValueError("A source is missing valid citation metadata.")
        sources.append(
            TutorSource(
                source_id=source_id.strip(),
                grade=grade,
                subject=subject.strip(),
                page=page,
                source_url=public_web_url(raw.get("source_url")),
                image_url=public_web_url(raw.get("image_url")),
            )
        )

    if status == "answered":
        answer = payload.get("answer")
        if not isinstance(answer, str) or not answer.strip() or not sources:
            raise ValueError("An answer requires non-empty text and at least one source.")
        return TutorResponse(status="answered", answer=answer.strip(), sources=tuple(sources))

    answer = payload.get("answer")
    if (answer is not None and answer != "") or sources:
        raise ValueError("A no-source response cannot include an answer or citations.")
    return TutorResponse(status="no_source", answer=None, sources=())
