import argparse
import json
import time
from pathlib import Path


PROJECT_FOLDER = Path(__file__).resolve().parents[2]
RAW_FILES_FOLDER = PROJECT_FOLDER / "books timeline" / "Extracted raw files"
OUTPUT_FOLDER = PROJECT_FOLDER / "books timeline" / "SaT filtered files"
MAX_SECTION_CHARS = 300
BUFFER_CHARS = 40
MIN_SECTION_CHARS = 40
MODEL_NAME = "sat-3l-sm"


def merge_short_sentences(sat_sentences):
    groups = []
    sentence_offset = 0
    sentence_number = 0

    while sentence_number < len(sat_sentences):
        sentence = sat_sentences[sentence_number]
        start_char = sentence_offset
        end_char = start_char + len(sentence)
        sentence_number += 1

        while len(sentence) < MIN_SECTION_CHARS and sentence_number < len(sat_sentences):
            next_sentence = sat_sentences[sentence_number]
            sentence += next_sentence
            end_char += len(next_sentence)
            sentence_number += 1

        groups.append({
            "text": sentence,
            "start_char": start_char,
            "end_char": end_char,
        })
        sentence_offset = end_char

    if len(groups) >= 2 and len(groups[-1]["text"]) < MIN_SECTION_CHARS:
        last_section = groups[-1]
        previous_section = groups[-2]
        previous_section["text"] += last_section["text"]
        previous_section["end_char"] = last_section["end_char"]
        groups.pop()

    return groups


def build_sections(original_text, sat_sentences, page_id):
    sections = []
    section_number = 1

    for group in merge_short_sentences(sat_sentences):
        start_char = group["start_char"]
        end_char = group["end_char"]
        sentence = original_text[start_char:end_char]

        if start_char == end_char:
            continue

        if len(sentence) <= MAX_SECTION_CHARS:
            sections.append({
                "section_id": f"{page_id}_s{section_number:03d}",
                "text": sentence,
                "start_char": start_char,
                "end_char": end_char,
                "overlap_chars": 0,
            })
            section_number += 1
        else:
            chunk_start = start_char
            while chunk_start < end_char:
                chunk_end = min(end_char, chunk_start + MAX_SECTION_CHARS)
                overlap = BUFFER_CHARS if chunk_start > start_char else 0
                sections.append({
                    "section_id": f"{page_id}_s{section_number:03d}",
                    "text": original_text[chunk_start:chunk_end],
                    "start_char": chunk_start,
                    "end_char": chunk_end,
                    "overlap_chars": overlap,
                })
                section_number += 1
                if chunk_end >= end_char:
                    break
                chunk_start = chunk_end - BUFFER_CHARS

    return sections


def valid_existing_output(output_path, raw_text):
    if not output_path.exists():
        return False
    try:
        output = json.loads(output_path.read_text(encoding="utf-8"))
        if output.get("original_text") != raw_text:
            return False
        if "sat_sentences" in output:
            return False
        sections = output.get("sections")
        if not isinstance(sections, list) or not sections:
            return False

        for index, section in enumerate(sections, start=1):
            if section.get("section_id") != f"{output_path.stem}_s{index:03d}".replace("_sections", ""):
                return False
            start = section.get("start_char")
            end = section.get("end_char")
            text = section.get("text")
            overlap = section.get("overlap_chars")
            if not isinstance(start, int) or not isinstance(end, int):
                return False
            if not isinstance(text, str) or text != raw_text[start:end]:
                return False
            if not isinstance(overlap, int) or len(text) > MAX_SECTION_CHARS:
                return False
            if overlap not in (0, BUFFER_CHARS):
                return False

        return True
    except (json.JSONDecodeError, UnicodeDecodeError, OSError, KeyError, TypeError):
        return False


def page_is_selected(raw_path, grade, mode, start_page, end_page):
    if grade not in ("10rangi", "11rangi"):
        return False
    if raw_path.parent.name == "Информатикийн" or "Информатик" in raw_path.parent.name:
        return False
    if grade == "10rangi" and raw_path.parent.name == "Нийгэм судлал" and raw_path.name == "page_500.json":
        return False
    if mode in ("page", "chapter"):
        number = int(raw_path.stem.split("_")[1])
        if mode == "page":
            return number == 23
        return start_page <= number <= end_page
    return True


def get_page_files(mode, start_page, end_page):
    files = []
    for grade_dir in sorted(RAW_FILES_FOLDER.glob("*rangi")):
        if grade_dir.name not in ("10rangi", "11rangi"):
            continue
        for subject_dir in sorted(grade_dir.iterdir()):
            if not subject_dir.is_dir():
                continue
            if "Информатик" in subject_dir.name:
                continue
            for raw_path in sorted(subject_dir.glob("page_*.json")):
                if page_is_selected(raw_path, grade_dir.name, mode, start_page, end_page):
                    files.append(raw_path)
    return files


def empty_summary():
    return {
        "available_pages": 0,
        "text_pages": 0,
        "skipped_pages": 0,
        "sections": 0,
        "characters": 0,
        "exact_text_preservation_failures": [],
    }


