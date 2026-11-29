"""Collect and archive space mission metadata from Wikidata Query Service."""

import argparse
from collections import Counter, deque
from contextlib import contextmanager
import csv
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
import json
import math
import os
from pathlib import Path
import re
from string import Template
from tempfile import mkdtemp, NamedTemporaryFile
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]
QUERIES = Path(__file__).with_name("queries")
RAW_DIR = ROOT / "data" / "raw" / "wikidata"
ENDPOINT = "https://query.wikidata.org/sparql"
USER_AGENT = "ASTRA-KG/0.1 (space mission metadata collector; Python urllib)"
ENTITY_URI = re.compile(r"https?://www\.wikidata\.org/entity/(Q[1-9][0-9]*)")
METADATA_FIELDS = (
    "mission_name", "mission_description", "operating_agency", "launch_date",
    "end_date", "mission_type", "destination", "spacecraft", "launch_vehicle",
    "country", "mission_status", "official_website", "parent_astronomical_body",
    "state_of_use",
)
UNSUPPORTED_FIELDS = {"mission_status": "No reliable general-purpose Wikidata mapping."}
CSV_FIELDS = ("wikidata_id", *METADATA_FIELDS, "wikidata_source_url", "retrieved_at")
SCOPES = {
    "lunar": (("Q2133344", "Q5916", "Q40218"), "Q405"),
    "mars": (("Q2133344", "Q5916", "Q40218"), "Q111"),
    "planetary_probes": (("Q26529",), None),
    "space_telescopes": (("Q148578",), None),
    "crewed": (("Q752783",), None),
    "research_satellites": (("Q105839698",), None),
}
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
MAX_RETRY_WAIT = 60


class CollectionError(Exception):
    """The endpoint or its response could not support the current request."""


def utc_timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def artifact_path(path):
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)


