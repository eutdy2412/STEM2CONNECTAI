import base64
import json
import os
import socket
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from .chunking_policy import add_char_limit_boundaries
else:
    from chunking_policy import add_char_limit_boundaries


PROJECT_FOLDER = Path(__file__).resolve().parents[2]
PROMPT_PATH = PROJECT_FOLDER / "ingestion" / "prompts" / "boundary_detection.txt"
DEFAULT_LOG_PATH = PROJECT_FOLDER / "ingestion" / "logs" / "boundary_failures.jsonl"


DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
MAX_INLINE_REQUEST_BYTES = 20_000_000
API_TIMEOUT_SECONDS = 60
SUPPORTED_IMAGE_MIME_TYPES = {
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
BOUNDARY_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "boundaries": {"type": "array", "items": {"type": "string"}},
        "images": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "image_id": {"type": "string"},
                    "section_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["image_id", "section_ids"],
            },
        },
        "standalone_image_sections": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["boundaries", "images", "standalone_image_sections"],
}


class BoundaryAPIError(RuntimeError):
    """A safe, structured error raised at the Gemini request boundary."""

    def __init__(
        self,
        category,
        message,
        http_status=None,
        provider_message=None,
    ):
        super().__init__(message)
        self.category = category
        self.http_status = http_status
        self.provider_message = provider_message

    def to_record(self):
        record = {"category": self.category, "message": str(self)}
        if self.http_status is not None:
            record["http_status"] = self.http_status
        if self.provider_message:
            record["provider_message"] = self.provider_message
        return record


def _safe_message(message, api_key):
    return " ".join(str(message).split()).replace(api_key, "[redacted]")[:500]


def _gemini_input(prompt, input_payload):
    message = prompt
    if input_payload is not None and "\n\nINPUT:\n" not in prompt:
        prompt_payload = {
            key: value
            for key, value in input_payload.items()
            if key != "original_images"
        }
        original_images = input_payload.get("original_images", {})
        if isinstance(original_images, dict):
            prompt_payload.setdefault("original_image_ids", list(original_images))
        message += "\n\nINPUT:\n" + json.dumps(prompt_payload, ensure_ascii=False)
    contents = [{"type": "text", "text": message}]

    if input_payload is None:
        return contents

    for image_id, image_path in input_payload.get("original_images", {}).items():
        if not image_path:
            raise RuntimeError("Image path is missing for image " + image_id)

        path = Path(image_path).expanduser()
        if not path.is_absolute():
            project_path = PROJECT_FOLDER / path
            if project_path.is_file():
                path = project_path
            else:
                raw_root = PROJECT_FOLDER / "books timeline" / "Extracted raw files"
                raw_relative_path = (
                    Path(*path.parts[1:])
                    if path.parts and path.parts[0] == "books"
                    else path
                )
                raw_path = raw_root / raw_relative_path
                if raw_path.is_file():
                    path = raw_path

        mime_type = SUPPORTED_IMAGE_MIME_TYPES.get(path.suffix.lower())
        if mime_type is None:
            raise RuntimeError(
                "Unsupported image format for image "
                + image_id
                + "; supported formats are HEIC, HEIF, JPEG, PNG, and WebP"
            )

        try:
            image_bytes = path.read_bytes()
        except OSError as error:
            if not path.exists():
                detail = "file does not exist"
            else:
                detail = "file could not be read"
            raise RuntimeError("Image " + image_id + " " + detail) from error
        if not image_bytes:
            raise RuntimeError("Image file is empty for image " + image_id)

        contents.append(
            {
                "type": "image",
                "data": base64.b64encode(image_bytes).decode("utf-8"),
                "mime_type": mime_type,
            }
        )

    if len(json.dumps(contents, ensure_ascii=False).encode("utf-8")) > MAX_INLINE_REQUEST_BYTES:
        raise RuntimeError(
            "Gemini inline image request exceeds the 20 MB request limit"
        )

    return contents


