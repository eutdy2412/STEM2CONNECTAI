import argparse
import json
import time
from pathlib import Path, PurePosixPath

from ingestion.stages import detect_boundaries as detector
from ingestion.stages.detect_boundaries import BoundaryAPIError
from ingestion.stages.gemini_secrets import get_gemini_api_key
from ingestion.stages.run_boundaries import (
    _image_items,
    _read_json,
    run_boundary_page,
)


PROJECT_FOLDER = Path(__file__).resolve().parents[2]
SAT_ROOT = PROJECT_FOLDER / "books timeline" / "SaT filtered files"
SOURCE_ROOT = PROJECT_FOLDER / "books timeline" / "Extracted raw files"
BOUNDARY_ROOT = PROJECT_FOLDER / "books timeline" / "Boundary files"
SUMMARY_PATH = BOUNDARY_ROOT / "boundary_batch_summary.json"
BOUNDARY_KEYS = {"boundaries", "images", "standalone_image_sections"}


def _validate_existing_output(sat_page_path, source_page_path, output_path):
    sat_page = _read_json(sat_page_path)
    source_page = _read_json(source_page_path)
    page_number = sat_page.get("page_index")
    if not isinstance(page_number, int) or isinstance(page_number, bool):
        raise ValueError("Invalid SaT page index")
    if source_page.get("page_index") != page_number:
        raise ValueError("Page indexes do not match")
    if source_page.get("subject") != sat_page.get("subject"):
        raise ValueError("Subjects do not match")

    sections = sat_page.get("sections")
    if not isinstance(sections, list) or not sections:
        raise ValueError("Invalid SaT sections")
    image_items = _image_items(source_page, page_number)
    contract = detector.extract_contract(sections, page_number, image_items)

    output = _read_json(output_path)
    legacy_keys = BOUNDARY_KEYS | {"grade", "subject", "page_index"}
    success_keys = legacy_keys | {"processing_status", "fallback_used"}
    fallback_keys = success_keys | {"fallback_reason", "failure"}
    if set(output) not in (legacy_keys, success_keys, fallback_keys):
        raise ValueError("Unexpected output structure")
    if (
        output.get("grade") != sat_page.get("grade")
        or output.get("subject") != sat_page.get("subject")
        or output.get("page_index") != page_number
    ):
        raise ValueError("Output metadata does not match the page")
    detector.validate_output(
        {key: output[key] for key in BOUNDARY_KEYS},
        contract,
    )
    if set(output) == legacy_keys:
        return "success"
    if output.get("processing_status") == "success":
        if output.get("fallback_used") is not False or set(output) != success_keys:
            raise ValueError("Invalid successful output status")
        return "success"
    if output.get("processing_status") == "fallback":
        if (
            output.get("fallback_used") is not True
            or not isinstance(output.get("fallback_reason"), str)
            or not isinstance(output.get("failure"), dict)
            or output["failure"].get("category") != output["fallback_reason"]
        ):
            raise ValueError("Invalid fallback output status")
        return "fallback"
    raise ValueError("Invalid output status")


def _systemic_api_status(error):
    if not isinstance(error, BoundaryAPIError):
        return None
    if error.category == "http_error":
        status = error.http_status
        if status is not None and (
            status in {400, 401, 403, 404, 408, 429} or 500 <= status <= 599
        ):
            return "failed_http_{}".format(status)
        return None
    if error.category in {"configuration_error", "timeout", "transport_error"}:
        return "failed_{}".format(error.category)
    return None


def _systemic_failure_record(failure):
    if not isinstance(failure, dict):
        return False
    category = failure.get("category")
    if category in {"configuration_error", "timeout", "transport_error"}:
        return True
    status = failure.get("http_status")
    return (
        category == "http_error"
        and isinstance(status, int)
        and (status in {400, 401, 403, 404, 408, 429} or 500 <= status <= 599)
    )


def _failure_status(error):
    if error.category == "http_error" and error.http_status is not None:
        return "failed_http_{}".format(error.http_status)
    return "failed_{}".format(error.category)


def _load_prior_fallback_paths(summary_path):
    summary_path = Path(summary_path)
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return set()
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Could not read the previous boundary batch summary") from error

    if not isinstance(summary, dict) or not isinstance(summary.get("pages"), list):
        raise ValueError("The previous boundary batch summary has an invalid structure")

    fallback_paths = set()
    for page in summary["pages"]:
        if not isinstance(page, dict):
            raise ValueError("The previous boundary batch summary has an invalid page")
        status = page.get("status")
        if status != "fallback" and page.get("fallback_retry_pending") is not True:
            continue
        path = page.get("path")
        if not isinstance(path, str) or not path:
            raise ValueError("A previous fallback summary entry has no page path")
        relative_path = PurePosixPath(path)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise ValueError("A previous fallback summary entry has an unsafe path")
        fallback_paths.add(relative_path.as_posix())
    return fallback_paths


