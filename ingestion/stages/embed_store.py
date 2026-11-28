"""Embed finalized chunk text and store vectors in a persistent Chroma collection."""

from __future__ import annotations

import argparse
import email.utils
import hashlib
import io
import inspect
import json
import math
import numbers
import re
import struct
import sys
import time
import threading
from collections import Counter, deque
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

if __package__:
    from .gemini_secrets import get_gemini_api_key
else:
    from gemini_secrets import get_gemini_api_key


PROJECT_FOLDER = Path(__file__).resolve().parents[2]
CHUNK_FOLDER = PROJECT_FOLDER / "ingestion" / "data" / "chunks"
CHROMA_FOLDER = PROJECT_FOLDER / "ingestion" / "data" / "chroma"
SUPPORTED_PROVIDER = "google-genai"
CHUNK_ID_PATTERN = re.compile(r"^chunk-[0-9a-f]{20}$")
EMBEDDING_MODE = "text"
MULTIMODAL_MODE = "multimodal"
DOCUMENT_FORMAT = "title_text_v1_subject_grade_title"
QUERY_FORMAT = "question_answering_v1"
MULTIMODAL_DOCUMENT_FORMAT = "title_text_images_v1_subject_grade_title"
MULTIMODAL_QUERY_FORMAT = "search_result_query_v1"
MAX_IMAGES_PER_REQUEST = 6
SUPPORTED_IMAGE_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)
DEFAULT_REQUEST_INTERVAL_SECONDS = 0.0
DEFAULT_REQUESTS_PER_MINUTE = 60
DEFAULT_WORKERS = 4
MAX_RETRY_DELAY_SECONDS = 60.0
PROGRESS_INTERVAL = 25
EMBEDDING_DIMENSION_KEY = "embedding_dimension"


@dataclass(frozen=True)
class EmbeddingSettings:
    provider: str
    model: str
    api_version: str
    document_format: str = DOCUMENT_FORMAT
    query_format: str = QUERY_FORMAT
    mode: str = EMBEDDING_MODE

    def __post_init__(self) -> None:
        for name, value in (
            ("provider", self.provider),
            ("model", self.model),
            ("api_version", self.api_version),
            ("document_format", self.document_format),
            ("query_format", self.query_format),
            ("mode", self.mode),
        ):
            if (
                not isinstance(value, str)
                or not value
                or value != value.strip()
                or any(character.isspace() for character in value)
            ):
                raise ValueError(f"{name} must be a non-empty, whitespace-free string")
        if self.provider != SUPPORTED_PROVIDER:
            raise ValueError(f"Unsupported embedding provider: {self.provider}")
        formats_by_mode = {
            EMBEDDING_MODE: (DOCUMENT_FORMAT, QUERY_FORMAT),
            MULTIMODAL_MODE: (
                MULTIMODAL_DOCUMENT_FORMAT,
                MULTIMODAL_QUERY_FORMAT,
            ),
        }
        expected_formats = formats_by_mode.get(self.mode)
        if expected_formats is None:
            raise ValueError(f"Unsupported embedding mode: {self.mode}")
        if (self.document_format, self.query_format) != expected_formats:
            raise ValueError(
                f"Unsupported document/query formats for {self.mode} embeddings"
            )


def collection_metadata(settings: EmbeddingSettings) -> dict[str, str | int]:
    return {
        "embedding_provider": settings.provider,
        "embedding_model": settings.model,
        "embedding_api_version": settings.api_version,
        "embedding_mode": settings.mode,
        "embedding_document_format": settings.document_format,
        "embedding_query_format": settings.query_format,
    }


def settings_from_collection(collection: Any) -> EmbeddingSettings:
    """Read the exact embedding configuration persisted with a collection."""
    metadata = collection.metadata
    if not isinstance(metadata, Mapping):
        raise ValueError("Chroma collection has no embedding configuration metadata")
    mode = metadata.get("embedding_mode")
    if mode not in (EMBEDDING_MODE, MULTIMODAL_MODE):
        raise ValueError("Chroma collection has an unsupported embedding mode")
    return EmbeddingSettings(
        provider=metadata.get("embedding_provider"),
        model=metadata.get("embedding_model"),
        api_version=metadata.get("embedding_api_version"),
        document_format=metadata.get("embedding_document_format"),
        query_format=metadata.get("embedding_query_format"),
        mode=mode,
    )


def create_gemini_client(
    settings: EmbeddingSettings,
    api_key: str | None = None,
) -> Any:
    """Create the configured Google Gen AI client without logging its key."""
    if settings.provider != SUPPORTED_PROVIDER:
        raise ValueError(f"Unsupported embedding provider: {settings.provider}")
    try:
        from google import genai
        from google.genai import types
    except ImportError as error:
        raise RuntimeError(
            "The embedding client requires the google-genai package."
        ) from error

    key = api_key if api_key is not None else get_gemini_api_key()
    if not isinstance(key, str) or not key.strip():
        raise RuntimeError("A non-empty Gemini API key is required.")
    return genai.Client(
        api_key=key.strip(),
        http_options=types.HttpOptions(
            api_version=settings.api_version,
            timeout=60_000,
        ),
    )


def _safe_exception_summary(error: BaseException) -> str:
    """Return only an allowlisted exception name and numeric provider codes."""
    chain: list[BaseException] = []
    current: BaseException | None = error
    while current is not None and current not in chain:
        chain.append(current)
        current = current.__cause__
    provider_error = chain[-1]
    name = type(provider_error).__name__
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name) is None:
        name = "ProviderError"

    details = [name]
    for attribute, label in (("status_code", "status"), ("code", "code")):
        for chained_error in reversed(chain):
            value = getattr(chained_error, attribute, None)
            if isinstance(value, bool):
                continue
            if isinstance(value, numbers.Integral):
                details.append(f"{label}={int(value)}")
                break
            if isinstance(value, str) and re.fullmatch(r"\d{3,5}", value):
                details.append(f"{label}={value}")
                break
    for chained_error in chain:
        attempts = getattr(chained_error, "attempts", None)
        if isinstance(attempts, numbers.Integral) and not isinstance(attempts, bool):
            details.append(f"attempts={int(attempts)}")
            break
    if _is_daily_quota_exhaustion(error):
        details.append("daily_quota_exhausted=true")
    return ", ".join(details)