def _http_error_detail(error, api_key):
    try:
        body = error.read()
        error_data = json.loads(body.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return ""

    api_error = error_data.get("error") if isinstance(error_data, dict) else None
    message = api_error.get("message") if isinstance(api_error, dict) else None
    if not isinstance(message, str):
        return ""
    return _safe_message(message, api_key)


def call_gemini_api(prompt, input_payload=None, model=None):
    from ingestion.stages.gemini_secrets import get_gemini_api_key

    try:
        api_key = get_gemini_api_key()
    except RuntimeError as error:
        raise BoundaryAPIError(
            "configuration_error",
            str(error),
        ) from error
    request_model = model or os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    try:
        contents = _gemini_input(prompt, input_payload)
    except (OSError, RuntimeError, TypeError, ValueError) as error:
        raise BoundaryAPIError(
            "invalid_input",
            _safe_message(error, api_key),
        ) from error
    request_body = {
        "model": request_model,
        "input": contents,
        "generation_config": {"temperature": 0},
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": BOUNDARY_RESPONSE_SCHEMA,
        },
        "store": False,
    }
    request = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        data=json.dumps(request_body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=API_TIMEOUT_SECONDS) as response:
            response_data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = _http_error_detail(error, api_key)
        suffix = ": " + detail if detail else ""
        raise BoundaryAPIError(
            "http_error",
            "Gemini API returned HTTP status {}{}".format(error.code, suffix),
            http_status=error.code,
            provider_message=detail or None,
        ) from error
    except urllib.error.URLError as error:
        reason = error.reason
        if isinstance(reason, (TimeoutError, socket.timeout)):
            category = "timeout"
            message = "Gemini API request failed: timed out"
        else:
            category = "transport_error"
            message = "Gemini API request failed: " + _safe_message(reason, api_key)
        raise BoundaryAPIError(category, message) from error
    except (TimeoutError, socket.timeout) as error:
        raise BoundaryAPIError(
            "timeout",
            "Gemini API request timed out",
        ) from error
    except OSError as error:
        raise BoundaryAPIError(
            "transport_error",
            "Gemini API request failed: " + _safe_message(error, api_key),
        ) from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BoundaryAPIError(
            "invalid_response",
            "Gemini API returned an invalid response",
        ) from error
    finally:
        del api_key

    if not isinstance(response_data, dict):
        raise BoundaryAPIError(
            "invalid_response",
            "Gemini API response was not a JSON object",
        )

    output_text = response_data.get("output_text")
    if isinstance(output_text, str) and output_text:
        return output_text

    output_parts = []
    steps = response_data.get("steps")
    if isinstance(steps, list):
        for step in steps:
            if not isinstance(step, dict) or step.get("type") != "model_output":
                continue
            content = step.get("content")
            if not isinstance(content, list):
                continue
            output_parts.extend(
                part["text"]
                for part in content
                if isinstance(part, dict)
                and part.get("type") == "text"
                and isinstance(part.get("text"), str)
            )

    response_text = "".join(output_parts)
    if not response_text:
        raise BoundaryAPIError(
            "invalid_response",
            "Gemini API response did not contain model text",
        )
    return response_text


def extract_contract(section_items, page_number, image_items):
    ordered_section_ids = []
    section_text = {}

    for item in section_items:
        if isinstance(item, str):
            section_id = item
            text = ""
        elif isinstance(item, dict):
            section_id = item.get("section_id")
            text = item.get("text", "")
        else:
            raise ValueError("Section items must be strings or objects")

        if not isinstance(section_id, str):
            raise ValueError("Every section must have a string section_id")
        if section_id in section_text:
            raise ValueError("Duplicate section ID in input: " + section_id)
        ordered_section_ids.append(section_id)
        section_text[section_id] = text if isinstance(text, str) else ""

    original_images = {}
    for item in image_items:
        if isinstance(item, str):
            image_id = item
            image_path = ""
        elif isinstance(item, dict):
            image_id = item.get("image_id")
            image_path = item.get("image_path", item.get("path", ""))
        else:
            raise ValueError("Image items must be strings or objects")

        if not isinstance(image_id, str):
            raise ValueError("Every image must have a string image_id")
        if image_id in original_images:
            raise ValueError("Duplicate image ID in input: " + image_id)
        original_images[image_id] = image_path if isinstance(image_path, str) else ""

    if not ordered_section_ids:
        raise ValueError("The page must contain at least one section")

    return {
        "ordered_section_ids": ordered_section_ids,
        "section_text": section_text,
        "page_number": page_number,
        "original_images": original_images,
    }


def deterministic_fallback(contract):
    """Keep every known image without guessing which text section it illustrates."""
    section_ids = contract["ordered_section_ids"]
    return {
        "boundaries": section_ids[:-1],
        "images": [
            {"image_id": image_id, "section_ids": []}
            for image_id in contract["original_images"]
        ],
        "standalone_image_sections": [],
    }


