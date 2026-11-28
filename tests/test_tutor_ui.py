import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import app
from streamlit.testing.v1 import AppTest
from tutor_app import tutor_ui
from tutor_app.tutor_contract import TutorRequest, TutorResponse, TutorSource
from tutor_app.ui_text import ENGLISH, MONGOLIAN, SUBJECTS, SUBJECT_LABELS, TEXT, text


class TutorUiTests(unittest.TestCase):
    def test_subject_selector_has_exact_supported_subjects(self):
        self.assertEqual(
            SUBJECTS,
            (
                "Физик",
                "Хими",
                "Биологи",
                "Нийгэм судлал",
                "Газарзүй",
                "Монголын түүх",
            ),
        )
        self.assertEqual(
            tuple(SUBJECT_LABELS[ENGLISH].values()),
            (
                "Physics",
                "Chemistry",
                "Biology",
                "Social Studies",
                "Geography",
                "History",
            ),
        )
        self.assertEqual(tuple(SUBJECT_LABELS[MONGOLIAN]), SUBJECTS)
        self.assertNotIn("Математик", SUBJECTS)
        self.assertNotIn("Math", SUBJECT_LABELS[ENGLISH].values())

    def test_every_ui_message_has_mongolian_and_english_text(self):
        self.assertEqual(set(TEXT[MONGOLIAN]), set(TEXT[ENGLISH]))
        for key in TEXT[MONGOLIAN]:
            with self.subTest(key=key):
                self.assertTrue(TEXT[MONGOLIAN][key])
                self.assertTrue(TEXT[ENGLISH][key])
        self.assertEqual(text(MONGOLIAN, "grade"), "Анги")
        self.assertEqual(text(ENGLISH, "grade"), "Grade")
        for language in (MONGOLIAN, ENGLISH):
            for key in ("service_unavailable", "answer_error", "no_source"):
                message = text(language, key).lower()
                self.assertNotIn("api", message)
                self.assertNotIn("backend", message)
        self.assertIn("холбогдоогүй", text(MONGOLIAN, "service_status"))
        self.assertIn("not connected", text(ENGLISH, "service_status"))

    def test_source_card_uses_selected_ui_language(self):
        source = TutorSource(
            source_id="geography-p4",
            grade="10",
            subject="Газарзүй",
            page=4,
        )
        with patch.object(tutor_ui.st, "container", return_value=nullcontext()):
            with patch.object(tutor_ui.st, "markdown") as markdown:
                with patch.object(tutor_ui.st, "caption") as caption:
                    tutor_ui.render_source_card(source, ENGLISH)

        markdown.assert_called_once_with("**Grade 10 · Geography · page 4**")
        self.assertIn(
            "A source link is not available yet.",
            [call.args[0] for call in caption.call_args_list],
        )

    def test_answer_text_is_rendered_unchanged_in_english_ui(self):
        answer = "Монгол хэлээрх хариултыг UI хэлээс үл хамааран хэвээр харуулна."
        response = TutorResponse(status="answered", answer=answer, sources=())
        for language in (MONGOLIAN, ENGLISH):
            with self.subTest(language=language):
                with patch.object(tutor_ui.st, "markdown") as markdown:
                    tutor_ui.render_tutor_response(response, language)

                self.assertIn(unittest.mock.call(answer), markdown.call_args_list)
                self.assertEqual(markdown.call_args_list[1].args[0], answer)

    def test_ui_language_does_not_change_tutor_request(self):
        state = {"messages": [], "ui_language": ENGLISH}
        fake_streamlit = SimpleNamespace(
            session_state=state,
            spinner=lambda _label: nullcontext(),
        )
        with patch.object(app, "st", fake_streamlit):
            with patch.object(
                app,
                "get_tutor_response",
                return_value={"status": "no_source", "answer": None, "sources": []},
            ) as get_response:
                app.submit_question("Гэрлийн хугарал гэж юу вэ?", "10", "Физик")

        get_response.assert_called_once_with(
            TutorRequest(
                question="Гэрлийн хугарал гэж юу вэ?",
                grade="10",
                subject="Физик",
            )
        )

    def test_invalid_questions_block_backend_calls_and_preserve_error_state(self):
        for question, error_key in (
            ("   ", "empty_question"),
            ("x" * 2001, "question_too_long"),
        ):
            with self.subTest(error_key=error_key):
                state = {"messages": [], "ui_language": MONGOLIAN}
                fake_streamlit = SimpleNamespace(
                    session_state=state,
                    spinner=lambda _label: nullcontext(),
                )
                with patch.object(app, "st", fake_streamlit):
                    with patch.object(app, "get_tutor_response") as get_response:
                        app.submit_question(question, "10", "Физик")

                get_response.assert_not_called()
                self.assertEqual(state["validation_error"], error_key)
                self.assertEqual(state["messages"], [])

    def test_language_toggle_localizes_controls_and_preserves_selection(self):
        app_test = AppTest.from_file(
            str(Path(__file__).resolve().parents[1] / "app.py")
        ).run()
        self.assertFalse(app_test.exception)
        self.assertEqual(app_test.radio[0].label, "Хэл / Language")
        self.assertEqual(
            app_test.selectbox[0].options, ["10-р анги", "11-р анги"]
        )
        self.assertEqual(
            app_test.selectbox[1].options,
            ["Физик", "Хими", "Биологи", "Нийгэм судлал", "Газарзүй", "Монголын түүх"],
        )
        self.assertEqual(len(app_test.selectbox[1].options), 6)
        self.assertTrue(
            any("холбогдоогүй" in message.value.lower() for message in app_test.info)
        )
        self.assertFalse(app_test.header)
        self.assertTrue(any("Сайн байна уу!" in item.value for item in app_test.caption))
        self.assertIn("Заавал", app_test.text_area[0].help)
        self.assertEqual(app_test.text_area[0].max_chars, 2000)

        app_test.selectbox[0].set_value("11")
        app_test.selectbox[1].set_value("Газарзүй")
        app_test.run()
        app_test.radio[0].set_value("English").run()

        self.assertFalse(app_test.exception)
        self.assertEqual(app_test.selectbox[0].label, "Grade")
        self.assertEqual(app_test.selectbox[0].options, ["Grade 10", "Grade 11"])
        self.assertEqual(app_test.selectbox[0].value, "11")
        self.assertEqual(app_test.selectbox[1].label, "Subject")
        self.assertEqual(app_test.selectbox[1].value, "Газарзүй")
        self.assertTrue(
            any("not connected" in message.value.lower() for message in app_test.info)
        )
        self.assertFalse(app_test.header)
        self.assertIn("Required", app_test.text_area[0].help)
        self.assertEqual(
            app_test.selectbox[1].options,
            [
                "Physics",
                "Chemistry",
                "Biology",
                "Social Studies",
                "Geography",
                "History",
            ],
        )
        app_test.radio[0].set_value("Монгол").run()
        self.assertEqual(app_test.selectbox[0].value, "11")
        self.assertEqual(app_test.selectbox[1].value, "Газарзүй")
        self.assertEqual(app_test.selectbox[0].options, ["10-р анги", "11-р анги"])

    def test_validation_warning_is_field_adjacent_in_both_languages(self):
        app_test = AppTest.from_file(
            str(Path(__file__).resolve().parents[1] / "app.py")
        ).run()

        app_test.text_area[0].set_value("   ").run()
        app_test.button[0].click().run()

        self.assertTrue(app_test.warning)
        self.assertEqual(app_test.warning[-1].value, "Асуултаа бичнэ үү.")

        app_test.radio[0].set_value("English").run()
        app_test.text_area[0].set_value("x" * 2001).run()
        app_test.button[0].click().run()

        self.assertTrue(app_test.warning)
        self.assertEqual(
            app_test.warning[-1].value,
            "A question cannot be longer than 2,000 characters.",
        )

    def test_conversation_heading_appears_after_question_is_submitted(self):
        app_test = AppTest.from_file(
            str(Path(__file__).resolve().parents[1] / "app.py")
        ).run()

        app_test.text_area[0].set_value("Гэрлийн хугарал гэж юу вэ?").run()
        app_test.button[0].click().run()

        self.assertFalse(app_test.exception)
        self.assertEqual(app_test.header[0].value, "Суралцах яриа")
        self.assertEqual(app_test.text_area[0].value, "Гэрлийн хугарал гэж юу вэ?")


if __name__ == "__main__":
    unittest.main()
