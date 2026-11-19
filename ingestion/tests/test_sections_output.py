import json
import sys
import time
import unittest
from pathlib import Path


PAGE_FILE = Path(
    "/Users/Robot/Desktop/Hackathons/STEM2CONNECTAI/"
    "books timeline/Extracted raw files/10rangi/Физик/page_023.json"
)
PHYSICS_DIR = PAGE_FILE.parent
TEST_DIR = Path(__file__).parent
OUTPUT_DIR = TEST_DIR / "output"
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

        groups.append(
            {
                "text": sentence,
                "start_char": start_char,
                "end_char": end_char,
            }
        )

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

        sentence_start = sentence_end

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


class TestSectionsOutput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            create_output()
        except ImportError as error:
            raise unittest.SkipTest(
                "wtpsplit is not installed. Install wtpsplit and torch."
            ) from error
        with LEGACY_OUTPUT_FILE.open("r", encoding="utf-8") as output_handle:
            cls.output = json.load(output_handle)

    def test_json_exists_and_has_required_fields(self):
        self.assertTrue(LEGACY_OUTPUT_FILE.exists())
        required_fields = [
            "page_file",
            "original_text",
            "sections",
            "max_section_chars",
            "buffer_chars",
            "minimum_section_chars",
        ]
        for field in required_fields:
            self.assertIn(field, self.output)

    def test_sat_sentences_preserve_text_exactly(self):
        page = json.loads(PAGE_FILE.read_text(encoding="utf-8"))
        from wtpsplit import SaT
        sat_sentences = SaT("sat-3l-sm").split(page["text"])
        self.assertEqual("".join(sat_sentences), page["text"])

    def test_section_offsets_and_lengths(self):
        for section in self.output["sections"]:
            start = section["start_char"]
            end = section["end_char"]
            self.assertLessEqual(len(section["text"]), MAX_SECTION_CHARS)
            self.assertEqual(self.output["original_text"][start:end], section["text"])
            if len(section["text"]) <= MAX_SECTION_CHARS:
                self.assertEqual(section["overlap_chars"], 0)

    def test_long_sentence_makes_exactly_two_overlapping_sections(self):
        long_sentence = "a" * 350
        sections = build_sections(long_sentence, [long_sentence])
        self.assertEqual(len(sections), 2)
        overlap_chars = sections[0]["overlap_chars"]
        self.assertEqual(overlap_chars, 2 * BUFFER_CHARS)
        self.assertEqual(sections[1]["overlap_chars"], overlap_chars)
        self.assertEqual(
            sections[0]["text"][-overlap_chars:],
            sections[1]["text"][:overlap_chars],
        )
        self.assertEqual(
            sections[0]["text"] + sections[1]["text"][overlap_chars:],
            long_sentence,
        )

    def test_overlap_only_belongs_to_one_long_sentence(self):
        overlapping_sections = []
        for section in self.output["sections"]:
            if section["overlap_chars"] > 0:
                overlapping_sections.append(section)
        self.assertEqual(len(overlapping_sections) % 2, 0)
        for index in range(0, len(overlapping_sections), 2):
            first = overlapping_sections[index]
            second = overlapping_sections[index + 1]
            self.assertEqual(
                first["end_char"] - second["start_char"],
                first["overlap_chars"],
            )

    def test_short_sat_fragments_are_merged_forward(self):
        sentences = ["4. ", "45° налуутай уулын оройгоос тест.", "Унах."]
        sections = build_sections("".join(sentences), sentences)
        self.assertNotEqual(sections[0]["text"], "4. ")
        self.assertGreaterEqual(len(sections[0]["text"]), MIN_SECTION_CHARS)

    def test_short_final_fragment_is_merged_backward(self):
        sentences = ["45° налуутай уулын оройгоос тест.", "Унах үеийн хурдыг ол."]
        sections = build_sections("".join(sentences), sentences)
        self.assertEqual(len(sections), 1)
        self.assertTrue(sections[0]["text"].endswith("Унах үеийн хурдыг ол."))

    def test_page_023_exact_preservation(self):
        summary = process_pages("page", PAGE_FILE)
        self.assertTrue(summary["exact_text_preserved"])
        output_path = PAGES_OUTPUT_DIR / "page_023_sections.json"
        self.assertTrue(output_path.exists())
        output = json.loads(output_path.read_text(encoding="utf-8"))
        page = json.loads(PAGE_FILE.read_text(encoding="utf-8"))
        self.assertEqual(output["original_text"], page["text"])

    def test_chapter_processing(self):
        summary = process_pages("chapter", start_page=2, end_page=20)
        self.assertEqual(summary["available_page_files"], 19)
        self.assertEqual(summary["processed_text_pages"], 18)
        self.assertEqual(
            [item["page"] for item in summary["skipped_pages"]],
            ["page_004.json"],
        )
        self.assertTrue(summary["exact_text_preserved"])
        for page_name in ["page_002", "page_003", "page_020"]:
            self.assertTrue(
                (PAGES_OUTPUT_DIR / ("%s_sections.json" % page_name)).exists()
            )
        self.assertFalse(
            (PAGES_OUTPUT_DIR / "page_004_sections.json").exists()
        )

    def test_complete_physics_book_no_text_loss(self):
        summary = process_pages("book")
        available = sorted(PHYSICS_DIR.glob("page_*.json"))
        self.assertEqual(summary["available_page_files"], len(available))
        self.assertEqual(len(summary["skipped_pages"]), 3)
        self.assertTrue(summary["exact_text_preserved"])
        for path in PAGES_OUTPUT_DIR.glob("*_sections.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotIn("sat_sentences", data)
            for section in data["sections"]:
                start = section["start_char"]
                end = section["end_char"]
                self.assertLessEqual(len(section["text"]), MAX_SECTION_CHARS)
                self.assertEqual(
                    data["original_text"][start:end],
                    section["text"],
                )


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("page", "chapter", "book"):
        mode = sys.argv.pop(1)
        if mode == "page":
            print(json.dumps(process_pages("page", PAGE_FILE), ensure_ascii=False))
        elif mode == "chapter":
            print(json.dumps(process_pages("chapter", start_page=2, end_page=20), ensure_ascii=False))
        else:
            print(json.dumps(process_pages("book"), ensure_ascii=False))
    else:
        unittest.main(verbosity=2)
