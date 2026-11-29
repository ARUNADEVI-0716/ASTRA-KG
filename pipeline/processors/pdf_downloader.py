"""Download and cache verified public NTRS PDFs."""

import csv
from hashlib import sha256
from io import BytesIO
import json
import re
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pypdf import PdfReader

from ..collectors._common import HttpClient, artifact_path, atomic_output, utc_timestamp, write_json
from ..collectors.nasa_ntrs_collector import ORIGIN, NtrsError, extract_citation


RIGHTS = {"GOV_PUBLIC_USE_PERMITTED", "PUBLIC_USE_PERMITTED"}


class DownloadError(Exception):
    """A document failed an access or integrity check."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def rights_check(distribution, dissemination, available, copyright):
    if distribution != "PUBLIC" or dissemination != "DOCUMENT_AND_METADATA" or not available:
        raise DownloadError("NTRS does not confirm public full-text availability")
    if (not isinstance(copyright, dict) or copyright.get("determinationType") not in RIGHTS
            or copyright.get("containsThirdPartyMaterial") is not False
            or copyright.get("thirdPartyContentCondition") not in (None, "NOT_SET")):
        raise DownloadError("Copyright metadata does not meet the pilot's public-use criteria")


def verified_url(url, citation_id):
    parts = urlsplit(url)
    if ((parts.scheme, parts.netloc) != ("https", "ntrs.nasa.gov") or parts.fragment
            or not parts.path.startswith(f"/api/citations/{citation_id}/downloads/")
            or {"..", "."}.intersection(unquote(parts.path).split("/"))
            or not parts.path.lower().endswith(".pdf")):
        raise DownloadError("Expected a citation-specific NASA NTRS PDF URL")
    return url


def load_selection(catalog_path, selection_path):
    selected = json.loads(selection_path.read_text(encoding="utf-8"))
    if not isinstance(selected, list) or not 1 <= len(selected) <= 10:
        raise ValueError("Select between one and ten citations")
    with catalog_path.open(encoding="utf-8", newline="") as stream:
        catalog = {row["ntrs_id"]: row for row in csv.DictReader(stream)}
    seen = set()
    for item in selected:
        if not isinstance(item, dict) or not isinstance(item.get("citation_id"), str):
            raise ValueError("Each selection needs a citation ID and rationale")
        citation_id = item["citation_id"]
        rationale = item.get("rationale")
        if (not re.fullmatch(r"[1-9][0-9]*", citation_id) or citation_id in seen
                or not isinstance(rationale, str) or not rationale.strip() or citation_id not in catalog):
            raise ValueError(f"Invalid, missing, or duplicate selection: {citation_id}")
        seen.add(citation_id)
        yield {**catalog[citation_id], "citation_id": citation_id, "rationale": rationale}


def check_pdf(data):
    if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
        raise DownloadError("Response lacks a PDF header or EOF marker")
    try:
        reader = PdfReader(BytesIO(data))
        if not reader.is_encrypted and not len(reader.pages):
            raise ValueError("no pages")
    except Exception as exc:
        raise DownloadError(f"PDF could not be parsed: {exc}") from exc


class PdfDownloader(HttpClient):
    def __init__(self, *, user_agent="ASTRA-KG/0.1 (NASA PDF evidence pilot)", **kwargs):
        kwargs.setdefault("opener", build_opener(NoRedirect()).open)
        kwargs.setdefault("max_response_bytes", 64 * 1024 * 1024)
        super().__init__(user_agent=user_agent, **kwargs)

    def download(self, row, directory):
        citation_id = row["citation_id"]
        if not re.fullmatch(r"[1-9][0-9]*", citation_id):
            raise DownloadError("Invalid citation ID")
        rights = json.loads(row["copyright"] or "{}")
        rights_check(row["distribution"], row["dissemination"],
                     row["downloads_available"] == "True", rights)
        urls = json.loads(row["pdf_urls"] or "[]")
        if not urls:
            raise DownloadError("PDF URL is unavailable")
        url = verified_url(urls[0], citation_id)
        directory.mkdir(parents=True, exist_ok=True)
        url_key = sha256(url.encode()).hexdigest()[:20]
        receipt_path = directory / f"{citation_id}-{url_key}.json"
        if receipt_path.is_file():
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            digest = receipt["sha256"]
            if (not re.fullmatch(r"[0-9a-f]{64}", digest)
                    or receipt["source_document_url"] != url):
                raise DownloadError("Cached receipt did not match the requested document")
            path = directory / f"{digest}.pdf"
            if not path.is_file() or sha256(path.read_bytes()).hexdigest() != digest:
                raise DownloadError("Cached PDF failed its SHA-256 check")
            return path, {**receipt, "download_status": "cached"}

        # Recheck the current citation before fetching full text.
        current = self.request(Request(f"{ORIGIN}/api/citations/{citation_id}",
                                       headers={"Accept": "application/json"}), stage=f"{citation_id} rights")
        try:
            citation, _ = extract_citation(json.loads(current), utc_timestamp(), "")
        except (NtrsError, ValueError, TypeError, KeyError) as exc:
            raise DownloadError("Could not read current NTRS citation metadata") from exc
        if citation is None or str(citation["ntrs_id"]) != citation_id:
            raise DownloadError("Current NTRS citation does not match the selected public record")
        rights_check(citation["distribution"], citation["dissemination"],
                     citation["downloads_available"], citation["copyright"])
        if url not in citation["pdf_urls"]:
            raise DownloadError("Selected PDF link is absent from the current citation")

        data = self.request(Request(url, headers={"Accept": "application/pdf"}),
                            stage=f"{citation_id} PDF")
        check_pdf(data)
        digest = sha256(data).hexdigest()
        path = directory / f"{digest}.pdf"
        if not path.exists():
            with atomic_output(path, binary=True) as stream:
                stream.write(data)
        elif sha256(path.read_bytes()).hexdigest() != digest:
            raise DownloadError("Existing content-addressed file failed its SHA-256 check")
        receipt = {
            "source_citation_id": citation_id, "source_document_url": url,
            "ntrs_record_url": citation["ntrs_record_url"], "sha256": digest,
            "size_bytes": len(data), "retrieval_timestamp": utc_timestamp(),
            "distribution": citation["distribution"], "dissemination": citation["dissemination"],
            "copyright": citation["copyright"], "pdf_path": artifact_path(path),
        }
        write_json(receipt_path, receipt)
        return path, {**receipt, "download_status": "downloaded"}
