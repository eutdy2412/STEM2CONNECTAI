"""Localized presentation text for the tutor interface."""

from __future__ import annotations

from typing import Final


MONGOLIAN: Final = "mn"
ENGLISH: Final = "en"

SUBJECTS: Final = (
    "Физик",
    "Хими",
    "Биологи",
    "Нийгэм судлал",
    "Газарзүй",
    "Монголын түүх",
)

SUBJECT_LABELS: Final = {
    MONGOLIAN: {
        "Физик": "Физик",
        "Хими": "Хими",
        "Биологи": "Биологи",
        "Нийгэм судлал": "Нийгэм судлал",
        "Газарзүй": "Газарзүй",
        "Монголын түүх": "Монголын түүх",
    },
    ENGLISH: {
        "Физик": "Physics",
        "Хими": "Chemistry",
        "Биологи": "Biology",
        "Нийгэм судлал": "Social Studies",
        "Газарзүй": "Geography",
        "Монголын түүх": "History",
    },
}

TEXT: Final = {
    MONGOLIAN: {
        "service_status": "Хариултын үйлчилгээ хараахан холбогдоогүй байна.",
        "grade": "Анги",
        "subject": "Хичээл",
        "selection_hint": "Сонгосон анги, хичээл дараагийн асуултад хэрэглэгдэнэ.",
        "clear_conversation": "Яриаг цэвэрлэх",
        "confirm_clear": "Одоогийн яриаг цэвэрлэх үү?",
        "confirm_clear_yes": "Тийм, цэвэрлэх",
        "cancel": "Болих",
        "conversation": "Суралцах яриа",
        "question": "Асуулт",
        "question_placeholder": "Асуултаа Монгол хэлээр бичнэ үү…",
        "question_help": "Заавал бөглөнө · 2,000 тэмдэгт хүртэл.",
        "submit_question": "Асуулт илгээх",
        "preparing_answer": "Хариулт бэлдэж байна…",
        "greeting": (
            "Сайн байна уу! Анги, хичээлээ сонгоод Монгол хэлээр асуултаа бичээрэй. "
            "Жишээ: “Гэрлийн хугарлыг энгийнээр тайлбарлаач.”"
        ),
        "retry_question": "Асуултыг дахин оролдох",
        "empty_question": "Асуултаа бичнэ үү.",
        "question_too_long": "Асуулт 2000 тэмдэгтээс урт байж болохгүй.",
        "service_unavailable": (
            "Хариулт авах үйлчилгээ одоогоор боломжгүй байна. Асуулт тань хадгалагдсан "
            "тул хэсэг хүлээгээд дахин оролдоно уу."
        ),
        "answer_error": (
            "Хариулт авах үед асуудал гарлаа. Асуулт тань хадгалагдсан тул дахин "
            "оролдох эсвэл асуултаа өөрөөр бичнэ үү."
        ),
        "no_source": (
            "Энэ асуултад тохирох сурах бичгийн эх сурвалж олдсонгүй. Асуултаа өөрөөр "
            "бичих эсвэл хичээлээ шалгаад дахин оролдоно уу."
        ),
        "answer_heading": "Тайлбар",
        "sources_heading": "Сурах бичгийн эх сурвалж",
        "source_link": "Эх сурах бичгийг нээх",
        "source_link_unavailable": "Эх сурвалжийн холбоос одоогоор боломжгүй.",
        "image_expander": "Зураг, диаграммыг харах",
        "image_caption": "{page}-р хуудасны зураг",
        "image_load_error": (
            "Зургийг ачаалж чадсангүй. Хариулт болон текст эх сурвалж хэвээр байна."
        ),
        "no_image": "Энэ эх сурвалжид үзүүлэх зураг алга.",
        "source_caption": "{grade}-р анги · {subject} · {page}-р хуудас",
        "message_caption": "{grade}-р анги · {subject}",
    },
    ENGLISH: {
        "service_status": "The answer service is not connected yet.",
        "grade": "Grade",
        "subject": "Subject",
        "selection_hint": "Your selected grade and subject will be used for your next question.",
        "clear_conversation": "Clear conversation",
        "confirm_clear": "Clear the current conversation?",
        "confirm_clear_yes": "Yes, clear it",
        "cancel": "Cancel",
        "conversation": "Study conversation",
        "question": "Question",
        "question_placeholder": "Type your question in Mongolian…",
        "question_help": "Required · Up to 2,000 characters.",
        "submit_question": "Send question",
        "preparing_answer": "Preparing an answer…",
        "greeting": (
            "Hello! Choose a grade and subject, then ask your question in Mongolian. "
            "Example: “Explain how light refracts in simple terms.”"
        ),
        "retry_question": "Try question again",
        "empty_question": "Please enter a question.",
        "question_too_long": "A question cannot be longer than 2,000 characters.",
        "service_unavailable": (
            "The answer service is not available yet. Your question has been saved; "
            "please wait a little and try again."
        ),
        "answer_error": (
            "We couldn't get an answer. Your question has been saved; please try again "
            "or rephrase it."
        ),
        "no_source": (
            "No suitable textbook source was found for this question. Try rephrasing it "
            "or check your selected subject."
        ),
        "answer_heading": "Explanation",
        "sources_heading": "Textbook sources",
        "source_link": "Open textbook source",
        "source_link_unavailable": "A source link is not available yet.",
        "image_expander": "View image or diagram",
        "image_caption": "Image from page {page}",
        "image_load_error": (
            "The image couldn't be loaded. The answer and text source are still available."
        ),
        "no_image": "No image is available for this source.",
        "source_caption": "Grade {grade} · {subject} · page {page}",
        "message_caption": "Grade {grade} · {subject}",
    },
}


def text(language: str, key: str, **values: object) -> str:
    """Return a localized UI string, falling back safely to Mongolian."""
    template = TEXT.get(language, TEXT[MONGOLIAN])[key]
    return template.format(**values)


def subject_label(language: str, subject: str) -> str:
    """Localize known book subjects while preserving unknown source metadata."""
    return SUBJECT_LABELS.get(language, SUBJECT_LABELS[MONGOLIAN]).get(subject, subject)
