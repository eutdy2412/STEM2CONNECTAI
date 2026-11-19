import json
from pathlib import Path

import requests

from medle_extractor import download_book, is_valid_image

project_folder = Path(
    "/Users/Robot/Desktop/Hackathons/STEM2CONNECTAI/books timeline/Extracted raw files"
)
project_root = project_folder.parents[1]

# ? These are page numbers missing from the downloaded Grade 10 manifests
missing_pages = [
    {
        "grade": "10",
        "subject": "Биологи",
        "book_id": "257",
        "page_numbers": [21, 37, 108],
    },
    {
        "grade": "10",
        "subject": "Газарзүй",
        "book_id": "259",
        "page_numbers": [44],
    },
    {
        "grade": "10",
        "subject": "Монголын түүх",
        "book_id": "262",
        "page_numbers": [4],
    },
    {
        "grade": "10",
        "subject": "Хими",
        "book_id": "260",
        "page_numbers": [107],
    },
]


def page_is_complete(manifest_path):
    if not manifest_path.is_file():
        return False

    try:
        with open(manifest_path, "r", encoding="utf-8") as file:
            page_contents = json.load(file)
    except (OSError, json.JSONDecodeError) as error:
        print("Could not read existing page file; will retry:", error)
        return False

    if not isinstance(page_contents, dict):
        return False

    image_paths = page_contents.get("image_paths")
    image_urls = page_contents.get("image_urls")
    image_errors = page_contents.get("image_errors")
    expected_image_count = page_contents.get("expected_image_count")
    downloaded_image_count = page_contents.get("downloaded_image_count")

    if not isinstance(image_paths, list) or not isinstance(image_urls, list):
        return False
    if not isinstance(image_errors, list):
        return False
    if not isinstance(expected_image_count, int) or isinstance(expected_image_count, bool):
        return False
    if not isinstance(downloaded_image_count, int) or isinstance(downloaded_image_count, bool):
        return False
    if downloaded_image_count != len(image_paths) or downloaded_image_count != len(image_urls):
        return False
    if image_errors:
        return False

    image_status = page_contents.get("image_status")
    if image_status == "no_images":
        return expected_image_count == 0 and downloaded_image_count == 0
    if image_status != "downloaded" or expected_image_count != downloaded_image_count:
        return False

    for image_relative_path in image_paths:
        if not isinstance(image_relative_path, str):
            return False
        image_path = project_root / image_relative_path
        try:
            image_bytes = image_path.read_bytes()
        except OSError:
            print("Existing image is missing; will retry:", image_relative_path)
            return False
        if not is_valid_image(image_path.suffix.lower(), image_bytes):
            print("Existing image is invalid; will retry:", image_relative_path)
            return False

    return True


def download_missing_pages():
    for book in missing_pages:
        book_folder = (
            project_folder / f"{book['grade']}rangi" / book["subject"]
        )
        pages_to_download = []

        for page_number in book["page_numbers"]:
            manifest_path = book_folder / f"page_{page_number:03d}.json"
            if page_is_complete(manifest_path):
                print("Page is already complete; skipping", manifest_path)
            else:
                pages_to_download.append(page_number)

        if not pages_to_download:
            continue

        try:
            download_book(
                book["grade"],
                book["subject"],
                book["book_id"],
                target_page_numbers=pages_to_download,
            )
        except (
            KeyError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
            requests.RequestException,
        ) as error:
            print(
                "Could not finish requested pages for",
                book["subject"],
                book["grade"],
                ":",
                error,
            )

    print("Finished checking the requested missing pages.")


if __name__ == "__main__":
    download_missing_pages()
