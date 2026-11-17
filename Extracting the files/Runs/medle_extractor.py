from bs4 import BeautifulSoup as bs
import html
import json
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests

url = "https://medle.mn/"
api_url = "https://www.medle.mn/api/graphql"
science_subjects = ["Мэдээллийн технологи", "Биологи", "Хими", "Физик"]
social_subjects = ["Нийгэм судлал", "Монголын түүх", "Газар зүй", "Газарзүй"]
grades = ["10", "11"]

# * One-page test: Grade 10 Physics, page 4
grade = "10"
subject = "Физик"
book_id = "258"
page_index = "4"
page_link = f"{url}mobiletextbook/readContent/{grade}/{book_id}"

# ? Checking that the selected book is in the requested grade and subjects
if grade not in grades:
    raise ValueError(f"{grade} is not in the selected grades")

if subject not in science_subjects and subject not in social_subjects:
    raise ValueError(f"{subject} is not in the selected subjects")

# ? Fetching one page's text and image links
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

payload = {
    "operationName": "GetTextbookSearchContentList",
    "query": query,
    "variables": {
        "textBookId": book_id,
        "pageNumber": page_index,
    },
}

response = requests.post(api_url, json=payload, timeout=15)
response.raise_for_status()
response_data = response.json()

if response_data.get("errors"):
    raise RuntimeError(f"Medle returned errors: {response_data['errors']}")

page_candidates = response_data.get("data", {}).get("textbookSearchContentsList", [])
page_data = next(
    (candidate for candidate in page_candidates
     if candidate.get("TEXTBOOK_PAGE_NUMBER") == page_index),
    None,
)

if page_data is None:
    raise ValueError(f"Page {page_index} was not found for book {book_id}")

# ? PAGE_CONTENT contains escaped HTML, so decode it before finding images
page_html = html.unescape(page_data.get("PAGE_CONTENT") or "")
page_soup = bs(page_html, "html.parser")
page_text = page_soup.get_text(" ", strip=True)
page_images = page_soup.find_all("img")

if not page_images:
    raise ValueError(f"Page {page_index} has no images to download")

project_root = Path(__file__).resolve().parents[2]
book_folder = project_root / "books" / f"{grade}rangi" / subject
book_folder.mkdir(parents=True, exist_ok=True)

page_number = f"{int(page_index):03d}"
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

    image_urls.append(image_url)
    image_paths.append(image_path.relative_to(project_root).as_posix())

if not image_paths:
    raise ValueError(f"No downloadable images were found on page {page_index}")

page_record = {
    "grade": grade,
    "subject": subject,
    "book_id": book_id,
    "page_index": int(page_data["TEXTBOOK_PAGE_NUMBER"]),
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
