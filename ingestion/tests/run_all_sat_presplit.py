import json
import sys
import time
from pathlib import Path


ROOT = Path("/Users/Robot/Desktop/Hackathons/STEM2CONNECTAI/books timeline/Extracted raw files")
TEST_DIR = Path(__file__).parent
OUTPUT_DIR = TEST_DIR / "output"
PAGES_OUTPUT_DIR = OUTPUT_DIR / "pages"
SUMMARY_FILE = OUTPUT_DIR / "all_books_summary.json"

sys.path.insert(0, str(TEST_DIR))
from test_sections_output import build_sections


def main():
    started = time.monotonic()
    from wtpsplit import SaT

    sat = SaT("sat-3l-sm")
    books = []
    total_files = 0
    total_text_pages = 0
    total_image_only_pages = 0
    total_sections = 0
    total_characters = 0
    failures = []
    uncertainties = []

    PAGES_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    for grade_dir in sorted(path for path in ROOT.iterdir()
                            if path.is_dir() and path.name in ("10rangi", "11rangi")):
        for subject_dir in sorted(path for path in grade_dir.iterdir()
                                  if path.is_dir() and path.name != "Информатик"):
            page_files = sorted(subject_dir.glob("page_*.json"),
                                key=lambda path: path.name)
            if not page_files:
                continue

            book_started = time.monotonic()
            page_count = len(page_files)
            text_pages = 0
            image_only_pages = 0
            section_count = 0
            text_characters = 0
            skipped_pages = []
            exact_preservation = True

            out_dir = PAGES_OUTPUT_DIR / grade_dir.name / subject_dir.name
            out_dir.mkdir(parents=True, exist_ok=True)

            for page_path in page_files:
                try:
                    page = json.loads(page_path.read_text(encoding="utf-8"))
                    original_text = page.get("text", "")
                    if not isinstance(original_text, str) or not original_text.strip():
                        image_only_pages += 1
                        skipped_pages.append({
                            "page": page_path.name,
                            "reason": "empty-text/image-only",
                        })
                        continue

                    sat_sentences = sat.split(original_text)
                    page_exact = "".join(sat_sentences) == original_text
                    exact_preservation = exact_preservation and page_exact
                    text_pages += 1
                    text_characters += len(original_text)

                    sections = build_sections(original_text, sat_sentences, page_path.stem)
                    section_count += len(sections)

                    for section in sections:
                        start = section["start_char"]
                        end = section["end_char"]
                        if len(section["text"]) > 300:
                            exact_preservation = False
                            failures.append({
                                "page_file": str(page_path),
                                "reason": "section exceeds 300 characters",
                            })
                        if original_text[start:end] != section["text"]:
                            exact_preservation = False
                            failures.append({
                                "page_file": str(page_path),
                                "reason": "section text or offsets do not preserve source",
                            })

                    if not page_exact:
                        failures.append({
                            "page_file": str(page_path),
                            "reason": "SaT sentence join differs from original text",
                        })

                    output = {
                        "page_file": str(page_path),
                        "original_text": original_text,
                        "sections": sections,
                        "max_section_chars": 300,
                        "buffer_chars": 40,
                        "minimum_section_chars": 40,
                    }
                    output_path = out_dir / (page_path.stem + "_sections.json")
                    output_path.write_text(
                        json.dumps(output, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                except Exception as error:
                    exact_preservation = False
                    failures.append({
                        "page_file": str(page_path),
                        "reason": "%s: %s" % (type(error).__name__, str(error)),
                    })

            runtime = round(time.monotonic() - book_started, 3)
            books.append({
                "grade": grade_dir.name,
                "subject": subject_dir.name,
                "page_count": page_count,
                "text_page_count": text_pages,
                "image_only_count": image_only_pages,
                "section_count": section_count,
                "character_count": text_characters,
                "skipped_pages": skipped_pages,
                "runtime_seconds": runtime,
                "exact_preservation": exact_preservation,
            })

            total_files += page_count
            total_text_pages += text_pages
            total_image_only_pages += image_only_pages
            total_sections += section_count
            total_characters += text_characters

    summary = {
        "stage": "SaT pre-split",
        "book_count": len(books),
        "books": books,
        "total_files": total_files,
        "total_text_pages": total_text_pages,
        "total_image_only_pages": total_image_only_pages,
        "total_sections": total_sections,
        "total_characters": total_characters,
        "exact_preservation_passed": (
            not failures
            and all(book["exact_preservation"] for book in books)
        ),
        "failures": failures,
        "uncertainties": uncertainties,
        "runtime_seconds": round(time.monotonic() - started, 3),
        "raw_sat_sentences_in_output": False,
        "excluded_subject": "Информатик",
        "grades": ["10rangi", "11rangi"],
    }
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    SUMMARY_FILE.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
