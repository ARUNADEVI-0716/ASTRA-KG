"""Extract native PDF text while retaining PDF page locations and gaps."""

from dataclasses import dataclass
import re

from pypdf import PdfReader


@dataclass(frozen=True)
class Extraction:
    status: str
    metadata: dict
    pages: list
    error: str | None = None


HEADING = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+)?(?:abstract|introduction|background|mission overview|"
    r"findings|conclusions?|recommendations?|lessons learned|results|summary|"
    r"corrective actions?|failure analysis|root causes?)\s*:?\s*$", re.IGNORECASE
)


def extract(path):
    pages = []
    metadata = {}
    try:
        with path.open("rb") as stream:
            reader = PdfReader(stream)
            if reader.is_encrypted:
                return Extraction("encrypted", {}, [], "PDF is encrypted")
            count = len(reader.pages)
            if not count:
                return Extraction("failed", {}, [], "PDF has no pages")
            try:
                info = reader.metadata or {}
                metadata = {field: str(info[key]) for field, key in (
                    ("title", "/Title"), ("author", "/Author"), ("subject", "/Subject"),
                    ("creation_date", "/CreationDate"), ("creator", "/Creator"),
                ) if info.get(key)}
            except Exception as exc:
                metadata = {"metadata_error": f"{type(exc).__name__}: {exc}"}
            for index in range(count):
                try:
                    page = reader.pages[index]
                    text = page.extract_text()
                    if text and text.strip():
                        status = "text"
                    else:
                        contents = page.get_contents()
                        status = "blank" if contents is None or not contents.get_data().strip() else "no_extractable_text"
                    heading = next((line.strip() for line in (text or "").splitlines()
                                    if HEADING.fullmatch(line.strip())), None)
                    pages.append({"page_number": index + 1, "status": status,
                                  "section_heading": heading, "extracted_text": text or ""})
                except Exception as exc:
                    pages.append({"page_number": index + 1, "status": "failed",
                                  "section_heading": None, "extracted_text": "",
                                  "error": f"{type(exc).__name__}: {exc}"})
    except Exception as exc:
        return Extraction("failed", metadata, pages, f"{type(exc).__name__}: {exc}")
    statuses = {page["status"] for page in pages}
    if statuses == {"text"} or statuses == {"text", "blank"}:
        status = "completed"
    elif "text" in statuses or "failed" in statuses and len(statuses) > 1:
        status = "partial"
    elif statuses == {"failed"}:
        status = "failed"
    else:
        status = "no_extractable_text"
    return Extraction(status, metadata, pages)