def chunk_assignments(contract, output):
    section_ids = contract["ordered_section_ids"]
    standalone = set(output["standalone_image_sections"])
    chunks = []
    chunk = []
    boundary_set = set(output["boundaries"])

    for section_id in section_ids:
        if section_id in standalone:
            if chunk:
                chunks.append(chunk)
                chunk = []
            continue

        chunk.append(section_id)
        if section_id in boundary_set:
            chunks.append(chunk)
            chunk = []
    if chunk:
        chunks.append(chunk)

    return chunks


def parse_model_response(model_response):
    if model_response is None:
        raise ValueError("Missing JSON response")
    if isinstance(model_response, str):
        if not model_response.strip():
            raise ValueError("Missing JSON response")
        try:
            return json.loads(model_response)
        except json.JSONDecodeError as error:
            raise ValueError("Invalid JSON: " + str(error)) from error
    if isinstance(model_response, dict):
        return model_response
    raise ValueError("Invalid JSON: response must be a JSON object")


def validate_output(model_response, contract):
    output = parse_model_response(model_response)

    if not isinstance(output, dict):
        raise ValueError("Output must be a JSON object")
    required_keys = {"boundaries", "images", "standalone_image_sections"}
    if set(output.keys()) != required_keys:
        raise ValueError("Output must contain exactly boundaries, images, and standalone_image_sections")

    ordered_ids = contract["ordered_section_ids"]
    section_position = {
        section_id: position
        for position, section_id in enumerate(ordered_ids)
    }
    if not ordered_ids:
        raise ValueError("The page must contain at least one section")

    boundaries = output["boundaries"]
    if not isinstance(boundaries, list):
        raise ValueError("boundaries must be a JSON array")
    if any(not isinstance(section_id, str) for section_id in boundaries):
        raise ValueError("Every boundary must be a section ID")

    seen_boundaries = set()
    boundary_positions = []
    for section_id in boundaries:
        if section_id not in section_position:
            raise ValueError("Wrong section ID in boundaries: " + section_id)
        if section_id in seen_boundaries:
            raise ValueError("Duplicated section in boundaries: " + section_id)
        seen_boundaries.add(section_id)
        boundary_positions.append(section_position[section_id])
    if boundary_positions != sorted(boundary_positions):
        raise ValueError("Boundaries must be in ascending section order")
    if ordered_ids[-1] in seen_boundaries:
        raise ValueError("The final section cannot be a boundary")

    standalone = output["standalone_image_sections"]
    if not isinstance(standalone, list):
        raise ValueError("standalone_image_sections must be a JSON array")
    if any(not isinstance(section_id, str) for section_id in standalone):
        raise ValueError("Every standalone image section must be a section ID")

    seen_standalone = set()
    standalone_positions = []
    for section_id in standalone:
        if section_id not in section_position:
            raise ValueError("Wrong section ID in standalone_image_sections: " + section_id)
        if section_id in seen_standalone:
            raise ValueError("Duplicated section in standalone_image_sections: " + section_id)
        if section_id in seen_boundaries:
            raise ValueError("A section cannot be both a boundary and standalone")
        seen_standalone.add(section_id)
        standalone_positions.append(section_position[section_id])

    images = output["images"]
    if not isinstance(images, list):
        raise ValueError("images must be a JSON array")

    known_image_ids = set(contract["original_images"].keys())
    seen_images = set()
    assigned_sections = set()

    for image in images:
        if not isinstance(image, dict):
            raise ValueError("Each images item must be a JSON object")
        if set(image.keys()) != {"image_id", "section_ids"}:
            raise ValueError("Each images item must contain exactly image_id and section_ids")

        image_id = image["image_id"]
        section_ids = image["section_ids"]
        if not isinstance(image_id, str):
            raise ValueError("image_id must be a string")
        if image_id not in known_image_ids:
            raise ValueError("Unknown image ID: " + image_id)
        if image_id in seen_images:
            raise ValueError("Duplicated image ID: " + image_id)
        seen_images.add(image_id)

        if not isinstance(section_ids, list):
            raise ValueError("section_ids must be a JSON array")
        if any(not isinstance(section_id, str) for section_id in section_ids):
            raise ValueError("Every image section ID must be a string")

        for section_id in section_ids:
            if section_id not in section_position:
                raise ValueError("Wrong section ID in image assignment: " + section_id)
            if section_id in seen_standalone:
                raise ValueError("A standalone image section cannot also have text image assignment")
            assigned_sections.add(section_id)

    missing_images = [
        image_id
        for image_id in contract["original_images"]
        if image_id not in seen_images
    ]
    if missing_images:
        raise ValueError(
            "Missing image assignment for original image IDs: "
            + ", ".join(missing_images)
        )

    all_sections = set(ordered_ids)
    assigned_chunk_sections = set()
    for chunk in chunk_assignments(contract, output):
        for section_id in chunk:
            if section_id in assigned_chunk_sections:
                raise ValueError("Duplicated section in chunk assignments: " + section_id)
            assigned_chunk_sections.add(section_id)
    assigned_chunk_sections.update(seen_standalone)

    if assigned_chunk_sections != all_sections:
        missing = [section_id for section_id in ordered_ids if section_id not in assigned_chunk_sections]
        raise ValueError("Missing section in chunk assignments: " + ", ".join(missing))

    for chunk in chunk_assignments(contract, output):
        if len(chunk) != len(set(chunk)):
            raise ValueError("Duplicated section in chunk assignment")

    capped_boundaries = add_char_limit_boundaries(
        ordered_ids,
        contract["section_text"],
        output["boundaries"],
        output["standalone_image_sections"],
    )
    if capped_boundaries != output["boundaries"]:
        output = dict(output)
        output["boundaries"] = capped_boundaries

    return output


