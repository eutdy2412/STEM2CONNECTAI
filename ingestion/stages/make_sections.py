import json
import sys
import time
from pathlib import Path


PROJECT_FOLDER = Path(__file__).resolve().parents[2]
RAW_FILES_FOLDER = PROJECT_FOLDER / "books timeline" / "Extracted raw files"
PAGE_FILE = RAW_FILES_FOLDER / "10rangi" / "Физик" / "page_023.json"
PHYSICS_DIR = PAGE_FILE.parent
OUTPUT_DIR = PROJECT_FOLDER / "ingestion" / "tests" / "output"
LEGACY_OUTPUT_FILE = OUTPUT_DIR / "page_023_sections.json"
PAGES_OUTPUT_DIR = OUTPUT_DIR / "pages"
MAX_SECTION_CHARS = 300
BUFFER_CHARS = 40
MIN_SECTION_CHARS = 40


def merge_short_sentences(sat_sentences):
    groups = []
    sentence_offset = 0
    sentence_number = 0

    while sentence_number < len(sat_sentences):
        sentence = sat_sentences[sentence_number]
        start_char = sentence_offset
        end_char = sentence_offset + len(sentence)
        sentence_number += 1

        while len(sentence) < MIN_SECTION_CHARS and sentence_number < len(sat_sentences):
            next_sentence = sat_sentences[sentence_number]
            sentence = sentence + next_sentence
            end_char = end_char + len(next_sentence)
            sentence_number += 1

        groups.append({
            "text": sentence,
            "start_char": start_char,
            "end_char": end_char,
        })
        sentence_offset = end_char

    if groups:
        if len(groups[-1]["text"]) < MIN_SECTION_CHARS:
            last_section = groups[-1]
            if len(groups) >= 2:
                previous_section = groups[-2]
                previous_section["text"] = (
                    previous_section["text"] + last_section["text"]
                )
                previous_section["end_char"] = last_section["end_char"]
                groups.pop()

    return groups


def build_sections(original_text, sat_sentences, page_id="page_023"):
    sections = []
    sentence_number = 1
    groups = merge_short_sentences(sat_sentences)

    for group in groups:
        sentence_start = group["start_char"]
        sentence_end = group["end_char"]
        sentence = original_text[sentence_start:sentence_end]

        if len(sentence) <= MAX_SECTION_CHARS:
            section = {
                "section_id": "%s_s%03d" % (page_id, sentence_number),
                "text": original_text[sentence_start:sentence_end],
                "start_char": sentence_start,
                "end_char": sentence_end,
                "overlap_chars": 0,
            }
            sections.append(section)
            sentence_number += 1
        else:
            midpoint = len(sentence) // 2
            first_end = min(sentence_end, sentence_start + midpoint + BUFFER_CHARS)
            second_start = max(sentence_start, sentence_start + midpoint - BUFFER_CHARS)

            first_section = {
                "section_id": "%s_s%03d" % (page_id, sentence_number),
                "text": original_text[sentence_start:first_end],
                "start_char": sentence_start,
                "end_char": first_end,
                "overlap_chars": first_end - second_start,
            }
            second_section = {
                "section_id": "%s_s%03d" % (page_id, sentence_number + 1),
                "text": original_text[second_start:sentence_end],
                "start_char": second_start,
                "end_char": sentence_end,
                "overlap_chars": first_end - second_start,
            }
            sections.append(first_section)
            sections.append(second_section)
            sentence_number += 2

    return sections


def create_output():
    from wtpsplit import SaT

    with PAGE_FILE.open("r", encoding="utf-8") as page_handle:
        page = json.load(page_handle)
    original_text = page["text"]
    sat_sentences = SaT("sat-3l-sm").split(original_text)
    sections = build_sections(original_text, sat_sentences, "page_023")

    output = {
        "page_file": str(PAGE_FILE),
        "original_text": original_text,
        "sections": sections,
        "max_section_chars": MAX_SECTION_CHARS,
        "buffer_chars": BUFFER_CHARS,
        "minimum_section_chars": MIN_SECTION_CHARS,
    }
    LEGACY_OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LEGACY_OUTPUT_FILE.open("w", encoding="utf-8") as output_handle:
        json.dump(output, output_handle, ensure_ascii=False, indent=2)
    return output


def process_pages(mode="page", page_file=PAGE_FILE, start_page=2, end_page=20):
    """Process page, chapter, or complete Physics book files in sorted order."""
    if mode == "page":
        page_files = [page_file]
    elif mode == "chapter":
        page_files = [
            path for path in sorted(PHYSICS_DIR.glob("page_*.json"))
            if start_page <= int(path.stem.split("_")[1]) <= end_page
        ]
    elif mode == "book":
        page_files = sorted(PHYSICS_DIR.glob("page_*.json"))
    else:
        raise ValueError("mode must be page, chapter, or book")

    from wtpsplit import SaT

    started = time.monotonic()
    sat = SaT("sat-3l-sm")
    PAGES_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    processed = []
    skipped = []
    text_chars = 0
    section_count = 0
    exact_text_preserved = True

    for path in page_files:
        page = json.loads(path.read_text(encoding="utf-8"))
        original_text = page.get("text", "")
        if not isinstance(original_text, str) or not original_text.strip():
            skipped.append({
                "page": path.name,
                "reason": "empty-text/image-only",
            })
            continue

        sat_sentences = sat.split(original_text)
        exact_join = "".join(sat_sentences) == original_text
        exact_text_preserved = exact_text_preserved and exact_join
        page_id = path.stem
        sections = build_sections(original_text, sat_sentences, page_id)
        output = {
            "page_file": str(path),
            "original_text": original_text,
            "sections": sections,
            "max_section_chars": MAX_SECTION_CHARS,
            "buffer_chars": BUFFER_CHARS,
            "minimum_section_chars": MIN_SECTION_CHARS,
        }
        output_path = PAGES_OUTPUT_DIR / ("%s_sections.json" % page_id)
        with output_path.open("w", encoding="utf-8") as handle:
            json.dump(output, handle, ensure_ascii=False, indent=2)
        processed.append(path.name)
        text_chars += len(original_text)
        section_count += len(sections)

    summary = {
        "mode": mode,
        "selected_page_range": (
            "page_%03d through page_%03d" % (start_page, end_page)
            if mode == "chapter"
            else None
        ),
        "available_page_files": len(page_files),
        "processed_text_pages": len(processed),
        "skipped_pages": skipped,
        "section_count": section_count,
        "original_text_chars": text_chars,
        "exact_text_preserved": exact_text_preserved,
        "runtime_seconds": round(time.monotonic() - started, 3),
        "raw_sat_sentences_in_output": False,
    }
    summary_path = OUTPUT_DIR / ("%s_summary.json" % mode)
    with summary_path.open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
    return summary


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("page", "chapter", "book"):
        mode = sys.argv.pop(1)
        if mode == "page":
            print(json.dumps(process_pages("page", PAGE_FILE), ensure_ascii=False))
        elif mode == "chapter":
            print(json.dumps(
                process_pages("chapter", start_page=2, end_page=20),
                ensure_ascii=False,
            ))
        else:
            print(json.dumps(process_pages("book"), ensure_ascii=False))
