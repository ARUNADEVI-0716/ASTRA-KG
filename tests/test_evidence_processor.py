import csv
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from pipeline.processors.evidence_processor import candidates, process
from pipeline.processors.pdf_downloader import PdfDownloader
from test_pdf_downloader import catalog_row
from test_pdf_extractor import fixture_pdf


class EvidenceTests(unittest.TestCase):
    def test_contents_and_conditional_fragments_are_excluded(self):
        page = {"status": "text", "extracted_text":
                "Lessons learned ...........................................\n"
                "If a failure occurred, corrective actions would be considered."}
        self.assertFalse(list(candidates(page)))

    def test_candidate_exact_offsets_and_unverified_status(self):
        text = "Recommendations\nThe team recommended that thermal limits be verified on the ground."
        page = {"status": "text", "extracted_text": text, "evidence_id": "page-id", "page_number": 5}
        candidate, = candidates(page)
        self.assertEqual(candidate["page_number"], 5)
        self.assertEqual(candidate["candidate_types"], ["recommendation"])
        self.assertEqual(candidate["section_heading"], "Recommendations")
        self.assertEqual(candidate["claim_status"], "candidate_unverified")
        self.assertEqual(candidate["extracted_text"], text[candidate["text_start"]:candidate["text_end"]])
        self.assertEqual(candidate["page_evidence_id"], "page-id")

    def test_pipeline_outputs_page_gaps_provenance_and_preserves_catalog(self):
        body = fixture_pdf(None, b"BT /F1 10 Tf (The team recommended that the test be repeated.) Tj ET")
        row, metadata = catalog_row()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "metadata.csv"
            selection = root / "selection.json"
            evidence_path = root / "evidence.jsonl"
            pages_path = root / "pages.jsonl"
            row["ntrs_id"] = row["citation_id"]
            with catalog.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=row)
                writer.writeheader()
                writer.writerow(row)
            before = catalog.read_bytes()
            selection.write_text(json.dumps([{"citation_id": "123", "rationale": "Test fixture"}]))
            downloader = PdfDownloader(opener=Mock(side_effect=[BytesIO(metadata), BytesIO(body)]),
                                       interval=0)
            report = process(downloader=downloader, catalog=catalog, selection=selection,
                             pdfs=root / "pdfs", pages_path=pages_path, evidence_path=evidence_path,
                             report_path=root / "report.json")
            self.assertEqual(before, catalog.read_bytes())
            self.assertEqual(report["pages_processed"], 2)
            self.assertEqual(report["pages_blank"], 1)
            self.assertEqual(report["missing_source_references"], 0)
            page, = [json.loads(line) for line in pages_path.read_text().splitlines()[1:]]
            candidate, = [json.loads(line) for line in evidence_path.read_text().splitlines()]
            self.assertEqual(candidate["page_number"], 2)
            self.assertEqual(candidate["source_citation_id"], "123")
            self.assertEqual(candidate["source_sha256"], page["source_sha256"])
            self.assertEqual(candidate["source_document_url"], page["source_document_url"])
