"""Build the public catalog from the chunk corpus, not UI-only options."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping

from tutor_app.ui_text import ENGLISH, MONGOLIAN, SUBJECT_LABELS


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CHUNK_DIR = PROJECT_ROOT / "books timeline" / "Chunked files" / "complete_corpus"
STARTER_QUESTIONS = {
    ENGLISH: [
        "Explain an important idea from this textbook.",
        "Give me a simple example from this subject.",
        "What should I remember about this topic?",
    ],
    MONGOLIAN: [
        "Энэ сурах бичгийн нэг чухал санааг тайлбарлаач.",
        "Энэ хичээлээс энгийн жишээ хэлж өгөөч.",
        "Энэ сэдвийн талаар юуг санах хэрэгтэй вэ?",
    ],
}


def catalog_from_records(records: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Return one stable subject/book entry for every represented book."""
    entries: dict[tuple[str, str, str], dict[str, Any]] = {}
    for record in records:
        grade = record.get("grade")
        subject = record.get("subject")
        book_id = record.get("book_id", record.get("book"))
        if (
            isinstance(grade, bool)
            or not isinstance(grade, (str, int))
            or not str(grade).strip()
            or not isinstance(subject, str)
            or not subject.strip()
            or isinstance(book_id, bool)
            or not isinstance(book_id, (str, int))
            or not str(book_id).strip()
        ):
            continue

        grade_text = str(grade).strip()
        subject_text = subject.strip()
        book_text = str(book_id).strip()
        key = (grade_text, subject_text, book_text)
        if key in entries:
            continue
        labels = SUBJECT_LABELS.get(MONGOLIAN, {})
        english_name = SUBJECT_LABELS.get(ENGLISH, {}).get(subject_text, subject_text)
        entry = {
            "id": f"grade-{grade_text}-book-{book_text}",
            "subject_id": f"grade-{grade_text}-book-{book_text}",
            "book_id": book_text,
            "subject": subject_text,
            "source_subject": subject_text,
            "name": {"en": english_name, "mn": labels.get(subject_text, subject_text)},
            "book_label": {
                "en": f"{english_name} · Grade {grade_text}",
                "mn": f"{labels.get(subject_text, subject_text)} · {grade_text}-р анги",
            },
            "book_label_kind": "catalog",
            "book_label_is_official": False,
            "starter_questions": {
                "en": list(STARTER_QUESTIONS[ENGLISH]),
                "mn": list(STARTER_QUESTIONS[MONGOLIAN]),
            },
        }
        entries[key] = entry

    same_subject_books: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for (grade, subject, _book_id), entry in entries.items():
        same_subject_books.setdefault((grade, subject), []).append(entry)
    for (grade, subject, _book_id), entry in entries.items():
        siblings = same_subject_books[(grade, subject)]
        if len(siblings) > 1:
            entry["book_label"]["en"] += f" · Book {entry['book_id']}"
            entry["book_label"]["mn"] += f" · Ном {entry['book_id']}"

    by_grade: dict[str, list[dict[str, Any]]] = {}
    for (grade, _subject, _book_id), entry in entries.items():
        by_grade.setdefault(grade, []).append(entry)

    def grade_sort_key(value: str) -> tuple[int, str]:
        return (0, f"{int(value):08d}") if value.isdecimal() else (1, value.casefold())

    grades = []
    for grade in sorted(by_grade, key=grade_sort_key):
        subjects = sorted(
            by_grade[grade],
            key=lambda item: (
                item["name"]["en"].casefold(),
                item["book_id"],
            ),
        )
        grade_value: int | str = int(grade) if grade.isdecimal() else grade
        grades.append({"grade": grade_value, "subjects": subjects})
    return {"grades": grades}


@lru_cache(maxsize=4)
def _catalog_for_directory(directory: str) -> dict[str, Any]:
    root = Path(directory)
    if not root.is_dir():
        raise RuntimeError("The configured textbook chunk directory is unavailable.")
    records = []
    for path in root.glob("*.json"):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(value, dict):
            records.append(
                {
                    field: value.get(field)
                    for field in (
                        "grade",
                        "subject",
                        "book_id",
                        "book",
                    )
                }
            )
    return catalog_from_records(records)


def get_catalog(directory: Path | None = None) -> dict[str, Any]:
    """Load and cache the catalog from the configured chunk source directory."""
    root = directory or Path(
        os.environ.get("CHUNK_CATALOG_DIR", str(DEFAULT_CHUNK_DIR))
    )
    return _catalog_for_directory(str(root.resolve()))
