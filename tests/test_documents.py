import io
import unittest

from pypdf import PdfWriter

from tutor_api.documents import (
    MAX_DOCUMENT_BYTES,
    MAX_DOCUMENT_PAGES,
    DocumentUploadError,
    extract_pdf_pages,
)


def make_pdf(page_count):
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=612, height=792)
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


class DocumentUploadTests(unittest.TestCase):
    def test_extracts_physical_page_entries_even_for_image_only_pages(self):
        pages = extract_pdf_pages(make_pdf(2))

        self.assertEqual([page.page_number for page in pages], [1, 2])
        self.assertEqual([page.text for page in pages], ["", ""])

    def test_rejects_non_pdf_and_oversized_uploads(self):
        with self.assertRaises(DocumentUploadError) as invalid:
            extract_pdf_pages(b"not a PDF")
        self.assertEqual(invalid.exception.code, "document_invalid")

        with self.assertRaises(DocumentUploadError) as oversized:
            extract_pdf_pages(b"%PDF-" + b"x" * MAX_DOCUMENT_BYTES)
        self.assertEqual(oversized.exception.code, "document_too_large")

    def test_rejects_pdfs_above_the_page_limit(self):
        with self.assertRaises(DocumentUploadError) as too_many_pages:
            extract_pdf_pages(make_pdf(MAX_DOCUMENT_PAGES + 1))
        self.assertEqual(too_many_pages.exception.code, "document_too_many_pages")


if __name__ == "__main__":
    unittest.main()
