"""Download and unpack the private textbook data archives during API startup."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Mapping
from urllib.parse import urlparse


PROJECT_ROOT = Path(__file__).resolve().parents[1]
STORAGE_SETTINGS = (
    "DATA_STORAGE_ENDPOINT_URL",
    "DATA_STORAGE_REGION",
    "DATA_STORAGE_ACCESS_KEY_ID",
    "DATA_STORAGE_SECRET_ACCESS_KEY",
    "DATA_STORAGE_BUCKET_NAME",
)
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 1024**3
MAX_ARCHIVE_COMPRESSED_BYTES = 1024**3
MAX_ARCHIVE_PARTS = 1024
MAX_MANIFEST_BYTES = 64 * 1024


@dataclass(frozen=True)
class DataArchive:
    object_key: str
    parent: Path
    directory: str


def _archives(environment: Mapping[str, str], root: Path) -> tuple[DataArchive, ...]:
    return (
        DataArchive(
            environment.get(
                "DATA_CHROMA_OBJECT_KEY",
                "chroma_full_corpus_gemini_embedding_2.zip",
            ),
            root / "ingestion" / "data",
            "chroma_full_corpus_gemini_embedding_2",
        ),
        DataArchive(
            environment.get("DATA_CATALOG_OBJECT_KEY", "complete_corpus.zip"),
            root / "books timeline" / "Chunked files",
            "complete_corpus",
        ),
        DataArchive(
            environment.get(
                "DATA_IMAGES_OBJECT_KEY",
                "Extracted raw files.zip",
            ),
            root / "books timeline",
            "Extracted raw files",
        ),
    )


def _configuration(environment: Mapping[str, str]) -> dict[str, str] | None:
    values = {name: environment.get(name, "").strip() for name in STORAGE_SETTINGS}
    present = [name for name, value in values.items() if value]
    required = environment.get("DATA_STORAGE_REQUIRED", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }

    if not present:
        if required:
            raise RuntimeError(
                "External data is required, but its storage credentials are not configured."
            )
        return None

    missing = [name for name, value in values.items() if not value]
    if missing:
        raise RuntimeError(
            f"Incomplete external storage configuration; missing: {', '.join(missing)}."
        )
    endpoint = urlparse(values["DATA_STORAGE_ENDPOINT_URL"])
    if endpoint.scheme != "https" or not endpoint.netloc:
        raise RuntimeError("DATA_STORAGE_ENDPOINT_URL must be an HTTPS URL.")
    return values


def _s3_client_options(configuration: Mapping[str, str]) -> dict[str, Any]:
    try:
        from botocore.config import Config
    except ImportError as error:
        raise RuntimeError(
            "The boto3 package is required for external data downloads."
        ) from error

    return {
        "endpoint_url": configuration["DATA_STORAGE_ENDPOINT_URL"],
        "region_name": configuration["DATA_STORAGE_REGION"],
        "aws_access_key_id": configuration["DATA_STORAGE_ACCESS_KEY_ID"],
        "aws_secret_access_key": configuration["DATA_STORAGE_SECRET_ACCESS_KEY"],
        "config": Config(s3={"addressing_style": "path"}),
    }


def _create_s3_client(configuration: Mapping[str, str]) -> Any:
    try:
        import boto3
    except ImportError as error:
        raise RuntimeError(
            "The boto3 package is required for external data downloads."
        ) from error

    return boto3.client("s3", **_s3_client_options(configuration))


def _download_archive(
    s3: Any,
    bucket: str,
    object_key: str,
    destination: Path,
    temporary_root: Path,
) -> None:
    response = s3.get_object(
        Bucket=bucket,
        Key=f"{object_key}.manifest.json",
    )
    body = response["Body"]
    manifest_bytes = body.read(MAX_MANIFEST_BYTES + 1)
    body.close()
    if len(manifest_bytes) > MAX_MANIFEST_BYTES:
        raise RuntimeError(f"Storage manifest for {object_key!r} is too large.")

    try:
        manifest = json.loads(manifest_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Storage manifest for {object_key!r} is invalid JSON.") from error

    if not isinstance(manifest, dict) or manifest.get("format_version") != 1:
        raise RuntimeError(f"Storage manifest for {object_key!r} has an unsupported format.")
    if manifest.get("object_key") != object_key:
        raise RuntimeError(f"Storage manifest does not match archive {object_key!r}.")

    size_bytes = manifest.get("size_bytes")
    digest = manifest.get("sha256")
    parts = manifest.get("parts")
    if (
        not isinstance(size_bytes, int)
        or isinstance(size_bytes, bool)
        or not 0 < size_bytes <= MAX_ARCHIVE_COMPRESSED_BYTES
        or not isinstance(digest, str)
        or re.fullmatch(r"[0-9a-f]{64}", digest) is None
        or not isinstance(parts, list)
        or not 0 < len(parts) <= MAX_ARCHIVE_PARTS
    ):
        raise RuntimeError(f"Storage manifest for {object_key!r} has invalid archive metadata.")

    expected_parts = [f"{object_key}.part{index:03d}" for index in range(1, len(parts) + 1)]
    if parts != expected_parts:
        raise RuntimeError(f"Storage manifest for {object_key!r} has invalid part names.")

    hasher = hashlib.sha256()
    actual_size = 0
    with destination.open("wb") as archive_file:
        for index, part_key in enumerate(parts, start=1):
            part_path = temporary_root / f"part-{index:04d}"
            s3.download_file(bucket, part_key, str(part_path))
            with part_path.open("rb") as part_file:
                while True:
                    chunk = part_file.read(1024 * 1024)
                    if not chunk:
                        break
                    actual_size += len(chunk)
                    if actual_size > MAX_ARCHIVE_COMPRESSED_BYTES:
                        raise RuntimeError(f"Storage archive {object_key!r} is too large.")
                    hasher.update(chunk)
                    archive_file.write(chunk)
            part_path.unlink()

    if actual_size != size_bytes or hasher.hexdigest() != digest:
        raise RuntimeError(f"Storage archive {object_key!r} failed its integrity check.")


def _is_macos_metadata(parts: tuple[str, ...]) -> bool:
    return any(
        part == "__MACOSX" or part == ".DS_Store" or part.startswith("._")
        for part in parts
    )


def _extract_archive(archive_path: Path, parent: Path, expected_directory: str) -> None:
    parent.mkdir(parents=True, exist_ok=True)
    parent_resolved = parent.resolve()

    with zipfile.ZipFile(archive_path) as archive:
        infos = archive.infolist()
        usable_infos = []

        for info in infos:
            normalized_name = info.filename.replace("\\", "/")
            raw_parts = normalized_name.split("/")
            archive_path_parts = PurePosixPath(normalized_name)
            parts = archive_path_parts.parts
            if not parts or archive_path_parts.is_absolute():
                raise ValueError(f"Invalid path in archive: {info.filename!r}.")
            if any(part in {"..", "."} for part in raw_parts) or parts[0].endswith(":"):
                raise ValueError(f"Unsafe path in archive: {info.filename!r}.")
            if _is_macos_metadata(parts):
                continue
            if parts[0] != expected_directory:
                raise ValueError(
                    f"Archive must contain files under {expected_directory!r}; "
                    f"found {info.filename!r}."
                )
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError(f"Symbolic links are not allowed in archives: {info.filename!r}.")
            usable_infos.append((info, parts))

        if not usable_infos:
            raise ValueError(f"Archive contains no usable files for {expected_directory!r}.")
        if sum(info.file_size for info, _parts in usable_infos) > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
            raise ValueError("Archive exceeds the 1 GiB uncompressed size limit.")

        for info, parts in usable_infos:
            destination = parent.joinpath(*parts)
            if not destination.resolve().is_relative_to(parent_resolved):
                raise ValueError(f"Archive path escapes its destination: {info.filename!r}.")
            if info.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue

            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, destination.open("wb") as target:
                shutil.copyfileobj(source, target)


def _ready_marker(
    root: Path,
    configuration: Mapping[str, str],
    archives: tuple[DataArchive, ...],
) -> Path:
    identity = "\n".join(
        (
            str(root),
            configuration["DATA_STORAGE_ENDPOINT_URL"],
            configuration["DATA_STORAGE_REGION"],
            configuration["DATA_STORAGE_BUCKET_NAME"],
            *(archive.object_key for archive in archives),
        )
    )
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]
    return root / f".external-data-ready-{digest}"


def prepare_external_data(
    *,
    environ: Mapping[str, str] | None = None,
    project_root: Path | None = None,
    client_factory: Callable[..., Any] | None = None,
) -> bool:
    """Download and unpack configured archives; return whether work was done."""
    environment = os.environ if environ is None else environ
    configuration = _configuration(environment)
    if configuration is None:
        return False

    root = (project_root or PROJECT_ROOT).resolve()
    archives = _archives(environment, root)
    marker = _ready_marker(root, configuration, archives)
    if marker.is_file() and all(
        (archive.parent / archive.directory).is_dir() for archive in archives
    ):
        return False
    marker.unlink(missing_ok=True)

    if client_factory is None:
        s3 = _create_s3_client(configuration)
    else:
        s3 = client_factory("s3", **_s3_client_options(configuration))

    with tempfile.TemporaryDirectory(prefix="tutor-data-") as temporary_directory:
        temporary_root = Path(temporary_directory)
        for index, archive in enumerate(archives):
            local_archive = temporary_root / f"data-{index}.zip"
            _download_archive(
                s3,
                configuration["DATA_STORAGE_BUCKET_NAME"],
                archive.object_key,
                local_archive,
                temporary_root,
            )
            try:
                _extract_archive(local_archive, archive.parent, archive.directory)
            except (OSError, ValueError, zipfile.BadZipFile) as error:
                raise RuntimeError(
                    f"Could not unpack storage archive {archive.object_key!r}: {error}"
                ) from error

    marker.write_text("ready\n", encoding="utf-8")
    return True
