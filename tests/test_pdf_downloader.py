from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from pipeline.processors.pdf_downloader import DownloadError, PdfDownloader
from test_pdf_extractor import fixture_pdf


def catalog_row(citation_id="123"):
    url = f"https://ntrs.nasa.gov/api/citations/{citation_id}/downloads/test.pdf"
    rights = {"determinationType": "GOV_PUBLIC_USE_PERMITTED", "containsThirdPartyMaterial": False}
    row = {"citation_id": citation_id, "title": "Fixture", "distribution": "PUBLIC",
           "dissemination": "DOCUMENT_AND_METADATA", "downloads_available": "True",
           "copyright": json.dumps(rights), "pdf_urls": json.dumps([url])}
    live = {"id": int(citation_id), "title": "Fixture", "distribution": "PUBLIC",
            "disseminated": "DOCUMENT_AND_METADATA", "downloadsAvailable": True,
            "copyright": rights, "downloads": [{"links": {"pdf": url}, "draft": False}]}
    return row, json.dumps(live).encode()


class PdfDownloadTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.archive = Path(temp.name)

    def test_download_reuses_cache_and_content_address(self):
        first, first_metadata = catalog_row()
        second, second_metadata = catalog_row("124")
        pdf = fixture_pdf(None)
        opener = Mock(side_effect=[BytesIO(first_metadata), BytesIO(pdf),
                                   BytesIO(second_metadata), BytesIO(pdf)])
        downloader = PdfDownloader(opener=opener, interval=0)
        path, downloaded = downloader.download(first, self.archive)
        self.assertEqual(downloaded["download_status"], "downloaded")
        cached_path, cached = downloader.download(first, self.archive)
        self.assertEqual(cached["download_status"], "cached")
        self.assertEqual(cached["retrieval_timestamp"], downloaded["retrieval_timestamp"])
        self.assertEqual(path, cached_path)
        other_path, other = downloader.download(second, self.archive)
        self.assertEqual(path, other_path)
        self.assertEqual(other["source_citation_id"], "124")
        self.assertEqual(opener.call_count, 4)
        self.assertEqual(len(list(self.archive.glob("*.pdf"))), 1)

    def test_invalid_pdf_and_ineligible_rights(self):
        row, metadata = catalog_row()
        opener = Mock(side_effect=[BytesIO(metadata), BytesIO(b"<html>blocked</html>")])
        downloader = PdfDownloader(opener=opener, interval=0)
        with self.assertRaisesRegex(DownloadError, "lacks a PDF"):
            downloader.download(row, self.archive)
        self.assertFalse(list(self.archive.glob("*.pdf")))
        row["copyright"] = "{}"
        with self.assertRaisesRegex(DownloadError, "Copyright metadata"):
            downloader.download(row, self.archive)
        self.assertEqual(opener.call_count, 2)

    def test_current_restriction_blocks_pdf_request(self):
        row, metadata = catalog_row()
        current = json.loads(metadata)
        current["distribution"] = "OFFICE_ONLY"
        opener = Mock(return_value=BytesIO(json.dumps(current).encode()))
        with self.assertRaisesRegex(DownloadError, "does not match"):
            PdfDownloader(opener=opener, interval=0).download(row, self.archive)
        self.assertEqual(opener.call_count, 1)
