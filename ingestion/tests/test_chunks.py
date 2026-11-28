import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


TEST_DIR = Path(__file__).resolve().parent
PROJECT_FOLDER = TEST_DIR.parents[1]
sys.path.insert(0, str(PROJECT_FOLDER / "ingestion" / "stages"))

import build_chunks
from chunking_policy import MAX_CHUNK_CHARS


RAW_PAGE_FOLDER = PROJECT_FOLDER / "books timeline" / "Extracted raw files"
SECTION_FOLDER = PROJECT_FOLDER / "ingestion" / "data" / "sections"
BOOK_TIMELINE = PROJECT_FOLDER / "books timeline"


class TestChunkAssembly(unittest.TestCase):
    def setUp(self):
        self.page = {
            "grade": "10",
            "subject": "Физик",
            "book_id": "258",
            "page_index": 23,
            "page_link": "https://medle.mn/mobiletextbook/readContent/10/258",
            "text": "First sentence. Second sentence.",
            "image_urls": ["https://example.test/one.png"],
            "image_paths": ["books/10rangi/Физик/023_01.png"],
        }
        self.sections = [
            {
                "section_id": "page_023_s001",
                "text": "First sentence.",
                "start_char": 0,
                "end_char": 15,
                "overlap_chars": 0,
            },
            {
                "section_id": "page_023_s002",
                "text": " Second sentence.",
                "start_char": 15,
                "end_char": 32,
                "overlap_chars": 0,
            },
        ]

    def test_deterministic_id_and_preserved_text(self):
        self.assertEqual(
            build_chunks.deterministic_chunk_id({"a": 1, "b": [2, 3]}),
            build_chunks.deterministic_chunk_id({"b": [2, 3], "a": 1}),
        )
        preserved = build_chunks.preserve_sections(self.page["text"], self.sections)
        self.assertEqual(
            preserved[0]["text"],
            self.page["text"][preserved[0]["start_char"]:preserved[0]["end_char"]],
        )

    def test_invalid_section_offsets_preserve_text_and_become_unavailable(self):
        source_text = "source text"
        section = {
            "section_id": "page_023_s001",
            "text": "preserved section text",
            "start_char": -1,
            "end_char": 7,
        }
        preserved = build_chunks.preserve_sections(source_text, [section])[0]
        self.assertEqual(preserved["text"], "preserved section text")
        self.assertIsNone(preserved["start_char"])
        self.assertIsNone(preserved["end_char"])

        too_long = dict(section, start_char=1, end_char=len(source_text) + 1)
        preserved_too_long = build_chunks.preserve_sections(source_text, [too_long])[0]
        self.assertEqual(preserved_too_long["text"], "preserved section text")
        self.assertIsNone(preserved_too_long["start_char"])
        self.assertIsNone(preserved_too_long["end_char"])

    def test_section_text_assembly_trims_only_overlapping_source_spans(self):
        overlapping = [
            {"text": "abcdefg", "start_char": 0, "end_char": 7},
            {"text": "fghij", "start_char": 5, "end_char": 10},
        ]
        self.assertEqual(build_chunks.assemble_section_text(overlapping), "abcdefghij")

        reversed_overlapping = [
            {"text": "fghij", "start_char": 5, "end_char": 10},
            {"text": "abcdefg", "start_char": 0, "end_char": 7},
        ]
        self.assertEqual(
            build_chunks.assemble_section_text(reversed_overlapping),
            "abcdefghij",
        )

        contiguous = [
            {"text": "abc", "start_char": 0, "end_char": 3},
            {"text": "def", "start_char": 3, "end_char": 6},
        ]
        self.assertEqual(build_chunks.assemble_section_text(contiguous), "abcdef")

        with_gap = [
            {"text": "abc", "start_char": 0, "end_char": 3},
            {"text": "ghi", "start_char": 6, "end_char": 9},
        ]
        self.assertEqual(build_chunks.assemble_section_text(with_gap), "abcghi")

    def test_section_text_assembly_uses_verified_overlap_when_offsets_are_missing(self):
        sections = [
            {"text": "abcdefg"},
            {"text": "fghij", "overlap_chars": 2},
            {"text": "xyz", "overlap_chars": 2},
        ]
        self.assertEqual(
            build_chunks.assemble_section_text(sections),
            "abcdefghijxyz",
        )

    def test_section_text_assembly_tracks_offsets_across_missing_offsets(self):
        sections = [
            {"text": "abcdefg", "start_char": 0, "end_char": 7},
            {"text": "fghij", "overlap_chars": 2},
            {"text": "fghij", "start_char": 5, "end_char": 10},
        ]
        self.assertEqual(build_chunks.assemble_section_text(sections), "abcdefghij")

    def test_mixed_offsets_preserve_input_order_when_source_order_is_unknown(self):
        sections = [
            {"text": "fghij", "start_char": 5, "end_char": 10},
            {"text": "XYZ"},
            {"text": "abcdefg", "start_char": 0, "end_char": 7},
            {"text": "123"},
        ]
        self.assertEqual(
            build_chunks.assemble_section_text(sections),
            "abcdefghijXYZ123",
        )

    def test_real_sat_page_can_be_assembled_by_section_ids(self):
        boundary = {
            "page_id": "page_023",
            "grade": "10",
            "subject": "Физик",
            "section_ids": ["page_023_s001", "page_023_s002"],
            "include_all_images": True,
        }
        chunks = build_chunks.assemble_boundary_document(
            boundary,
            "page_023.json",
            SECTION_FOLDER,
            RAW_PAGE_FOLDER,
            PROJECT_FOLDER,
        )
        self.assertEqual(len(chunks), 1)
        chunk = chunks[0]
        self.assertTrue(chunk["chunk_id"].startswith("chunk-"))
        self.assertEqual(chunk["grade"], "10")
        self.assertEqual(chunk["subject"], "Физик")
        self.assertEqual(chunk["page_start"], 23)
        self.assertEqual(chunk["section_ids"][0], "page_023_s001")
        self.assertEqual(len(chunk["image_ids"]), 6)
        self.assertEqual(
            len(chunk["image_paths"]),
            6,
        )

    def test_coverage_rejects_duplication_missing_and_gaps(self):
        one = dict(self.sections[0])
        two = dict(self.sections[1])
        build_chunks.validate_source_coverage(
            self.page["text"], [one, two],
            [{"section_ids": ["page_023_s001", "page_023_s002"]}],
        )

        with self.assertRaises(ValueError):
            build_chunks.validate_source_coverage(
                self.page["text"], [one, two],
                [{"section_ids": ["page_023_s001", "page_023_s001"]}],
            )

        with self.assertRaises(ValueError):
            build_chunks.validate_source_coverage(
                self.page["text"], [one, two],
                [{"section_ids": ["page_023_s001"]}],
            )

    def test_image_only_chunk_and_shared_image(self):
        boundary = {
            "page_id": "page_023",
            "grade": "10",
            "subject": "Физик",
            "section_ids": [],
            "include_all_images": True,
        }
        chunk = build_chunks.assemble_boundary_document(
            boundary,
            "page_023.json",
            SECTION_FOLDER,
            RAW_PAGE_FOLDER,
            PROJECT_FOLDER,
        )[0]
        self.assertEqual(chunk["section_ids"], [])
        self.assertEqual(chunk["text"], "")
        self.assertEqual(len(chunk["image_ids"]), 6)

        boundary["page_id"] = "page_023"
        chunk_again = build_chunks.assemble_boundary_document(
            boundary,
            "page_023.json",
            SECTION_FOLDER,
            RAW_PAGE_FOLDER,
            PROJECT_FOLDER,
        )[0]
        self.assertEqual(chunk["chunk_id"], chunk_again["chunk_id"])

    def test_empty_section_without_images_does_not_create_chunk(self):
        empty_section = {
            "section_id": "page_023_s001",
            "text": "",
            "start_char": 0,
            "end_char": 0,
            "overlap_chars": 0,
        }
        boundary = {
            "page_id": "page_023",
            "section_ids": ["page_023_s001"],
        }
        with patch.object(
            build_chunks, "load_page", return_value=(dict(self.page, text=""), None)
        ), patch.object(
            build_chunks, "load_sections", return_value=[empty_section]
        ):
            chunks = build_chunks.assemble_boundary_document(
                boundary,
                "page_023.json",
                SECTION_FOLDER,
                RAW_PAGE_FOLDER,
                PROJECT_FOLDER,
            )

        self.assertEqual(chunks, [])

    def test_real_gemini_boundary_sample_integration(self):
        boundary_path = (
            BOOK_TIMELINE / "Boundary files" / "10rangi" / "Физик" / "page_005.json"
        )
        sat_path = (
            BOOK_TIMELINE / "SaT filtered files" / "10rangi" / "Физик" / "page_005.json"
        )
        raw_path = (
            BOOK_TIMELINE / "Extracted raw files" / "10rangi" / "Физик" / "page_005.json"
        )
        boundary = json.loads(boundary_path.read_text(encoding="utf-8"))
        sat_page = json.loads(sat_path.read_text(encoding="utf-8"))
        raw_page = json.loads(raw_path.read_text(encoding="utf-8"))

        chunks = build_chunks.assemble_boundary_document(
            boundary,
            boundary_path.name,
            SECTION_FOLDER,
            RAW_PAGE_FOLDER,
            PROJECT_FOLDER,
        )

        source_sections = sat_page["sections"]
        source_ids = [section["section_id"] for section in source_sections]
        chunk_section_ids = [
            section_id for chunk in chunks for section_id in chunk["section_ids"]
        ]
        self.assertEqual(chunk_section_ids, source_ids)
        self.assertEqual(len(chunk_section_ids), len(set(chunk_section_ids)))
        self.assertTrue(
            all(
                section["text"] == raw_page["text"][section["start_char"]:section["end_char"]]
                for section in source_sections
            )
        )
        self.assertTrue(sat_page["original_text"] == raw_page["text"])
        self.assertEqual(len(chunks), 4)
        self.assertEqual(
            [chunk["section_ids"] for chunk in chunks],
            [
                ["page_005_s001", "page_005_s002"],
                ["page_005_s003", "page_005_s004"],
                ["page_005_s005"],
                ["page_005_s006"],
            ],
        )
        source_by_id = {section["section_id"]: section for section in source_sections}

        def expected_text(section_ids):
            intervals = sorted(
                (source_by_id[section_id]["start_char"],
                 source_by_id[section_id]["end_char"])
                for section_id in section_ids
            )
            pieces = []
            covered_end = None
            for start, end in intervals:
                pieces.append(raw_page["text"][max(start, covered_end or start):end])
                covered_end = max(covered_end or end, end)
            return "".join(pieces)

        independently_expected = [expected_text(chunk["section_ids"]) for chunk in chunks]
        self.assertEqual([chunk["text"] for chunk in chunks], independently_expected)
        self.assertEqual("".join(independently_expected), raw_page["text"])
        self.assertEqual(chunks[0]["image_ids"], ["page_005_i01"])
        self.assertEqual(chunks[1]["image_ids"], ["page_005_i01"])
        self.assertEqual(chunks[0]["image_paths"], raw_page["image_paths"])
        self.assertEqual(chunks[1]["image_paths"], raw_page["image_paths"])
        self.assertEqual(chunks[2]["image_ids"], [])
        self.assertEqual(chunks[3]["image_ids"], [])
        self.assertEqual(chunks[2]["image_paths"], [])
        self.assertEqual(chunks[3]["image_paths"], [])

    def test_gemini_chunks_are_capped_between_sections(self):
        sections = [
            {"section_id": f"page_023_s00{index}", "text": "x" * 800}
            for index in range(1, 4)
        ]
        boundary = {
            "boundaries": [],
            "images": [],
            "standalone_image_sections": [],
        }

        specs = build_chunks.build_gemini_specs(
            boundary,
            "page_023.json",
            sections,
            {"image_ids": [], "image_paths": []},
        )

        self.assertEqual(
            [spec["section_ids"] for spec in specs],
            [
                ["page_023_s001"],
                ["page_023_s002"],
                ["page_023_s003"],
            ],
        )
        self.assertTrue(
            all(
                sum(len(section["text"]) for section in sections
                    if section["section_id"] in spec["section_ids"])
                <= MAX_CHUNK_CHARS
                for spec in specs
            )
        )

    def test_deterministic_fallback_emits_unassigned_images_as_image_only_chunks(self):
        boundary = {
            "grade": "10",
            "subject": "Физик",
            "page_index": 23,
            "processing_status": "fallback",
            "fallback_used": True,
            "fallback_reason": "model_output_validation_failed",
            "failure": {
                "category": "model_output_validation_failed",
                "failure": "model_output_validation_failed",
            },
            "boundaries": ["page_023_s001"],
            "images": [{"image_id": "page_023_i01", "section_ids": []}],
            "standalone_image_sections": [],
        }

        with patch.object(build_chunks, "load_page", return_value=(self.page, None)), patch.object(
            build_chunks, "load_sections", return_value=self.sections
        ):
            chunks = build_chunks.assemble_boundary_document(
                boundary,
                "page_023.json",
                SECTION_FOLDER,
                RAW_PAGE_FOLDER,
                PROJECT_FOLDER,
            )

        self.assertEqual(
            [section_id for chunk in chunks for section_id in chunk["section_ids"]],
            ["page_023_s001", "page_023_s002"],
        )
        image_chunks = [chunk for chunk in chunks if chunk["image_ids"]]
        self.assertEqual(len(image_chunks), 1)
        self.assertEqual(image_chunks[0]["section_ids"], [])
        self.assertEqual(image_chunks[0]["text"], "")
        self.assertEqual(image_chunks[0]["image_ids"], ["page_023_i01"])
        self.assertEqual(
            image_chunks[0]["image_paths"],
            ["books/10rangi/Физик/023_01.png"],
        )

    def test_non_deterministic_fallback_remains_blocked(self):
        boundary = {
            "grade": "10",
            "subject": "Физик",
            "page_index": 23,
            "processing_status": "fallback",
            "fallback_used": True,
            "fallback_reason": "timeout",
            "failure": {"category": "timeout", "failure": "timeout"},
            "boundaries": ["page_023_s001"],
            "images": [{"image_id": "page_023_i01", "section_ids": []}],
            "standalone_image_sections": [],
        }

        with self.assertRaisesRegex(ValueError, "validated deterministic fallback"):
            build_chunks.build_gemini_specs(
                boundary,
                "page_023.json",
                self.sections,
                self.page,
            )

    def test_fallback_preserves_manifest_custom_image_ids(self):
        page = dict(self.page, image_ids=["custom-image-id"])
        boundary = {
            "grade": "10",
            "subject": "Физик",
            "page_index": 23,
            "processing_status": "fallback",
            "fallback_used": True,
            "fallback_reason": "model_output_validation_failed",
            "failure": {
                "category": "model_output_validation_failed",
                "failure": "model_output_validation_failed",
            },
            "boundaries": ["page_023_s001"],
            "images": [{"image_id": "custom-image-id", "section_ids": []}],
            "standalone_image_sections": [],
        }

        specs = build_chunks.build_gemini_specs(
            boundary,
            "page_023.json",
            self.sections,
            page,
        )

        self.assertEqual(specs[-1]["_assigned_image_ids"], ["custom-image-id"])
        self.assertEqual(
            specs[-1]["_resolved_image_paths"],
            {"custom-image-id": "books/10rangi/Физик/023_01.png"},
        )

    def test_fallback_image_record_rejects_extra_keys(self):
        boundary = {
            "grade": "10",
            "subject": "Физик",
            "page_index": 23,
            "processing_status": "fallback",
            "fallback_used": True,
            "fallback_reason": "model_output_validation_failed",
            "failure": {
                "category": "model_output_validation_failed",
                "failure": "model_output_validation_failed",
            },
            "boundaries": ["page_023_s001"],
            "images": [
                {
                    "image_id": "page_023_i01",
                    "section_ids": [],
                    "note": "unexpected",
                }
            ],
            "standalone_image_sections": [],
        }

        with self.assertRaisesRegex(ValueError, "invalid image record"):
            build_chunks.build_gemini_specs(
                boundary,
                "page_023.json",
                self.sections,
                self.page,
            )

    def test_oversized_source_section_is_preserved_and_warned(self):
        source_text = "x" * (MAX_CHUNK_CHARS + 1)
        page = dict(
            self.page,
            text=source_text,
            image_urls=[],
            image_paths=[],
        )
        sections = [
            {
                "section_id": "page_023_s001",
                "text": source_text,
                "start_char": 0,
                "end_char": len(source_text),
            }
        ]
        boundary = {
            "page_id": "page_023",
            "boundaries": [],
            "images": [],
            "standalone_image_sections": [],
        }

        with patch.object(build_chunks, "load_page", return_value=(page, None)), patch.object(
            build_chunks, "load_sections", return_value=sections
        ):
            with self.assertWarnsRegex(
                RuntimeWarning,
                f"exceeding the {MAX_CHUNK_CHARS}-character chunk limit",
            ):
                chunks = build_chunks.assemble_boundary_document(
                    boundary,
                    "page_023.json",
                    SECTION_FOLDER,
                    RAW_PAGE_FOLDER,
                    PROJECT_FOLDER,
                )

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0]["text"], source_text)
        self.assertEqual(chunks[0]["section_ids"], ["page_023_s001"])


if __name__ == "__main__":
    unittest.main()
