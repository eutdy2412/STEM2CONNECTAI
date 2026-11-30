"""Validation and text extraction for temporary PDF question uploads."""

from __future__ import annotations

import io
from dataclasses import dataclass

from pypdf import PdfReader, PdfWriter


MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_DOCUMENT_PAGES = 60
MAX_DOCUMENT_TEXT_CHARACTERS = 120_000


@dataclass(frozen=True)
class DocumentPage:
    page_number: int
    text: str


class DocumentUploadError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def extract_pdf_pages(data: bytes) -> list[DocumentPage]:
    if not data or b"%PDF-" not in data[:1024]:
        raise DocumentUploadError("document_invalid", "Choose a valid PDF file.")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DocumentUploadError(
            "document_too_large",
            "The PDF must be 10 MB or smaller.",
        )

    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise DocumentUploadError(
                "document_encrypted",
                "Remove the PDF password and upload it again.",
            )
        page_count = len(reader.pages)
        if page_count == 0:
            raise DocumentUploadError("document_invalid", "The PDF has no pages.")
        if page_count > MAX_DOCUMENT_PAGES:
            raise DocumentUploadError(
                "document_too_many_pages",
                f"The PDF must have {MAX_DOCUMENT_PAGES} pages or fewer.",
            )
        pages = [
            DocumentPage(page_number=index, text=page.extract_text() or "")
            for index, page in enumerate(reader.pages, start=1)
        ]
    except DocumentUploadError:
        raise
    except Exception as error:
        raise DocumentUploadError(
            "document_invalid",
            "This PDF could not be read. Try exporting it again and re-uploading.",
        ) from error

    character_count = sum(len(page.text) for page in pages)
    if character_count > MAX_DOCUMENT_TEXT_CHARACTERS:
        raise DocumentUploadError(
            "document_text_too_large",
            "The PDF contains too much text to process in one request.",
        )
    return pages


def select_pdf_page_range(
    data: bytes,
    pages: list[DocumentPage],
    page_start: int | None,
    page_end: int | None,
) -> tuple[list[DocumentPage], bytes]:
    if page_start is None and page_end is None:
        return pages, data
    if (
        page_start is None
        or page_start < 1
        or page_end is not None and page_end < page_start
    ):
        raise DocumentUploadError(
            "document_page_range_invalid",
            "Choose a valid page range within the uploaded PDF.",
        )

    selected_end = page_end if page_end is not None else page_start
    if selected_end > len(pages):
        raise DocumentUploadError(
            "document_page_range_invalid",
            f"Choose PDF pages between 1 and {len(pages)}.",
        )

    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        writer = PdfWriter()
        for page in reader.pages[page_start - 1 : selected_end]:
            writer.add_page(page)
        output = io.BytesIO()
        writer.write(output)
    except Exception as error:
        raise DocumentUploadError(
            "document_invalid",
            "This PDF could not be read. Try exporting it again and re-uploading.",
        ) from error

    return pages[page_start - 1 : selected_end], output.getvalue()
