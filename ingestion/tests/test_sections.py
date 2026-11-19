import json
import unittest
from pathlib import Path


class TestSaTMongolianSplitter(unittest.TestCase):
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
            "/Users/Robot/Desktop/Hackathons/STEM2CONNECTAI/"
            "books timeline/Extracted raw files/10rangi/Физик"
        )

    def read_page_text(self, page_path):
        with page_path.open("r", encoding="utf-8") as page_file:
            page = json.load(page_file)
        return page["text"]

    def test_one_real_page_json_is_split_without_losing_text(self):
        page_path = self.physics_folder / "page_002.json"
        text = self.read_page_text(page_path)
        sentences = self.sat.split(text)

        self.assertGreaterEqual(len(sentences), 2)
        self.assertEqual("".join(sentences), text)
        self.assertTrue(all(isinstance(sentence, str) for sentence in sentences))

    def test_two_real_physics_pages_preserve_text(self):
        page_names = ["page_002.json", "page_011.json"]

        for page_name in page_names:
            page_path = self.physics_folder / page_name
            text = self.read_page_text(page_path)
            sentences = self.sat.split(text)

            self.assertGreaterEqual(len(sentences), 1)
            self.assertEqual("".join(sentences), text)

    def test_small_physics_folder_preserves_text(self):
        page_paths = sorted(self.physics_folder.glob("page_*.json"))[:10]
        checked_page_count = 0

        for page_path in page_paths:
            text = self.read_page_text(page_path)
            if text == "":
                continue

            sentences = self.sat.split(text)
            checked_page_count += 1

            self.assertEqual("".join(sentences), text)

        self.assertGreaterEqual(checked_page_count, 1)

    def test_complete_physics_subject_preserves_text(self):
        page_paths = sorted(self.physics_folder.glob("page_*.json"))
        checked_page_count = 0
        empty_page_count = 0
        failed_pages = []

        for page_path in page_paths:
            text = self.read_page_text(page_path)
            if text == "":
                empty_page_count += 1
                continue

            sentences = self.sat.split(text)
            checked_page_count += 1

            if "".join(sentences) != text:
                failed_pages.append(page_path.name)

        self.assertEqual(failed_pages, [])
        self.assertGreater(checked_page_count, 0)
        print(
            "Physics check:",
            checked_page_count,
            "text pages;",
            empty_page_count,
            "empty pages;",
            len(page_paths),
            "total.",
        )

    def test_mongolian_text_is_split_into_sentences(self):
        text = (
            "Монгол Улс нь дотооддоо олон үндэстэнтэй. "
            "Физикийн хичээлээр хөдөлгөөнийг судална."
        )

        sentences = self.sat.split(text)

        self.assertEqual(len(sentences), 2)
        self.assertEqual(
            sentences,
            [
                "Монгол Улс нь дотооддоо олон үндэстэнтэй. ",
                "Физикийн хичээлээр хөдөлгөөнийг судална.",
            ],
        )

    def test_real_page_text_keeps_every_character(self):
        text = (
            "Энэхүү сурах бичиг нь Боловсролын Яамнаас батлагдсан. "
            "Сурах бичгийн саналыг textbook@mecs.gov.mn хаягаар илгээнэ үү."
        )

        sentences = self.sat.split(text)
        joined_text = "".join(sentences)

        self.assertGreaterEqual(len(sentences), 2)
        self.assertEqual(joined_text, text)


if __name__ == "__main__":
    unittest.main()
