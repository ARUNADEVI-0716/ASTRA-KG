import tempfile
from io import BytesIO
from pathlib import Path
import unittest

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from pipeline.processors.pdf_extractor import extract


def fixture_pdf(*contents, title=None, encrypted=False):
    """Create a small synthetic PDF with text, blank, or graphic pages."""
    writer = PdfWriter()
    for content in contents:
        page = writer.add_blank_page(width=200, height=200)
        if content:
            font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                     NameObject("/Subtype"): NameObject("/Type1"),
                                     NameObject("/BaseFont"): NameObject("/Helvetica")})
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
            stream = DecodedStreamObject()
            stream.set_data(content)
            page[NameObject("/Contents")] = writer._add_object(stream)
    if title:
        writer.add_metadata({"/Title": title})
    if encrypted:
        writer.encrypt("fixture-password")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


class PdfExtractionTests(unittest.TestCase):
    def parse(self, data):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.pdf"
            path.write_bytes(data)
            return extract(path)

    def test_multi_page_blank_and_no_extractable_text(self):
        result = self.parse(fixture_pdf(
            b"BT /F1 10 Tf 20 100 Td (Introduction) Tj ET", None,
            b"q BI /W 1 /H 1 /BPC 8 /CS /G ID \x00 EI Q", title="Synthetic report"))
        self.assertEqual(result.metadata["title"], "Synthetic report")
        self.assertEqual(result.status, "partial")
        self.assertEqual([page["page_number"] for page in result.pages], [1, 2, 3])
        self.assertEqual([page["status"] for page in result.pages],
                         ["text", "blank", "no_extractable_text"])
        self.assertEqual(result.pages[0]["section_heading"], "Introduction")

    def test_malformed_and_encrypted_pdfs(self):
        self.assertEqual(self.parse(b"not a PDF").status, "failed")
        self.assertEqual(self.parse(fixture_pdf(None, encrypted=True)).status, "encrypted")

    def test_missing_title(self):
        result = self.parse(fixture_pdf(None))
        self.assertEqual(result.status, "no_extractable_text")
        self.assertNotIn("title", result.metadata)
