from bs4 import BeautifulSoup as bs
import html
import json
from pathlib import Path
import time
from urllib.parse import urljoin, urlparse
import requests

url = "https://medle.mn/"
api_url = "https://www.medle.mn/api/graphql"
science_subjects = ["Биологи", "Хими", "Физик"]
social_subjects = ["Нийгэм судлал", "Монголын түүх", "Газар зүй", "Газарзүй"]
grades = ["10", "11"]

# ? Asking Medle for book names and IDs for one grade
# ? The variables below fill the $placeholders in this request
textbooks_query = """
query GetTextBooks($cmsClassCode: String!, $academicLevel: String!) {
  textBooks(cmsClassCode: $cmsClassCode, academicLevel: $academicLevel) {
    textbookId
    textbookName
    academicLevel
  }
}
"""

contents_query = """
query GetTextbookContentsList($cmsTextbookId: String!) {
  textbookContentsList(cmsTextbookId: $cmsTextbookId) {
    LVL
    PARENT_TEXTBOOK_CONTENT_ID
    TEXTBOOK_CONTENT_ID
    TEXTBOOK_CONTENT_NAME
    SEQUENCE
  }
}
"""

pages_query = """
query GetTextbookPageContentsList($contextTextbookContentId: String!) {
  textbookPageContentsList(
    contextTextbookContentId: $contextTextbookContentId
  ) {
    TB_CONTENT_PAGE_ID
    TEXTBOOK_PAGE_NUMBER
    SEQUENCE
    PAGE_CONTENT
  }
}
"""

book_summaries = []


def find_grade_books(grade):
    # ? Checking that the selected grade is in the requested grades
    if grade not in grades:
        raise ValueError(f"{grade} is not in the selected grades")

    textbooks_payload = {
        "operationName": "GetTextBooks",
        "query": textbooks_query,
        "variables": {
            "cmsClassCode": "2",
            "academicLevel": grade,
        },
    }
    textbooks_response = requests.post(api_url, json=textbooks_payload, timeout=15)
    textbooks_response.raise_for_status()
    textbooks_data = textbooks_response.json()

    if textbooks_data.get("errors"):
        raise RuntimeError(f"Medle returned errors: {textbooks_data['errors']}")

    textbooks = textbooks_data.get("data", {}).get("textBooks", [])
    selected_subjects = []
    selected_books = []

    # ? Keeping the subject filter so unrelated book titles are not downloaded
    for textbook in textbooks:
        full_book_name = textbook["textbookName"].strip()
        subject = full_book_name.removesuffix(f" {grade}").strip()

        if subject == "Газар зүй":
            subject = "Газарзүй"

        if subject not in science_subjects and subject not in social_subjects:
            continue

        selected_subjects.append(subject)
        selected_books.append(
            {
                "subject": subject,
                "book_id": str(textbook["textbookId"]),
            }
        )

    return selected_subjects, selected_books


def is_valid_image(image_extension, image_bytes):
    if image_extension == ".png":
        return image_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    if image_extension in [".jpg", ".jpeg"]:
        return image_bytes.startswith(b"\xff\xd8")
    return False


