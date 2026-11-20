import unittest

from tutor_app.tutor_contract import (
    TutorRequest,
    public_web_url,
    response_from_payload,
    validate_question,
)
from tutor_app.tutor_service import TutorServiceNotConnected, get_tutor_response


class TutorContractTests(unittest.TestCase):
    def test_valid_answer_requires_traceable_source_and_keeps_public_urls(self):
        response = response_from_payload(
            {
                "status": "answered",
                "answer": "Тайлбар",
                "sources": [
                    {
                        "source_id": "physics-p12",
                        "grade": "10",
                        "subject": "Физик",
                        "page": 12,
                        "source_url": "https://example.edu/book/page/12",
                        "image_url": "https://cdn.example.edu/diagram.png",
                    }
                ],
            }
        )

        self.assertEqual(response.answer, "Тайлбар")
        self.assertEqual(response.sources[0].page, 12)
        self.assertEqual(response.sources[0].image_url, "https://cdn.example.edu/diagram.png")

    def test_no_source_response_has_no_answer_or_citations(self):
        response = response_from_payload(
            {"status": "no_source", "answer": None, "sources": []}
        )

        self.assertEqual(response.status, "no_source")
        self.assertEqual(response.sources, ())

    def test_answer_without_source_is_rejected(self):
        with self.assertRaises(ValueError):
            response_from_payload(
                {"status": "answered", "answer": "Unsupported", "sources": []}
            )

    def test_local_paths_and_private_hosts_are_not_renderable_urls(self):
        self.assertIsNone(public_web_url("/Users/student/private/book.png"))
        self.assertIsNone(public_web_url("file:///private/book.png"))
        self.assertIsNone(public_web_url("http://127.0.0.1/book"))
        self.assertEqual(public_web_url("https://example.edu/book"), "https://example.edu/book")

    def test_question_validation_rejects_blank_and_oversized_input(self):
        with self.assertRaises(ValueError):
            validate_question("   ")
        with self.assertRaises(ValueError):
            validate_question("x" * 2001)
        self.assertEqual(validate_question("  Сайн уу?  "), "Сайн уу?")

    def test_service_does_not_invent_an_answer_before_backend_exists(self):
        with self.assertRaises(TutorServiceNotConnected):
            get_tutor_response(TutorRequest("асуулт", "10", "Физик"))


if __name__ == "__main__":
    unittest.main()