def write_failure_log(contract, errors, logger_path=DEFAULT_LOG_PATH):
    logger_path = Path(logger_path)
    logger_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "page_number": contract["page_number"],
        "section_ids": contract["ordered_section_ids"],
        "image_ids": list(contract["original_images"].keys()),
        "status": "fallback",
        "fallback_used": True,
        "failure": "model_output_validation_failed",
        "attempt_errors": errors,
        "fallback": deterministic_fallback(contract),
    }
    with logger_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def write_api_failure_log(contract, error, logger_path=DEFAULT_LOG_PATH):
    logger_path = Path(logger_path)
    logger_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "page_number": contract["page_number"],
        "section_ids": contract["ordered_section_ids"],
        "image_ids": list(contract["original_images"].keys()),
        "status": (
            "fallback" if _api_failure_fallback_allowed(error) else "failed"
        ),
        "fallback_used": _api_failure_fallback_allowed(error),
        "failure": error.to_record(),
    }
    if record["fallback_used"]:
        record["fallback"] = deterministic_fallback(contract)
    with logger_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def _api_failure_fallback_allowed(error):
    if error.category in {"timeout", "transport_error", "invalid_response"}:
        return True
    return (
        error.category == "http_error"
        and error.http_status is not None
        and (
            error.http_status in {408, 429}
            or 500 <= error.http_status <= 599
        )
    )


def correction_prompt(base_prompt, previous_error, attempt_number):
    return (
        base_prompt.strip()
        + "\n\nCORRECTION ATTEMPT "
        + str(attempt_number)
        + "\nYour previous response was invalid:\n"
        + str(previous_error)
        + "\nReturn only corrected valid JSON in the exact requested schema."
    )


def detect_boundaries(
    section_items,
    page_number,
    image_items,
    api_callable=None,
    logger_path=DEFAULT_LOG_PATH,
    status_callback=None,
):
    contract = extract_contract(section_items, page_number, image_items)
    base_prompt = PROMPT_PATH.read_text(encoding="utf-8")

    prompt_payload = {
        "ordered_section_ids": contract["ordered_section_ids"],
        "section_text": contract["section_text"],
        "page_number": contract["page_number"],
        "original_image_ids": list(contract["original_images"]),
    }
    image_payload = {"original_images": contract["original_images"]}

    if api_callable is None:
        api_callable = call_gemini_api

    errors = []
    prompt = base_prompt + "\n\nINPUT:\n" + json.dumps(prompt_payload, ensure_ascii=False)

    for attempt in range(3):
        try:
            model_response = api_callable(prompt, image_payload)
            output = validate_output(model_response, contract)
            if status_callback is not None:
                status_callback("success", None)
            return output
        except BoundaryAPIError as error:
            failure_record = write_api_failure_log(contract, error, logger_path)
            if failure_record["fallback_used"]:
                if status_callback is not None:
                    status_callback("fallback", failure_record)
                return deterministic_fallback(contract)
            raise
        except (ValueError, json.JSONDecodeError) as error:
            errors.append({"attempt": attempt + 1, "error": str(error)})
            if attempt < 2:
                prompt = correction_prompt(base_prompt, error, attempt + 2)
                prompt += "\n\nINPUT:\n" + json.dumps(prompt_payload, ensure_ascii=False)

    failure_record = write_failure_log(contract, errors, logger_path)
    if status_callback is not None:
        status_callback("fallback", failure_record)
    return deterministic_fallback(contract)


def main():
    print(
        "Use `python -m ingestion.stages.run_boundaries <SaT-page.json> "
        "<raw-page.json>` to process a page."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
