import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from tutor_api.data_bootstrap import _download_archive, _extract_archive, prepare_external_data
from upload_supabase_data import _zip_directory, upload_archive


STORAGE_ENV = {
    "DATA_STORAGE_REQUIRED": "true",
    "DATA_STORAGE_ENDPOINT_URL": "https://test-project.storage.supabase.co/storage/v1/s3",
    "DATA_STORAGE_REGION": "us-east-1",
    "DATA_STORAGE_ACCESS_KEY_ID": "test-access-key",
    "DATA_STORAGE_SECRET_ACCESS_KEY": "test-secret-key",
    "DATA_STORAGE_BUCKET_NAME": "test-bucket",
}


class FakeS3:
    def __init__(self):
        self.objects = {}
        self.downloads = []
        self.manifest_reads = []

    def put_object(self, *, Bucket, Key, Body, **_kwargs):
        self.objects[Key] = Body

    def get_object(self, *, Bucket, Key):
        self.manifest_reads.append((Bucket, Key))
        return {"Body": io.BytesIO(self.objects[Key])}

    def download_file(self, bucket, object_key, destination):
        self.downloads.append((bucket, object_key))
        Path(destination).write_bytes(self.objects[object_key])


class DataBootstrapTests(unittest.TestCase):
    def test_local_run_skips_external_storage_when_not_configured(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            self.assertFalse(
                prepare_external_data(environ={}, project_root=Path(temporary_directory))
            )

    def test_required_or_partial_storage_configuration_fails_clearly(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            with self.assertRaisesRegex(RuntimeError, "External data is required"):
                prepare_external_data(
                    environ={"DATA_STORAGE_REQUIRED": "true"},
                    project_root=Path(temporary_directory),
                )

            with self.assertRaisesRegex(RuntimeError, "DATA_STORAGE_BUCKET_NAME"):
                prepare_external_data(
                    environ={"DATA_STORAGE_ENDPOINT_URL": "https://test.example"},
                    project_root=Path(temporary_directory),
                )

            with self.assertRaisesRegex(RuntimeError, "must be an HTTPS URL"):
                prepare_external_data(
                    environ={
                        **STORAGE_ENV,
                        "DATA_STORAGE_ENDPOINT_URL": "http://test-project.storage.supabase.co",
                    },
                    project_root=Path(temporary_directory),
                )

    def test_downloads_and_extracts_all_archives_once_using_supabase_s3_settings(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            archive_directory = root / "archives"
            archive_directory.mkdir()
            archive_contents = {
                "chroma_full_corpus_gemini_embedding_2.zip": {
                    "chroma_full_corpus_gemini_embedding_2/chroma.sqlite3": "index",
                },
                "complete_corpus.zip": {
                    "complete_corpus/chunk-1.json": '{"grade":"10"}',
                },
                "Extracted raw files.zip": {
                    "Extracted raw files/10rangi/Физик/page_001.json": '{"page_index":1}',
                    "Extracted raw files/10rangi/Физик/001.jpg": "image",
                },
            }
            archives = {}
            for archive_name, files in archive_contents.items():
                archive_path = archive_directory / archive_name
                with zipfile.ZipFile(archive_path, "w") as archive:
                    for filename, contents in files.items():
                        archive.writestr(filename, contents)
                archives[archive_name] = archive_path

            fake_s3 = FakeS3()
            expected_downloads = []
            for archive_name, archive_path in archives.items():
                manifest = upload_archive(
                    fake_s3,
                    "test-bucket",
                    archive_path,
                    archive_name,
                    part_size=64,
                )
                expected_downloads.extend(
                    ("test-bucket", part_key) for part_key in manifest["parts"]
                )
            client_kwargs = {}

            def client_factory(service_name, **kwargs):
                self.assertEqual(service_name, "s3")
                client_kwargs.update(kwargs)
                return fake_s3

            environment = {
                **STORAGE_ENV,
                "DATA_CHROMA_OBJECT_KEY": "chroma_full_corpus_gemini_embedding_2.zip",
                "DATA_CATALOG_OBJECT_KEY": "complete_corpus.zip",
                "DATA_IMAGES_OBJECT_KEY": "Extracted raw files.zip",
            }

            self.assertTrue(
                prepare_external_data(
                    environ=environment,
                    project_root=root,
                    client_factory=client_factory,
                )
            )
            self.assertEqual(fake_s3.downloads, expected_downloads)
            self.assertEqual(
                fake_s3.manifest_reads,
                [
                    ("test-bucket", "chroma_full_corpus_gemini_embedding_2.zip.manifest.json"),
                    ("test-bucket", "complete_corpus.zip.manifest.json"),
                    ("test-bucket", "Extracted raw files.zip.manifest.json"),
                ],
            )
            self.assertEqual(
                client_kwargs["endpoint_url"],
                STORAGE_ENV["DATA_STORAGE_ENDPOINT_URL"],
            )
            self.assertEqual(client_kwargs["region_name"], STORAGE_ENV["DATA_STORAGE_REGION"])
            self.assertEqual(client_kwargs["config"].s3["addressing_style"], "path")
            self.assertEqual(
                (
                    root
                    / "ingestion/data/chroma_full_corpus_gemini_embedding_2/chroma.sqlite3"
                ).read_text(encoding="utf-8"),
                "index",
            )
            self.assertTrue(
                (
                    root
                    / "books timeline/Chunked files/complete_corpus/chunk-1.json"
                ).is_file()
            )
            self.assertTrue(
                (
                    root
                    / "books timeline/Extracted raw files/10rangi/Физик/page_001.json"
                ).is_file()
            )
            self.assertTrue(
                (
                    root
                    / "books timeline/Extracted raw files/10rangi/Физик/001.jpg"
                ).is_file()
            )

            self.assertFalse(
                prepare_external_data(
                    environ=environment,
                    project_root=root,
                    client_factory=client_factory,
                )
            )
            self.assertEqual(len(fake_s3.downloads), len(expected_downloads))

    def test_rejects_storage_parts_that_fail_the_manifest_digest(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            archive_path = root / "small.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("expected/file.txt", "data")

            fake_s3 = FakeS3()
            manifest = upload_archive(
                fake_s3,
                "test-bucket",
                archive_path,
                "small.zip",
                part_size=32,
            )
            fake_s3.objects[manifest["parts"][0]] = b"tampered"

            with self.assertRaisesRegex(RuntimeError, "failed its integrity check"):
                _download_archive(
                    fake_s3,
                    "test-bucket",
                    "small.zip",
                    root / "reassembled.zip",
                    root,
                )

    def test_upload_archives_keep_expected_root_and_skip_macos_metadata(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "Extracted raw files"
            source.mkdir()
            (source / "page_001.json").write_text("{}", encoding="utf-8")
            (source / ".DS_Store").write_text("metadata", encoding="utf-8")
            destination = root / "archive.zip"

            _zip_directory(source, destination)

            with zipfile.ZipFile(destination) as archive:
                self.assertEqual(
                    archive.namelist(),
                    ["Extracted raw files/page_001.json"],
                )

    def test_rejects_zip_paths_that_escape_the_data_folder(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            archive_path = root / "unsafe.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("expected/../../outside.txt", "unsafe")

            with self.assertRaisesRegex(ValueError, "Unsafe path"):
                _extract_archive(archive_path, root / "out", "expected")
            self.assertFalse((root / "outside.txt").exists())


if __name__ == "__main__":
    unittest.main()
