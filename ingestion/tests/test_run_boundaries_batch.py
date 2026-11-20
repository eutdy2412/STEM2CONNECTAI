import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ingestion.stages import detect_boundaries
from ingestion.stages.detect_boundaries import BoundaryAPIError
from ingestion.stages import run_boundaries_batch as batch


class TestRunBoundariesBatch(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(
            dir=Path(__file__).resolve().parents[2]
        )
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.sat_root = self.root / "sat"
        self.source_root = self.root / "source"
        self.boundary_root = self.root / "boundary"
        self.summary_path = self.boundary_root / "summary.json"
        self.relative_path = Path("10rangi/Physics/page_004.json")
        self.sat_page = self.write_json(
            self.sat_root / self.relative_path,
            {
                "grade": "10",
                "subject": "Physics",
                "page_index": 4,
                "sections": [
                    {"section_id": "page_004_s001", "text": "synthetic one"},
                    {"section_id": "page_004_s002", "text": "synthetic two"},
                ],
            },
        )
        self.source_page = self.write_json(
            self.source_root / self.relative_path,
            {
                "subject": "Physics",
                "page_index": 4,
                "image_paths": ["books/10rangi/Physics/004_01.png"],
            },
        )

    @staticmethod
    def write_json(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    @staticmethod
    def valid_response():
        return {
            "boundaries": ["page_004_s001"],
            "images": [
                {
                    "image_id": "page_004_i01",
                    "section_ids": ["page_004_s001"],
                }
            ],
            "standalone_image_sections": [],
        }

    def run_batch(self, **kwargs):
        return batch.run_batch(
            sat_root=self.sat_root,
            source_root=self.source_root,
            boundary_root=self.boundary_root,
            summary_path=self.summary_path,
            progress_callable=Mock(),
            **kwargs,
        )

    def test_saves_success_and_skips_a_structurally_valid_existing_output(self):
        api = Mock(return_value=self.valid_response())
        first = self.run_batch(api_callable=api)
        self.assertEqual(first["counts"]["successful"], 1)
        self.assertEqual(first["pages"][0]["status"], "success")

        api.reset_mock()
        second = self.run_batch(api_callable=api)
        self.assertEqual(second["counts"]["skipped"], 1)
        self.assertEqual(second["pages"][0]["status"], "skipped_valid")
        api.assert_not_called()

    def test_prior_summary_fallbacks_retry_legacy_outputs_by_full_relative_path(self):
        fallback_paths = (
            Path("10rangi/Биологи/page_046.json"),
            Path("10rangi/Биологи/page_133.json"),
            Path("10rangi/Газарзүй/page_018.json"),
            Path("10rangi/Газарзүй/page_051.json"),
            Path("10rangi/Газарзүй/page_069.json"),
            Path("10rangi/Газарзүй/page_083.json"),
            Path("10rangi/Газарзүй/page_084.json"),
        )
        self.sat_page.unlink()
        self.source_page.unlink()
        for relative_path in fallback_paths:
            page_number = int(relative_path.stem[-3:])
            subject = relative_path.parent.name
            section_id = "page_{:03d}_s001".format(page_number)
            self.write_json(
                self.sat_root / relative_path,
                {
                    "grade": "10",
                    "subject": subject,
                    "page_index": page_number,
                    "sections": [{"section_id": section_id, "text": "fixture"}],
                },
            )
            self.write_json(
                self.source_root / relative_path,
                {
                    "subject": subject,
                    "page_index": page_number,
                    "image_paths": [],
                },
            )
            self.write_json(
                self.boundary_root / relative_path,
                {
                    "grade": "10",
                    "subject": subject,
                    "page_index": page_number,
                    "boundaries": [],
                    "images": [],
                    "standalone_image_sections": [],
                },
            )

        self.write_json(
            self.summary_path,
            {
                "counts": {"fallback": len(fallback_paths)},
                "pages": [
                    {"path": path.as_posix(), "status": "fallback"}
                    for path in fallback_paths
                ],
            },
        )
        api = Mock(
            return_value={
                "boundaries": [],
                "images": [],
                "standalone_image_sections": [],
            }
        )

        summary = self.run_batch(api_callable=api, sleep_callable=Mock())

        self.assertEqual(api.call_count, len(fallback_paths))
        self.assertEqual(summary["counts"]["successful"], len(fallback_paths))
        self.assertEqual(
            [page["path"] for page in summary["pages"]],
            [path.as_posix() for path in sorted(fallback_paths)],
        )
        for relative_path in fallback_paths:
            output = json.loads(
                (self.boundary_root / relative_path).read_text(encoding="utf-8")
            )
            self.assertEqual(output["processing_status"], "success")
            self.assertFalse(output["fallback_used"])

    def test_failed_legacy_fallback_retry_remains_pending_for_next_resume(self):
        output_path = self.boundary_root / self.relative_path
        self.write_json(
            output_path,
            {
                "grade": "10",
                "subject": "Physics",
                "page_index": 4,
                "boundaries": [],
                "images": [],
                "standalone_image_sections": [],
            },
        )
        self.write_json(
            self.summary_path,
            {
                "counts": {"fallback": 1},
                "pages": [
                    {"path": self.relative_path.as_posix(), "status": "fallback"}
                ],
            },
        )
        error = BoundaryAPIError(
            "http_error",
            "Gemini API returned HTTP status 400: invalid request",
            http_status=400,
            provider_message="invalid request",
        )
        failed_record = {
            "status": "failed",
            "fallback_used": False,
            "failure": error.to_record(),
        }
        with patch.object(
            detect_boundaries,
            "write_api_failure_log",
            return_value=failed_record,
        ):
            failed = self.run_batch(api_callable=Mock(side_effect=error))

        self.assertEqual(failed["pages"][0]["status"], "failed_http_400")
        self.assertTrue(failed["pages"][0]["fallback_retry_pending"])

        resumed = self.run_batch(api_callable=Mock(return_value=self.valid_response()))

        self.assertEqual(resumed["pages"][0]["status"], "success")
        output = json.loads(output_path.read_text(encoding="utf-8"))
        self.assertEqual(output["processing_status"], "success")

    def test_invalid_existing_output_is_preserved_and_recorded_as_failure(self):
        output_path = self.boundary_root / self.relative_path
        output_path.parent.mkdir(parents=True)
        output_path.write_text("{bad json", encoding="utf-8")
        api = Mock(return_value=self.valid_response())

        summary = self.run_batch(api_callable=api)

        self.assertEqual(summary["counts"]["failed"], 1)
        self.assertEqual(
            summary["pages"][0]["status"],
            "failed_invalid_existing_output",
        )
        self.assertEqual(output_path.read_text(encoding="utf-8"), "{bad json")
        api.assert_not_called()

    def test_detector_fallback_is_counted_separately(self):
        api = Mock(return_value={})

        def append_failure_log(*args, **kwargs):
            return {
                "failure": "model_output_validation_failed",
                "attempt_errors": [],
            }

        with patch.object(
            detect_boundaries,
            "write_failure_log",
            side_effect=append_failure_log,
        ):
            summary = self.run_batch(
                api_callable=api,
                sleep_callable=Mock(),
            )

        self.assertEqual(summary["counts"]["fallback"], 1)
        self.assertEqual(summary["pages"][0]["status"], "fallback")
        output = json.loads(
            (self.boundary_root / self.relative_path).read_text(encoding="utf-8")
        )
        self.assertTrue(output["fallback_used"])
        self.assertEqual(api.call_count, 3)

    def test_quota_error_stops_before_processing_later_pages(self):
        second_relative = Path("10rangi/Physics/page_005.json")
        self.write_json(
            self.sat_root / second_relative,
            {
                "grade": "10",
                "subject": "Physics",
                "page_index": 5,
                "sections": [{"section_id": "page_005_s001", "text": "fixture"}],
            },
        )
        self.write_json(
            self.source_root / second_relative,
            {"subject": "Physics", "page_index": 5, "image_paths": []},
        )
        self.write_json(
            self.boundary_root / second_relative,
            {
                "grade": "10",
                "subject": "Physics",
                "page_index": 5,
                "boundaries": [],
                "images": [],
                "standalone_image_sections": [],
            },
        )
        api = Mock(
            side_effect=BoundaryAPIError(
                "http_error",
                "Gemini API returned HTTP status 429: quota",
                http_status=429,
                provider_message="quota",
            )
        )

        failure_record = {
            "status": "fallback",
            "fallback_used": True,
            "failure": api.side_effect.to_record(),
            "fallback": {
                "boundaries": ["page_004_s001"],
                "images": [],
                "standalone_image_sections": [],
            },
        }
        with patch.object(
            detect_boundaries,
            "write_api_failure_log",
            return_value=failure_record,
        ):
            summary = self.run_batch(api_callable=api)

        self.assertEqual(api.call_count, 1)
        self.assertEqual(summary["counts"]["fallback"], 1)
        self.assertEqual(summary["counts"]["skipped"], 1)
        self.assertEqual(summary["counts"]["not_processed"], 0)
        self.assertEqual(
            [page["status"] for page in summary["pages"]],
            ["fallback", "skipped_valid"],
        )
        self.assertEqual(
            summary["pages"][0]["failure"]["http_status"],
            429,
        )
        self.assertEqual(
            summary["pages"][0]["failure"]["provider_message"],
            "quota",
        )

    def test_input_preparation_failure_is_summarized_without_api_request(self):
        source_data = json.loads(self.source_page.read_text(encoding="utf-8"))
        source_data["image_paths"] = ["books/10rangi/Physics/004_01.bmp"]
        self.source_page.write_text(json.dumps(source_data), encoding="utf-8")
        key = "synthetic-batch-key"

        def structured_failure(_contract, error, _logger_path):
            return {
                "status": "failed",
                "fallback_used": False,
                "failure": error.to_record(),
            }

        with patch(
            "ingestion.stages.gemini_secrets.get_gemini_api_key",
            return_value=key,
        ), patch(
            "ingestion.stages.detect_boundaries.urllib.request.urlopen"
        ) as urlopen, patch.object(
            detect_boundaries,
            "write_api_failure_log",
            side_effect=structured_failure,
        ):
            summary = self.run_batch(
                key_loader=Mock(return_value=key),
                sleep_callable=Mock(),
            )

        urlopen.assert_not_called()
        self.assertEqual(summary["counts"]["failed"], 1)
        page = summary["pages"][0]
        self.assertEqual(page["status"], "failed_invalid_input")
        self.assertEqual(page["failure"]["category"], "invalid_input")
        self.assertIn("Unsupported image format", page["failure"]["message"])
        self.assertNotIn(key, json.dumps(summary))

    def test_key_resolution_failure_is_summarized_without_api_request(self):
        error_message = "Gemini API key is not configured"
        with patch(
            "ingestion.stages.detect_boundaries.urllib.request.urlopen"
        ) as urlopen:
            summary = self.run_batch(
                key_loader=Mock(side_effect=RuntimeError(error_message)),
            )

        urlopen.assert_not_called()
        self.assertEqual(summary["counts"]["not_processed"], 1)
        page = summary["pages"][0]
        self.assertEqual(page["status"], "not_processed_preflight_failure")
        self.assertEqual(page["failure"]["category"], "configuration_error")
        self.assertEqual(page["failure"]["message"], error_message)

    def test_http_400_is_summarized_and_stops_later_pages(self):
        second_relative = Path("10rangi/Physics/page_005.json")
        self.write_json(
            self.sat_root / second_relative,
            {
                "grade": "10",
                "subject": "Physics",
                "page_index": 5,
                "sections": [{"section_id": "page_005_s001", "text": "fixture"}],
            },
        )
        self.write_json(
            self.source_root / second_relative,
            {"subject": "Physics", "page_index": 5, "image_paths": []},
        )
        error = BoundaryAPIError(
            "http_error",
            "Gemini API returned HTTP status 400: invalid request schema",
            http_status=400,
            provider_message="invalid request schema",
        )
        api = Mock(side_effect=error)
        failure_record = {
            "status": "failed",
            "fallback_used": False,
            "failure": error.to_record(),
        }

        with patch.object(
            detect_boundaries,
            "write_api_failure_log",
            return_value=failure_record,
        ):
            summary = self.run_batch(api_callable=api)

        self.assertEqual(api.call_count, 1)
        self.assertEqual(
            [page["status"] for page in summary["pages"]],
            ["failed_http_400", "not_processed_systemic_stop"],
        )
        self.assertEqual(summary["pages"][0]["failure"]["http_status"], 400)
        self.assertEqual(
            summary["pages"][0]["failure"]["provider_message"],
            "invalid request schema",
        )

    def test_systemic_stop_preserves_flagged_fallback_for_resume_retry(self):
        second_relative = Path("10rangi/Physics/page_005.json")
        self.write_json(
            self.sat_root / second_relative,
            {
                "grade": "10",
                "subject": "Physics",
                "page_index": 5,
                "sections": [{"section_id": "page_005_s001", "text": "fixture"}],
            },
        )
        self.write_json(
            self.source_root / second_relative,
            {"subject": "Physics", "page_index": 5, "image_paths": []},
        )
        fallback_path = self.boundary_root / second_relative
        self.write_json(
            fallback_path,
            {
                "grade": "10",
                "subject": "Physics",
                "page_index": 5,
                "processing_status": "fallback",
                "fallback_used": True,
                "fallback_reason": "model_output_validation_failed",
                "failure": {
                    "category": "model_output_validation_failed",
                    "failure": "model_output_validation_failed",
                },
                "boundaries": [],
                "images": [],
                "standalone_image_sections": [],
            },
        )
        quota_error = BoundaryAPIError(
            "http_error",
            "Gemini API returned HTTP status 429: quota",
            http_status=429,
            provider_message="quota",
        )
        first_run_api = Mock(side_effect=quota_error)

        failure_record = {
            "status": "fallback",
            "fallback_used": True,
            "failure": quota_error.to_record(),
            "fallback": {
                "boundaries": ["page_004_s001"],
                "images": [],
                "standalone_image_sections": [],
            },
        }
        with patch.object(
            detect_boundaries,
            "write_api_failure_log",
            return_value=failure_record,
        ):
            stopped = self.run_batch(api_callable=first_run_api)

        self.assertEqual(first_run_api.call_count, 1)
        self.assertEqual(
            [page["status"] for page in stopped["pages"]],
            ["fallback", "not_processed_systemic_stop"],
        )
        self.assertTrue(json.loads(fallback_path.read_text(encoding="utf-8"))["fallback_used"])

        resume_api = Mock(
            side_effect=[
                self.valid_response(),
                {
                    "boundaries": [],
                    "images": [],
                    "standalone_image_sections": [],
                },
            ]
        )
        resumed = self.run_batch(api_callable=resume_api, sleep_callable=Mock())

        self.assertEqual(resume_api.call_count, 2)
        self.assertEqual(resumed["counts"]["successful"], 2)
        self.assertEqual(resumed["counts"]["fallback"], 0)
        self.assertEqual(
            [page["status"] for page in resumed["pages"]],
            ["success", "success"],
        )
        self.assertFalse(json.loads(fallback_path.read_text(encoding="utf-8"))["fallback_used"])

    def test_requests_are_sequential_with_one_second_spacing(self):
        second_relative = Path("10rangi/Physics/page_005.json")
        self.write_json(
            self.sat_root / second_relative,
            {
                "grade": "10",
                "subject": "Physics",
                "page_index": 5,
                "sections": [{"section_id": "page_005_s001", "text": "fixture"}],
            },
        )
        self.write_json(
            self.source_root / second_relative,
            {"subject": "Physics", "page_index": 5, "image_paths": []},
        )
        api = Mock(
            side_effect=[
                self.valid_response(),
                {
                    "boundaries": [],
                    "images": [],
                    "standalone_image_sections": [],
                },
            ]
        )
        sleep = Mock()

        summary = self.run_batch(api_callable=api, sleep_callable=sleep)

        self.assertEqual(summary["counts"]["successful"], 2)
        sleep.assert_called_once_with(1.0)
        self.assertEqual(api.call_count, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
