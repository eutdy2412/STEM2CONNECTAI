import json
from pathlib import Path

# ! Stage 1: Find the project and data folders
project_folder = Path(__file__).resolve().parents[2]
raw_files_folder = project_folder / "books timeline" / "Extracted raw files"
books_folder = raw_files_folder
logs_folder = project_folder / "ingestion" / "logs"
log_file_path = logs_folder / "validation_errors.json"

# ! Stage 2: Choose the subjects that should be audited
selected_subjects = [
    "Биологи",
    "Физик",
    "Хими",
    "Газарзүй",
    "Монголын түүх",
    "Нийгэм судлал",
]

must_haves = {
    "grade": str,
    "subject": str,
    "book_id": str,
    "page_index": int,
    "page_link": str,
    "text": str,
    "image_urls": list,
    "image_paths": list,
    "expected_image_count": int,
    "downloaded_image_count": int,
    "image_status": str,
    "image_errors": list,
    "content_id": int,
    "content_ids": list,
    "topic": str,
    "topics": list,
}

# ? Checking that every list has the right kind of items
list_item_types = {
    "image_urls": str,
    "image_paths": str,
    "content_ids": int,
    "topics": str,
}

image_error_fields = {
    "image_number": int,
    "image_source": str,
    "error": str,
}


def add_error(errors, audit_code, error_message, file_path):
    # ! Add one error in a format another program can read
    error = {
        "audit_code": audit_code,
        "error_message": error_message,
        "file_path": str(file_path),
    }
    errors.append(error)
    return error


def add_page_information(error, page_contents):
    # ! Add page information when the page data can still be read
    fields = [
        "grade",
        "subject",
        "book_id",
        "page_index",
        "page_link",
    ]

    for field in fields:
        if field in page_contents:
            error[field] = page_contents[field]


def add_image_information(error, page_contents, image_number):
    # ! Add image information so a later program can repair the image
    if "image_urls" in page_contents:
        image_urls = page_contents["image_urls"]
        if image_number <= len(image_urls):
            error["image_url"] = image_urls[image_number - 1]

    if "image_paths" in page_contents:
        image_paths = page_contents["image_paths"]
        if image_number <= len(image_paths):
            error["image_path"] = image_paths[image_number - 1]

    error["image_number"] = image_number


def fetch_contents_utf8(file_path, errors):
    # ! Stage 3: Check and read one JSON page
    if not file_path.is_file():
        error = add_error(
            errors,
            "AUDIT-001",
            "The page JSON file does not exist.",
            file_path,
        )
        return None

    try:
        with open(file_path, "r", encoding="utf-8") as file:
            page_contents = json.load(file)
    except json.JSONDecodeError as error_message:
        error = add_error(
            errors,
            "AUDIT-002",
            "The page is not valid JSON.",
            file_path,
        )
        error["details"] = str(error_message)
        return None
    except UnicodeDecodeError as error_message:
        error = add_error(
            errors,
            "AUDIT-003",
            "The page is not valid UTF-8.",
            file_path,
        )
        error["details"] = str(error_message)
        return None
    except OSError as error_message:
        error = add_error(
            errors,
            "AUDIT-001",
            "The page file could not be opened.",
            file_path,
        )
        error["details"] = str(error_message)
        return None

    return page_contents