class RollingWindowRateLimiter:
    """Thread-safe request limiter using a true rolling 60-second window."""

    def __init__(
        self,
        requests_per_minute: int,
        *,
        minimum_interval_seconds: float = 0.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if (
            isinstance(requests_per_minute, bool)
            or not isinstance(requests_per_minute, int)
            or requests_per_minute < 1
        ):
            raise ValueError("requests_per_minute must be a positive integer")
        if (
            isinstance(minimum_interval_seconds, bool)
            or not isinstance(minimum_interval_seconds, (int, float))
            or not math.isfinite(minimum_interval_seconds)
            or minimum_interval_seconds < 0
        ):
            raise ValueError(
                "minimum_interval_seconds must be finite and non-negative"
            )
        self.requests_per_minute = requests_per_minute
        self.minimum_interval_seconds = float(minimum_interval_seconds)
        self._clock = clock
        self._sleep = sleep
        self._timestamps: deque[float] = deque()
        self._lock = threading.Lock()
        self.request_count = 0
        self.wait_count = 0
        self.wait_seconds = 0.0

    def acquire(self) -> None:
        with self._lock:
            while True:
                now = self._clock()
                while self._timestamps and now - self._timestamps[0] >= 60.0:
                    self._timestamps.popleft()
                rolling_delay = (
                    max(0.0, self._timestamps[0] + 60.0 - now)
                    if len(self._timestamps) >= self.requests_per_minute
                    else 0.0
                )
                spacing_delay = (
                    max(
                        0.0,
                        self._timestamps[-1]
                        + self.minimum_interval_seconds
                        - now,
                    )
                    if self._timestamps and self.minimum_interval_seconds
                    else 0.0
                )
                delay = max(rolling_delay, spacing_delay)
                if delay <= 0:
                    self._timestamps.append(now)
                    self.request_count += 1
                    return
                self.wait_count += 1
                self.wait_seconds += delay
                self._sleep(delay)


def _exception_chain(error: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    current: BaseException | None = error
    while current is not None and current not in chain:
        chain.append(current)
        current = current.__cause__ or current.__context__
    return chain


def _retry_after_seconds(error: BaseException) -> float | None:
    for candidate in _exception_chain(error):
        response = getattr(candidate, "response", None)
        headers = getattr(candidate, "headers", None)
        if headers is None and response is not None:
            headers = getattr(response, "headers", None)
        if isinstance(headers, Mapping):
            retry_after = headers.get("Retry-After", headers.get("retry-after"))
            if retry_after is not None:
                try:
                    return min(MAX_RETRY_DELAY_SECONDS, max(0.0, float(retry_after)))
                except (TypeError, ValueError):
                    try:
                        retry_date = email.utils.parsedate_to_datetime(
                            str(retry_after)
                        )
                        if retry_date.tzinfo is None:
                            retry_date = retry_date.replace(tzinfo=timezone.utc)
                        return min(
                            MAX_RETRY_DELAY_SECONDS,
                            max(
                                0.0,
                                (
                                    retry_date - datetime.now(timezone.utc)
                                ).total_seconds(),
                            ),
                        )
                    except (TypeError, ValueError):
                        pass
        retry_delay = getattr(candidate, "retry_delay", None)
        if retry_delay is not None:
            total_seconds = getattr(retry_delay, "total_seconds", None)
            if callable(total_seconds):
                try:
                    return min(
                        MAX_RETRY_DELAY_SECONDS,
                        max(0.0, float(total_seconds())),
                    )
                except (TypeError, ValueError):
                    pass
            seconds = getattr(retry_delay, "seconds", None)
            nanos = getattr(retry_delay, "nanos", 0)
            if isinstance(seconds, numbers.Real) and isinstance(nanos, numbers.Real):
                return min(
                    MAX_RETRY_DELAY_SECONDS,
                    max(0.0, float(seconds) + float(nanos) / 1_000_000_000),
                )
    return None


def _is_daily_quota_exhaustion(error: BaseException) -> bool:
    for candidate in _exception_chain(error):
        text = str(candidate).lower()
        if any(
            marker in text
            for marker in (
                "requests per day",
                "request per day",
                "daily quota",
                "per-day quota",
                "rpd quota",
                "quota exceeded for the day",
            )
        ):
            return True
    return False


def _retryable_provider_error(error: BaseException) -> bool:
    if _is_daily_quota_exhaustion(error):
        return False
    for candidate in _exception_chain(error):
        status = getattr(candidate, "status_code", None)
        if status is None:
            status = getattr(candidate, "code", None)
        if isinstance(status, str) and status.isdigit():
            status = int(status)
        if status == 429 or (
            isinstance(status, numbers.Integral) and 500 <= status <= 599
        ):
            return True
        if isinstance(candidate, (TimeoutError, ConnectionError, OSError)):
            return True
        name = type(candidate).__name__.lower()
        if any(token in name for token in ("timeout", "connection", "transport", "network")):
            return True
    return False


def _vector_values(values: Any) -> list[float]:
    if hasattr(values, "tolist") and callable(values.tolist):
        values = values.tolist()
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        try:
            values = list(values)
        except (TypeError, ValueError) as error:
            raise ValueError("Embedding vector must be a one-dimensional sequence") from error
    if not values:
        raise ValueError("Embedding response contained an empty or invalid vector")

    vector: list[float] = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, numbers.Real):
            raise ValueError("Embedding vector contains a non-numeric value")
        numeric_value = float(value)
        if not math.isfinite(numeric_value):
            raise ValueError("Embedding vector contains a non-finite value")
        try:
            packed = struct.pack("<f", numeric_value)
        except (OverflowError, struct.error) as error:
            raise ValueError(
                "Embedding vector contains a value outside float32 range"
            ) from error
        quantized_value = struct.unpack("<f", packed)[0]
        if not math.isfinite(quantized_value):
            raise ValueError("Embedding vector contains a non-finite float32 value")
        vector.append(quantized_value)

    if math.hypot(*vector) == 0:
        raise ValueError("Embedding vector must not be all zeroes")
    return vector


def _embedding_digest(vector: Sequence[float]) -> str:
    packed = struct.pack(f"<{len(vector)}f", *vector)
    return hashlib.sha256(packed).hexdigest()


def _validated_embedding(
    values: Any,
    *,
    expected_dimension: int | None = None,
) -> tuple[list[float], str]:
    vector = _vector_values(values)
    if expected_dimension is not None:
        if (
            isinstance(expected_dimension, bool)
            or not isinstance(expected_dimension, int)
            or expected_dimension < 1
        ):
            raise ValueError("expected_dimension must be a positive integer")
        if len(vector) != expected_dimension:
            raise ValueError(
                "Embedding dimension mismatch: expected {}, received {}".format(
                    expected_dimension, len(vector)
                )
            )
    return vector, _embedding_digest(vector)


def _response_vector(
    response: Any,
    *,
    expected_dimension: int | None = None,
) -> list[float]:
    embeddings = (
        response.get("embeddings")
        if isinstance(response, Mapping)
        else getattr(response, "embeddings", None)
    )
    if hasattr(embeddings, "tolist") and callable(embeddings.tolist):
        embeddings = embeddings.tolist()
    if not isinstance(embeddings, Sequence) or isinstance(embeddings, (str, bytes)):
        raise ValueError("Embedding response did not contain an embeddings list")
    if len(embeddings) != 1:
        raise ValueError("Expected exactly one vector for one text input")

    item = embeddings[0]
    values = (
        item.get("values")
        if isinstance(item, Mapping)
        else getattr(item, "values", None)
    )
    vector, _ = _validated_embedding(
        values,
        expected_dimension=expected_dimension,
    )
    return vector


def _persist_embedding_dimension(collection: Any, dimension: int) -> None:
    metadata = collection.metadata
    if not isinstance(metadata, Mapping):
        raise ValueError("Chroma collection has no embedding configuration metadata")
    saved_dimension = metadata.get(EMBEDDING_DIMENSION_KEY)
    if saved_dimension is not None:
        if (
            isinstance(saved_dimension, bool)
            or not isinstance(saved_dimension, int)
            or saved_dimension < 1
        ):
            raise ValueError("Chroma collection has an invalid embedding dimension")
        if saved_dimension != dimension:
            raise ValueError(
                "Embedding dimension mismatch with the existing Chroma collection"
            )
        return

    modify = getattr(collection, "modify", None)
    if not callable(modify):
        raise RuntimeError("Chroma collection cannot persist its embedding dimension")
    updated_metadata = dict(metadata)
    updated_metadata[EMBEDDING_DIMENSION_KEY] = dimension
    modify(metadata=updated_metadata)


def _collection_embedding_dimension(collection: Any) -> int | None:
    metadata = collection.metadata
    if not isinstance(metadata, Mapping):
        raise ValueError("Chroma collection has no embedding configuration metadata")
    saved_dimension = metadata.get(EMBEDDING_DIMENSION_KEY)
    if saved_dimension is not None:
        if (
            isinstance(saved_dimension, bool)
            or not isinstance(saved_dimension, int)
            or saved_dimension < 1
        ):
            raise ValueError("Chroma collection has an invalid embedding dimension")
        return saved_dimension

    result = collection.get(limit=128, include=["embeddings"])
    embeddings = result.get("embeddings")
    if embeddings is None:
        return None
    dimensions: Counter[int] = Counter()
    for values in embeddings:
        try:
            vector, _ = _validated_embedding(values)
        except ValueError:
            continue
        dimensions[len(vector)] += 1
    if not dimensions:
        return None

    highest_count = max(dimensions.values())
    most_common = [
        dimension
        for dimension, count in dimensions.items()
        if count == highest_count
    ]
    if len(most_common) != 1:
        raise ValueError(
            "Cannot infer a single embedding dimension from existing Chroma vectors"
        )
    dimension = most_common[0]
    _persist_embedding_dimension(collection, dimension)
    return dimension


def embed_text(
    client: Any,
    settings: EmbeddingSettings,
    text: str,
    *,
    expected_dimension: int | None = None,
    request_limiter: RollingWindowRateLimiter | None = None,
) -> list[float]:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Text to embed must be a non-empty string")
    return _embed_contents(
        client,
        settings,
        text,
        expected_dimension=expected_dimension,
        request_limiter=request_limiter,
    )


def _embed_contents(
    client: Any,
    settings: EmbeddingSettings,
    contents: Any,
    *,
    expected_dimension: int | None = None,
    request_limiter: RollingWindowRateLimiter | None = None,
) -> list[float]:
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            if request_limiter is not None:
                request_limiter.acquire()
            response = client.models.embed_content(
                model=settings.model,
                contents=contents,
            )
            return _response_vector(
                response,
                expected_dimension=expected_dimension,
            )
        except Exception as error:
            last_error = error
            if not _retryable_provider_error(error) or attempt == 2:
                break
            retry_after = _retry_after_seconds(error)
            time.sleep(
                retry_after if retry_after is not None else min(2**attempt, MAX_RETRY_DELAY_SECONDS)
            )
    provider_failure = RuntimeError(
        "Embedding provider failed after {} attempt(s) ({}); the run is resumable "
        "and completed chunks were already stored".format(
            attempt + 1,
            _safe_exception_summary(last_error or RuntimeError()),
        )
    )
    provider_failure.attempts = attempt + 1
    raise provider_failure from last_error


def document_embedding_input(chunk: Mapping[str, Any], settings: EmbeddingSettings) -> str:
    if settings.mode != EMBEDDING_MODE or settings.document_format != DOCUMENT_FORMAT:
        raise ValueError(f"Unsupported document format: {settings.document_format}")
    text = chunk.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Text to embed must be a non-empty string")

    subject = chunk.get("subject")
    grade = chunk.get("grade")
    if subject and grade:
        title = "{} — Grade {}".format(str(subject).strip(), str(grade).strip())
    elif subject:
        title = str(subject).strip()
    else:
        title = "none"
    return "title: {} | text: {}".format(title, text)


def _multimodal_document_text(
    chunk: Mapping[str, Any],
    settings: EmbeddingSettings,
) -> str:
    if (
        settings.mode != MULTIMODAL_MODE
        or settings.document_format != MULTIMODAL_DOCUMENT_FORMAT
    ):
        raise ValueError(f"Unsupported document format: {settings.document_format}")
    text = chunk.get("text")
    if not isinstance(text, str):
        raise ValueError("Chunk text must be a string")
    subject = chunk.get("subject")
    grade = chunk.get("grade")
    if subject and grade:
        title = "{} — Grade {}".format(str(subject).strip(), str(grade).strip())
    elif subject:
        title = str(subject).strip()
    else:
        title = "none"
    if not text.strip():
        return "title: {}".format(title)
    return "title: {} | text: {}".format(title, text)


def _image_part(data: bytes, mime_type: str) -> Any:
    try:
        from google.genai import types
    except ImportError as error:
        raise RuntimeError(
            "Multimodal embedding requires the google-genai package."
        ) from error
    return types.Part.from_bytes(data=data, mime_type=mime_type)


def _multimodal_content(parts: Sequence[Any]) -> Any:
    try:
        from google.genai import types
    except ImportError as error:
        raise RuntimeError(
            "Multimodal embedding requires the google-genai package."
        ) from error
    return types.Content(parts=list(parts))


def _text_part(text: str) -> Any:
    try:
        from google.genai import types
    except ImportError as error:
        raise RuntimeError(
            "Multimodal embedding requires the google-genai package."
        ) from error
    return types.Part(text=text)


def embed_multimodal(
    client: Any,
    settings: EmbeddingSettings,
    text: str,
    images: Sequence[tuple[bytes, str]],
    *,
    expected_dimension: int | None = None,
    request_limiter: RollingWindowRateLimiter | None = None,
) -> list[float]:
    if settings.mode != MULTIMODAL_MODE:
        raise ValueError("Multimodal content requires multimodal collection settings")
    if not isinstance(text, str):
        raise ValueError("Text context must be a string")
    if not isinstance(images, Sequence) or isinstance(images, (str, bytes)):
        raise ValueError("Images must be a sequence of image bytes and MIME types")
    if len(images) > MAX_IMAGES_PER_REQUEST:
        raise ValueError(
            f"A multimodal embedding request supports at most {MAX_IMAGES_PER_REQUEST} images"
        )
    if not text.strip() and not images:
        raise ValueError("Multimodal content must include usable text or an image")

    parts: list[Any] = []
    if text.strip():
        parts.append(_text_part(text))
    for data, mime_type in images:
        if not isinstance(data, bytes):
            raise ValueError("Image content must be bytes")
        if mime_type not in ("image/png", "image/jpeg"):
            raise ValueError(f"Unsupported image MIME type: {mime_type}")
        parts.append(_image_part(data, mime_type))
    contents = _multimodal_content(parts)
    return _embed_contents(
        client,
        settings,
        contents,
        expected_dimension=expected_dimension,
        request_limiter=request_limiter,
    )


def question_embedding_input(question: str, settings: EmbeddingSettings) -> str:
    if settings.mode == MULTIMODAL_MODE:
        if settings.query_format != MULTIMODAL_QUERY_FORMAT:
            raise ValueError(f"Unsupported query format: {settings.query_format}")
        if not isinstance(question, str) or not question.strip():
            raise ValueError("Question to embed must be a non-empty string")
        return "task: search result | query: {}".format(question.strip())
    if settings.mode != EMBEDDING_MODE or settings.query_format != QUERY_FORMAT:
        raise ValueError(f"Unsupported query format: {settings.query_format}")
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Question to embed must be a non-empty string")
    return "task: question answering | query: {}".format(question.strip())


def embed_question(
    question: str,
    collection: Any,
    *,
    api_key: str | None = None,
    client_factory: Callable[[EmbeddingSettings, str | None], Any] = create_gemini_client,
) -> list[float]:
    """Embed a future question with the provider/model/version stored in Chroma."""
    settings = settings_from_collection(collection)
    expected_dimension = _collection_embedding_dimension(collection)
    client = client_factory(settings, api_key)
    return embed_text(
        client,
        settings,
        question_embedding_input(question, settings),
        expected_dimension=expected_dimension,
    )


def create_chroma_collection(
    persist_path: Path,
    collection_name: str,
    settings: EmbeddingSettings,
) -> Any:
    try:
        import chromadb
    except ImportError as error:
        raise RuntimeError(
            "Persistent indexing requires the chromadb package."
        ) from error

    client = chromadb.PersistentClient(path=str(persist_path))
    collection = client.get_or_create_collection(
        name=collection_name,
        metadata=collection_metadata(settings),
        embedding_function=None,
    )
    saved_settings = settings_from_collection(collection)
    if saved_settings != settings:
        raise ValueError(
            "The existing Chroma collection uses different embedding settings. "
            "Use its recorded settings or choose a new collection name."
        )
    return collection


def _json_string_list(value: Any, field_name: str) -> str:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError(f"{field_name} must be a list of strings")
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def chunk_metadata(chunk: Mapping[str, Any]) -> dict[str, str | int]:
    metadata: dict[str, str | int] = {}
    for field in ("grade", "subject"):
        value = chunk.get(field)
        if value is not None:
            if not isinstance(value, (str, int)) or isinstance(value, bool):
                raise ValueError(f"{field} must be a string or integer")
            metadata[field] = str(value).strip()
            if not metadata[field]:
                raise ValueError(f"{field} must not be empty")

    book_id = chunk.get("book_id", chunk.get("book"))
    if book_id is not None:
        if not isinstance(book_id, (str, int)) or isinstance(book_id, bool):
            raise ValueError("book_id must be a string or integer")
        metadata["book_id"] = str(book_id)

    for field in ("page_start", "page_end"):
        value = chunk.get(field)
        if value is not None:
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{field} must be a positive integer")
            metadata[field] = value

    if "section_ids" in chunk:
        metadata["section_ids_json"] = _json_string_list(
            chunk["section_ids"], "section_ids"
        )
    if "image_ids" in chunk:
        metadata["image_ids_json"] = _json_string_list(chunk["image_ids"], "image_ids")

    source_url = chunk.get("source_url")
    if source_url is not None:
        if not isinstance(source_url, str):
            raise ValueError("source_url must be a string")
        if source_url.strip():
            metadata["source_url"] = source_url.strip()

    source_urls = chunk.get("source_urls")
    if source_urls is not None:
        metadata["source_urls_json"] = _json_string_list(source_urls, "source_urls")
    return metadata


def _read_chunk_images(
    chunk: Mapping[str, Any],
    image_root: Path,
) -> tuple[list[tuple[bytes, str]], list[str]]:
    image_paths = chunk.get("image_paths", [])
    if not isinstance(image_paths, list):
        raise ValueError("image_paths must be a list of relative local paths")
    if len(image_paths) > MAX_IMAGES_PER_REQUEST:
        raise ValueError(
            f"chunk contains {len(image_paths)} images; the maximum is "
            f"{MAX_IMAGES_PER_REQUEST}"
        )

    image_ids = chunk.get("image_ids", [])
    if not isinstance(image_ids, list) or any(
        not isinstance(image_id, str)
        or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", image_id) is None
        for image_id in image_ids
    ):
        raise ValueError("image_ids must contain only safe image identifiers")
    if image_ids and len(image_ids) != len(image_paths):
        raise ValueError("image_ids and image_paths must contain the same number of entries")

    resolved_root = Path(image_root).resolve()
    images: list[tuple[bytes, str]] = []
    image_digests: list[str] = []
    for image_path_value in image_paths:
        if not isinstance(image_path_value, str) or not image_path_value.strip():
            raise ValueError("each image_paths entry must be a non-empty relative path")
        image_path = Path(image_path_value)
        if image_path.is_absolute() or ".." in image_path.parts:
            raise ValueError("image paths must be relative to the project image root")
        try:
            resolved_path = (resolved_root / image_path).resolve(strict=True)
            resolved_path.relative_to(resolved_root)
        except ValueError:
            raise ValueError("image path resolves outside the project image root") from None
        except OSError:
            raise OSError("image file is unavailable") from None
        if not resolved_path.is_file():
            raise ValueError("image path is not a regular file")
        try:
            data = resolved_path.read_bytes()
        except OSError as error:
            raise OSError("image file cannot be read") from None

        mime_type = next(
            (
                candidate_mime
                for signature, candidate_mime in SUPPORTED_IMAGE_SIGNATURES
                if data.startswith(signature)
            ),
            None,
        )
        if mime_type is None:
            raise ValueError("image must contain valid PNG or JPEG data")
        try:
            from PIL import Image
        except ImportError as error:
            raise RuntimeError(
                "Multimodal image validation requires the Pillow package."
            ) from error
        expected_format = {
            "image/png": "PNG",
            "image/jpeg": "JPEG",
        }[mime_type]
        try:
            with Image.open(io.BytesIO(data)) as image:
                if image.format != expected_format:
                    raise ValueError("image format does not match its signature")
                image.verify()
            with Image.open(io.BytesIO(data)) as image:
                if image.format != expected_format:
                    raise ValueError("image format does not match its signature")
                image.load()
        except Exception:
            raise ValueError("image data is corrupt or cannot be decoded") from None
        images.append((data, mime_type))
        image_digests.append(hashlib.sha256(data).hexdigest())
    return images, image_digests


def load_chunk(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path}: invalid JSON") from error
    if not isinstance(value, dict):
        raise ValueError(f"{path}: chunk JSON must contain an object")

    chunk_id = value.get("chunk_id")
    if not isinstance(chunk_id, str) or CHUNK_ID_PATTERN.fullmatch(chunk_id) is None:
        raise ValueError(f"{path}: chunk_id must be a stable build_chunks ID")
    if not isinstance(value.get("text"), str):
        raise ValueError(f"{path}: text must be a string")
    chunk_metadata(value)
    return value


def _existing_record(collection: Any, chunk_id: str) -> dict[str, Any] | None:
    result = collection.get(
        ids=[chunk_id],
        include=["documents", "metadatas", "embeddings"],
    )
    ids = result.get("ids", [])
    if chunk_id not in ids:
        return None
    index = ids.index(chunk_id)
    metadatas = result.get("metadatas") or []
    documents = result.get("documents") or []
    embeddings = result.get("embeddings")
    return {
        "metadata": (
            dict(metadatas[index])
            if index < len(metadatas) and isinstance(metadatas[index], Mapping)
            else None
        ),
        "document": documents[index] if index < len(documents) else None,
        "embedding": (
            embeddings[index]
            if embeddings is not None and index < len(embeddings)
            else None
        ),
    }


def _metadata_matches(actual: Any, expected: Mapping[str, Any]) -> bool:
    if not isinstance(actual, Mapping):
        return False
    actual_without_digest = {
        key: value for key, value in actual.items() if key != "embedding_sha256"
    }
    return actual_without_digest == expected


def _backfill_embedding_digest(
    collection: Any,
    chunk_id: str,
    metadata: Mapping[str, Any],
    embedding_digest: str,
) -> None:
    updated_metadata = dict(metadata)
    updated_metadata["embedding_sha256"] = embedding_digest
    collection.update(ids=[chunk_id], metadatas=[updated_metadata])


def index_chunks(
    input_folder: Path,
    collection: Any,
    embedder: Callable[..., Sequence[float]],
    *,
    image_root: Path = PROJECT_FOLDER,
    request_interval_seconds: float = DEFAULT_REQUEST_INTERVAL_SECONDS,
    workers: int = DEFAULT_WORKERS,
    requests_per_minute: int = DEFAULT_REQUESTS_PER_MINUTE,
    rate_limiter: RollingWindowRateLimiter | None = None,
    progress_callback: Callable[[Mapping[str, Any]], None] | None = None,
) -> dict[str, int]:
    input_folder = Path(input_folder)
    if not input_folder.is_dir():
        raise FileNotFoundError(f"Chunk input folder does not exist: {input_folder}")
    if (
        isinstance(request_interval_seconds, bool)
        or not isinstance(request_interval_seconds, (int, float))
        or not math.isfinite(request_interval_seconds)
        or request_interval_seconds < 0
    ):
        raise ValueError("request_interval_seconds must be a finite non-negative number")
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        raise ValueError("workers must be a positive integer")
    if (
        isinstance(requests_per_minute, bool)
        or not isinstance(requests_per_minute, int)
        or requests_per_minute < 1
    ):
        raise ValueError("requests_per_minute must be a positive integer")
    chunk_paths = sorted(input_folder.rglob("*.json"))
    if not chunk_paths:
        raise ValueError(f"No chunk JSON files found in {input_folder}")
    settings = settings_from_collection(collection)
    if rate_limiter is None:
        rate_limiter = RollingWindowRateLimiter(
            requests_per_minute,
            minimum_interval_seconds=request_interval_seconds,
        )

    summary = {
        "chunk_files": len(chunk_paths),
        "processed": 0,
        "processed_files": 0,
        "indexed": 0,
        "resumed": 0,
        "integrity_backfilled": 0,
        "empty_text": 0,
        "image_only": 0,
        "removed_empty": 0,
        "requests": 0,
        "retry_requests": 0,
        "rate_limiter_waits": 0,
        "rate_limiter_wait_seconds": 0.0,
        "failed_files": 0,
        "failed_vectors": 0,
    }
    embedding_dimension = _collection_embedding_dimension(collection)
    seen_ids: set[str] = set()
    processed_paths: set[int] = set()
    failure_results: list[tuple[int, Path, str, BaseException]] = []
    initial_request_count = rate_limiter.request_count
    initial_wait_count = rate_limiter.wait_count
    initial_wait_seconds = rate_limiter.wait_seconds
    logical_request_count = 0
    logical_request_lock = threading.Lock()

    def update_rate_metrics() -> None:
        summary["requests"] = rate_limiter.request_count - initial_request_count
        summary["retry_requests"] = max(
            0,
            summary["requests"] - logical_request_count,
        )
        summary["rate_limiter_waits"] = (
            rate_limiter.wait_count - initial_wait_count
        )
        summary["rate_limiter_wait_seconds"] = round(
            rate_limiter.wait_seconds - initial_wait_seconds,
            3,
        )

    def mark_processed(position: int) -> None:
        if position in processed_paths:
            return
        processed_paths.add(position)
        summary["processed"] += 1
        summary["processed_files"] = summary["processed"]
        update_rate_metrics()
        if (
            progress_callback is not None
            and (
                summary["processed"] % PROGRESS_INTERVAL == 0
                or summary["processed"] == len(chunk_paths)
            )
        ):
            progress_callback(dict(summary))

    def embed_one(
        chunk_id: str,
        embedding_input: str,
        images: Sequence[tuple[bytes, str]],
        expected_dimension: int | None,
    ) -> tuple[str, list[float], str]:
        nonlocal logical_request_count
        with logical_request_lock:
            logical_request_count += 1
        try:
            parameters = inspect.signature(embedder).parameters
            accepts_kwargs = any(
                parameter.kind == inspect.Parameter.VAR_KEYWORD
                for parameter in parameters.values()
            )
            limiter_aware = "request_limiter" in parameters or accepts_kwargs
        except (TypeError, ValueError):
            parameters = {}
            limiter_aware = False
        options: dict[str, Any] = {}
        if limiter_aware:
            options["request_limiter"] = rate_limiter
        if "expected_dimension" in parameters or accepts_kwargs:
            options["expected_dimension"] = expected_dimension
        if settings.mode == MULTIMODAL_MODE:
            if "images" not in parameters and not accepts_kwargs:
                raise TypeError("Multimodal embedder must accept images=...")
            options["images"] = images
            if limiter_aware:
                raw_embedding = embedder(embedding_input, **options)
            else:
                rate_limiter.acquire()
                raw_embedding = embedder(embedding_input, images=images)
        elif limiter_aware:
            raw_embedding = embedder(embedding_input, **options)
        else:
            rate_limiter.acquire()
            raw_embedding = embedder(embedding_input)
        vector, digest = _validated_embedding(
            raw_embedding,
            expected_dimension=expected_dimension,
        )
        return chunk_id, vector, digest

    def preflight(position: int) -> dict[str, Any] | None:
        nonlocal embedding_dimension
        path = chunk_paths[position]
        chunk = load_chunk(path)
        chunk_id = chunk["chunk_id"]
        if chunk_id in seen_ids:
            raise ValueError(f"Duplicate chunk_id in input files: {chunk_id}")
        seen_ids.add(chunk_id)

        text = chunk["text"]
        metadata = chunk_metadata(chunk)
        metadata["content_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
        images: list[tuple[bytes, str]] = []
        image_digests: list[str] = []
        if settings.mode == MULTIMODAL_MODE:
            try:
                images, image_digests = _read_chunk_images(chunk, image_root)
            except (OSError, ValueError) as error:
                raise ValueError(
                    "Invalid multimodal chunk {} ({}): {}".format(
                        path.name,
                        chunk_id,
                        error,
                    )
                ) from error
            if image_digests:
                metadata["image_content_sha256_json"] = json.dumps(
                    image_digests,
                    separators=(",", ":"),
                )
            embedding_input = _multimodal_document_text(chunk, settings)
            input_identity = {
                "mode": settings.mode,
                "text": embedding_input,
                "images": [
                    {"mime_type": mime_type, "sha256": digest}
                    for (_, mime_type), digest in zip(images, image_digests)
                ],
            }
            metadata["embedding_input_sha256"] = hashlib.sha256(
                json.dumps(
                    input_identity,
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
        else:
            embedding_input = (
                document_embedding_input(chunk, settings) if text.strip() else ""
            )
            metadata["embedding_input_sha256"] = hashlib.sha256(
                embedding_input.encode("utf-8")
            ).hexdigest()
        existing_record = _existing_record(collection, chunk_id)
        if not text.strip() and (
            settings.mode == EMBEDDING_MODE or not images
        ):
            if existing_record is not None:
                collection.delete(ids=[chunk_id])
                summary["removed_empty"] += 1
            summary["empty_text"] += 1
            mark_processed(position)
            return None
        if not text.strip():
            summary["image_only"] += 1

        existing_vector: list[float] | None = None
        existing_digest: str | None = None
        if existing_record is not None:
            try:
                existing_vector, existing_digest = _validated_embedding(
                    existing_record["embedding"],
                    expected_dimension=embedding_dimension,
                )
            except (TypeError, ValueError):
                existing_vector = None
                existing_digest = None
            if existing_vector is not None and embedding_dimension is None:
                embedding_dimension = len(existing_vector)
                _persist_embedding_dimension(collection, embedding_dimension)

        existing_metadata = (
            existing_record.get("metadata") if existing_record is not None else None
        )
        stored_digest = (
            existing_metadata.get("embedding_sha256")
            if isinstance(existing_metadata, Mapping)
            else None
        )
        if (
            existing_record is not None
            and _metadata_matches(existing_metadata, metadata)
            and existing_record.get("document") == text
            and existing_vector is not None
            and (stored_digest is None or stored_digest == existing_digest)
        ):
            if stored_digest is None:
                _backfill_embedding_digest(
                    collection,
                    chunk_id,
                    metadata,
                    existing_digest,
                )
                summary["integrity_backfilled"] += 1
            summary["resumed"] += 1
            mark_processed(position)
            return None
        return {
            "position": position,
            "path": path,
            "chunk_id": chunk_id,
            "text": text,
            "metadata": metadata,
            "embedding_input": embedding_input,
            "images": images,
        }

    def persist_result(
        future: Future[tuple[str, list[float], str]],
        context: Mapping[str, Any],
    ) -> None:
        nonlocal embedding_dimension
        try:
            result_id, embedding, digest = future.result()
            if result_id != context["chunk_id"]:
                raise RuntimeError("Embedding worker returned a mismatched chunk ID")
            if embedding_dimension is not None and len(embedding) != embedding_dimension:
                raise ValueError(
                    "Embedding dimension mismatch: expected {}, received {}".format(
                        embedding_dimension, len(embedding)
                    )
                )
            if embedding_dimension is None:
                embedding_dimension = len(embedding)
                _persist_embedding_dimension(collection, embedding_dimension)
            metadata = dict(context["metadata"])
            metadata["embedding_sha256"] = digest
            collection.upsert(
                ids=[result_id],
                embeddings=[embedding],
                documents=[context["text"]],
                metadatas=[metadata],
            )
            summary["indexed"] += 1
            mark_processed(context["position"])
        except Exception as error:
            failure_results.append(
                (
                    context["position"],
                    context["path"],
                    context["chunk_id"],
                    error,
                )
            )

    next_position = 0
    pending: dict[Future[tuple[str, list[float], str]], dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="embed") as pool:
        while next_position < len(chunk_paths) or pending:
            while (
                not failure_results
                and next_position < len(chunk_paths)
                and len(pending) < workers
            ):
                context = preflight(next_position)
                next_position += 1
                if context is None:
                    continue
                future = pool.submit(
                    embed_one,
                    context["chunk_id"],
                    context["embedding_input"],
                    context["images"],
                    embedding_dimension,
                )
                pending[future] = context
            if not pending:
                continue
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            completed = sorted(done, key=lambda future: pending[future]["position"])
            for future in completed:
                context = pending.pop(future)
                persist_result(future, context)

    update_rate_metrics()
    if failure_results:
        failure_results.sort(key=lambda result: result[0])
        summary["failed_files"] = len(failure_results)
        summary["failed_vectors"] = len(failure_results)
        first_position, first_path, first_id, first_error = failure_results[0]
        first_summary = _safe_exception_summary(first_error)
        failed_ids = ", ".join(item[2] for item in failure_results)
        failure_label = "chunk" if len(failure_results) == 1 else "chunks"
        failure_progress: dict[str, Any] = dict(summary)
        failure_progress.update(
            {
                "failure_position": first_position + 1,
                "failure_file": first_path.name,
                "failure_chunk_id": first_id,
                "failure_chunk_ids": failed_ids,
                "failure_summary": first_summary,
            }
        )
        callback_failure = None
        if progress_callback is not None:
            try:
                progress_callback(failure_progress)
            except Exception as callback_error:
                callback_failure = _safe_exception_summary(callback_error)
        callback_detail = (
            f"; failure progress callback failed: {callback_failure}"
            if callback_failure is not None
            else ""
        )
        raise RuntimeError(
            "Vector embedding failed for {} {} ({} failed) from file {} "
            "at file position {}/{}; completed counters: processed_files={}/{}, "
            "indexed_vectors={}, resumed_vectors={}, integrity_backfilled_records={}, "
            "empty_text_files={}, requests={}, retry_requests={}, "
            "rate_limiter_waits={}, provider={}{}".format(
                failure_label,
                failed_ids,
                len(failure_results),
                first_path.name,
                first_position + 1,
                len(chunk_paths),
                summary["processed"],
                len(chunk_paths),
                summary["indexed"],
                summary["resumed"],
                summary["integrity_backfilled"],
                summary["empty_text"],
                summary["requests"],
                summary["retry_requests"],
                summary["rate_limiter_waits"],
                first_summary,
                callback_detail,
            )
        ) from first_error
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Embed finalized chunk text and store it in persistent Chroma."
    )
    parser.add_argument("--chunks", type=Path, default=CHUNK_FOLDER)
    parser.add_argument("--persist", type=Path, default=CHROMA_FOLDER)
    parser.add_argument("--collection", default="text_chunks")
    parser.add_argument(
        "--mode",
        choices=[EMBEDDING_MODE, MULTIMODAL_MODE],
        default=EMBEDDING_MODE,
        help=(
            "Embedding input mode. Multimodal mode uses a separate collection "
            "configuration and embeds local PNG/JPEG bytes."
        ),
    )
    parser.add_argument(
        "--request-interval-seconds",
        type=float,
        default=DEFAULT_REQUEST_INTERVAL_SECONDS,
        help="Optional minimum spacing between API requests (in addition to the RPM cap).",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_WORKERS,
        help="Maximum number of distinct chunk requests in flight (default: 4).",
    )
    parser.add_argument(
        "--requests-per-minute",
        type=int,
        default=DEFAULT_REQUESTS_PER_MINUTE,
        help="Maximum provider requests in any rolling minute (default: 60).",
    )
    parser.add_argument(
        "--provider",
        required=True,
        choices=[SUPPORTED_PROVIDER],
        help="Embedding provider; currently only google-genai is supported.",
    )
    parser.add_argument(
        "--model",
        required=True,
        help="Exact embedding model ID (for example, the model chosen for this project).",
    )
    parser.add_argument(
        "--api-version",
        required=True,
        help="Google Gen AI API version to use and save with the collection.",
    )
    args = parser.parse_args(argv)

    try:
        if args.mode == MULTIMODAL_MODE:
            settings = EmbeddingSettings(
                args.provider,
                args.model,
                args.api_version,
                document_format=MULTIMODAL_DOCUMENT_FORMAT,
                query_format=MULTIMODAL_QUERY_FORMAT,
                mode=MULTIMODAL_MODE,
            )
        else:
            settings = EmbeddingSettings(args.provider, args.model, args.api_version)
        collection = create_chroma_collection(
            args.persist, args.collection, settings
        )
        client = create_gemini_client(settings)
        rate_limiter = RollingWindowRateLimiter(
            args.requests_per_minute,
            minimum_interval_seconds=args.request_interval_seconds,
        )

        def report_progress(progress: Mapping[str, Any]) -> None:
            if progress.get("failed_vectors"):
                print(
                    "Stopped: vector for chunk {failure_chunk_id} from file "
                    "{failure_file} at file position {failure_position}/"
                    "{chunk_files}; completed files={processed}, vectors "
                    "indexed={indexed}, vectors resumed={resumed}, integrity "
                    "backfilled records={integrity_backfilled}, empty-text "
                    "files={empty_text}, failed IDs={failure_chunk_ids}, "
                    "requests={requests}, retries={retry_requests}, "
                    "limiter waits={rate_limiter_waits}; provider={failure_summary}".format(**progress),
                    flush=True,
                )
            else:
                print(
                    "Progress files {processed}/{chunk_files}: vectors "
                    "indexed={indexed}, vectors resumed={resumed}, integrity "
                    "backfilled records={integrity_backfilled}, empty-text files={empty_text}, "
                    "requests={requests}, retries={retry_requests}, "
                    "limiter waits={rate_limiter_waits}".format(**progress),
                    flush=True,
                )

        def run_embedder(
            text: str,
            *,
            request_limiter: RollingWindowRateLimiter,
            expected_dimension: int | None,
            images: Sequence[tuple[bytes, str]] = (),
        ) -> list[float]:
            if settings.mode == MULTIMODAL_MODE:
                return embed_multimodal(
                    client,
                    settings,
                    text,
                    images,
                    expected_dimension=expected_dimension,
                    request_limiter=request_limiter,
                )
            return embed_text(
                client,
                settings,
                text,
                expected_dimension=expected_dimension,
                request_limiter=request_limiter,
            )

        summary = index_chunks(
            args.chunks,
            collection,
            run_embedder,
            request_interval_seconds=args.request_interval_seconds,
            workers=args.workers,
            requests_per_minute=args.requests_per_minute,
            rate_limiter=rate_limiter,
            progress_callback=report_progress,
        )
    except (FileNotFoundError, OSError, RuntimeError, ValueError) as error:
        parser.exit(1, "Error: " + str(error) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
