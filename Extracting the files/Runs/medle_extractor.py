from bs4 import BeautifulSoup as bs
import html
import json
from pathlib import Path
import time
from urllib.parse import urljoin, urlparse
import requests

url = "https://medle.mn/"
api_url = "https://www.medle.mn/api/graphql"
science_subjects = ["Мэдээллийн технологи", "Биологи", "Хими", "Физик"]
social_subjects = ["Нийгэм судлал", "Монголын түүх", "Газар зүй", "Газарзүй"]
grades = ["10", "11"]

# * One-book test: Grade 10 Physics
grade = "10"
subject = "Физик"
book_id = "258"
page_index = 2
page_link = f"{url}mobiletextbook/readContent/{grade}/{book_id}"

# ? Checking that the selected book is in the requested grade and subjects
if grade not in grades:
    raise ValueError(f"{grade} is not in the selected grades")

if subject not in science_subjects and subject not in social_subjects:
    raise ValueError(f"{subject} is not in the selected subjects")

# ? Medle returns all pages from the section containing page_index
query = """
query GetTextbookSearchContentList($textBookId: String!, $pageNumber: String!) {
  textbookSearchContentsList(textBookId: $textBookId, pageNumber: $pageNumber) {
    TB_CONTENT_PAGE_ID
    TEXTBOOK_PAGE_NUMBER
    SEQUENCE
    PAGE_CONTENT
    TEXTBOOK_CONTENT_ID
    TEXTBOOK_CONTENT_NAME
    PARENT_TEXTBOOK_CONTENT_ID
    PARENT_TEXTBOOK_CONTENT_NAME
    SUBJECT_AREA_ID
    ACADEMIC_LEVEL
  }
}
"""

project_root = Path(__file__).resolve().parents[2]
book_folder = project_root / "books" / f"{grade}rangi" / subject
book_folder.mkdir(parents=True, exist_ok=True)

saved_page_numbers = set()
image_count = 0

# ? Move to the next section by asking for the page after the section just returned
while True:
    payload = {
        "operationName": "GetTextbookSearchContentList",
        "query": query,
        "variables": {
            "textBookId": book_id,
            "pageNumber": str(page_index),
        },
    }

    response = requests.post(api_url, json=payload, timeout=15)
    response.raise_for_status()
    response_data = response.json()

    if response_data.get("errors"):
        raise RuntimeError(f"Medle returned errors: {response_data['errors']}")

    page_candidates = response_data.get("data", {}).get(
        "textbookSearchContentsList", []
    )
    if not page_candidates:
        break

    section_page_numbers = []

    for page_data in page_candidates:
        page_index = int(page_data["TEXTBOOK_PAGE_NUMBER"])
        section_page_numbers.append(page_index)
        page_number = f"{page_index:03d}"
        saved_page_numbers.add(page_index)

        # ? PAGE_CONTENT contains escaped HTML, so decode it before finding images
        page_html = html.unescape(page_data.get("PAGE_CONTENT") or "")
        page_soup = bs(page_html, "html.parser")
        page_text = page_soup.get_text(" ", strip=True)
        page_images = page_soup.find_all("img")

        image_urls = []
        image_paths = []

        for image_number, image_tag in enumerate(page_images, start=1):
            image_source = image_tag.get("src")
            if not image_source:
                continue

            image_url = urljoin(page_link, image_source)
            image_extension = Path(urlparse(image_url).path).suffix.lower()
            if image_extension not in [".png", ".jpg", ".jpeg"]:
                raise ValueError(f"Unsupported image type: {image_extension}")

            image_path = book_folder / f"{page_number}_{image_number:02d}{image_extension}"
            if image_path.exists():
                image_bytes = image_path.read_bytes()
                print("THE IMAGE IS THERE", image_path)
            else:
                image_response = requests.get(image_url, timeout=15)
                image_response.raise_for_status()
                image_bytes = image_response.content

            if image_extension == ".png" and not image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError(f"The downloaded file is not a valid PNG: {image_url}")
            if image_extension in [".jpg", ".jpeg"] and not image_bytes.startswith(b"\xff\xd8"):
                raise ValueError(f"The downloaded file is not a valid JPEG: {image_url}")

            if not image_path.exists():
                with image_path.open("wb") as image_file:
                    image_file.write(image_bytes)
                print("Successfully downloaded", image_url)
                time.sleep(0.1)

            image_urls.append(image_url)
            image_paths.append(image_path.relative_to(project_root).as_posix())
            image_count += 1

        page_record = {
            "grade": grade,
            "subject": subject,
            "book_id": book_id,
            "page_index": page_index,
            "page_link": page_link,
            "text": page_text,
            "image_urls": image_urls,
            "image_paths": image_paths,
            "content_id": page_data.get("TB_CONTENT_PAGE_ID"),
            "topic": page_data.get("TEXTBOOK_CONTENT_NAME"),
        }

        manifest_path = book_folder / f"page_{page_number}.json"
        with manifest_path.open("w", encoding="utf-8") as manifest_file:
            json.dump(page_record, manifest_file, ensure_ascii=False, indent=2)

        print("Successfully saved page manifest", manifest_path)

    if not section_page_numbers:
        raise ValueError(f"No page numbers were returned for page {page_index}")

    # ? This makes sure the next request moves forward instead of repeating a section
    next_page_index = max(section_page_numbers) + 1
    if next_page_index <= page_index:
        raise ValueError(f"Medle did not return pages after page {page_index}")

    page_index = next_page_index
    time.sleep(0.1)

if not saved_page_numbers:
    raise ValueError(f"No pages were found for book {book_id}")

missing_page_numbers = [
    page_number
    for page_number in range(2, max(saved_page_numbers) + 1)
    if page_number not in saved_page_numbers
]
if missing_page_numbers:
    raise ValueError(f"Pages were not returned: {missing_page_numbers}")

print("Finished downloading", len(saved_page_numbers), "pages and", image_count, "images")