def check_main_fields(page_contents, file_path, errors):
    # ! Stage 4: Check that the page has the required fields and types
    if not isinstance(page_contents, dict):
        error = add_error(
            errors,
            "AUDIT-004",
            "The page JSON must contain an object.",
            file_path,
        )
        error["actual_type"] = type(page_contents).__name__
        return False

    missing_fields = []
    for field in must_haves:
        if field not in page_contents:
            missing_fields.append(field)

    for field in missing_fields:
        error = add_error(
            errors,
            "AUDIT-005",
            "A required field is missing.",
            file_path,
        )
        error["field_name"] = field

    page_has_wrong_type = False
    for field in must_haves:
        if field not in page_contents:
            continue

        expected_type = must_haves[field]
        value = page_contents[field]
        if not isinstance(value, expected_type):
            error = add_error(
                errors,
                "AUDIT-006",
                "A field has the wrong type.",
                file_path,
            )
            error["field_name"] = field
            error["expected_type"] = expected_type.__name__
            error["actual_type"] = type(value).__name__
            page_has_wrong_type = True
        elif expected_type is int and isinstance(value, bool):
            error = add_error(
                errors,
                "AUDIT-006",
                "An integer field contains true or false.",
                file_path,
            )
            error["field_name"] = field
            error["expected_type"] = "int"
            error["actual_type"] = "bool"
            page_has_wrong_type = True

    if missing_fields or page_has_wrong_type:
        return False

    for field in list_item_types:
        item_type = list_item_types[field]
        item_number = 0
        for item in page_contents[field]:
            item_number += 1
            if not isinstance(item, item_type):
                error = add_error(
                    errors,
                    "AUDIT-007",
                    "An item in a list has the wrong type.",
                    file_path,
                )
                error["field_name"] = field
                error["item_number"] = item_number
                error["expected_type"] = item_type.__name__
                error["actual_type"] = type(item).__name__
            elif item_type is int and isinstance(item, bool):
                error = add_error(
                    errors,
                    "AUDIT-007",
                    "A list item contains true or false instead of an integer.",
                    file_path,
                )
                error["field_name"] = field
                error["item_number"] = item_number
                error["expected_type"] = "int"
                error["actual_type"] = "bool"

    return True


def check_summary_values(page_contents, file_path, errors):
    # ! Stage 5: Check that summary values match their lists
    if not page_contents["content_ids"]:
        error = add_error(
            errors,
            "AUDIT-008",
            "content_ids cannot be empty.",
            file_path,
        )
        error["field_name"] = "content_ids"

    if not page_contents["topics"]:
        error = add_error(
            errors,
            "AUDIT-008",
            "topics cannot be empty.",
            file_path,
        )
        error["field_name"] = "topics"

    if page_contents["content_ids"]:
        if page_contents["content_id"] != page_contents["content_ids"][0]:
            error = add_error(
                errors,
                "AUDIT-009",
                "content_id does not match the first value in content_ids.",
                file_path,
            )
            error["field_name"] = "content_id"
            error["actual_value"] = page_contents["content_id"]
            error["expected_value"] = page_contents["content_ids"][0]

    if page_contents["topics"]:
        if page_contents["topic"] != page_contents["topics"][0]:
            error = add_error(
                errors,
                "AUDIT-009",
                "topic does not match the first value in topics.",
                file_path,
            )
            error["field_name"] = "topic"
            error["actual_value"] = page_contents["topic"]
            error["expected_value"] = page_contents["topics"][0]


def check_image_error_records(page_contents, file_path, errors):
    # ! Stage 6: Check the information about failed image downloads
    image_number = 0
    for image_error in page_contents["image_errors"]:
        image_number += 1
        if not isinstance(image_error, dict):
            error = add_error(
                errors,
                "AUDIT-010",
                "An image error must be an object.",
                file_path,
            )
            error["image_number"] = image_number
            continue

        if (
            "image_number" in image_error
            and isinstance(image_error["image_number"], int)
            and not isinstance(image_error["image_number"], bool)
        ):
            failed_image_number = image_error["image_number"]
        else:
            failed_image_number = image_number

        error = add_error(
            errors,
            "AUDIT-016",
            "This image download failed.",
            file_path,
        )
        add_page_information(error, page_contents)
        add_image_information(error, page_contents, failed_image_number)
        error["image_source"] = image_error.get("image_source")
        error["download_error"] = image_error.get("error")

        if "image_path" not in error and "page_index" in page_contents:
            image_source = image_error.get("image_source")
            if isinstance(image_source, str):
                source_path = Path(image_source.split("?")[0])
                image_extension = source_path.suffix.lower()
                if image_extension in [".png", ".jpg", ".jpeg"]:
                    error["image_path"] = (
                        f"books/{page_contents['grade']}rangi/"
                        f"{page_contents['subject']}/"
                        f"{page_contents['page_index']:03d}_"
                        f"{failed_image_number:02d}{image_extension}"
                    )
                else:
                    error["image_path_pattern"] = (
                        f"books/{page_contents['grade']}rangi/"
                        f"{page_contents['subject']}/"
                        f"{page_contents['page_index']:03d}_"
                        f"{failed_image_number:02d}"
                    )

        for field in image_error_fields:
            if field not in image_error:
                field_error = add_error(
                    errors,
                    "AUDIT-010",
                    "An image error is missing required information.",
                    file_path,
                )
                field_error["image_number"] = image_number
                field_error["missing_field"] = field
                continue

            expected_type = image_error_fields[field]
            value = image_error[field]
            if not isinstance(value, expected_type):
                field_error = add_error(
                    errors,
                    "AUDIT-010",
                    "An image error field has the wrong type.",
                    file_path,
                )
                field_error["image_number"] = image_number
                field_error["field_name"] = field
                field_error["expected_type"] = expected_type.__name__
                field_error["actual_type"] = type(value).__name__
            elif expected_type is int and isinstance(value, bool):
                field_error = add_error(
                    errors,
                    "AUDIT-010",
                    "image_number must be an integer.",
                    file_path,
                )
                field_error["image_number"] = image_number
                field_error["field_name"] = field


