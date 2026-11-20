import argparse
import json
import sys
from pathlib import Path

from ingestion.stages.detect_boundaries import detect_boundaries


PROJECT_FOLDER = Path(__file__).resolve().parents[2]
SAT_ROOT = PROJECT_FOLDER / "books timeline" / "SaT filtered files"
BOUNDARY_ROOT = PROJECT_FOLDER / "books timeline" / "Boundary files"


def _read_json(path):
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError("Invalid JSON file: " + str(path)) from error
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object in " + str(path))
    return data


def _image_items(source_page, page_number):
    image_paths = source_page.get("image_paths")
    if not isinstance(image_paths, list):
        raise ValueError("The source page must contain an image_paths list")

    items = []
    for index, image_path in enumerate(image_paths, start=1):
        if not isinstance(image_path, str) or not image_path.strip():
            raise ValueError("Every image path must be a non-empty string")
        items.append(
            {
                "image_id": "page_{:03d}_i{:02d}".format(page_number, index),
                "image_path": image_path,
            }
        )
    return items


def default_output_path(sat_page_path):
    sat_page_path = Path(sat_page_path).resolve()
    try:
        relative_path = sat_page_path.relative_to(SAT_ROOT.resolve())
    except ValueError as error:
        raise ValueError(
            "The SaT page must be inside " + str(SAT_ROOT)
        ) from error
    return BOUNDARY_ROOT / relative_path


def run_boundary_page(
    sat_page_path,
    source_page_path,
    output_path=None,
    api_callable=None,
    overwrite=False,
):
    sat_page = _read_json(sat_page_path)
    source_page = _read_json(source_page_path)
    page_number = sat_page.get("page_index")
    if not isinstance(page_number, int) or isinstance(page_number, bool):
        raise ValueError("The SaT page must contain an integer page_index")
    if source_page.get("page_index") != page_number:
        raise ValueError("The SaT and source page numbers do not match")
    if source_page.get("subject") != sat_page.get("subject"):
        raise ValueError("The SaT and source subjects do not match")

    sections = sat_page.get("sections")
    if not isinstance(sections, list) or not sections:
        raise ValueError("The SaT page must contain a non-empty sections list")

    if output_path is None:
        output_path = default_output_path(sat_page_path)
    else:
        output_path = Path(output_path)
    if output_path.exists() and not overwrite:
        raise FileExistsError(
            "Output already exists; pass --overwrite to replace it: "
            + str(output_path)
        )

    detection_status = {"status": "success", "failure": None}

    def record_status(status, failure_record):
        detection_status["status"] = status
        detection_status["failure"] = failure_record

    result = detect_boundaries(
        sections,
        page_number,
        _image_items(source_page, page_number),
        api_callable=api_callable,
        status_callback=record_status,
    )
    output = {
        "grade": sat_page.get("grade"),
        "subject": sat_page.get("subject"),
        "page_index": page_number,
        "processing_status": detection_status["status"],
        "fallback_used": detection_status["status"] == "fallback",
        **result,
    }
    if detection_status["status"] == "fallback":
        failure_record = detection_status["failure"]
        failure = failure_record["failure"]
        if isinstance(failure, dict):
            output["failure"] = failure
            output["fallback_reason"] = failure["category"]
        else:
            output["fallback_reason"] = "model_output_validation_failed"
            output["failure"] = {
                "category": "model_output_validation_failed",
                "failure": failure,
            }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return output_path


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Find chunk boundaries for one SaT-filtered textbook page."
    )
    parser.add_argument("sat_page", type=Path, help="Path to the SaT page JSON")
    parser.add_argument("source_page", type=Path, help="Path to the original page manifest")
    parser.add_argument(
        "--output",
        type=Path,
        help="Output JSON path (defaults to books timeline/Boundary files/)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace the output file if it already exists",
    )
    args = parser.parse_args(argv)

    try:
        output_path = run_boundary_page(
            args.sat_page,
            args.source_page,
            output_path=args.output,
            overwrite=args.overwrite,
        )
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, "Error: " + str(error) + "\n")

    output = _read_json(output_path)
    fallback_used = output.get("fallback_used") is True
    if fallback_used:
        print(
            "Saved flagged fallback to {}; review and retry before chunking.".format(
                output_path
            )
        )
    else:
        print("Saved boundary output to " + str(output_path))
    return int(fallback_used)


if __name__ == "__main__":
    sys.exit(main())
