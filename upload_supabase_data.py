"""Upload the textbook archives to private Supabase Storage in Free-plan-sized parts."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
import zipfile
from getpass import getpass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


PROJECT_ROOT = Path(__file__).resolve().parent
PART_SIZE_BYTES = 40 * 1024 * 1024


def upload_archive(
    s3: Any,
    bucket: str,
    archive_path: Path,
    object_key: str,
    *,
    part_size: int = PART_SIZE_BYTES,
) -> dict[str, Any]:
    if not 0 < part_size <= PART_SIZE_BYTES:
        raise ValueError("Part size must be greater than zero and no more than 40 MiB.")

    parts = []
    digest = hashlib.sha256()
    size_bytes = 0
    with archive_path.open("rb") as archive_file:
        part_number = 1
        while True:
            data = archive_file.read(part_size)
            if not data:
                break
            part_key = f"{object_key}.part{part_number:03d}"
            s3.put_object(Bucket=bucket, Key=part_key, Body=data)
            parts.append(part_key)
            digest.update(data)
            size_bytes += len(data)
            print(f"Uploaded {part_key}")
            part_number += 1

    if not parts:
        raise ValueError(f"Archive is empty: {archive_path}")

    manifest = {
        "format_version": 1,
        "object_key": object_key,
        "size_bytes": size_bytes,
        "sha256": digest.hexdigest(),
        "parts": parts,
    }
    s3.put_object(
        Bucket=bucket,
        Key=f"{object_key}.manifest.json",
        Body=json.dumps(manifest, separators=(",", ":")).encode("utf-8"),
        ContentType="application/json",
    )
    print(f"Uploaded manifest for {object_key} ({len(parts)} parts)")
    return manifest


def _zip_directory(source: Path, destination: Path) -> None:
    if not source.is_dir():
        raise FileNotFoundError(f"Expected data directory does not exist: {source}")
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(source.rglob("*")):
            if not path.is_file():
                continue
            relative_path = path.relative_to(source)
            if any(
                part == "__MACOSX" or part == ".DS_Store" or part.startswith("._")
                for part in relative_path.parts
            ):
                continue
            archive.write(path, Path(source.name) / relative_path)


def _configuration() -> tuple[Any, str]:
    endpoint = input("Supabase S3 endpoint URL: ").strip()
    region = input("Supabase S3 region: ").strip()
    bucket = input("Private bucket name: ").strip()
    access_key = getpass("Supabase S3 Access Key ID (hidden): ").strip()
    secret_key = getpass("Supabase S3 Secret Access Key (hidden): ").strip()
    parsed_endpoint = urlparse(endpoint)
    if parsed_endpoint.scheme != "https" or not parsed_endpoint.netloc:
        raise ValueError("The Supabase S3 endpoint must be an HTTPS URL.")
    if not region or not bucket or not access_key or not secret_key:
        raise ValueError("Region, bucket, and both S3 keys are required.")

    try:
        import boto3
        from botocore.config import Config
    except ImportError as error:
        raise RuntimeError("The boto3 package is required for Supabase uploads.") from error

    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        config=Config(s3={"addressing_style": "path"}),
    )
    return client, bucket


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chroma-zip",
        type=Path,
        default=PROJECT_ROOT / "ingestion/data/chroma_full_corpus_gemini_embedding_2.zip",
    )
    parser.add_argument(
        "--catalog-dir",
        type=Path,
        default=PROJECT_ROOT / "books timeline/Chunked files/complete_corpus",
    )
    parser.add_argument(
        "--images-dir",
        type=Path,
        default=PROJECT_ROOT / "books timeline/Extracted raw files",
    )
    arguments = parser.parse_args()

    if not arguments.chroma_zip.is_file():
        raise FileNotFoundError(f"Chroma archive does not exist: {arguments.chroma_zip}")
    if not arguments.catalog_dir.is_dir():
        raise FileNotFoundError(f"Catalog directory does not exist: {arguments.catalog_dir}")
    if not arguments.images_dir.is_dir():
        raise FileNotFoundError(f"Images directory does not exist: {arguments.images_dir}")

    s3, bucket = _configuration()
    with tempfile.TemporaryDirectory(prefix="tutor-supabase-upload-") as directory:
        temporary_root = Path(directory)
        catalog_zip = temporary_root / "complete_corpus.zip"
        images_zip = temporary_root / "Extracted raw files.zip"
        _zip_directory(arguments.catalog_dir, catalog_zip)
        _zip_directory(arguments.images_dir, images_zip)

        archives = (
            (
                arguments.chroma_zip,
                "chroma_full_corpus_gemini_embedding_2.zip",
            ),
            (catalog_zip, "complete_corpus.zip"),
            (images_zip, "Extracted raw files.zip"),
        )
        for archive_path, object_key in archives:
            print(f"Uploading {archive_path.name} to private bucket {bucket!r}")
            upload_archive(s3, bucket, archive_path, object_key)


if __name__ == "__main__":
    main()
