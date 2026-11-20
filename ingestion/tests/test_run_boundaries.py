import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ingestion.stages import detect_boundaries
from ingestion.stages.detect_boundaries import BoundaryAPIError
from ingestion.stages.run_boundaries import run_boundary_page


class TestRunBoundaryPage(unittest.TestCase):
    def write_json(self, path, value):
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def test_writes_boundary_json_from_a_sat_page_and_source_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sat_path = self.write_json(
                root / "sat.json",
                {
                    "grade": "10",
                    "subject": "Physics",
                    "page_index": 4,
                    "sections": [
                        {"section_id": "page_004_s001", "text": "first"},
                        {"section_id": "page_004_s002", "text": "second"},
                    ],
                },
            )
            source_path = self.write_json(
                root / "source.json",
                {
                    "subject": "Physics",
                    "page_index": 4,
                    "image_paths": ["books/10rangi/Physics/004_01.png"],
                },
            )
            output_path = root / "output.json"
            api_callable = Mock(
                return_value={
                    "boundaries": ["page_004_s001"],
                    "images": [
                        {
                            "image_id": "page_004_i01",
                            "section_ids": ["page_004_s001"],
                        }
                    ],
                    "standalone_image_sections": [],
                }
            )

            actual_path = run_boundary_page(
                sat_path,
                source_path,
                output_path,
                api_callable=api_callable,
            )

            result = json.loads(actual_path.read_text(encoding="utf-8"))
            self.assertEqual(actual_path, output_path)
            self.assertEqual(result["page_index"], 4)
            self.assertEqual(result["processing_status"], "success")
            self.assertFalse(result["fallback_used"])
            self.assertEqual(result["boundaries"], ["page_004_s001"])
            self.assertEqual(result["images"][0]["image_id"], "page_004_i01")
            api_callable.assert_called_once()
            self.assertEqual(
                api_callable.call_args.args[1]["original_images"],
                {"page_004_i01": "books/10rangi/Physics/004_01.png"},
            )
            self.assertNotIn("original_text", result)

    def test_validation_fallback_is_marked_in_saved_page_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sat_path = self.write_json(
                root / "sat.json",
                {
                    "page_index": 4,
                    "sections": [
                        {"section_id": "page_004_s001", "text": "first"},
                        {"section_id": "page_004_s002", "text": "second"},
                    ],
                },
            )
            source_path = self.write_json(
                root / "source.json",
                {"page_index": 4, "image_paths": []},
            )
            output_path = root / "output.json"
            fallback_record = {
                "failure": "model_output_validation_failed",
                "attempt_errors": [],
            }
            with patch.object(
                detect_boundaries,
                "write_failure_log",
                return_value=fallback_record,
            ):
                run_boundary_page(
                    sat_path,
                    source_path,
                    output_path,
                    api_callable=Mock(return_value={}),
                )

            output = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(output["processing_status"], "fallback")
        self.assertTrue(output["fallback_used"])
        self.assertEqual(
            output["fallback_reason"],
            "model_output_validation_failed",
        )
        self.assertEqual(
            output["failure"]["category"],
            "model_output_validation_failed",
        )

    def test_retryable_api_error_saves_explicit_non_success_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sat_path = self.write_json(
                root / "sat.json",
                {
                    "page_index": 4,
                    "sections": [
                        {"section_id": "page_004_s001", "text": "first"},
                        {"section_id": "page_004_s002", "text": "second"},
                    ],
                },
            )
            source_path = self.write_json(
                root / "source.json",
                {"page_index": 4, "image_paths": []},
            )
            output_path = root / "output.json"
            error = BoundaryAPIError(
                "http_error",
                "Gemini API returned HTTP status 429: quota",
                http_status=429,
                provider_message="quota",
            )
            failure_record = {
                "status": "fallback",
                "fallback_used": True,
                "failure": error.to_record(),
            }
            with patch.object(
                detect_boundaries,
                "write_api_failure_log",
                return_value=failure_record,
            ):
                run_boundary_page(
                    sat_path,
                    source_path,
                    output_path,
                    api_callable=Mock(side_effect=error),
                )
            output = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(output["processing_status"], "fallback")
        self.assertTrue(output["fallback_used"])
        self.assertEqual(output["fallback_reason"], "http_error")
        self.assertEqual(output["failure"]["http_status"], 429)
        self.assertEqual(
            output["boundaries"],
            ["page_004_s001"],
        )

    def test_page_number_mismatch_does_not_call_gemini(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sat_path = self.write_json(
                root / "sat.json",
                {
                    "page_index": 4,
                    "sections": [{"section_id": "page_004_s001", "text": "x"}],
                },
            )
            source_path = self.write_json(
                root / "source.json",
                {"page_index": 5, "image_paths": []},
            )
            api_callable = Mock()

            with self.assertRaisesRegex(ValueError, "do not match"):
                run_boundary_page(
                    sat_path,
                    source_path,
                    root / "output.json",
                    api_callable=api_callable,
                )

            api_callable.assert_not_called()

    def test_subject_mismatch_does_not_call_gemini(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sat_path = self.write_json(
                root / "sat.json",
                {
                    "subject": "Physics",
                    "page_index": 4,
                    "sections": [{"section_id": "page_004_s001", "text": "x"}],
                },
            )
            source_path = self.write_json(
                root / "source.json",
                {"subject": "Chemistry", "page_index": 4, "image_paths": []},
            )
            api_callable = Mock()

            with self.assertRaisesRegex(ValueError, "subjects do not match"):
                run_boundary_page(
                    sat_path,
                    source_path,
                    root / "output.json",
                    api_callable=api_callable,
                )

            api_callable.assert_not_called()

    def test_existing_output_is_preserved_without_overwrite_flag(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sat_path = self.write_json(
                root / "sat.json",
                {
                    "page_index": 4,
                    "sections": [{"section_id": "page_004_s001", "text": "x"}],
                },
            )
            source_path = self.write_json(
                root / "source.json",
                {"page_index": 4, "image_paths": []},
            )
            output_path = root / "output.json"
            output_path.write_text("keep", encoding="utf-8")
            api_callable = Mock()

            with self.assertRaisesRegex(FileExistsError, "already exists"):
                run_boundary_page(
                    sat_path,
                    source_path,
                    output_path,
                    api_callable=api_callable,
                )

            self.assertEqual(output_path.read_text(encoding="utf-8"), "keep")
            api_callable.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
