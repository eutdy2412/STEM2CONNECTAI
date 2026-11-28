"""Offline tests and an opt-in, one-request diagnostic for the stopped page."""

import json
import os
import re
import sys
import unittest
import urllib.error
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

from ingestion.stages import gemini_secrets
from ingestion.stages.detect_boundaries import (
    DEFAULT_GEMINI_MODEL,
    PROMPT_PATH,
    SUPPORTED_IMAGE_MIME_TYPES,
    PROJECT_FOLDER,
    call_gemini_api,
    deterministic_fallback,
    extract_contract,
    validate_output,
)


PAGE_NUMBER = 86
EXPECTED_SECTION_IDS = tuple(
    "page_086_s{:03d}".format(index) for index in range(1, 21)
)
SAT_PAGE_PATH = (
    PROJECT_FOLDER
    / "books timeline"
    / "SaT filtered files"
    / "10rangi"
    / "Газарзүй"
    / "page_086.json"
)
SOURCE_PAGE_PATH = (
    PROJECT_FOLDER
    / "books timeline"
    / "Extracted raw files"
    / "10rangi"
    / "Газарзүй"
    / "page_086.json"
)
LIVE_GATE = "RUN_PAGE_086_LIVE_DIAGNOSTIC"
HTTP_ERROR_PATTERN = re.compile(
    r"^Gemini API returned HTTP status (\d+)(?:: (.*))?$"
)
PRODUCTION_FALLBACK_GAP = (
    "gap: production propagates API/transport errors; this diagnostic alone "
    "uses an in-memory deterministic fallback"
)


