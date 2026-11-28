import sys
import unittest
from pathlib import Path


TEST_DIR = Path(__file__).resolve().parent
PROJECT_FOLDER = TEST_DIR.parents[1]
sys.path.insert(0, str(PROJECT_FOLDER / "ingestion" / "stages"))

import make_sections


class TestSectionGeneration(unittest.TestCase):
    def test_zero_length_split_output_does_not_create_a_section(self):
        self.assertEqual(make_sections.build_sections("", [""], "page_001"), [])

    def test_nonempty_source_text_is_preserved_when_split_has_empty_fragment(self):
        text = "A nonempty sentence that must remain intact."
        sections = make_sections.build_sections(text, ["", text], "page_001")

        self.assertEqual([section["text"] for section in sections], [text])
        self.assertTrue(all(section["text"] for section in sections))
        self.assertEqual(
            "".join(section["text"] for section in sections),
            text,
        )


if __name__ == "__main__":
    unittest.main()