def download_book(grade, subject, book_id, target_page_numbers=None):
    print("Starting", subject, grade, "book", book_id)

    # ? Fetching the book's contents so every topic and page can be found
    contents_payload = {
        "operationName": "GetTextbookContentsList",
        "query": contents_query,
        "variables": {"cmsTextbookId": book_id},
    }
    contents_response = requests.post(api_url, json=contents_payload, timeout=15)
    contents_response.raise_for_status()
    contents_data = contents_response.json()

    if contents_data.get("errors"):
        raise RuntimeError(f"Medle returned errors: {contents_data['errors']}")

    book_contents = contents_data.get("data", {}).get("textbookContentsList", [])
    if not book_contents:
        raise ValueError(f"No contents were found for book {book_id}")

    contents_by_parent = {}
    for content in book_contents:
        parent_content_id = str(content["PARENT_TEXTBOOK_CONTENT_ID"])
        contents_by_parent.setdefault(parent_content_id, []).append(content)

    leaf_contents = []
    visited_content_ids = set()

    def collect_leaf_contents(parent_content_id):
        child_contents = contents_by_parent.get(parent_content_id, [])
        child_contents.sort(key=lambda content: int(content["SEQUENCE"]))

        for content in child_contents:
            content_id = str(content["TEXTBOOK_CONTENT_ID"])
            if content_id in visited_content_ids:
                continue
            visited_content_ids.add(content_id)

            if content_id in contents_by_parent:
                collect_leaf_contents(content_id)
            else:
                leaf_contents.append(content)

    collect_leaf_contents("0")

    # ? Include any entries Medle returned outside the normal root tree
    for content in book_contents:
        content_id = str(content["TEXTBOOK_CONTENT_ID"])
        if content_id in visited_content_ids:
            continue
        if content_id in contents_by_parent:
            collect_leaf_contents(content_id)
        else:
            visited_content_ids.add(content_id)
            leaf_contents.append(content)

    if not leaf_contents:
        raise ValueError(f"No topics were found for book {book_id}")

    page_parts = {}

    # ? Each leaf topic returns its own page records; collect them by printed page number
    for topic_order, leaf_content in enumerate(leaf_contents):
        payload = {
            "operationName": "GetTextbookPageContentsList",
            "query": pages_query,
            "variables": {
                "contextTextbookContentId": str(leaf_content["TEXTBOOK_CONTENT_ID"]),
            },
        }

        response = requests.post(api_url, json=payload, timeout=15)
        response.raise_for_status()
        response_data = response.json()

        if response_data.get("errors"):
            raise RuntimeError(f"Medle returned errors: {response_data['errors']}")

        topic_pages = response_data.get("data", {}).get("textbookPageContentsList", [])
        for page_data in topic_pages:
            page_index = int(page_data["TEXTBOOK_PAGE_NUMBER"])
            page_parts.setdefault(page_index, []).append(
                {
                    "page_data": page_data,
                    "topic": leaf_content["TEXTBOOK_CONTENT_NAME"],
                    "topic_order": topic_order,
                }
            )

        time.sleep(0.1)

    if not page_parts and target_page_numbers is None:
        raise ValueError(f"No pages were found for book {book_id}")

    project_root = Path(__file__).resolve().parents[2]
    book_folder = (
        project_root
        / "books timeline"
        / "Extracted raw files"
        / f"{grade}rangi"
        / subject
    )
    book_folder.mkdir(parents=True, exist_ok=True)

    if target_page_numbers is None:
        page_numbers_to_process = sorted(page_parts)
        not_found_page_numbers = []
    else:
        target_page_numbers = set(target_page_numbers)
        page_numbers_to_process = sorted(target_page_numbers.intersection(page_parts))
        not_found_page_numbers = sorted(target_page_numbers.difference(page_parts))
        for page_index in not_found_page_numbers:
            print("Medle did not return page", page_index, "for", subject, grade)

    saved_page_numbers = set()
    image_count = 0
    image_error_count = 0

    # ? Build one page record at a time, combining content when a page belongs to two topics
    for page_index in page_numbers_to_process:
        page_number = f"{page_index:03d}"
        page_content_parts = sorted(
            page_parts[page_index],
            key=lambda part: (
                part["topic_order"],
                int(part["page_data"]["SEQUENCE"]),
            ),
        )
        page_html = html.unescape(
            " ".join(
                part["page_data"].get("PAGE_CONTENT") or ""
                for part in page_content_parts
            )
        )
        page_soup = bs(page_html, "html.parser")
        page_text = page_soup.get_text(" ", strip=True)
        page_images = page_soup.find_all("img")

        image_urls = []
        image_paths = []
        image_errors = []

        for image_number, image_tag in enumerate(page_images, start=1):
            image_source = image_tag.get("src")
            if not image_source:
                print("Failed to download image", image_number, "on page", page_index, ": missing image URL")
                image_errors.append(
                    {
                        "image_number": image_number,
                        "image_source": "missing",
                        "error": "The image tag has no source URL",
                    }
                )
                continue

            original_image_source = image_source

            try:
                # ? A few Medle links have extra text before the real image URL
                for url_start in ["https://", "http://"]:
                    if url_start in image_source and not image_source.startswith(url_start):
                        image_source = image_source[image_source.find(url_start):]
                        break

                image_url = urljoin(
                    f"{url}mobiletextbook/readContent/{grade}/{book_id}",
                    image_source,
                )
                parsed_image_url = urlparse(image_url)
                if parsed_image_url.scheme not in ["http", "https"] or not parsed_image_url.netloc:
                    raise ValueError(f"Invalid image link: {image_source}")

                image_extension = Path(parsed_image_url.path).suffix.lower()
                if image_extension not in [".png", ".jpg", ".jpeg"]:
                    raise ValueError(f"Unsupported image type: {image_extension}")

                image_path = book_folder / f"{page_number}_{image_number:02d}{image_extension}"
                image_bytes = None

                if image_path.exists():
                    existing_image_bytes = image_path.read_bytes()
                    if is_valid_image(image_extension, existing_image_bytes):
                        image_bytes = existing_image_bytes
                        print("THE IMAGE IS THERE", image_path)
                    else:
                        print("Existing image is invalid; downloading it again", image_path)

                if image_bytes is None:
                    image_response = requests.get(image_url, timeout=15)
                    image_response.raise_for_status()
                    image_bytes = image_response.content

                    if not is_valid_image(image_extension, image_bytes):
                        raise ValueError(f"The downloaded file is not a valid image: {image_url}")

                    with image_path.open("wb") as image_file:
                        image_file.write(image_bytes)
                    print("Successfully downloaded", image_url)
                    time.sleep(0.1)

                image_urls.append(image_url)
                image_paths.append(image_path.relative_to(project_root).as_posix())
                image_count += 1
            except (requests.RequestException, OSError, ValueError) as error:
                print(
                    "Failed to download image",
                    image_number,
                    "on page",
                    page_index,
                    ":",
                    error,
                )
                image_errors.append(
                    {
                        "image_number": image_number,
                        "image_source": original_image_source,
                        "error": str(error),
                    }
                )

        expected_image_count = len(page_images)
        downloaded_image_count = len(image_paths)
        if expected_image_count == 0:
            image_status = "no_images"
        elif not image_errors:
            image_status = "downloaded"
        elif downloaded_image_count:
            image_status = "partial"
        else:
            image_status = "failed"

        image_error_count += len(image_errors)

        topics = list(dict.fromkeys(part["topic"] for part in page_content_parts))
        content_ids = [
            part["page_data"]["TB_CONTENT_PAGE_ID"]
            for part in page_content_parts
        ]

        page_record = {
            "grade": grade,
            "subject": subject,
            "book_id": book_id,
            "page_index": page_index,
            "page_link": f"{url}mobiletextbook/readContent/{grade}/{book_id}",
            "text": page_text,
            "image_urls": image_urls,
            "image_paths": image_paths,
            "expected_image_count": expected_image_count,
            "downloaded_image_count": downloaded_image_count,
            "image_status": image_status,
            "image_errors": image_errors,
            "content_id": content_ids[0],
            "content_ids": content_ids,
            "topic": topics[0],
            "topics": topics,
        }

        manifest_path = book_folder / f"page_{page_number}.json"
        with manifest_path.open("w", encoding="utf-8") as manifest_file:
            json.dump(page_record, manifest_file, ensure_ascii=False, indent=2)

        saved_page_numbers.add(page_index)
        print("Successfully saved page manifest", manifest_path)

    if not saved_page_numbers and target_page_numbers is None:
        raise ValueError(f"No pages were saved for book {book_id}")

    if saved_page_numbers:
        print(
            "Finished",
            subject,
            "with",
            len(saved_page_numbers),
            "pages from",
            min(saved_page_numbers),
            "to",
            max(saved_page_numbers),
            "and",
            image_count,
            "images and",
            image_error_count,
            "image errors",
        )
    elif target_page_numbers is not None:
        print("No requested pages were returned for", subject, grade)

    return {
        "subject": subject,
        "book_id": book_id,
        "page_count": len(saved_page_numbers),
        "image_count": image_count,
        "image_error_count": image_error_count,
        "not_found_page_numbers": not_found_page_numbers,
    }


if __name__ == "__main__":
    for grade in grades:
        selected_subjects, selected_books = find_grade_books(grade)
        if not selected_books:
            raise ValueError(f"No selected books were found for grade {grade}")

        print("Selected subjects for grade", grade, ":", selected_subjects)

        for book in selected_books:
            book_summaries.append(
                download_book(grade, book["subject"], book["book_id"])
            )

        print("Finished grade", grade, "for", len(selected_books), "selected books")

    print("Finished both grades for", len(book_summaries), "selected books")
