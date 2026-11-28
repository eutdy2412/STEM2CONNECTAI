import io
import hashlib
import json
import shutil
import sys
import threading
import time
import uuid
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image


TEST_DIR = Path(__file__).resolve().parent
PROJECT_FOLDER = TEST_DIR.parents[1]
sys.path.insert(0, str(PROJECT_FOLDER / "ingestion" / "stages"))

import embed_store


FIXTURE_FOLDER = TEST_DIR / "fixtures" / "embedding_chunks"


def synthetic_image_bytes(image_format, color):
    image = Image.new("RGB", (3, 2), color)
    buffer = io.BytesIO()
    image.save(buffer, format=image_format)
    return buffer.getvalue()


class FakeCollection:
    def __init__(self, metadata=None):
        self.metadata = metadata or {}
        self.records = {}

    def get(self, ids=None, include=None, limit=None):
        include = include or []
        found_ids = (
            [chunk_id for chunk_id in ids if chunk_id in self.records]
            if ids is not None
            else list(self.records)
        )
        if limit is not None:
            found_ids = found_ids[:limit]
        result = {"ids": found_ids}
        if "metadatas" in include:
            result["metadatas"] = [
                self.records[chunk_id]["metadata"] for chunk_id in found_ids
            ]
        if "documents" in include:
            result["documents"] = [
                self.records[chunk_id]["document"] for chunk_id in found_ids
            ]
        if "embeddings" in include:
            result["embeddings"] = [
                self.records[chunk_id]["embedding"] for chunk_id in found_ids
            ]
        return result

    def upsert(self, ids, embeddings, documents, metadatas):
        for index, chunk_id in enumerate(ids):
            self.records[chunk_id] = {
                "embedding": embeddings[index],
                "document": documents[index],
                "metadata": metadatas[index],
            }

    def delete(self, ids):
        for chunk_id in ids:
            self.records.pop(chunk_id, None)

    def update(self, ids, metadatas=None):
        for index, chunk_id in enumerate(ids):
            if metadatas is not None:
                self.records[chunk_id]["metadata"] = metadatas[index]

    def modify(self, *, metadata):
        self.metadata = dict(metadata)


class EmbeddingResponse:
    def __init__(self, values):
        self.embeddings = [type("Item", (), {"values": values})()]


class ArrayLikeVector:
    def __init__(self, values):
        self.values = values

    def tolist(self):
        return list(self.values)


class FakeModels:
    def __init__(self):
        self.calls = []

    def embed_content(self, *, model, contents):
        self.calls.append((model, contents))
        return EmbeddingResponse([0.25, 0.75])


class FakeClient:
    def __init__(self):
        self.models = FakeModels()


