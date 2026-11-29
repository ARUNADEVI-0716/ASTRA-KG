# NASA PDF extraction and evidence processing

The pilot selected five entries from the NTRS citation catalog. The [selection manifest](../pipeline/processors/nasa_pdf_selection.json) records the abstract-based rationale for each entry.

| Citation ID | Selection rationale |
| --- | --- |
| 19970011947 | TSS-1R investigation of tether separation, with lessons learned. |
| 19710010996 | SERT 2 electrical power subsystem design and performance. |
| 19730018163 | Spacecraft thermal design, testing, and recommended practices. |
| 20100020864 | Communications simulation for design validation and performance verification. |
| 20190002705 | Small-satellite failure analysis covering partial, total, and launch-vehicle failures. |

The downloader requires a catalog PDF link, public full-text distribution, and a public-use copyright determination with no declared third-party content. On a fresh download it checks the current citation and PDF link again. Unknown rights and restricted documents are excluded. It checks the PDF header and EOF marker and uses pypdf to validate the document structure. It saves the bytes by SHA-256 and attaches a separate citation receipt with the rights metadata, source URLs, and retrieval timestamp. Cached reuse verifies the stored hash and uses the existing receipt. For ongoing redistribution compliance, see NASA's terms and current citation. [NASA NTRS terms](https://sti.nasa.gov/docs/STI_Open_API_Documentation_20210426.pdf)

## Reproduce

From the repository root in PowerShell with Python 3.11.

```powershell
python -m pip install -r requirements.txt
python -m pipeline.processors.evidence_processor
python -m unittest discover -s tests -v
```

Use `--selection` to provide a different manifest of at most ten citation IDs and rationales. Only the PDF URL and rights metadata in the NTRS catalog are used for selection validation. Run settings include `--timeout`, `--interval`, and `--retries`. The default interval is two seconds between sequential requests. PDFs and receipts are local artifacts under `data/raw/nasa_ntrs/pdfs/`, which is ignored by Git by default. The pipeline reads the NASA citation catalog without writing to it.

## Output and interpretation

- [Page JSONL](../data/processed/nasa_ntrs_pages.jsonl) contains one row per physical, one-based PDF page. Page status is `text`, `blank` where there is no page content stream, `no_extractable_text` where a stream exists and text could not be recovered, or `failed` when parsing raises a page error. PDF page positions can differ from printed page labels. Encrypted and malformed documents receive explicit document-level status. OCR is deferred.
- [Candidate JSONL](../data/processed/nasa_ntrs_evidence.jsonl) links excerpts to the source page, PDF hash, citation ID, and exact character range in the page text. Candidate types are lexical cues. Source-page text represents the document's words as recovered by the parser. Candidates are tagged `candidate_unverified`. The pipeline leaves inferred conclusions and unsupported attributes absent.
- [Extraction report](../data/evaluation/nasa_pdf_extraction_report.json) records per-document and page status, completeness, provenance checks, and candidate counts. Its download counters describe the latest execution. The original live download report remains in the PDF archive.

The live pilot downloaded five PDFs after five citation checks. The final cached extraction processed 491 pages, of which 483 had extractable text (98.37%), eight had page content without recoverable text, and none were classified as blank or failed. Three documents had some pages without text. The other two had text on every page. The final rules emitted 43 candidates with no missing source references. SHA-256 verification covered all PDF files and each candidate's text range was checked against its parent page.

The TSS-1R cause-related candidate on physical PDF page 31 corresponds to printed page 3-1, verified visually. The SERT 2 excerpt on PDF page 2 identifies three electrical power systems as mission context. These are document excerpts and review leads. Text order, hyphenation, scans, and damaged PDF structures can affect extraction. The native parser reported repeated dictionary keys in an older PDF but recovered text. The rules can also miss facts and select incidental mentions. [TSS-1R citation](https://ntrs.nasa.gov/citations/19970011947) · [SERT 2 citation](https://ntrs.nasa.gov/citations/19710010996) · [pypdf text extraction](https://pypdf.readthedocs.io/en/stable/user/extract-text.html)
