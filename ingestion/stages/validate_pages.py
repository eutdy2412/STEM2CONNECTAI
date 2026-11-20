import json
from pathlib import Path

# ! Stage 1: Find the project folder
# ? Finding the project folder from this file
project_folder = Path(__file__).resolve().parents[2]

# ! Stage 2: Choose the sample page
# ? Sample file path
sample_file_path = (
    project_folder / "books" / "10rangi" / "Физик" / "page_002.json"
)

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

errors = []


def fetch_contents_utf8(file_path):
    if not file_path:
        errors.append("AUDIT-001, The page JSON file does not exist")
    else:
        # ! Stage 3: Read the JSON file
        # ? json.load reads the file and turns JSON into Python data
        try:
            with open(file_path, "r", encoding="utf-8") as file:
                try:
                    page_contents = json.load(file)
                except:
                    errors.append("AUDIT-002, The file cannot be parsed as JSON")
        except:
            errors.append("AUDIT-003, The file cannot be read as UTF-8")
        return page_contents



def validate_page(page_contents):
    # ! Stage 4: Check the main JSON structure
    if not isinstance(page_contents, dict):
        errors.append("AUDIT-004, The Page JSON must contain an object")

    # ! Stage 5: Check that every required field exists
    missing_fields = []
    for field in must_haves:
        if field not in page_contents:

            missing_fields.append(field)

    if missing_fields:
        raise ValueError(f"Missing fields: {missing_fields}")

    # ! Stage 6: Check the type of every main field
    for field in must_haves:
        expected_type = must_haves[field]
        value = page_contents[field]
        if not isinstance(value, expected_type):
            raise TypeError(
                f"{field} should be {expected_type.__name__}, "
                f"not {type(value).__name__}."
            )
        if expected_type is int and isinstance(value, bool):
            raise TypeError(f"{field} should be an integer, not true or false.")

    # ! Stage 7: Check the type of every item inside important lists
    for field in list_item_types:
        item_type = list_item_types[field]
        for item in page_contents[field]:
            if not isinstance(item, item_type):
                raise TypeError(f"Every item in {field} should be {item_type.__name__}.")
            if item_type is int and isinstance(item, bool):
                raise TypeError(f"Every item in {field} should be an integer.")

    # ! Stage 8: Check that summary values match their lists
    if not page_contents["content_ids"]:
        raise ValueError("content_ids cannot be empty.")
    if not page_contents["topics"]:
        raise ValueError("topics cannot be empty.")
    if page_contents["content_id"] != page_contents["content_ids"][0]:
        raise ValueError("content_id must match the first value in content_ids.")
    if page_contents["topic"] != page_contents["topics"][0]:
        raise ValueError("topic must match the first value in topics.")

    # ! Stage 9: Check the structure of image error records
    for image_error in page_contents["image_errors"]:
        if not isinstance(image_error, dict):
            raise TypeError("Every image_errors item must be an object.")
        for field in image_error_fields:
            expected_type = image_error_fields[field]
            if field not in image_error:
                raise ValueError(f"An image error is missing {field}.")
            value = image_error[field]
            if not isinstance(value, expected_type):
                raise TypeError(f"image_errors.{field} has the wrong type.")
            if expected_type is int and isinstance(value, bool):
                raise TypeError("image_errors.image_number must be an integer.")

    # ! Stage 10: Check that image counts match
    expected_image_count = page_contents["expected_image_count"]
    downloaded_image_count = page_contents["downloaded_image_count"]
    image_errors = page_contents["image_errors"]

    if expected_image_count < 0 or downloaded_image_count < 0:
        raise ValueError("Image counts cannot be negative.")
    if downloaded_image_count != len(page_contents["image_paths"]):
        raise ValueError("downloaded_image_count does not match image_paths.")
    if downloaded_image_count != len(page_contents["image_urls"]):
        raise ValueError("downloaded_image_count does not match image_urls.")
    if expected_image_count != downloaded_image_count + len(image_errors):
        raise ValueError("Expected, downloaded, and failed image counts disagree.")

    # ! Stage 11: Work out the image status that should be used
    if expected_image_count == 0:
        correct_status = "no_images"
    elif not image_errors:
        correct_status = "downloaded"
    elif downloaded_image_count > 0:
        correct_status = "partial"
    else:
        correct_status = "failed"

    if page_contents["image_status"] != correct_status:
        raise ValueError(f"image_status should be {correct_status}.")

    # ! Stage 12: Check that every image file exists
    for image_path in page_contents["image_paths"]:
        full_image_path = project_folder / image_path
        if not full_image_path.is_file():
            raise FileNotFoundError(f"Image file does not exist: {image_path}")


def save_valid_page(page_contents, source_file_path):
    # ! Stage 13: Create the output folder
    output_folder = (
        project_folder
        / "ingestion"
        / "data"
        / "pages"
        / f"{page_contents['grade']}rangi"
        / page_contents["subject"]
    )
    output_folder.mkdir(parents=True, exist_ok=True)
    output_file_path = output_folder / source_file_path.name

    # ! Stage 14: Save the valid page
    # ? ensure_ascii=False keeps Mongolian text readable in the JSON file
    with open(output_file_path, "w", encoding="utf-8") as file:
        json.dump(page_contents, file, ensure_ascii=False, indent=2)

    return output_file_path


# ! Stage 15: Run the program
page_content = fetch_contents_utf8(sample_file_path)
validate_page(page_content)
saved_file_path = save_valid_page(page_content, sample_file_path)
print("Page is valid and saved to", saved_file_path)