def process(mode="all", start_page=2, end_page=20):
    started = time.monotonic()
    from wtpsplit import SaT

    sat = SaT(MODEL_NAME)
    page_files = get_page_files(mode, start_page, end_page)
    overall = empty_summary()
    grades = {}
    subjects = {}
    resumed = 0
    processed = 0
    skipped_details = []

    for raw_path in page_files:
        grade_dir = raw_path.parents[1].name
        subject = raw_path.parent.name
        key_grade = grade_dir
        key_subject = f"{grade_dir}/{subject}"
        grades.setdefault(key_grade, empty_summary())
        subjects.setdefault(key_subject, empty_summary())
        grade_count = grades[key_grade]
        subject_count = subjects[key_subject]

        overall["available_pages"] += 1
        grade_count["available_pages"] += 1
        subject_count["available_pages"] += 1

        page = json.loads(raw_path.read_text(encoding="utf-8"))
        original_text = page.get("text", "")
        if not isinstance(original_text, str) or not original_text.strip():
            reason = "empty-text/image-only"
            if grade_dir == "10rangi" and subject == "Нийгэм судлал" and raw_path.name == "page_500.json":
                reason = "false-page-500"
            skipped = {
                "grade": grade_dir,
                "subject": subject,
                "page": raw_path.name,
                "reason": reason,
            }
            skipped_details.append(skipped)
            overall["skipped_pages"] += 1
            grade_count["skipped_pages"] += 1
            subject_count["skipped_pages"] += 1
            continue

        output_dir = OUTPUT_FOLDER / grade_dir / subject
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / raw_path.name
        if valid_existing_output(output_path, original_text):
            resumed += 1
            text_count = len(original_text)
            try:
                existing = json.loads(output_path.read_text(encoding="utf-8"))
                section_count = len(existing["sections"])
            except (json.JSONDecodeError, OSError, KeyError, TypeError):
                section_count = 0
        else:
            sat_sentences = sat.split(original_text)
            exact_join = "".join(sat_sentences) == original_text
            page_id = raw_path.stem
            sections = build_sections(original_text, sat_sentences, page_id)
            output = {
                "page_file": str(raw_path),
                "grade": grade_dir,
                "subject": subject,
                "page_index": page.get("page_index"),
                "original_text": original_text,
                "sections": sections,
                "max_section_chars": MAX_SECTION_CHARS,
                "buffer_chars": BUFFER_CHARS,
                "minimum_section_chars": MIN_SECTION_CHARS,
                "sat_model": MODEL_NAME,
            }
            with output_path.open("w", encoding="utf-8") as handle:
                json.dump(output, handle, ensure_ascii=False, indent=2)
            processed += 1
            text_count = len(original_text)
            section_count = len(sections)
            if not exact_join:
                failure = f"{grade_dir}/{subject}/{raw_path.name}"
                overall["exact_text_preservation_failures"].append(failure)
                grade_count["exact_text_preservation_failures"].append(failure)
                subject_count["exact_text_preservation_failures"].append(failure)

            for section in sections:
                if section["text"] != original_text[section["start_char"]:section["end_char"]]:
                    failure = f"{grade_dir}/{subject}/{raw_path.name}"
                    if failure not in overall["exact_text_preservation_failures"]:
                        overall["exact_text_preservation_failures"].append(failure)
                    if failure not in grade_count["exact_text_preservation_failures"]:
                        grade_count["exact_text_preservation_failures"].append(failure)
                    if failure not in subject_count["exact_text_preservation_failures"]:
                        subject_count["exact_text_preservation_failures"].append(failure)

        overall["text_pages"] += 1
        grade_count["text_pages"] += 1
        subject_count["text_pages"] += 1
        overall["sections"] += section_count
        grade_count["sections"] += section_count
        subject_count["sections"] += section_count
        overall["characters"] += text_count
        grade_count["characters"] += text_count
        subject_count["characters"] += text_count

    summary = {
        "mode": mode,
        "model": MODEL_NAME,
        "selected_page_range": (
            f"page_{start_page:03d} through page_{end_page:03d}"
            if mode == "chapter"
            else "page_023" if mode == "page"
            else "all"
        ),
        "overall": overall,
        "grades": grades,
        "subjects": subjects,
        "processed_text_pages": processed,
        "resumed_valid_pages": resumed,
        "skipped": skipped_details,
        "raw_sat_sentences_in_output": False,
        "runtime_seconds": round(time.monotonic() - started, 3),
    }
    OUTPUT_FOLDER.mkdir(parents=True, exist_ok=True)
    summary_path = OUTPUT_FOLDER / "sat_summary.json"
    with summary_path.open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)

    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("page", "chapter", "all"))
    parser.add_argument("--start", type=int, default=2)
    parser.add_argument("--end", type=int, default=20)
    args = parser.parse_args()
    print(json.dumps(process(args.mode, args.start, args.end), ensure_ascii=False))


if __name__ == "__main__":
    main()
