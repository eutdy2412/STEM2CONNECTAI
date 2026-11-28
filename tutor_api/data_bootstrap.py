"""Download and unpack the private textbook data archives during API startup."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Mapping


PROJECT_ROOT = Path(__file__).resolve().parents[1]
R2_SETTINGS = (
    "R2_ACCOUNT_ID",
    "R2_ACCESS_KEY_ID",
    "R2_SECRET_ACCESS_KEY",
    "R2_BUCKET_NAME",
)
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 1024**3


@dataclass(frozen=True)
class DataArchive:
    object_key: str
    parent: Path
    directory: str


def _archives(environment: Mapping[str, str], root: Path) -> tuple[DataArchive, ...]:
    return (
        DataArchive(
            environment.get(
                "R2_CHROMA_OBJECT_KEY",
                "chroma_full_corpus_gemini_embedding_2.zip",
            ),
            root / "ingestion" / "data",
            "chroma_full_corpus_gemini_embedding_2",
        ),
        DataArchive(
            environment.get("R2_CATALOG_OBJECT_KEY", "complete_corpus.zip"),
            root / "books timeline" / "Chunked files",
            "complete_corpus",
        ),
        DataArchive(
            environment.get(
                "R2_IMAGES_OBJECT_KEY",
                "Extracted raw files.zip",
            ),
            root / "books timeline",
            "Extracted raw files",
        ),
    )


def _configuration(environment: Mapping[str, str]) -> dict[str, str] | None:
    values = {name: environment.get(name, "").strip() for name in R2_SETTINGS}
    present = [name for name, value in values.items() if value]
    required = environment.get("R2_DATA_REQUIRED", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }

    if not present:
        if required:
            raise RuntimeError("R2 data is required, but its credentials are not configured.")
        return None

    missing = [name for name, value in values.items() if not value]
    if missing:
        raise RuntimeError(f"Incomplete R2 configuration; missing: {', '.join(missing)}.")
    return values


def _create_s3_client(configuration: Mapping[str, str]) -> Any:
    try:
        import boto3
    except ImportError as error:
        raise RuntimeError("The boto3 package is required for R2 data downloads.") from error

    return boto3.client(
        "s3",
        endpoint_url=f"https://{configuration['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com",
        region_name="auto",
        aws_access_key_id=configuration["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=configuration["R2_SECRET_ACCESS_KEY"],
    )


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
            configuration["R2_ACCOUNT_ID"],
            configuration["R2_BUCKET_NAME"],
            *(archive.object_key for archive in archives),
        )
    )
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]
    return root / f".r2-data-ready-{digest}"


def prepare_r2_data(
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
        s3 = client_factory(
            "s3",
            endpoint_url=f"https://{configuration['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com",
            region_name="auto",
            aws_access_key_id=configuration["R2_ACCESS_KEY_ID"],
            aws_secret_access_key=configuration["R2_SECRET_ACCESS_KEY"],
        )

    with tempfile.TemporaryDirectory(prefix="tutor-r2-") as temporary_directory:
        temporary_root = Path(temporary_directory)
        for index, archive in enumerate(archives):
            local_archive = temporary_root / f"data-{index}.zip"
            s3.download_file(
                configuration["R2_BUCKET_NAME"],
                archive.object_key,
                str(local_archive),
            )
            try:
                _extract_archive(local_archive, archive.parent, archive.directory)
            except (OSError, ValueError, zipfile.BadZipFile) as error:
                raise RuntimeError(
                    f"Could not unpack R2 archive {archive.object_key!r}: {error}"
                ) from error

    marker.write_text("ready\n", encoding="utf-8")
    return True