def check_image_counts_and_status(page_contents, file_path, errors):
    # ! Stage 7: Check that image counts and image status agree
    expected_image_count = page_contents["expected_image_count"]
    downloaded_image_count = page_contents["downloaded_image_count"]
    image_errors = page_contents["image_errors"]

    if expected_image_count < 0:
        error = add_error(
            errors,
            "AUDIT-011",
            "expected_image_count cannot be negative.",
            file_path,
        )
        error["field_name"] = "expected_image_count"
        error["actual_value"] = expected_image_count

    if downloaded_image_count < 0:
        error = add_error(
            errors,
            "AUDIT-011",
            "downloaded_image_count cannot be negative.",
            file_path,
        )
        error["field_name"] = "downloaded_image_count"
        error["actual_value"] = downloaded_image_count

    if downloaded_image_count != len(page_contents["image_paths"]):
        error = add_error(
            errors,
            "AUDIT-012",
            "downloaded_image_count does not match image_paths.",
            file_path,
        )
        error["expected_value"] = len(page_contents["image_paths"])
        error["actual_value"] = downloaded_image_count

    if downloaded_image_count != len(page_contents["image_urls"]):
        error = add_error(
            errors,
            "AUDIT-012",
            "downloaded_image_count does not match image_urls.",
            file_path,
        )
        error["expected_value"] = len(page_contents["image_urls"])
        error["actual_value"] = downloaded_image_count

    if expected_image_count != downloaded_image_count + len(image_errors):
        error = add_error(
            errors,
            "AUDIT-012",
            "Expected, downloaded, and failed image counts disagree.",
            file_path,
        )
        error["expected_image_count"] = expected_image_count
        error["downloaded_image_count"] = downloaded_image_count
        error["image_error_count"] = len(image_errors)

    if expected_image_count == 0:
        correct_status = "no_images"
    elif not image_errors:
        correct_status = "downloaded"
    elif downloaded_image_count > 0:
        correct_status = "partial"
    else:
        correct_status = "failed"

    if page_contents["image_status"] != correct_status:
        error = add_error(
            errors,
            "AUDIT-013",
            "image_status does not match the image results.",
            file_path,
        )
        error["stored_status"] = page_contents["image_status"]
        error["correct_status"] = correct_status

def check_page_values(page_contents, file_path, errors):
    # ! Stage 8: Check that simple page values are usable
    fields_that_cannot_be_empty = [
        "grade",
        "subject",
        "book_id",
        "page_link",
    ]

    for field in fields_that_cannot_be_empty:
        if page_contents[field] == "":
            error = add_error(
                errors,
                "AUDIT-018",
                "A required text field is empty.",
                file_path,
            )
            error["field_name"] = field

    if page_contents["page_index"] < 1:
        error = add_error(
            errors,
            "AUDIT-018",
            "page_index must be greater than zero.",
            file_path,
        )
        error["field_name"] = "page_index"
        error["actual_value"] = page_contents["page_index"]

    for image_path in page_contents["image_paths"]:
        if image_path == "":
            error = add_error(
                errors,
                "AUDIT-018",
                "An image path is empty.",
                file_path,
            )
            error["field_name"] = "image_paths"

    for image_url in page_contents["image_urls"]:
        if image_url == "":
            error = add_error(
                errors,
                "AUDIT-018",
                "An image URL is empty.",
                file_path,
            )
            error["field_name"] = "image_urls"