def _write_summary(summary_path, statuses):
    def page_status(entry):
        return entry[1]

    counts = {
        "total": len(statuses),
        "successful": sum(page_status(entry) == "success" for entry in statuses),
        "skipped": sum(page_status(entry) == "skipped_valid" for entry in statuses),
        "fallback": sum(page_status(entry) == "fallback" for entry in statuses),
        "failed": sum(page_status(entry).startswith("failed_") for entry in statuses),
        "not_processed": sum(
            page_status(entry).startswith("not_processed_") for entry in statuses
        ),
    }
    summary = {
        "counts": counts,
        "pages": [
            {
                "path": entry[0],
                "status": entry[1],
                **({"failure": entry[2]} if len(entry) > 2 and entry[2] else {}),
                **(
                    {"fallback_retry_pending": True}
                    if len(entry) > 3 and entry[3]
                    else {}
                ),
            }
            for entry in statuses
        ],
    }
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def run_batch(
    sat_root=SAT_ROOT,
    source_root=SOURCE_ROOT,
    boundary_root=BOUNDARY_ROOT,
    summary_path=SUMMARY_PATH,
    api_callable=None,
    key_loader=get_gemini_api_key,
    sleep_callable=time.sleep,
    progress_callable=print,
):
    sat_root = Path(sat_root)
    source_root = Path(source_root)
    boundary_root = Path(boundary_root)
    summary_path = Path(summary_path)
    sat_pages = sorted(sat_root.rglob("page_*.json"))
    statuses = []
    prior_fallback_paths = _load_prior_fallback_paths(summary_path)

    if api_callable is None:
        try:
            key = key_loader()
            if not isinstance(key, str) or not key.strip():
                raise RuntimeError("Gemini API key is not configured")
            del key
        except RuntimeError as error:
            statuses = [
                (
                    path.relative_to(sat_root).as_posix(),
                    "not_processed_preflight_failure",
                    {"category": "configuration_error", "message": str(error)},
                    path.relative_to(sat_root).as_posix() in prior_fallback_paths,
                )
                for path in sat_pages
            ]
            return _write_summary(summary_path, statuses)
        api_callable = detector.call_gemini_api

    request_count = 0

    def paced_api(prompt, input_payload):
        nonlocal request_count
        if request_count:
            sleep_callable(1.0)
        request_count += 1
        return api_callable(prompt, input_payload)

    stopped = False
    for sat_page_path in sat_pages:
        relative_path = sat_page_path.relative_to(sat_root)
        relative_name = relative_path.as_posix()
        source_page_path = source_root / relative_path
        output_path = boundary_root / relative_path
        retry_fallback = relative_name in prior_fallback_paths
        fallback_retry_pending = retry_fallback
        failure = None

        if not source_page_path.is_file():
            status = "failed_missing_source"
        elif retry_fallback:
            status = None
        elif output_path.exists():
            try:
                existing_status = _validate_existing_output(
                    sat_page_path,
                    source_page_path,
                    output_path,
                )
            except (OSError, TypeError, ValueError) as error:
                status = "failed_invalid_existing_output"
                failure = {"category": "invalid_existing_output", "message": str(error)}
            else:
                if existing_status == "fallback":
                    if stopped:
                        status = "not_processed_systemic_stop"
                        retry_fallback = True
                        fallback_retry_pending = True
                    else:
                        retry_fallback = True
                        status = None
                else:
                    status = "skipped_valid"
        else:
            status = None

        if status is None and stopped:
            status = "not_processed_systemic_stop"
            fallback_retry_pending = retry_fallback
        elif status is None:
            try:
                run_boundary_page(
                    sat_page_path,
                    source_page_path,
                    output_path=output_path,
                    api_callable=paced_api,
                    overwrite=retry_fallback,
                )
            except BoundaryAPIError as error:
                status = _failure_status(error)
                failure = error.to_record()
                fallback_retry_pending = retry_fallback
                if _systemic_api_status(error) is not None:
                    stopped = True
            except (OSError, TypeError, ValueError) as error:
                status = "failed_page_error"
                failure = {"category": "invalid_input", "message": str(error)}
                fallback_retry_pending = retry_fallback
            else:
                output = _read_json(output_path)
                status = output.get("processing_status", "success")
                if status == "fallback":
                    failure = output.get("failure")
                    if _systemic_failure_record(failure):
                        stopped = True
                fallback_retry_pending = False

        statuses.append(
            (relative_name, status, failure, fallback_retry_pending)
        )
        _write_summary(summary_path, statuses)
        progress_callable("{} {}".format(status, relative_name))

    return _write_summary(summary_path, statuses)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Process every SaT page and resume from validated boundary outputs."
    )
    parser.add_argument(
        "--summary",
        type=Path,
        default=SUMMARY_PATH,
        help="Summary JSON path (defaults inside Boundary files)",
    )
    args = parser.parse_args(argv)

    page_count = sum(1 for _ in SAT_ROOT.rglob("page_*.json"))
    progress_count = 0

    def report_progress(message):
        nonlocal progress_count
        progress_count += 1
        if (
            progress_count == 1
            or progress_count % 50 == 0
            or message.startswith("failed_")
        ):
            print(
                "Progress {}/{}: {}".format(progress_count, page_count, message),
                flush=True,
            )

    summary = run_batch(
        summary_path=args.summary,
        progress_callable=report_progress,
    )
    print("Counts: " + json.dumps(summary["counts"], sort_keys=True))
    print("Summary saved to " + str(args.summary))
    return int(
        bool(
            summary["counts"]["failed"]
            or summary["counts"]["fallback"]
            or summary["counts"]["not_processed"]
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
