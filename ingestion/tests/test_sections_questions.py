import json
import re
import time
import unittest
from pathlib import Path


PHYSICS_FOLDER = Path(
    "/Users/Robot/Desktop/Hackathons/STEM2CONNECTAI/"
    "books timeline/Extracted raw files/10rangi/Физик"
)


class TestSaTQuestionPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from wtpsplit import SaT
        except ImportError as error:
            raise unittest.SkipTest(
                "wtpsplit is not installed. Install wtpsplit and torch."
            ) from error

        cls.sat = SaT("sat-3l-sm")

    @staticmethod
    def read_physics_pages():
        pages = []
        for page_path in sorted(PHYSICS_FOLDER.glob("page_*.json")):
            with page_path.open("r", encoding="utf-8") as page_file:
                page = json.load(page_file)
            text = page.get("text", "")
            pages.append((page_path.name, text))
        return pages

    @classmethod
    def question_pages(cls):
        question_markers = re.compile(r"[?？]")
        pages = []
        for page_name, text in cls.read_physics_pages():
            if not text.strip():
                continue
            if question_markers.search(text):
                if not re.search(r"[.!。]\s*$", text.strip()):
                    pages.append((page_name, text))
        return pages

    def test_question_only_physics_page_preserves_text(self):
        started = time.perf_counter()
        pages = self.question_pages()

        self.assertGreater(len(pages), 0)
        for page_name, original_text in pages:
            with self.subTest(page=page_name):
                sentences = self.sat.split(original_text)
                self.assertTrue(
                    all(isinstance(sentence, str) for sentence in sentences),
                    f"{page_name}: every sentence must be a string",
                )
                self.assertEqual(
                    "".join(sentences),
                    original_text,
                    f"{page_name}: SaT changed the original text",
                )

        print(
            "Question-page SaT:",
            len(pages),
            "pages;",
            f"runtime={time.perf_counter() - started:.3f}s",
        )


if __name__ == "__main__":
    unittest.main()