class EmbedStoreTests(unittest.TestCase):
    def setUp(self):
        self.settings = embed_store.EmbeddingSettings(
            "google-genai", "gemini-embedding-2", "v1beta"
        )
        self.client = FakeClient()
        self.collection = FakeCollection(embed_store.collection_metadata(self.settings))

    def test_indexes_chunk_id_text_and_retrieval_metadata_without_local_paths(self):
        summary = embed_store.index_chunks(
            FIXTURE_FOLDER,
            self.collection,
            lambda text: embed_store.embed_text(self.client, self.settings, text),
        )

        chunk_id = "chunk-0123456789abcdef0123"
        record = self.collection.records[chunk_id]
        self.assertEqual(summary["indexed"], 1)
        self.assertEqual(record["document"], "Жишээ тайлбарын текст.")
        self.assertEqual(record["embedding"], [0.25, 0.75])
        self.assertRegex(record["metadata"]["embedding_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(self.collection.metadata["embedding_dimension"], 2)
        self.assertEqual(record["metadata"]["grade"], "10")
        self.assertEqual(record["metadata"]["subject"], "Физик")
        self.assertEqual(record["metadata"]["page_start"], 12)
        self.assertEqual(record["metadata"]["image_ids_json"], '["page_012_i01"]')
        self.assertNotIn("image_paths", record["metadata"])
        self.assertEqual(
            self.client.models.calls,
            [
                (
                    "gemini-embedding-2",
                    "title: Физик — Grade 10 | text: Жишээ тайлбарын текст.",
                )
            ],
        )
        self.assertEqual(
            self.collection.metadata["embedding_document_format"],
            embed_store.DOCUMENT_FORMAT,
        )
        self.assertEqual(
            self.collection.metadata["embedding_query_format"],
            embed_store.QUERY_FORMAT,
        )

    def test_rerun_skips_matching_chunk_without_embedding_again(self):
        embed_store.index_chunks(
            FIXTURE_FOLDER, self.collection, lambda _: [0.25, 0.75]
        )
        summary = embed_store.index_chunks(
            FIXTURE_FOLDER,
            self.collection,
            lambda _: self.fail("matching chunk should resume without an API call"),
        )

        self.assertEqual(summary["resumed"], 1)
        self.assertEqual(summary["indexed"], 0)

    def test_existing_array_vector_is_validated_without_reembedding(self):
        embed_store.index_chunks(
            FIXTURE_FOLDER, self.collection, lambda _: [0.25, 0.75]
        )
        chunk_id = "chunk-0123456789abcdef0123"
        self.collection.records[chunk_id]["embedding"] = ArrayLikeVector([0.25, 0.75])

        summary = embed_store.index_chunks(
            FIXTURE_FOLDER,
            self.collection,
            lambda _: self.fail("valid array-backed vectors should resume"),
        )

        self.assertEqual(summary["resumed"], 1)
        self.assertEqual(summary["indexed"], 0)

    def test_same_id_with_changed_text_is_reembedded(self):
        embed_store.index_chunks(
            FIXTURE_FOLDER, self.collection, lambda _: [0.25, 0.75]
        )
        original_loader = embed_store.load_chunk

        def changed_chunk(path):
            chunk = original_loader(path)
            chunk["text"] = "Шинэ тайлбар."
            return chunk

        with patch.object(embed_store, "load_chunk", side_effect=changed_chunk):
            summary = embed_store.index_chunks(
                FIXTURE_FOLDER, self.collection, lambda _: [0.5, 0.5]
            )

        record = self.collection.records["chunk-0123456789abcdef0123"]
        self.assertEqual(summary["indexed"], 1)
        self.assertEqual(record["document"], "Шинэ тайлбар.")
        self.assertEqual(record["embedding"], [0.5, 0.5])

    def test_corrupted_document_or_vector_is_reembedded(self):
        embed_store.index_chunks(
            FIXTURE_FOLDER, self.collection, lambda _: [0.25, 0.75]
        )
        chunk_id = "chunk-0123456789abcdef0123"
        self.collection.records[chunk_id]["document"] = "corrupted stored text"
        self.collection.records[chunk_id]["embedding"] = [0.0]
        calls = []

        summary = embed_store.index_chunks(
            FIXTURE_FOLDER,
            self.collection,
            lambda text: calls.append(text) or [0.6, 0.8],
        )

        record = self.collection.records[chunk_id]
        self.assertEqual(summary["indexed"], 1)
        self.assertEqual(summary["resumed"], 0)
        self.assertEqual(calls, ["title: Физик — Grade 10 | text: Жишээ тайлбарын текст."])
        self.assertEqual(record["document"], "Жишээ тайлбарын текст.")
        self.assertAlmostEqual(record["embedding"][0], 0.6)
        self.assertAlmostEqual(record["embedding"][1], 0.8)

    def test_digest_detects_same_dimension_vector_corruption(self):
        embed_store.index_chunks(
            FIXTURE_FOLDER, self.collection, lambda _: [0.25, 0.75]
        )
        chunk_id = "chunk-0123456789abcdef0123"
        self.collection.records[chunk_id]["embedding"] = [0.6, 0.8]
        calls = []

        summary = embed_store.index_chunks(
            FIXTURE_FOLDER,
            self.collection,
            lambda text: calls.append(text) or [0.25, 0.75],
        )

        self.assertEqual(summary["indexed"], 1)
        self.assertEqual(summary["resumed"], 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.collection.records[chunk_id]["embedding"], [0.25, 0.75])

    def test_legacy_record_dimension_and_digest_are_backfilled_without_reembedding(self):
        embed_store.index_chunks(
            FIXTURE_FOLDER, self.collection, lambda _: [0.25, 0.75]
        )
        chunk_id = "chunk-0123456789abcdef0123"
        self.collection.metadata.pop("embedding_dimension")
        self.collection.records[chunk_id]["metadata"].pop("embedding_sha256")

        summary = embed_store.index_chunks(
            FIXTURE_FOLDER,
            self.collection,
            lambda _: self.fail("healthy legacy records should not be re-embedded"),
        )

        self.assertEqual(summary["resumed"], 1)
        self.assertEqual(summary["integrity_backfilled"], 1)
        self.assertEqual(self.collection.metadata["embedding_dimension"], 2)
        self.assertRegex(
            self.collection.records[chunk_id]["metadata"]["embedding_sha256"],
            r"^[0-9a-f]{64}$",
        )

    def test_embedding_error_keeps_chunk_context_and_original_cause(self):
        def fail_embedding(_text):
            raise ValueError("provider rejected the request")

        with self.assertRaisesRegex(
            RuntimeError, "Vector embedding failed for chunk chunk-0123456789abcdef0123"
        ) as raised:
            embed_store.index_chunks(FIXTURE_FOLDER, self.collection, fail_embedding)

        self.assertIsInstance(raised.exception.__cause__, ValueError)
        self.assertEqual(
            str(raised.exception.__cause__), "provider rejected the request"
        )
        self.assertIn("file example.json", str(raised.exception))
        self.assertIn("file position 1/1", str(raised.exception))
        self.assertIn("completed counters", str(raised.exception))
        self.assertIn("processed_files=0/1", str(raised.exception))
        self.assertIn("indexed_vectors=0", str(raised.exception))
        self.assertIn("resumed_vectors=0", str(raised.exception))
        self.assertIn("integrity_backfilled_records=0", str(raised.exception))
        self.assertIn("empty_text_files=0", str(raised.exception))
        self.assertNotIn("provider rejected the request", str(raised.exception))

    def test_empty_text_is_not_sent_to_embedding_provider(self):
        original_loader = embed_store.load_chunk

        def blank_chunk(path):
            chunk = original_loader(path)
            chunk["text"] = " \n "
            return chunk

        with patch.object(embed_store, "load_chunk", side_effect=blank_chunk):
            summary = embed_store.index_chunks(
                FIXTURE_FOLDER,
                self.collection,
                lambda _: self.fail("blank text must not be embedded"),
            )

        self.assertEqual(summary["empty_text"], 1)
        self.assertEqual(self.collection.records, {})

    def test_question_embedding_uses_settings_saved_in_collection(self):
        received = []

        def client_factory(settings, api_key):
            received.append((settings, api_key))
            return self.client

        vector = embed_store.embed_question(
            "Асуулт?",
            self.collection,
            api_key="test-key",
            client_factory=client_factory,
        )

        self.assertEqual(vector, [0.25, 0.75])
        self.assertEqual(received, [(self.settings, "test-key")])
        self.assertEqual(
            self.client.models.calls[-1],
            (
                "gemini-embedding-2",
                "task: question answering | query: Асуулт?",
            ),
        )

    def test_invalid_collection_configuration_is_rejected(self):
        client = SimpleNamespace(
            get_or_create_collection=lambda **_: self.collection
        )
        chromadb_stub = SimpleNamespace(
            PersistentClient=lambda **_: client
        )
        with patch.dict(sys.modules, {"chromadb": chromadb_stub}):
            with self.assertRaisesRegex(ValueError, "different embedding settings"):
                embed_store.create_chroma_collection(
                    Path("unused"),
                    "existing",
                    embed_store.EmbeddingSettings(
                        "google-genai", "different-model", "v1beta"
                    ),
                )

    def test_embedding_response_rejects_non_finite_values(self):
        with self.assertRaisesRegex(ValueError, "non-finite"):
            embed_store._response_vector(EmbeddingResponse([float("nan")]))

    def test_embedding_response_rejects_zero_and_wrong_dimension_vectors(self):
        with self.assertRaisesRegex(ValueError, "all zeroes"):
            embed_store._response_vector(EmbeddingResponse([0.0, 0.0]))
        with self.assertRaisesRegex(ValueError, "dimension mismatch"):
            embed_store._response_vector(
                EmbeddingResponse([0.25, 0.75]),
                expected_dimension=3,
            )

    def test_retryable_provider_error_uses_bounded_exponential_backoff(self):
        class QuotaError(Exception):
            status_code = 429

        calls = []

        class FailingModels:
            def embed_content(self, *, model, contents):
                calls.append((model, contents))
                raise QuotaError("RESOURCE_EXHAUSTED")

        client = SimpleNamespace(models=FailingModels())
        with patch.object(embed_store.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "after 3 attempt"):
                embed_store.embed_text(
                    client,
                    self.settings,
                    "title: none | text: sample",
                )

        self.assertEqual(len(calls), 3)
        self.assertEqual(
            [call.args[0] for call in sleep.call_args_list],
            [1, 2],
        )

    def test_provider_failure_callback_and_error_include_completed_counts_safely(self):
        class QuotaError(Exception):
            status_code = 429

            def __str__(self):
                return "https://provider.invalid/request?key=DO_NOT_PRINT"

        class FailingModels:
            def embed_content(self, *, model, contents):
                raise QuotaError()

        chunk_path = next(FIXTURE_FOLDER.glob("*.json"))
        original_chunk = embed_store.load_chunk(chunk_path)
        seeded_chunk = dict(
            original_chunk,
            chunk_id="chunk-11111111111111111111",
        )
        with patch.object(embed_store, "load_chunk", return_value=seeded_chunk):
            embed_store.index_chunks(
                FIXTURE_FOLDER,
                self.collection,
                lambda _: [0.25, 0.75],
                request_interval_seconds=0,
            )
        self.collection.records[seeded_chunk["chunk_id"]]["metadata"].pop(
            "embedding_sha256"
        )

        first_chunk = dict(
            original_chunk,
            chunk_id="chunk-aaaaaaaaaaaaaaaaaaaa",
        )
        empty_chunk = dict(
            original_chunk,
            chunk_id="chunk-22222222222222222222",
            text=" \n ",
        )
        failing_chunk = dict(
            original_chunk,
            chunk_id="chunk-33333333333333333333",
            text="A final chunk for the failure test.",
        )
        chunks = [first_chunk, seeded_chunk, empty_chunk, failing_chunk]
        progress = []

        def fake_embedder(text):
            if text == embed_store.document_embedding_input(first_chunk, self.settings):
                return [0.6, 0.8]
            return embed_store.embed_text(
                SimpleNamespace(models=FailingModels()),
                self.settings,
                text,
            )

        with patch.object(embed_store.time, "sleep"):
            with self.assertRaises(RuntimeError) as raised:
                with patch.object(
                    Path,
                    "rglob",
                    return_value=[chunk_path, chunk_path, chunk_path, chunk_path],
                ), patch.object(
                    embed_store,
                    "load_chunk",
                    side_effect=chunks,
                ):
                    embed_store.index_chunks(
                        FIXTURE_FOLDER,
                        self.collection,
                        fake_embedder,
                        request_interval_seconds=0,
                        progress_callback=progress.append,
                    )

        message = str(raised.exception)
        self.assertIn("QuotaError", message)
        self.assertIn("status=429", message)
        self.assertIn("attempts=3", message)
        self.assertIn("chunk-33333333333333333333", message)
        self.assertIn("file example.json", message)
        self.assertIn("file position 4/4", message)
        self.assertIn("processed_files=3/4", message)
        self.assertIn("indexed_vectors=1", message)
        self.assertIn("resumed_vectors=1", message)
        self.assertIn("integrity_backfilled_records=1", message)
        self.assertIn("empty_text_files=1", message)
        self.assertNotIn("provider.invalid", message)
        self.assertNotIn("DO_NOT_PRINT", message)
        self.assertEqual(len(progress), 1)
        self.assertEqual(progress[0]["processed"], 3)
        self.assertEqual(progress[0]["indexed"], 1)
        self.assertEqual(progress[0]["resumed"], 1)
        self.assertEqual(progress[0]["integrity_backfilled"], 1)
        self.assertEqual(progress[0]["empty_text"], 1)
        self.assertEqual(progress[0]["failed_files"], 1)
        self.assertEqual(progress[0]["failed_vectors"], 1)
        self.assertEqual(progress[0]["failure_position"], 4)
        self.assertEqual(progress[0]["failure_file"], "example.json")
        self.assertEqual(progress[0]["failure_chunk_id"], "chunk-33333333333333333333")
        self.assertIn("QuotaError", progress[0]["failure_summary"])
        self.assertIn("status=429", progress[0]["failure_summary"])
        self.assertIn("attempts=3", progress[0]["failure_summary"])
        self.assertNotIn("provider.invalid", progress[0]["failure_summary"])
        self.assertNotIn("DO_NOT_PRINT", progress[0]["failure_summary"])

    def test_callback_failure_is_visible_without_masking_provider_failure(self):
        class QuotaError(Exception):
            status_code = 429

            def __str__(self):
                return "https://provider.invalid/request?key=DO_NOT_PRINT"

        class FailingModels:
            def embed_content(self, *, model, contents):
                raise QuotaError()

        def failing_callback(_progress):
            raise OSError("private callback path")

        with patch.object(embed_store.time, "sleep"):
            with self.assertRaises(RuntimeError) as raised:
                embed_store.index_chunks(
                    FIXTURE_FOLDER,
                    self.collection,
                    lambda text: embed_store.embed_text(
                        SimpleNamespace(models=FailingModels()),
                        self.settings,
                        text,
                    ),
                    progress_callback=failing_callback,
                )

        message = str(raised.exception)
        self.assertIn("provider=QuotaError, status=429, attempts=3", message)
        self.assertIn("failure progress callback failed: OSError", message)
        self.assertNotIn("provider.invalid", message)
        self.assertNotIn("DO_NOT_PRINT", message)
        self.assertNotIn("private callback path", message)
        self.assertIsInstance(raised.exception.__cause__.__cause__, QuotaError)

    def test_rolling_window_limiter_waits_until_oldest_request_expires(self):
        now = [0.0]
        waits = []

        def fake_sleep(seconds):
            waits.append(seconds)
            now[0] += seconds

        limiter = embed_store.RollingWindowRateLimiter(
            2,
            clock=lambda: now[0],
            sleep=fake_sleep,
        )
        limiter.acquire()
        limiter.acquire()
        limiter.acquire()

        self.assertEqual(waits, [60.0])
        self.assertEqual(limiter.request_count, 3)
        self.assertEqual(limiter.wait_count, 1)

    def test_concurrent_workers_keep_ids_attached_and_chroma_writes_serialized(self):
        chunk_path = next(FIXTURE_FOLDER.glob("*.json"))
        original_chunk = embed_store.load_chunk(chunk_path)
        chunks = [
            dict(original_chunk, chunk_id="chunk-{:020x}".format(index + 1), text=f"source-{index}")
            for index in range(6)
        ]
        worker_threads = set()
        writer_threads = set()
        active = [0]
        maximum_active = [0]
        active_lock = threading.Lock()

        class TrackingCollection(FakeCollection):
            def _record_writer(self):
                writer_threads.add(threading.get_ident())

            def get(self, *args, **kwargs):
                self._record_writer()
                return super().get(*args, **kwargs)

            def upsert(self, *args, **kwargs):
                self._record_writer()
                return super().upsert(*args, **kwargs)

            def modify(self, *args, **kwargs):
                self._record_writer()
                return super().modify(*args, **kwargs)

        collection = TrackingCollection(embed_store.collection_metadata(self.settings))

        def fake_embedder(text):
            nonlocal worker_threads
            worker_threads.add(threading.get_ident())
            source_index = int(text.rsplit("source-", 1)[1])
            with active_lock:
                active[0] += 1
                maximum_active[0] = max(maximum_active[0], active[0])
            time.sleep(0.03)
            with active_lock:
                active[0] -= 1
            return [float(source_index + 1), 1.0]

        with patch.object(Path, "rglob", return_value=[chunk_path] * len(chunks)), patch.object(
            embed_store, "load_chunk", side_effect=chunks
        ):
            summary = embed_store.index_chunks(
                FIXTURE_FOLDER,
                collection,
                fake_embedder,
                workers=2,
                requests_per_minute=1000,
            )

        self.assertEqual(summary["indexed"], 6)
        self.assertLessEqual(maximum_active[0], 2)
        self.assertGreater(maximum_active[0], 1)
        self.assertTrue(worker_threads.isdisjoint(writer_threads))
        for index, chunk in enumerate(chunks):
            record = collection.records[chunk["chunk_id"]]
            self.assertEqual(record["document"], f"source-{index}")
            self.assertEqual(record["embedding"], [float(index + 1), 1.0])

    def test_retry_after_is_respected_and_clamped(self):
        class RetryError(Exception):
            status_code = 429

            def __init__(self, value):
                super().__init__("temporary provider limit")
                self.response = SimpleNamespace(headers={"Retry-After": value})

        for retry_after, expected_wait in (("7", 7.0), ("120", 60.0)):
            calls = []

            class RetryModels:
                def embed_content(self, *, model, contents):
                    calls.append(contents)
                    if len(calls) == 1:
                        raise RetryError(retry_after)
                    return EmbeddingResponse([0.25, 0.75])

            with patch.object(embed_store.time, "sleep") as sleep:
                result = embed_store.embed_text(
                    SimpleNamespace(models=RetryModels()),
                    self.settings,
                    "safe text",
                )

            self.assertEqual(result, [0.25, 0.75])
            self.assertEqual(len(calls), 2)
            self.assertEqual(sleep.call_args_list[0].args, (expected_wait,))

    def test_server_and_network_errors_retry_boundedly(self):
        for error in (type("ServerError", (Exception,), {"status_code": 503})(), ConnectionError()):
            calls = []

            class RetryModels:
                def embed_content(self, *, model, contents):
                    calls.append(contents)
                    if len(calls) == 1:
                        raise error
                    return EmbeddingResponse([0.25, 0.75])

            with patch.object(embed_store.time, "sleep") as sleep:
                result = embed_store.embed_text(
                    SimpleNamespace(models=RetryModels()),
                    self.settings,
                    "safe text",
                )
            self.assertEqual(result, [0.25, 0.75])
            self.assertEqual(len(calls), 2)
            self.assertEqual(sleep.call_args_list[0].args, (1,))

    def test_daily_quota_stops_without_retrying_or_exposing_error_body(self):
        class DailyQuotaError(Exception):
            status_code = 429

            def __str__(self):
                return "daily quota exceeded; key=PRIVATE"

        calls = []

        class QuotaModels:
            def embed_content(self, *, model, contents):
                calls.append(contents)
                raise DailyQuotaError()

        with patch.object(embed_store.time, "sleep") as sleep:
            with self.assertRaises(RuntimeError) as raised:
                embed_store.embed_text(
                    SimpleNamespace(models=QuotaModels()),
                    self.settings,
                    "safe text",
                )

        self.assertEqual(len(calls), 1)
        sleep.assert_not_called()
        self.assertIn("daily_quota_exhausted=true", str(raised.exception))
        self.assertNotIn("PRIVATE", str(raised.exception))

    def test_partial_failure_is_resumable_without_reembedding_successful_ids(self):
        chunk_path = next(FIXTURE_FOLDER.glob("*.json"))
        original_chunk = embed_store.load_chunk(chunk_path)
        chunks = [
            dict(original_chunk, chunk_id="chunk-aaaaaaaaaaaaaaaaaaaa", text="first"),
            dict(original_chunk, chunk_id="chunk-bbbbbbbbbbbbbbbbbbbb", text="second"),
        ]
        calls = []

        def fail_second(text):
            calls.append(text)
            if text.endswith("second"):
                raise ValueError("private provider detail")
            return [0.25, 0.75]

        load_index = [0]

        def reusable_loader(_path):
            chunk = chunks[load_index[0] % len(chunks)]
            load_index[0] += 1
            return chunk

        with patch.object(Path, "rglob", return_value=[chunk_path, chunk_path]), patch.object(
            embed_store, "load_chunk", side_effect=reusable_loader
        ):
            with self.assertRaisesRegex(RuntimeError, "chunk-bbbbbbbbbbbbbbbbbbbb"):
                embed_store.index_chunks(
                    FIXTURE_FOLDER,
                    self.collection,
                    fail_second,
                    workers=1,
                    requests_per_minute=1000,
                )

            retry_calls = []
            summary = embed_store.index_chunks(
                FIXTURE_FOLDER,
                self.collection,
                lambda text: retry_calls.append(text) or [0.5, 0.5],
                workers=1,
                requests_per_minute=1000,
            )

        self.assertEqual(summary["resumed"], 1)
        self.assertEqual(summary["indexed"], 1)
        self.assertEqual(len(retry_calls), 1)
        self.assertTrue(retry_calls[0].endswith("second"))


class MultimodalEmbedStoreTests(unittest.TestCase):
    PNG_BYTES = synthetic_image_bytes("PNG", (30, 80, 120))
    JPEG_BYTES = synthetic_image_bytes("JPEG", (130, 40, 90))

    def setUp(self):
        self.settings = embed_store.EmbeddingSettings(
            "google-genai",
            "gemini-embedding-2",
            "v1beta",
            document_format=embed_store.MULTIMODAL_DOCUMENT_FORMAT,
            query_format=embed_store.MULTIMODAL_QUERY_FORMAT,
            mode=embed_store.MULTIMODAL_MODE,
        )
        self.client = FakeClient()
        self.collection = FakeCollection(embed_store.collection_metadata(self.settings))
        self.scratch = (
            TEST_DIR
            / "output"
            / ("multimodal_embed_store_" + uuid.uuid4().hex)
        )
        self.scratch.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.scratch, ignore_errors=True)
        self.chunk_path = self.scratch / "chunk.json"

    def write_chunk(self, **updates):
        chunk = {
            "chunk_id": "chunk-0123456789abcdef0123",
            "text": "Зургийн тайлбар.",
            "subject": "Физик",
            "grade": 10,
            "image_ids": ["page_012_i01"],
            "image_paths": ["image.png"],
        }
        chunk.update(updates)
        self.chunk_path.write_text(
            json.dumps(chunk, ensure_ascii=False),
            encoding="utf-8",
        )
        return chunk

    def index(self, embedder, *, rate_limiter=None):
        options = {}
        if rate_limiter is not None:
            options["rate_limiter"] = rate_limiter
        return embed_store.index_chunks(
            self.scratch,
            self.collection,
            embedder,
            image_root=self.scratch,
            workers=1,
            requests_per_minute=1000,
            **options,
        )

    def test_text_and_png_are_sent_together_as_one_multimodal_request(self):
        (self.scratch / "image.png").write_bytes(self.PNG_BYTES)
        self.write_chunk()

        def fake_embedder(
            text,
            *,
            images,
            request_limiter,
            expected_dimension,
        ):
            return embed_store.embed_multimodal(
                self.client,
                self.settings,
                text,
                images,
                request_limiter=request_limiter,
                expected_dimension=expected_dimension,
            )

        summary = self.index(fake_embedder)
        contents = self.client.models.calls[0][1]
        self.assertEqual(summary["indexed"], 1)
        self.assertEqual(len(contents.parts), 2)
        self.assertEqual(
            contents.parts[0].text,
            "title: Физик — Grade 10 | text: Зургийн тайлбар.",
        )
        self.assertEqual(contents.parts[1].inline_data.data, self.PNG_BYTES)
        self.assertEqual(contents.parts[1].inline_data.mime_type, "image/png")
        metadata = self.collection.records["chunk-0123456789abcdef0123"]["metadata"]
        self.assertEqual(
            metadata["image_content_sha256_json"],
            json.dumps([hashlib.sha256(self.PNG_BYTES).hexdigest()]),
        )
        self.assertNotIn("image_paths", metadata)
        self.assertNotIn("image.png", repr(metadata))

    def test_image_only_jpeg_chunk_is_embedded(self):
        (self.scratch / "image.png").write_bytes(self.JPEG_BYTES)
        self.write_chunk(text=" \n ")

        limiter = embed_store.RollingWindowRateLimiter(10)
        calls = []

        def fake_embedder(text, *, images):
            calls.append((text, images))
            return [0.25, 0.75]

        summary = self.index(fake_embedder, rate_limiter=limiter)
        self.assertEqual(summary["image_only"], 1)
        self.assertEqual(summary["empty_text"], 0)
        self.assertEqual(calls[0][0], "title: Физик — Grade 10")
        self.assertEqual(calls[0][1][0][0], self.JPEG_BYTES)
        self.assertEqual(calls[0][1][0][1], "image/jpeg")
        self.assertEqual(limiter.request_count, 1)

    def test_missing_image_fails_with_chunk_context_without_path_leakage(self):
        private_path = "private/synthetic_local_path_marker_missing.png"
        self.write_chunk(image_paths=[private_path])
        with self.assertRaisesRegex(
            ValueError, r"Invalid multimodal chunk chunk\.json \(chunk-0123456789abcdef0123\)"
        ) as raised:
            self.index(lambda text, *, images: self.fail("must not embed"))
        self.assertNotIn(private_path, str(raised.exception))
        self.assertNotIn(private_path, str(raised.exception.__cause__))

    def test_unreadable_image_fails_with_chunk_context(self):
        (self.scratch / "image.png").write_bytes(self.PNG_BYTES)
        private_path = "private/synthetic_local_path_marker_unreadable.png"
        self.write_chunk(image_paths=[private_path])
        (self.scratch / private_path).parent.mkdir(parents=True)
        (self.scratch / private_path).write_bytes(self.PNG_BYTES)
        original_read_bytes = Path.read_bytes

        def unreadable(path):
            if path.name == "synthetic_local_path_marker_unreadable.png":
                raise PermissionError(f"test-only unreadable image: {path}")
            return original_read_bytes(path)

        with patch.object(Path, "read_bytes", unreadable):
            with self.assertRaisesRegex(ValueError, "image file cannot be read") as raised:
                self.index(lambda text, *, images: self.fail("must not embed"))
        self.assertNotIn(private_path, str(raised.exception))
        self.assertNotIn(private_path, str(raised.exception.__cause__))

    def test_cli_error_does_not_log_local_image_path(self):
        private_path = "private/synthetic_local_path_marker_cli.png"
        self.write_chunk(image_paths=[private_path])
        stderr = io.StringIO()
        arguments = [
            "--mode",
            "multimodal",
            "--chunks",
            str(self.scratch),
            "--persist",
            str(self.scratch / "unused-index"),
            "--collection",
            "offline-test",
            "--provider",
            "google-genai",
            "--model",
            "gemini-embedding-2",
            "--api-version",
            "v1beta",
        ]
        with patch.object(embed_store, "create_chroma_collection", return_value=self.collection):
            with patch.object(embed_store, "create_gemini_client", return_value=self.client):
                with patch("sys.stderr", stderr):
                    with self.assertRaises(SystemExit) as raised:
                        embed_store.main(arguments)
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("chunk-0123456789abcdef0123", stderr.getvalue())
        self.assertNotIn(private_path, stderr.getvalue())

    def test_unsupported_image_data_fails_instead_of_being_dropped(self):
        (self.scratch / "image.png").write_bytes(b"not an image")
        self.write_chunk()
        with self.assertRaisesRegex(ValueError, "valid PNG or JPEG"):
            self.index(lambda text, *, images: self.fail("must not embed"))

    def test_corrupt_png_and_jpeg_payloads_fail_even_with_valid_signatures(self):
        corrupt_images = (
            ("corrupt.png", self.PNG_BYTES[:24], ["corrupt_png"]),
            ("corrupt.jpg", self.JPEG_BYTES[:20], ["corrupt_jpeg"]),
        )
        for filename, image_bytes, identifiers in corrupt_images:
            with self.subTest(filename=filename):
                (self.scratch / filename).write_bytes(image_bytes)
                self.write_chunk(
                    image_paths=[filename],
                    image_ids=identifiers,
                )
                with self.assertRaisesRegex(
                    ValueError,
                    "image data is corrupt or cannot be decoded",
                ):
                    self.index(lambda text, *, images: self.fail("must not embed"))

    def test_more_than_six_images_fails_without_truncation(self):
        self.write_chunk(
            image_ids=[],
            image_paths=["{}.png".format(index) for index in range(7)],
        )
        with self.assertRaisesRegex(ValueError, "maximum is 6"):
            self.index(lambda text, *, images: self.fail("must not embed"))
        self.assertEqual(self.client.models.calls, [])

    def test_changed_image_content_invalidates_resume(self):
        image_path = self.scratch / "image.png"
        image_path.write_bytes(self.PNG_BYTES)
        self.write_chunk()
        calls = []

        def fake_embedder(text, *, images, **_kwargs):
            calls.append(images[0][0])
            return [0.25, 0.75]

        first = self.index(fake_embedder)
        first_digest = self.collection.records[
            "chunk-0123456789abcdef0123"
        ]["metadata"]["image_content_sha256_json"]
        second = self.index(fake_embedder)
        self.assertEqual(first["indexed"], 1)
        self.assertEqual(second["resumed"], 1)
        self.assertEqual(len(calls), 1)

        image_path.write_bytes(synthetic_image_bytes("PNG", (200, 15, 70)))
        third = self.index(fake_embedder)
        new_digest = self.collection.records[
            "chunk-0123456789abcdef0123"
        ]["metadata"]["image_content_sha256_json"]
        self.assertEqual(third["indexed"], 1)
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(first_digest, new_digest)

    def test_multimodal_settings_are_distinct_and_use_documented_query_format(self):
        metadata = embed_store.collection_metadata(self.settings)
        self.assertEqual(metadata["embedding_mode"], "multimodal")
        self.assertNotEqual(
            metadata["embedding_document_format"],
            embed_store.DOCUMENT_FORMAT,
        )
        self.assertNotEqual(
            metadata["embedding_query_format"],
            embed_store.QUERY_FORMAT,
        )
        self.assertEqual(
            embed_store.settings_from_collection(self.collection),
            self.settings,
        )

        calls = []
        client = SimpleNamespace(
            models=SimpleNamespace(
                embed_content=lambda *, model, contents: (
                    calls.append((model, contents)),
                    EmbeddingResponse([0.25, 0.75]),
                )[1]
            )
        )
        embed_store.embed_question(
            "Зургийн асуулт?",
            self.collection,
            client_factory=lambda _settings, _key: client,
        )
        self.assertEqual(
            calls,
            [
                (
                    "gemini-embedding-2",
                    "task: search result | query: Зургийн асуулт?",
                )
            ],
        )

        text_collection = FakeCollection(
            embed_store.collection_metadata(
                embed_store.EmbeddingSettings(
                    "google-genai", "gemini-embedding-2", "v1beta"
                )
            )
        )
        chromadb_stub = SimpleNamespace(
            PersistentClient=lambda **_: SimpleNamespace(
                get_or_create_collection=lambda **__: text_collection
            )
        )
        with patch.dict(sys.modules, {"chromadb": chromadb_stub}):
            with self.assertRaisesRegex(ValueError, "different embedding settings"):
                embed_store.create_chroma_collection(
                    Path("unused"),
                    "existing_text_collection",
                    self.settings,
                )

    def test_sdk_serializes_text_and_image_as_one_aggregated_content(self):
        from google import genai
        from google.genai import models, types

        sdk_client = genai.Client(api_key="offline-test-key")
        serialized = []

        class SerializingModels:
            def embed_content(self, *, model, contents):
                parameters = types._EmbedContentParameters(
                    model=model,
                    contents=contents,
                )
                serialized.append(
                    models._EmbedContentParameters_to_mldev(
                        sdk_client._api_client,
                        parameters,
                    )
                )
                return EmbeddingResponse([0.25, 0.75])

        fake_client = SimpleNamespace(models=SerializingModels())
        text = "title: Физик — Grade 10 | text: Зургийн тайлбар."
        embed_store.embed_multimodal(
            fake_client,
            self.settings,
            text,
            [(self.PNG_BYTES, "image/png")],
        )

        requests = serialized[-1]["requests"]
        self.assertEqual(len(requests), 1)
        content = requests[0]["content"]
        self.assertEqual(len(content.parts), 2)
        self.assertEqual(content.parts[0].text, text)
        self.assertEqual(content.parts[1].inline_data.data, self.PNG_BYTES)
        self.assertEqual(content.parts[1].inline_data.mime_type, "image/png")

        embed_store.embed_multimodal(
            fake_client,
            self.settings,
            "",
            [(self.JPEG_BYTES, "image/jpeg")],
        )
        requests = serialized[-1]["requests"]
        self.assertEqual(len(requests), 1)
        self.assertEqual(len(requests[0]["content"].parts), 1)
        self.assertEqual(
            requests[0]["content"].parts[0].inline_data.data,
            self.JPEG_BYTES,
        )


if __name__ == "__main__":
    unittest.main()
