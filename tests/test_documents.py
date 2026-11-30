import io
import unittest

from pypdf import PdfReader, PdfWriter

from tutor_api.documents import (
    MAX_DOCUMENT_BYTES,
    MAX_DOCUMENT_PAGES,
    DocumentPage,
    DocumentUploadError,
    extract_pdf_pages,
    select_pdf_page_range,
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

    def test_selects_requested_pages_but_keeps_original_page_numbers(self):
        data = make_pdf(4)
        pages = [
            DocumentPage(page_number=number, text=f"Page {number}")
            for number in range(1, 5)
        ]

        selected_pages, selected_pdf = select_pdf_page_range(data, pages, 2, 3)

        self.assertEqual([page.page_number for page in selected_pages], [2, 3])
        self.assertEqual([page.text for page in selected_pages], ["Page 2", "Page 3"])
        self.assertEqual(len(PdfReader(io.BytesIO(selected_pdf)).pages), 2)

    def test_keeps_full_pdf_without_range_and_rejects_out_of_bounds_ranges(self):
        data = make_pdf(2)
        pages = extract_pdf_pages(data)

        selected_pages, selected_pdf = select_pdf_page_range(data, pages, None, None)
        self.assertEqual(selected_pages, pages)
        self.assertEqual(selected_pdf, data)

        with self.assertRaises(DocumentUploadError) as out_of_bounds:
            select_pdf_page_range(data, pages, 1, 3)
        self.assertEqual(out_of_bounds.exception.code, "document_page_range_invalid")


if __name__ == "__main__":
    unittest.main()
