import base64
import json
import os
import sys
import tempfile
import types
import urllib.error
import unittest
from pathlib import Path
from io import BytesIO
from unittest.mock import Mock, patch

from ingestion.stages.chunking_policy import MAX_CHUNK_CHARS
from ingestion.stages.detect_boundaries import (
    BoundaryAPIError,
    _gemini_input,
    call_gemini_api,
    chunk_assignments,
    detect_boundaries,
    deterministic_fallback,
    extract_contract,
    validate_output,
)


class TestBoundaryDetection(unittest.TestCase):
    def setUp(self):
        self.sections = [
            {"section_id": "page_023_s001", "text": "first text"},
            {"section_id": "page_023_s002", "text": "second text"},
            {"section_id": "page_023_s003", "text": "third text"},
        ]
        self.images = [
            {"image_id": "page_023_i01", "image_path": "books/023_01.png"},
            {"image_id": "page_023_i02", "image_path": "books/023_02.png"},
        ]
        self.contract = extract_contract(self.sections, 23, self.images)

    def unassigned_images(self):
        return [
            {"image_id": image["image_id"], "section_ids": []}
            for image in self.images
        ]

    def test_missing_json(self):
        with self.assertRaisesRegex(ValueError, "Missing JSON"):
            validate_output(None, self.contract)
        with self.assertRaisesRegex(ValueError, "Missing JSON"):
            validate_output("", self.contract)

    def test_empty_page_is_rejected_before_an_api_call(self):
        with self.assertRaisesRegex(ValueError, "at least one section"):
            extract_contract([], 23, self.images)

    def test_wrong_section_id(self):
        response = {
            "boundaries": ["wrong_id"],
            "images": [],
            "standalone_image_sections": [],
        }
        with self.assertRaisesRegex(ValueError, "Wrong section ID"):
            validate_output(response, self.contract)

    def test_unordered_boundaries(self):
        response = {
            "boundaries": ["page_023_s002", "page_023_s001"],
            "images": [],
            "standalone_image_sections": [],
        }
        with self.assertRaisesRegex(ValueError, "ascending"):
            validate_output(response, self.contract)

    def test_duplicated_section(self):
        response = {
            "boundaries": ["page_023_s001", "page_023_s001"],
            "images": [],
            "standalone_image_sections": [],
        }
        with self.assertRaisesRegex(ValueError, "Duplicated section"):
            validate_output(response, self.contract)

    def test_missing_section(self):
        response = {
            "boundaries": ["page_023_s001"],
            "images": self.unassigned_images(),
            "standalone_image_sections": [],
        }
        validate_output(response, self.contract)

        sections_with_missing_output = [
            {"section_id": "page_023_s001", "text": "first text"},
            {"section_id": "page_023_s002", "text": "second text"},
        ]
        contract_with_missing_output = extract_contract(
            sections_with_missing_output,
            23,
            self.images,
        )
        response_for_missing_output = {
            "boundaries": ["page_023_s001"],
            "images": self.unassigned_images(),
            "standalone_image_sections": [],
        }
        self.assertEqual(
            validate_output(response_for_missing_output, contract_with_missing_output),
            response_for_missing_output,
        )

    def test_unknown_image_id(self):
        response = {
            "boundaries": [],
            "images": [{"image_id": "unknown", "section_ids": ["page_023_s001"]}],
            "standalone_image_sections": [],
        }
        with self.assertRaisesRegex(ValueError, "Unknown image ID"):
            validate_output(response, self.contract)

    def test_shared_image_assignment(self):
        response = {
            "boundaries": ["page_023_s001"],
            "images": [
                {
                    "image_id": "page_023_i01",
                    "section_ids": ["page_023_s001", "page_023_s002"],
                },
                {"image_id": "page_023_i02", "section_ids": []},
            ],
            "standalone_image_sections": [],
        }
        self.assertEqual(validate_output(response, self.contract), response)

    def test_missing_known_image_is_rejected(self):
        response = {
            "boundaries": [],
            "images": [
                {"image_id": "page_023_i01", "section_ids": ["page_023_s001"]}
            ],
            "standalone_image_sections": [],
        }
        with self.assertRaisesRegex(ValueError, "Missing image assignment"):
            validate_output(response, self.contract)

    def test_standalone_image_section(self):
        response = {
            "boundaries": ["page_023_s001"],
            "images": self.unassigned_images(),
            "standalone_image_sections": ["page_023_s002"],
        }
        self.assertEqual(validate_output(response, self.contract), response)

    def test_deterministic_fallback_preserves_images_without_section_guesses(self):
        output = deterministic_fallback(self.contract)

        self.assertEqual(
            output["images"],
            [
                {"image_id": "page_023_i01", "section_ids": []},
                {"image_id": "page_023_i02", "section_ids": []},
            ],
        )
        self.assertEqual(output["standalone_image_sections"], [])
        self.assertEqual(validate_output(output, self.contract), output)

        no_images = extract_contract(self.sections, 23, [])
        self.assertEqual(deterministic_fallback(no_images)["images"], [])

    def test_long_chunks_get_boundaries_between_sections(self):
        long_sections = [
            {"section_id": f"page_023_s00{index}", "text": "x" * 800}
            for index in range(1, 4)
        ]
        contract = extract_contract(long_sections, 23, [])
        response = {
            "boundaries": [],
            "images": [],
            "standalone_image_sections": [],
        }

        normalized = validate_output(response, contract)

        self.assertEqual(
            normalized["boundaries"],
            ["page_023_s001", "page_023_s002"],
        )

    def test_single_oversized_section_is_kept_alone(self):
        sections = [
            {"section_id": "page_023_s001", "text": "x" * (MAX_CHUNK_CHARS + 1)},
            {"section_id": "page_023_s002", "text": "short"},
        ]
        contract = extract_contract(sections, 23, [])
        response = {
            "boundaries": [],
            "images": [],
            "standalone_image_sections": [],
        }

        normalized = validate_output(response, contract)

        self.assertEqual(normalized["boundaries"], ["page_023_s001"])

    def test_standalone_section_separates_text_chunks(self):
        sections = [
            {"section_id": "page_023_s001", "text": "first"},
            {"section_id": "page_023_s002", "text": "image only"},
            {"section_id": "page_023_s003", "text": "last"},
        ]
        contract = extract_contract(sections, 23, [])
        output = {
            "boundaries": [],
            "images": [],
            "standalone_image_sections": ["page_023_s002"],
        }

        self.assertEqual(
            chunk_assignments(contract, output),
            [["page_023_s001"], ["page_023_s003"]],
        )

    def test_api_prompt_sends_image_ids_not_local_paths(self):
        captured = {}

        def capture_api(prompt, payload):
            captured["prompt"] = prompt
            captured["payload"] = payload
            return {
                "boundaries": ["page_023_s002"],
                "images": self.unassigned_images(),
                "standalone_image_sections": [],
            }

        detect_boundaries(
            self.sections,
            23,
            self.images,
            api_callable=capture_api,
            logger_path=Path(tempfile.gettempdir()) / "unused_boundary_test.jsonl",
        )

        self.assertIn('"original_image_ids": ["page_023_i01", "page_023_i02"]', captured["prompt"])
        self.assertNotIn("books/023_01.png", captured["prompt"])
        self.assertEqual(
            captured["payload"],
            {"original_images": {
                "page_023_i01": "books/023_01.png",
                "page_023_i02": "books/023_02.png",
            }},
        )

    def test_invalid_json(self):
        with self.assertRaisesRegex(ValueError, "Invalid JSON"):
            validate_output("{bad", self.contract)

    def test_valid_response(self):
        response = {
            "boundaries": ["page_023_s002"],
            "images": [
                {
                    "image_id": "page_023_i01",
                    "section_ids": ["page_023_s001", "page_023_s002"],
                },
                {"image_id": "page_023_i02", "section_ids": []},
            ],
            "standalone_image_sections": [],
        }
        self.assertEqual(validate_output(response, self.contract), response)

    def test_retry_twice_then_fallback(self):
        calls = []

        def invalid_api(prompt, payload):
            calls.append(prompt)
            return "{not json"

        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "boundary_failures.jsonl"
            output = detect_boundaries(
                self.sections,
                23,
                self.images,
                api_callable=invalid_api,
                logger_path=log_path,
            )
            self.assertEqual(len(calls), 3)
            self.assertEqual(output["boundaries"], ["page_023_s001", "page_023_s002"])
            self.assertEqual(
                output["images"],
                [
                    {"image_id": "page_023_i01", "section_ids": []},
                    {"image_id": "page_023_i02", "section_ids": []},
                ],
            )
            self.assertEqual(output["standalone_image_sections"], [])
            records = [
                json.loads(line)
                for line in log_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["page_number"], 23)
            self.assertEqual(records[0]["failure"], "model_output_validation_failed")

    def test_correction_prompt_is_used_after_invalid_output(self):
        calls = []

        def recovering_api(prompt, payload):
            calls.append(prompt)
            if len(calls) == 1:
                return "{not json"
            if len(calls) == 2:
                return {
                    "boundaries": ["page_023_s002"],
                    "images": self.unassigned_images(),
                    "standalone_image_sections": [],
                }
            return "{}"

        output = detect_boundaries(
            self.sections,
            23,
            self.images,
            api_callable=recovering_api,
            logger_path=Path(tempfile.gettempdir()) / "unused_boundary_test.jsonl",
        )
        self.assertEqual(output["boundaries"], ["page_023_s002"])
        self.assertEqual(len(calls), 2)
        self.assertIn("CORRECTION ATTEMPT", calls[1])

    def test_synthetic_detection_does_not_require_a_key(self):
        def synthetic_api(prompt, payload):
            return {
                "boundaries": ["page_023_s002"],
                "images": self.unassigned_images(),
                "standalone_image_sections": [],
            }

        with patch.dict(os.environ, {}, clear=True):
            output = detect_boundaries(
                self.sections,
                23,
                self.images,
                api_callable=synthetic_api,
            )
        self.assertEqual(output["boundaries"], ["page_023_s002"])

    def test_default_api_raises_configured_missing_key_error(self):
        secrets_module = types.ModuleType("ingestion.stages.gemini_secrets")
        secrets_module.get_gemini_api_key = Mock(
            side_effect=RuntimeError("GEMINI_API_KEY is not configured")
        )
        with patch.dict(sys.modules, {"ingestion.stages.gemini_secrets": secrets_module}):
            with self.assertRaisesRegex(RuntimeError, "GEMINI_API_KEY is not configured"):
                detect_boundaries(self.sections, 23, self.images)
        secrets_module.get_gemini_api_key.assert_called_once_with()

    def test_gemini_request_includes_image_bytes_and_configured_model(self):
        with tempfile.TemporaryDirectory() as directory:
            image_path = Path(directory) / "diagram.png"
            image_bytes = b"synthetic-image-bytes"
            image_path.write_bytes(image_bytes)
            secrets_module = types.ModuleType("ingestion.stages.gemini_secrets")
            secrets_module.get_gemini_api_key = Mock(
                return_value="synthetic-key"
            )

            request = {}

            class FakeResponse:
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def read(self):
                    return json.dumps(
                        {
                            "steps": [
                                {
                                    "type": "model_output",
                                    "content": [
                                        {"type": "text", "text": '{"result": "ok"}'}
                                    ],
                                }
                            ]
                        }
                    ).encode("utf-8")

            def fake_urlopen(api_request, timeout):
                request["request"] = api_request
                request["timeout"] = timeout
                return FakeResponse()

            payload = {
                "section_text": {"section_1": "synthetic page text"},
                "original_images": {"image_1": str(image_path)},
            }
            with patch.dict(
                sys.modules,
                {"ingestion.stages.gemini_secrets": secrets_module},
            ), patch.dict(
                os.environ, {"GEMINI_MODEL": "gemini-test-model"}
            ), patch(
                "ingestion.stages.detect_boundaries.urllib.request.urlopen",
                side_effect=fake_urlopen,
            ):
                result = call_gemini_api("synthetic prompt", payload)

            self.assertEqual(result, '{"result": "ok"}')
            self.assertEqual(request["timeout"], 60)
            self.assertEqual(
                request["request"].full_url,
                "https://generativelanguage.googleapis.com/v1beta/interactions",
            )
            self.assertEqual(
                request["request"].get_header("X-goog-api-key"),
                "synthetic-key",
            )
            request_body = json.loads(request["request"].data.decode("utf-8"))
            self.assertEqual(request_body["model"], "gemini-test-model")
            self.assertEqual(
                request_body["generation_config"],
                {"temperature": 0},
            )
            self.assertFalse(request_body["store"])
            self.assertEqual(
                request_body["response_format"]["mime_type"],
                "application/json",
            )
            self.assertEqual(request_body["input"][0]["type"], "text")
            self.assertIn("synthetic page text", request_body["input"][0]["text"])
            self.assertNotIn(str(image_path), request_body["input"][0]["text"])
            self.assertIn("original_image_ids", request_body["input"][0]["text"])
            self.assertEqual(
                request_body["input"][1],
                {
                    "type": "image",
                    "data": base64.b64encode(image_bytes).decode("utf-8"),
                    "mime_type": "image/png",
                },
            )
            secrets_module.get_gemini_api_key.assert_called_once_with()

    def test_api_error_detail_is_shown_without_exposing_the_key(self):
        secrets_module = types.ModuleType("ingestion.stages.gemini_secrets")
        secrets_module.get_gemini_api_key = Mock(return_value="synthetic-key")
        error_body = json.dumps(
            {
                "error": {
                    "message": "Invalid request schema; key was synthetic-key"
                }
            }
        ).encode("utf-8")
        api_error = urllib.error.HTTPError(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            400,
            "Bad Request",
            hdrs=None,
            fp=BytesIO(error_body),
        )

        with patch.dict(
            sys.modules,
            {"ingestion.stages.gemini_secrets": secrets_module},
        ), patch(
            "ingestion.stages.detect_boundaries.urllib.request.urlopen",
            side_effect=api_error,
        ):
            with self.assertRaisesRegex(
                BoundaryAPIError,
                "HTTP status 400: Invalid request schema; key was \\[redacted\\]",
            ) as error:
                call_gemini_api("synthetic prompt")

        self.assertNotIn("synthetic-key", str(error.exception))
        self.assertEqual(error.exception.category, "http_error")
        self.assertEqual(error.exception.http_status, 400)
        self.assertEqual(
            error.exception.to_record(),
            {
                "category": "http_error",
                "message": "Gemini API returned HTTP status 400: Invalid request schema; key was [redacted]",
                "http_status": 400,
                "provider_message": "Invalid request schema; key was [redacted]",
            },
        )

    def test_api_failure_is_persisted_as_a_structured_safe_record(self):
        api_key = "synthetic-key"
        secrets_module = types.ModuleType("ingestion.stages.gemini_secrets")
        secrets_module.get_gemini_api_key = Mock(return_value=api_key)
        body = json.dumps(
            {"error": {"message": "provider echoed " + api_key}}
        ).encode("utf-8")
        api_error = urllib.error.HTTPError(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            429,
            "Too Many Requests",
            hdrs=None,
            fp=BytesIO(body),
        )
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "boundary_failures.jsonl"
            with patch.dict(
                sys.modules,
                {"ingestion.stages.gemini_secrets": secrets_module},
            ), patch(
                "ingestion.stages.detect_boundaries.urllib.request.urlopen",
                side_effect=api_error,
            ):
                result = detect_boundaries(
                    self.sections,
                    23,
                    [],
                    logger_path=log_path,
                )
            record = json.loads(log_path.read_text(encoding="utf-8").splitlines()[0])

        self.assertEqual(result["boundaries"], ["page_023_s001", "page_023_s002"])
        self.assertEqual(record["status"], "fallback")
        self.assertTrue(record["fallback_used"])
        self.assertEqual(record["failure"]["category"], "http_error")
        self.assertEqual(record["failure"]["http_status"], 429)
        self.assertEqual(
            record["failure"]["provider_message"],
            "provider echoed [redacted]",
        )
        self.assertEqual(record["fallback"]["boundaries"], [
            "page_023_s001",
            "page_023_s002",
        ])
        self.assertNotIn(api_key, json.dumps(record))

    def test_non_retryable_http_error_is_recorded_without_fallback(self):
        error = BoundaryAPIError(
            "http_error",
            "Gemini API returned HTTP status 400: invalid request",
            http_status=400,
            provider_message="invalid request",
        )
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "boundary_failures.jsonl"
            with self.assertRaises(BoundaryAPIError):
                detect_boundaries(
                    self.sections,
                    23,
                    [],
                    api_callable=Mock(side_effect=error),
                    logger_path=log_path,
                )
            record = json.loads(log_path.read_text(encoding="utf-8").splitlines()[0])

        self.assertEqual(record["status"], "failed")
        self.assertFalse(record["fallback_used"])
        self.assertNotIn("fallback", record)

    def test_timeout_transport_invalid_response_and_input_are_classified(self):
        cases = (
            (urllib.error.URLError(TimeoutError("timed out")), "timeout"),
            (urllib.error.URLError("connection reset"), "transport_error"),
            (UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid"), "invalid_response"),
        )
        for error, category in cases:
            with self.subTest(category=category):
                secrets_module = types.ModuleType("ingestion.stages.gemini_secrets")
                secrets_module.get_gemini_api_key = Mock(return_value="synthetic-key")
                with patch.dict(
                    sys.modules,
                    {"ingestion.stages.gemini_secrets": secrets_module},
                ), patch(
                    "ingestion.stages.detect_boundaries.urllib.request.urlopen",
                    side_effect=error,
                ):
                    with self.assertRaises(BoundaryAPIError) as raised:
                        call_gemini_api("synthetic prompt")
                self.assertEqual(raised.exception.category, category)

        secrets_module = types.ModuleType("ingestion.stages.gemini_secrets")
        secrets_module.get_gemini_api_key = Mock(return_value="synthetic-key")
        with patch.dict(
            sys.modules,
            {"ingestion.stages.gemini_secrets": secrets_module},
        ):
            with self.assertRaises(BoundaryAPIError) as raised:
                call_gemini_api(
                    "synthetic prompt",
                    {"original_images": {"image_1": "/missing/image.bmp"}},
                )
        self.assertEqual(raised.exception.category, "invalid_input")

    def test_missing_image_file_has_useful_error(self):
        payload = {
            "original_images": {"image_1": "/missing/boundary-image.png"},
        }
        secrets_module = types.ModuleType("ingestion.stages.gemini_secrets")
        secrets_module.get_gemini_api_key = Mock(return_value="synthetic-key")
        with patch.dict(sys.modules, {"ingestion.stages.gemini_secrets": secrets_module}):
            with self.assertRaisesRegex(
                RuntimeError,
                "Image image_1 file does not exist",
            ):
                call_gemini_api("synthetic prompt", payload)

    def test_unreadable_image_file_has_useful_error(self):
        with tempfile.TemporaryDirectory() as directory:
            image_path = Path(directory) / "diagram.png"
            image_path.write_bytes(b"synthetic-image-bytes")
            secrets_module = types.ModuleType("ingestion.stages.gemini_secrets")
            secrets_module.get_gemini_api_key = Mock(return_value="synthetic-key")
            payload = {"original_images": {"image_1": str(image_path)}}

            with patch.dict(
                sys.modules,
                {"ingestion.stages.gemini_secrets": secrets_module},
            ), patch.object(Path, "read_bytes", side_effect=PermissionError):
                with self.assertRaisesRegex(
                    RuntimeError,
                    "Image image_1 file could not be read",
                ):
                    call_gemini_api("synthetic prompt", payload)

    def test_books_manifest_path_resolves_to_private_raw_files(self):
        with tempfile.TemporaryDirectory() as directory:
            project_root = Path(directory)
            image_path = (
                project_root
                / "books timeline"
                / "Extracted raw files"
                / "10rangi"
                / "Физик"
                / "004_01.png"
            )
            image_path.parent.mkdir(parents=True)
            image_bytes = b"synthetic-image-bytes"
            image_path.write_bytes(image_bytes)

            payload = {
                "original_images": {
                    "page_004_i01": "books/10rangi/Физик/004_01.png"
                }
            }
            with patch(
                "ingestion.stages.detect_boundaries.PROJECT_FOLDER",
                project_root,
            ):
                contents = _gemini_input("synthetic prompt", payload)

        self.assertEqual(
            contents[1]["data"],
            base64.b64encode(image_bytes).decode("utf-8"),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