def check_image_files(page_contents, file_path, errors):
    # ! Stage 9: Check that image files exist and are real images
    image_number = 0
    for image_path in page_contents["image_paths"]:
        image_number += 1
        full_image_path = raw_files_folder / Path(image_path).relative_to("books")

        if not full_image_path.is_file():
            error = add_error(
                errors,
                "AUDIT-014",
                "The image file does not exist.",
                file_path,
            )
            add_page_information(error, page_contents)
            add_image_information(error, page_contents, image_number)
            continue

        try:
            image_bytes = full_image_path.read_bytes()
        except OSError as error_message:
            error = add_error(
                errors,
                "AUDIT-015",
                "The image file could not be read.",
                file_path,
            )
            error["image_path"] = image_path
            error["details"] = str(error_message)
            continue

        image_extension = full_image_path.suffix.lower()
        image_is_valid = False

        if image_extension == ".png":
            image_is_valid = image_bytes.startswith(b"\x89PNG\r\n\x1a\n")
        elif image_extension in [".jpg", ".jpeg"]:
            image_is_valid = image_bytes.startswith(b"\xff\xd8")

        if not image_is_valid:
            error = add_error(
                errors,
                "AUDIT-015",
                "The image file is not a valid PNG or JPEG.",
                file_path,
            )
            add_page_information(error, page_contents)
            add_image_information(error, page_contents, image_number)
            error["file_extension"] = image_extension


def check_page_filename(page_contents, file_path, errors):
    # ! Stage 10: Check that the filename matches the page number
    file_name = file_path.stem
    expected_file_name = f"page_{page_contents['page_index']:03d}"

    if file_name != expected_file_name:
        error = add_error(
            errors,
            "AUDIT-017",
            "The filename does not match page_index.",
            file_path,
        )
        error["actual_filename"] = file_name
        error["expected_filename"] = expected_file_name


def validate_page(page_contents, file_path, errors):
    # ! Stage 11: Run all checks for one page
    main_fields_are_valid = check_main_fields(
        page_contents,
        file_path,
        errors,
    )

    if not main_fields_are_valid:
        return

    check_summary_values(page_contents, file_path, errors)
    check_image_error_records(page_contents, file_path, errors)
    check_image_counts_and_status(page_contents, file_path, errors)
    check_page_values(page_contents, file_path, errors)
    check_image_files(page_contents, file_path, errors)
    check_page_filename(page_contents, file_path, errors)


def find_page_files():
    # ! Stage 12: Find every page in the selected book folders
    page_files = []

    for grade_folder in books_folder.iterdir():
        if not grade_folder.is_dir():
            continue

        for subject_folder in grade_folder.iterdir():
            if not subject_folder.is_dir():
                continue
            if subject_folder.name not in selected_subjects:
                continue

            for file_path in subject_folder.iterdir():
                if file_path.is_file() and file_path.suffix == ".json":
                    if file_path.name.startswith("page_"):
                        page_files.append(file_path)

    return page_files


def audit_all_pages():
    # ! Stage 13: Audit every page and collect every error
    errors = []
    page_files = find_page_files()
    files_checked = 0

    for file_path in page_files:
        files_checked += 1
        page_contents = fetch_contents_utf8(file_path, errors)
        if page_contents is None:
            continue

        validate_page(page_contents, file_path, errors)

    return files_checked, errors


def save_audit_log(files_checked, errors):
    # ! Stage 14: Save the audit results for another program
    logs_folder.mkdir(parents=True, exist_ok=True)

    files_with_errors = []
    for error in errors:
        file_path = error["file_path"]
        if file_path not in files_with_errors:
            files_with_errors.append(file_path)

    audit_log = {
        "files_checked": files_checked,
        "files_with_errors": len(files_with_errors),
        "error_count": len(errors),
        "errors": errors,
    }

    with open(log_file_path, "w", encoding="utf-8") as file:
        json.dump(audit_log, file, ensure_ascii=False, indent=2)

    return log_file_path


# ! Stage 15: Run the audit
files_checked, errors = audit_all_pages()
saved_log_path = save_audit_log(files_checked, errors)

print("Files checked:", files_checked)
print("Errors found:", len(errors))
print("Audit log saved to:", saved_log_path)