@contextmanager
def dataset_lock(raw_dir):
    """Serialize collection and consolidation commands sharing the archive."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    with (raw_dir / ".dataset.lock").open("a+b") as stream:
        # The OS releases this advisory lock if the process exits.
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise OSError("Another Wikidata dataset command is running.") from exc
        yield


@contextmanager
def atomic_output(path, *, binary=False):
    """Publish a complete file with a same-directory atomic replacement."""
    options = {} if binary else {"encoding": "utf-8", "newline": ""}
    with NamedTemporaryFile(mode="wb" if binary else "w", dir=path.parent,
                            prefix=".wikidata-", suffix=".tmp", delete=False,
                            **options) as stream:
        temporary = Path(stream.name)
        try:
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            temporary.replace(path)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def write_json(path, document):
    with atomic_output(path) as stream:
        json.dump(document, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def field_completeness(records, fields):
    count = len(records)
    result = {}
    for field in fields:
        present = sum(bool(record[field]) for record in records.values())
        result[field] = {"present": present, "missing": count - present,
                         "percent": round(100 * present / count, 2) if count else None}
    return result


def retry_after_seconds(header):
    """Read either form of the HTTP Retry-After header."""
    if not header:
        return 0
    header = header.strip()
    try:
        if header.isascii() and header.isdecimal():
            return int(header)
        retry_at = parsedate_to_datetime(header)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return max(0, (retry_at - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return 0


class SparqlClient:
    """A sequential JSON SELECT client with bounded retries per request."""

    def __init__(self, *, user_agent=USER_AGENT, timeout=25, retries=2, interval=2,
                 opener=urlopen, sleep=time.sleep, clock=time.monotonic):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        if not math.isfinite(interval) or interval < 0 or not 0 <= retries <= 4:
            raise ValueError("interval must be finite and nonnegative and retries must be 0–4")
        self.user_agent = user_agent
        self.timeout = timeout
        self.retries = retries
        self.interval = interval
        self.opener = opener
        self.sleep = sleep
        self.clock = clock
        self.next_request = 0
        self.attempt_count = 0
        self.request_errors = []

    def select(self, query, archive, *, stage):
        """Archive the response body before parsing and return its bindings."""
        params = urlencode({"query": query, "format": "json"})
        request = Request(f"{ENDPOINT}?{params}", headers={
            "Accept": "application/sparql-results+json",
            "User-Agent": self.user_agent,
        })
        for attempt in range(self.retries + 1):
            delay = self.next_request - self.clock()
            if delay > 0:
                self.sleep(delay)
            self.attempt_count += 1
            wait_hint = 0
            try:
                with self.opener(request, timeout=self.timeout) as response:
                    body = response.read(MAX_RESPONSE_BYTES + 1)
            except HTTPError as exc:
                status = exc.code
                wait_hint = retry_after_seconds(exc.headers.get("Retry-After")) if exc.headers else 0
                exc.close()
                retryable = status == 429 or 500 <= status < 600
                reason = f"HTTP {status}"
            except (OSError, HTTPException) as exc:
                retryable = True
                reason = f"{type(exc).__name__}: {exc}"
            else:
                self.next_request = self.clock() + self.interval
                if len(body) > MAX_RESPONSE_BYTES:
                    raise CollectionError("Response exceeded the 16 MiB size limit.")
                archive(body)
                return parse_bindings(body)

            wait = max(2 ** attempt, wait_hint)
            will_retry = retryable and attempt < self.retries and wait <= MAX_RETRY_WAIT
            self.request_errors.append({
                "stage": stage, "attempt": attempt + 1, "error": reason,
                "retrying": will_retry,
            })
            if not will_retry:
                if retryable and wait_hint > MAX_RETRY_WAIT:
                    reason += f" (Retry-After exceeds {MAX_RETRY_WAIT}s wait limit)"
                raise CollectionError(reason)
            self.next_request = self.clock() + max(self.interval, wait)


def parse_bindings(body):
    """Decode the SPARQL Results JSON envelope and validate its RDF terms."""
    try:
        payload = json.loads(body)
        variables = payload["head"]["vars"]
        rows = payload["results"]["bindings"]
        if not isinstance(variables, list) or not all(isinstance(var, str) for var in variables):
            raise ValueError("invalid result variables")
        if not isinstance(rows, list):
            raise ValueError("bindings must be a list")
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("binding must be an object")
            for variable, term in row.items():
                if (variable not in variables or not isinstance(term, dict)
                        or term.get("type") not in ("uri", "literal", "typed-literal", "bnode")
                        or not isinstance(term.get("value"), str)):
                    raise ValueError("invalid RDF term")
        return rows
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        raise CollectionError(f"Malformed SPARQL JSON response: {exc}") from exc


def mission_id(row):
    term = row.get("mission", {})
    entity = ENTITY_URI.fullmatch(term.get("value", ""))
    if term.get("type") != "uri" or not entity:
        raise CollectionError("Missing or invalid Wikidata mission URI.")
    return entity[1]


def extract_metadata(bindings, ids, retrieved_at):
    """Group distinct values by QID and field, preserving raw values and labels."""
    records = {}
    seen_values = {}
    repeated_values = 0
    for row in bindings:
        qid = mission_id(row)
        field = row.get("field", {}).get("value")
        if (qid not in ids or field not in METADATA_FIELDS or field in UNSUPPORTED_FIELDS
                or "value" not in row):
            raise CollectionError("Unexpected mission, field or term in metadata response.")
        if qid not in records:
            records[qid] = {
                "wikidata_id": qid, **{name: [] for name in METADATA_FIELDS},
                "wikidata_source_url": f"https://www.wikidata.org/wiki/{qid}",
                "retrieved_at": retrieved_at,
            }

        term = row["value"]
        value = term["value"]
        if not value or term["type"] == "bnode" or re.match(
            r"https?://www\.wikidata\.org/\.well-known/genid/", value
        ):
            continue
        label = row.get("label", {}).get("value")
        signature = qid, field, value
        if signature in seen_values:
            repeated_values += 1
            entry = seen_values[signature]
            if label and ("label" not in entry or label < entry["label"]):
                entry["label"] = label
            continue
        entry = {"value": value}
        if label:
            entry["label"] = label
        seen_values[signature] = entry
        records[qid][field].append(entry)

    for record in records.values():
        for field in METADATA_FIELDS:
            record[field].sort(key=lambda entry: (entry["value"], entry.get("label", "")))
    return records, repeated_values


def write_csv(path, records, *, history=False):
    """Write one row per QID with JSON arrays in the populated metadata cells."""
    json_fields = (*METADATA_FIELDS, "retrieval_history") if history else METADATA_FIELDS
    fields = (*CSV_FIELDS, "retrieval_history") if history else CSV_FIELDS
    with atomic_output(path) as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for qid in sorted(records):
            row = records[qid].copy()
            for field in json_fields:
                row[field] = json.dumps(row[field], ensure_ascii=False) if row[field] else ""
            writer.writerow(row)


def collect_missions(limit=20, page_size=25, *, client=None, raw_dir=RAW_DIR,
                     mode="live", previous_ids=frozenset()):
    """Collect a stratified sample and persist what was received, including failures."""
    if limit < 1 or not 1 <= page_size <= 50:
        raise ValueError("limit must be positive and page size must be 1–50")
    if mode not in {"live", "mocked"}:
        raise ValueError("mode must be live or mocked")
    client = client if client is not None else SparqlClient()
    before_attempts = client.attempt_count
    before_errors = len(client.request_errors)
    started_at = utc_timestamp()
    discovery = Template((QUERIES / "space_missions.sparql").read_text(encoding="utf-8"))
    destinations = Template((QUERIES / "mission_destinations.sparql").read_text(encoding="utf-8"))
    metadata = Template((QUERIES / "mission_metadata.sparql").read_text(encoding="utf-8"))
    discovery_size = min(page_size, (limit + len(SCOPES) - 1) // len(SCOPES))
    active = deque(SCOPES)
    buffers = {scope: deque() for scope in SCOPES}
    offsets = Counter()
    seen_ids = set()
    records = {}
    scope_counts = dict.fromkeys(SCOPES, 0)
    selected_scopes = {}
    duplicates = repeated_values = 0
    failures = []
    raw_files = []
    raw_dir.mkdir(parents=True, exist_ok=True)
    run_dir = Path(mkdtemp(prefix="run-", dir=raw_dir))
    report_path = run_dir / "collection_report.json"
    start = {"mode": mode, "started_at": started_at, "requested_limit": limit}
    write_json(run_dir / "collection_start.json", start)
    skipped_known = 0
    csv_path = None

    def request_rows(query, stage):
        def archive(body):
            path = run_dir / f"{len(raw_files) + 1:03d}-{stage}.json"
            with atomic_output(path, binary=True) as stream:
                stream.write(body)
            raw_files.append(artifact_path(path))

        return client.select(query, archive, stage=stage)

    try:
        while active and len(seen_ids) < limit:
            pending = []
            while active and len(pending) < page_size and len(seen_ids) < limit:
                scope = active.popleft()
                stage = f"discovery-{scope}"
                buffer = buffers[scope]
                if not buffer and offsets[scope] >= 0:
                    classes, target = SCOPES[scope]
                    template = destinations if target else discovery
                    query = template.substitute(classes=" ".join(f"wd:{qid}" for qid in classes),
                                                destination=target, offset=offsets[scope],
                                                limit=discovery_size)
                    ids = [mission_id(row) for row in request_rows(query, stage)]
                    if len(ids) > discovery_size:
                        raise CollectionError("Discovery page exceeded the requested size.")
                    buffer.extend(ids)
                    offsets[scope] = offsets[scope] + len(ids) if len(ids) == discovery_size else -1
                if buffer:
                    qid = buffer.popleft()
                    if qid in previous_ids:
                        skipped_known += 1
                    elif qid in seen_ids:
                        duplicates += 1
                    else:
                        seen_ids.add(qid)
                        selected_scopes[qid] = scope
                        pending.append(qid)
                if buffer or offsets[scope] >= 0:
                    active.append(scope)

            if pending:
                stage = "metadata"
                query = metadata.substitute(missions=" ".join(f"wd:{qid}" for qid in pending))
                batch, skipped = extract_metadata(request_rows(query, stage), set(pending),
                                                  utc_timestamp())
                if batch:
                    write_csv(run_dir / f"batch-{len(raw_files):03d}.csv", batch)
                repeated_values += skipped
                records.update(batch)
                for qid in batch:
                    scope_counts[selected_scopes[qid]] += 1
                missing = sorted(set(pending) - batch.keys())
                if missing:
                    failures.append({
                        "stage": stage, "error": "No metadata bindings for selected entities.",
                        "wikidata_ids": missing,
                    })
    except CollectionError as exc:
        failures.append({"stage": stage, "error": str(exc)})

    if records:
        csv_path = run_dir / "missions.csv"
        write_csv(csv_path, records)
    count = len(records)
    if failures:
        status = "partial" if records else "failed"
    else:
        status = "completed" if records else "empty"
    report = {
        **start,
        "status": status,
        "finished_at": utc_timestamp(),
        "source": {"name": "Wikidata Query Service", "endpoint": ENDPOINT,
                   "entity_url_template": "https://www.wikidata.org/wiki/{wikidata_id}"},
        "run_id": run_dir.name,
        "report_path": artifact_path(report_path),
        "metadata_batch_size": page_size,
        "discovery_page_size": discovery_size,
        "unique_candidates": len(seen_ids),
        "unique_missions": count,
        "missions_by_first_discovery_scope": scope_counts,
        "duplicate_discovery_occurrences": duplicates,
        "previously_collected_occurrences_skipped": skipped_known,
        "duplicate_metadata_values": repeated_values,
        "field_completeness": field_completeness(records, CSV_FIELDS),
        "unsupported_fields": UNSUPPORTED_FIELDS,
        "request_attempts": client.attempt_count - before_attempts,
        "request_errors": client.request_errors[before_errors:],
        "failures": failures,
        "raw_responses": raw_files,
        "extracted_csv": artifact_path(csv_path) if csv_path else None,
        "sample_records": [records[qid] for qid in sorted(records)[:3]],
    }
    write_json(report_path, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=20, help="maximum unique mission entities")
    parser.add_argument("--page-size", type=int, default=25, help="maximum entities per batch")
    parser.add_argument("--timeout", type=float, default=25, help="socket timeout in seconds")
    parser.add_argument("--retries", type=int, default=2, help="transient retries per request (0–4)")
    parser.add_argument("--interval", type=float, default=2, help="seconds between requests (minimum 1)")
    args = parser.parse_args(argv)
    if args.interval < 1:
        parser.error("--interval must be at least one second")
    contact = os.environ.get("WIKIDATA_CONTACT", "").strip()
    user_agent = f"{USER_AGENT} {contact}" if contact else USER_AGENT
    try:
        client = SparqlClient(user_agent=user_agent, timeout=args.timeout, retries=args.retries,
                              interval=args.interval)
        with dataset_lock(RAW_DIR):
            report = collect_missions(args.limit, args.page_size, client=client)
    except ValueError as exc:
        parser.error(str(exc))
    except OSError as exc:
        parser.exit(1, f"Could not read queries or write collection artifacts: {exc}\n")
    print(f"{report['status']}: {report['unique_missions']} unique missions. "
          f"Report: {report['report_path']}")
    return int(report["status"] != "completed")


if __name__ == "__main__":
    raise SystemExit(main())
