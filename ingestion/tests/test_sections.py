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
        cls.project_folder = Path(__file__).resolve().parents[2]

    def test_one_real_page_json_is_split_without_losing_text(self):
        page_path = (
            self.project_folder
            / "books"
            / "10rangi"
            / "Физик"
            / "page_002.json"
        )

        with page_path.open("r", encoding="utf-8") as page_file:
            page = json.load(page_file)

        text = page["text"]
        sentences = self.sat.split(text)

        self.assertGreaterEqual(len(sentences), 2)
        self.assertEqual("".join(sentences), text)
        self.assertTrue(all(isinstance(sentence, str) for sentence in sentences))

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
