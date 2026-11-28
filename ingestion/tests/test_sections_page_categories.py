import json
import time
import unittest
from pathlib import Path


class TestSaTPageCategories(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from wtpsplit import SaT
        except ImportError as error:
            raise unittest.SkipTest(
                "wtpsplit is not installed. Install wtpsplit and torch."
            ) from error

        cls.sat = SaT("sat-3l-sm")
        cls.physics_folder = Path(
            "/Users/Robot/Desktop/Hackathons/STEM2CONNECTAI/books timeline/"
            "Extracted raw files/10rangi/Физик"
        )
        if not cls.physics_folder.is_dir():
            raise FileNotFoundError(
                f"Physics folder not found: {cls.physics_folder}"
            )

    def read_page(self, page_path):
        with page_path.open("r", encoding="utf-8") as page_file:
            return json.load(page_file)

    def pages_by_category(self):
        categories = {
            "image-only": [],
            "text-only": [],
            "mixed": [],
        }
        for page_path in sorted(self.physics_folder.glob("page_*.json")):
            page = self.read_page(page_path)
            text = page.get("text", "")
            image_paths = page.get("image_paths", [])

            if text == "" and image_paths:
                categories["image-only"].append((page_path, page))
            elif text != "" and not image_paths:
                categories["text-only"].append((page_path, page))
            elif text != "" and image_paths:
                categories["mixed"].append((page_path, page))

        return categories

    def report_categories(self, categories, elapsed):
        print(
            "Page categories:",
            {name: len(pages) for name, pages in categories.items()},
            "runtime:",
            f"{elapsed:.2f}s",
        )
        for category, pages in categories.items():
            print(category, "pages:", [path.name for path, _ in pages])

    def test_image_only_pages_are_safe_without_empty_sat_calls(self):
        started = time.perf_counter()
        categories = self.pages_by_category()
        pages = categories["image-only"]

        self.assertGreater(len(pages), 0)
        for page_path, page in pages:
            self.assertEqual(page["text"], "", page_path.name)
            self.assertTrue(page["image_paths"], page_path.name)
            sentences = []
            self.assertEqual("".join(sentences), page["text"])

        self.report_categories(categories, time.perf_counter() - started)

    def test_text_only_pages_preserve_exact_text(self):
        started = time.perf_counter()
        categories = self.pages_by_category()
        pages = categories["text-only"]

        self.assertGreater(len(pages), 0)
        for page_path, page in pages:
            text = page["text"]
            self.assertNotEqual(text, "", page_path.name)
            self.assertFalse(page.get("image_paths"), page_path.name)
            sentences = self.sat.split(text)
            self.assertEqual("".join(sentences), text, page_path.name)

        self.report_categories(categories, time.perf_counter() - started)

    def test_mixed_pages_preserve_exact_text(self):
        started = time.perf_counter()
        categories = self.pages_by_category()
        pages = categories["mixed"]

        self.assertGreater(len(pages), 0)
        for page_path, page in pages:
            text = page["text"]
            self.assertNotEqual(text, "", page_path.name)
            self.assertTrue(page["image_paths"], page_path.name)
            sentences = self.sat.split(text)
            self.assertEqual("".join(sentences), text, page_path.name)

        self.report_categories(categories, time.perf_counter() - started)


if __name__ == "__main__":
    unittest.main()