def _read_page(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        page = json.load(handle)
    if not isinstance(page, dict):
        raise ValueError("Expected a JSON object")
    return page


def _resolve_image_path(image_path):
    path = Path(image_path).expanduser()
    if path.is_absolute():
        return path

    project_path = PROJECT_FOLDER / path
    if project_path.is_file():
        return project_path

    raw_root = PROJECT_FOLDER / "books timeline" / "Extracted raw files"
    relative_path = (
        Path(*path.parts[1:])
        if path.parts and path.parts[0] == "books"
        else path
    )
    return raw_root / relative_path


def _prepare_request(sat_page_path=None, source_page_path=None):
    sat_page_path = SAT_PAGE_PATH if sat_page_path is None else Path(sat_page_path)
    source_page_path = (
        SOURCE_PAGE_PATH
        if source_page_path is None
        else Path(source_page_path)
    )
    sat_page = _read_page(sat_page_path)
    source_page = _read_page(source_page_path)
    if sat_page.get("page_index") != PAGE_NUMBER:
        raise ValueError("The SaT input is not page 086")
    if source_page.get("page_index") != PAGE_NUMBER:
        raise ValueError("The source input is not page 086")
    if sat_page.get("page_index") != source_page.get("page_index"):
        raise ValueError("Page numbers do not match")
    if sat_page.get("subject") != source_page.get("subject"):
        raise ValueError("Subjects do not match")

    sections = sat_page.get("sections")
    if not isinstance(sections, list):
        raise ValueError("The SaT input has no section list")
    section_ids = tuple(
        item.get("section_id") if isinstance(item, dict) else None
        for item in sections
    )
    if section_ids != EXPECTED_SECTION_IDS:
        raise ValueError("The SaT section IDs do not match page 086")

    image_paths = source_page.get("image_paths")
    if not isinstance(image_paths, list):
        raise ValueError("The source input has no image list")
    image_items = [
        {
            "image_id": "page_{:03d}_i{:02d}".format(PAGE_NUMBER, index),
            "image_path": image_path,
        }
        for index, image_path in enumerate(image_paths, start=1)
        if isinstance(image_path, str) and image_path.strip()
    ]
    if len(image_items) != len(image_paths):
        raise ValueError("The source input contains an invalid image path")

    for image in image_items:
        path = _resolve_image_path(image["image_path"])
        if path.suffix.lower() not in SUPPORTED_IMAGE_MIME_TYPES:
            raise ValueError("An image input has an unsupported format")
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError("A page 086 image input is unavailable")
        try:
            with path.open("rb") as handle:
                if not handle.read(1):
                    raise FileNotFoundError("A page 086 image input is empty")
        except OSError as error:
            raise FileNotFoundError(
                "A page 086 image input is unavailable"
            ) from error

    if not PROMPT_PATH.is_file():
        raise FileNotFoundError("The boundary prompt is unavailable")

    contract = extract_contract(sections, PAGE_NUMBER, image_items)
    prompt_payload = {
        "ordered_section_ids": contract["ordered_section_ids"],
        "section_text": contract["section_text"],
        "page_number": contract["page_number"],
        "original_image_ids": list(contract["original_images"]),
    }
    prompt = (
        PROMPT_PATH.read_text(encoding="utf-8")
        + "\n\nINPUT:\n"
        + json.dumps(prompt_payload, ensure_ascii=False)
    )
    image_payload = {"original_images": contract["original_images"]}
    return contract, prompt, image_payload, len(image_items)


def _classify_error(error, api_key):
    message = str(error)
    http_match = HTTP_ERROR_PATTERN.match(message)
    if http_match:
        detail = http_match.group(2) or ""
        if api_key:
            detail = detail.replace(api_key, "[redacted]")
        return {
            "error_category": "http_error",
            "http_status": int(http_match.group(1)),
            "provider_detail": " ".join(detail.split())[:500],
        }

    prefix = "Gemini API request failed:"
    if message.startswith(prefix):
        reason = message[len(prefix):].strip().lower()
        category = (
            "timeout"
            if "timeout" in reason or "timed out" in reason
            else "transport_error"
        )
        return {"error_category": category}

    if message.startswith("Gemini API returned an invalid response"):
        return {"error_category": "invalid_response"}
    return {"error_category": "api_error"}


def diagnose_page_086(
    api_callable=None,
    sat_page_path=None,
    source_page_path=None,
):
    """Make at most one API call; never writes page output or failure logs."""
    try:
        contract, prompt, image_payload, image_count = _prepare_request(
            sat_page_path=sat_page_path,
            source_page_path=source_page_path,
        )
    except (OSError, ValueError, TypeError):
        return {
            "page_index": PAGE_NUMBER,
            "status": "skipped",
            "reason": "Required page input is unavailable or invalid",
            "production_fallback_contract": PRODUCTION_FALLBACK_GAP,
        }

    try:
        api_key = gemini_secrets.get_gemini_api_key()
    except RuntimeError:
        return {
            "page_index": PAGE_NUMBER,
            "status": "skipped",
            "reason": "Gemini API key is not configured",
            "production_fallback_contract": PRODUCTION_FALLBACK_GAP,
        }

    if not api_key:
        return {
            "page_index": PAGE_NUMBER,
            "status": "skipped",
            "reason": "Gemini API key is not configured",
            "production_fallback_contract": PRODUCTION_FALLBACK_GAP,
        }

    model = os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    if api_callable is None:
        api_callable = call_gemini_api

    try:
        response = api_callable(prompt, image_payload)
        output = validate_output(response, contract)
        return {
            "page_index": PAGE_NUMBER,
            "status": "success",
            "fallback_used": False,
            "section_count": len(contract["ordered_section_ids"]),
            "image_count": image_count,
            "model": model,
            "output": output,
            "production_fallback_contract": PRODUCTION_FALLBACK_GAP,
        }
    except Exception as error:
        error_info = _classify_error(error, api_key)
        fallback = deterministic_fallback(contract)
        result = {
            "page_index": PAGE_NUMBER,
            "status": "fallback",
            "fallback_used": True,
            "fallback_scope": "in_memory_only",
            "section_count": len(contract["ordered_section_ids"]),
            "image_count": image_count,
            "model": model,
            "output": fallback,
            "production_fallback_contract": PRODUCTION_FALLBACK_GAP,
        }
        result.update(error_info)
        return result
    finally:
        del api_key


def safe_report(result):
    """Return only safe status metadata, never page content, image bytes, or keys."""
    allowed_fields = (
        "page_index",
        "status",
        "reason",
        "fallback_used",
        "fallback_scope",
        "error_category",
        "http_status",
        "provider_detail",
        "section_count",
        "image_count",
        "model",
        "production_fallback_contract",
    )
    return {
        field: result[field]
        for field in allowed_fields
        if field in result
    }


def _run_live():
    if os.environ.get(LIVE_GATE) != "1":
        return {
            "page_index": PAGE_NUMBER,
            "status": "skipped",
            "reason": "Set {}=1 to enable the one-page live diagnostic".format(
                LIVE_GATE
            ),
        }
    return diagnose_page_086()


class TestPage086Diagnostic(unittest.TestCase):
    def setUp(self):
        self.api_key = "diagnostic-test-key-never-print"

    def _api_key_patch(self):
        return patch.object(
            gemini_secrets,
            "get_gemini_api_key",
            return_value=self.api_key,
        )

    @staticmethod
    def _http_error(status, provider_message):
        body = json.dumps(
            {"error": {"message": provider_message}}
        ).encode("utf-8")
        return urllib.error.HTTPError(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            status,
            "Provider error",
            hdrs=None,
            fp=BytesIO(body),
        )

    @staticmethod
    def _fake_success_response(boundaries, image_ids):
        output_text = json.dumps(
            {
                "boundaries": boundaries,
                "images": [
                    {"image_id": image_id, "section_ids": []}
                    for image_id in image_ids
                ],
                "standalone_image_sections": [],
            }
        )
        return BytesIO(
            json.dumps({"output_text": output_text}).encode("utf-8")
        )

    def test_exact_input_pair_and_deterministic_fallback_ids(self):
        contract, _, _, image_count = _prepare_request()
        self.assertEqual(contract["ordered_section_ids"], list(EXPECTED_SECTION_IDS))
        self.assertEqual(image_count, 1)

        first = deterministic_fallback(contract)
        second = deterministic_fallback(contract)
        expected = {
            "boundaries": list(EXPECTED_SECTION_IDS[:-1]),
            "images": [
                {
                    "image_id": next(iter(contract["original_images"])),
                    "section_ids": [],
                }
            ],
            "standalone_image_sections": [],
        }
        self.assertEqual(first, expected)
        self.assertEqual(second, expected)
        self.assertIn("gap:", PRODUCTION_FALLBACK_GAP)

    def test_http_status_and_sanitized_provider_detail_use_fallback_once(self):
        provider_message = (
            "Rate limit reached; echoed key: " + self.api_key
        )
        with self._api_key_patch(), patch(
            "ingestion.stages.detect_boundaries.urllib.request.urlopen",
            side_effect=self._http_error(429, provider_message),
        ) as urlopen:
            result = diagnose_page_086()

        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(result["status"], "fallback")
        self.assertEqual(result["error_category"], "http_error")
        self.assertEqual(result["http_status"], 429)
        self.assertEqual(
            result["provider_detail"],
            "Rate limit reached; echoed key: [redacted]",
        )
        self.assertTrue(result["fallback_used"])
        self.assertEqual(result["fallback_scope"], "in_memory_only")
        self.assertEqual(
            result["production_fallback_contract"],
            PRODUCTION_FALLBACK_GAP,
        )
        self.assertEqual(result["output"]["boundaries"], list(EXPECTED_SECTION_IDS[:-1]))
        rendered = json.dumps(safe_report(result), ensure_ascii=False)
        self.assertNotIn(self.api_key, rendered)
        self.assertIn("429", rendered)
        self.assertIn("Rate limit reached", rendered)

    def test_timeout_and_transport_errors_have_distinct_categories(self):
        cases = (
            (urllib.error.URLError(TimeoutError("timed out")), "timeout"),
            (urllib.error.URLError("connection reset"), "transport_error"),
        )
        for api_error, expected_category in cases:
            with self.subTest(category=expected_category):
                with self._api_key_patch(), patch(
                    "ingestion.stages.detect_boundaries.urllib.request.urlopen",
                    side_effect=api_error,
                ) as urlopen:
                    result = diagnose_page_086()
                self.assertEqual(urlopen.call_count, 1)
                self.assertEqual(result["error_category"], expected_category)
                self.assertEqual(result["status"], "fallback")
                self.assertNotIn("provider_detail", safe_report(result))

    def test_success_uses_one_request_for_only_the_configured_page_inputs(self):
        contract, _, _, _ = _prepare_request()
        response = self._fake_success_response(
            list(EXPECTED_SECTION_IDS[:-1]),
            list(contract["original_images"]),
        )
        with self._api_key_patch(), patch.dict(
            os.environ,
            {"GEMINI_MODEL": "configured-diagnostic-model"},
        ), patch(
            "ingestion.stages.detect_boundaries.urllib.request.urlopen",
            return_value=response,
        ) as urlopen:
            result = diagnose_page_086()

        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(result["status"], "success")
        self.assertFalse(result["fallback_used"])
        self.assertEqual(result["model"], "configured-diagnostic-model")
        request = urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "https://generativelanguage.googleapis.com/v1beta/interactions",
        )
        request_body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(request_body["model"], "configured-diagnostic-model")
        self.assertFalse(request_body["store"])
        self.assertEqual(len(request_body["input"]), 2)
        self.assertEqual(request_body["input"][1]["type"], "image")
        text_input = request_body["input"][0]["text"]
        for section_id in EXPECTED_SECTION_IDS:
            self.assertIn(section_id, text_input)
        self.assertNotIn("page_085_", text_input)
        self.assertNotIn("page_087_", text_input)
        self.assertNotIn(self.api_key, json.dumps(safe_report(result)))

    def test_missing_key_skips_without_request(self):
        with patch.object(
            gemini_secrets,
            "get_gemini_api_key",
            side_effect=RuntimeError("not configured"),
        ), patch(
            "ingestion.stages.detect_boundaries.urllib.request.urlopen"
        ) as urlopen:
            result = diagnose_page_086()

        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["reason"], "Gemini API key is not configured")
        urlopen.assert_not_called()

    def test_missing_page_file_skips_without_key_lookup_or_request(self):
        missing_path = SAT_PAGE_PATH.parent / "missing_page_086_diagnostic.json"
        api_callable = Mock(
            side_effect=AssertionError("Network/API callable must not be reached")
        )

        with ExitStack() as stack:
            key_lookup = stack.enter_context(
                patch.object(gemini_secrets, "get_gemini_api_key")
            )
            urlopen = stack.enter_context(
                patch(
                    "ingestion.stages.detect_boundaries."
                    "urllib.request.urlopen"
                )
            )
            for module_name in (
                "ingestion.tests.test_page_086_diagnostic",
                "test_page_086_diagnostic",
            ):
                module = sys.modules.get(module_name)
                if module is not None:
                    stack.enter_context(
                        patch.object(
                            module,
                            "SAT_PAGE_PATH",
                            missing_path,
                        )
                    )
            result = diagnose_page_086(
                api_callable=api_callable,
                sat_page_path=missing_path,
                source_page_path=SOURCE_PAGE_PATH,
            )

        self.assertEqual(result["status"], "skipped")
        self.assertEqual(
            result["reason"],
            "Required page input is unavailable or invalid",
        )
        key_lookup.assert_not_called()
        urlopen.assert_not_called()
        api_callable.assert_not_called()


if __name__ == "__main__":
    if sys.argv[1:] == ["--live"]:
        print(json.dumps(safe_report(_run_live()), ensure_ascii=False, indent=2))
    else:
        unittest.main(verbosity=2)
