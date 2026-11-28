import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from tutor_api.data_bootstrap import _extract_archive, prepare_r2_data


R2_ENV = {
    "R2_DATA_REQUIRED": "true",
    "R2_ACCOUNT_ID": "test-account",
    "R2_ACCESS_KEY_ID": "test-access-key",
    "R2_SECRET_ACCESS_KEY": "test-secret-key",
    "R2_BUCKET_NAME": "test-bucket",
}


class FakeS3:
    def __init__(self, archives):
        self.archives = archives
        self.downloads = []

    def download_file(self, bucket, object_key, destination):
        self.downloads.append((bucket, object_key))
        shutil.copyfile(self.archives[object_key], destination)


class DataBootstrapTests(unittest.TestCase):
    def test_local_run_skips_r2_when_not_configured(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            self.assertFalse(
                prepare_r2_data(environ={}, project_root=Path(temporary_directory))
            )

    def test_required_or_partial_r2_configuration_fails_clearly(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            with self.assertRaisesRegex(RuntimeError, "R2 data is required"):
                prepare_r2_data(
                    environ={"R2_DATA_REQUIRED": "true"},
                    project_root=Path(temporary_directory),
                )

            with self.assertRaisesRegex(RuntimeError, "R2_BUCKET_NAME"):
                prepare_r2_data(
                    environ={"R2_ACCOUNT_ID": "test-account"},
                    project_root=Path(temporary_directory),
                )

    def test_downloads_and_extracts_all_archives_once(self):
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

            fake_s3 = FakeS3(archives)
            client_kwargs = {}

            def client_factory(service_name, **kwargs):
                self.assertEqual(service_name, "s3")
                client_kwargs.update(kwargs)
                return fake_s3

            environment = {
                **R2_ENV,
                "R2_CHROMA_OBJECT_KEY": "chroma_full_corpus_gemini_embedding_2.zip",
                "R2_CATALOG_OBJECT_KEY": "complete_corpus.zip",
                "R2_IMAGES_OBJECT_KEY": "Extracted raw files.zip",
            }

            self.assertTrue(
                prepare_r2_data(
                    environ=environment,
                    project_root=root,
                    client_factory=client_factory,
                )
            )
            self.assertEqual(
                fake_s3.downloads,
                [
                    ("test-bucket", "chroma_full_corpus_gemini_embedding_2.zip"),
                    ("test-bucket", "complete_corpus.zip"),
                    ("test-bucket", "Extracted raw files.zip"),
                ],
            )
            self.assertEqual(
                client_kwargs["endpoint_url"],
                "https://test-account.r2.cloudflarestorage.com",
            )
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
                prepare_r2_data(
                    environ=environment,
                    project_root=root,
                    client_factory=client_factory,
                )
            )
            self.assertEqual(len(fake_s3.downloads), 3)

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
