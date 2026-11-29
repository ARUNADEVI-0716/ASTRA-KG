"""Expand the NASA LLIS catalog through the public web application's search route."""

import argparse
from collections import Counter, defaultdict, deque
import csv
import json
from pathlib import Path
import re
from tempfile import mkdtemp
from time import monotonic
from urllib.request import Request, build_opener
from urllib.robotparser import RobotFileParser

from ._common import HttpClient, RequestError, artifact_path, atomic_output, dataset_lock, field_completeness, utc_timestamp, write_json
from .nasa_llis_collector import (
    AGENT, FIELDS, LIST_FIELDS, ORIGIN, OUTPUT, RAW, REPORT, LessonError, NoRedirect,
    RestrictedLesson, parse_record, request,
)


PILOT = OUTPUT.with_name("nasa_llis_pilot.csv")
QUALITY = REPORT.with_name("nasa_llis_consolidated_report.json")
QUERIES = Path(__file__).with_name("nasa_llis_searches.json")
SEARCH = "/llis/lesson/_search"
EXTRA = ("matched_search_terms", "engineering_domains", "classification_rationale",
         "classification_method", "relevance", "retrieval_history")
OFF_TOPIC = re.compile(r"\b(?:human resources|employee benefits|public outreach|press release)\b", re.I)


def classify(record, searches):
    """Explain literal cues and retain weakly supported cases for review."""
    summary = " ".join((record["subject"], record["abstract"], *record["topics"])).casefold()
    narrative = " ".join(record[field] for field in
                         ("driving_event", "lesson_learned", "recommendations")).casefold()
    rationale = {}
    for query in searches:
        evidence = {}
        for cue in query["cues"]:
            pattern = rf"\b{re.escape(cue.casefold())}\b"
            if re.search(pattern, summary):
                evidence[cue] = "title_abstract_or_topic"
            elif re.search(pattern, narrative):
                evidence[cue] = "narrative"
        if evidence:
            rationale[query["domain"]] = evidence
    strong = any("title_abstract_or_topic" in cues.values() or len(cues) >= 2
                 for cues in rationale.values())
    status = "relevant" if strong else "uncertain"
    if not rationale and (match := OFF_TOPIC.search(record["subject"])):
        status = "irrelevant"
        rationale["off_topic"] = match[0]
    if not rationale:
        rationale["review"] = "No configured domain cue was found"
    return {
        "engineering_domains": [key for key in rationale if key not in {"off_topic", "review"}],
        "classification_rationale": rationale,
        "classification_method": "literal_domain_cues_v1",
        "relevance": status,
    }


def decode_page(body, size):
    try:
        payload = json.loads(body)
        hits = payload["hits"]["hits"]
        total = payload["hits"]["total"]
        if isinstance(total, dict):
            total = total["value"]
        if (not isinstance(hits, list) or len(hits) > size or type(total) is not int
                or total < 0 or payload.get("timed_out") is True
                or payload.get("_shards", {}).get("failed", 0)):
            raise ValueError("Invalid, timed out or incomplete search response")
    except (KeyError, TypeError, AttributeError, UnicodeError, ValueError) as exc:
        raise LessonError("Malformed or incomplete LLIS search response") from exc
    return hits, total


def search_page(client, term, offset, size):
    body = json.dumps({"sort": [{"_score": "desc"}], "from": offset, "size": size,
                       "query": {"query_string": {"query": term}}}).encode()
    req = Request(f"{ORIGIN}{SEARCH}", data=body,
                  headers={"Content-Type": "application/json", "Accept": "application/json"})
    return client.request(req, stage=f"search {term} [{offset}]")


def exclude_restricted(body, hits):
    """Keep unrestricted hits while withholding source data marked restricted."""
    withheld = 0
    for index, hit in enumerate(hits):
        lesson_id = search_id(hit)
        if not lesson_id:
            continue
        try:
            parse_record(hit, lesson_id, "", search_hit=True)
        except RestrictedLesson:
            hits[index] = {"withheld": True}
            withheld += 1
        except LessonError:
            pass
    if withheld:
        payload = json.loads(body)
        payload["hits"]["hits"] = hits
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return body, withheld


def read_pilot(pilot, pilot_report, raw):
    """Bootstrap from the immutable pilot CSV, including in a clean checkout."""
    records = {}
    history = defaultdict(list)
    if not pilot.is_file():
        return records, history
    archive = None
    if pilot_report.is_file():
        archive = raw / Path(json.loads(pilot_report.read_text(encoding="utf-8"))["archive"]).name
    with pilot.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            lesson_id = row["lesson_id"]
            records[lesson_id] = {field: json.loads(row[field] or "[]") if field in LIST_FIELDS
                                  else row[field] for field in FIELDS}
            history[lesson_id].append({
                "source_kind": "pilot_detail", "retrieved_at": row["retrieved_at"],
                "snapshot_csv": artifact_path(pilot),
                "raw_response": artifact_path(archive / f"{lesson_id}.json") if archive else None,
            })
    return records, history


def read_archive(raw):
    pages = {}
    records = {}
    runs = []
    for run in sorted(raw.glob("run-*"), key=lambda path: path.stat().st_mtime_ns):
        start = run / "search_start.json"
        if not start.is_file():
            continue
        info = json.loads(start.read_text(encoding="utf-8"))
        result = run / "search_report.json"
        outcome = (json.loads(result.read_text(encoding="utf-8")) if result.is_file()
                   else {"status": "interrupted", "request_failures": [],
                         "duration_seconds": None})
        runs.append({"run_id": run.name, **info, **outcome})
        for path in sorted(run.glob("search-*.meta.json")):
            page = json.loads(path.read_text(encoding="utf-8"))
            body = path.with_name(path.name.replace(".meta.json", ".json"))
            if body.is_file() and page["validated"]:
                hits, total = decode_page(body.read_bytes(), page["size"])
                key = page["term"], page["offset"], page["size"]
                pages.setdefault(key, (page, hits, total, body))
        for path in sorted(run.glob("selected-*.json")):
            row = json.loads(path.read_text(encoding="utf-8"))
            old = records.get(row["lesson_id"])
            if old is None or old["retrieved_at"] < row["retrieved_at"]:
                records[row["lesson_id"]] = row
    return pages, records, runs


def search_id(hit):
    lesson_id = str(hit.get("_id")) if isinstance(hit, dict) else ""
    return lesson_id if re.fullmatch(r"[1-9][0-9]*", lesson_id) else None


def publish(records, history, pages, runs, searches, output, quality, *, initial, target):
    matched = defaultdict(set)
    seen = set()
    duplicates = invalid = withheld = 0
    for page, hits, _, body in pages.values():
        for index, hit in enumerate(hits):
            lesson_id = search_id(hit)
            if not lesson_id:
                if isinstance(hit, dict) and hit.get("withheld") is True:
                    withheld += 1
                else:
                    invalid += 1
                continue
            try:
                parse_record(hit, lesson_id, page["retrieved_at"], search_hit=True)
            except LessonError:
                invalid += 1
                continue
            if lesson_id in seen:
                duplicates += 1
            seen.add(lesson_id)
            if lesson_id not in records:
                continue
            matched[lesson_id].add(page["term"])
            history[lesson_id].append({
                "source_kind": "search_hit", "search_term": page["term"],
                "retrieved_at": page["retrieved_at"], "raw_response": artifact_path(body),
                "hit_index": index,
            })

    rows = {}
    for lesson_id, record in sorted(records.items(), key=lambda item: int(item[0])):
        rows[lesson_id] = {**record, **classify(record, searches),
                           "matched_search_terms": sorted(matched[lesson_id]),
                           "retrieval_history": sorted(history[lesson_id],
                                                       key=lambda item: item["retrieved_at"])}
    domains = Counter(name for row in rows.values() for name in row["engineering_domains"])
    relevance = Counter(row["relevance"] for row in rows.values())
    report = {
        "generated_at": utc_timestamp(), "target": target,
        "search_terms": list(dict.fromkeys(page["term"] for page, *_ in pages.values())),
        "total_search_hits": sum(len(hits) for _, hits, _, _ in pages.values()),
        "unique_search_lesson_ids": len(seen), "duplicate_hits": duplicates, "invalid_hits": invalid,
        "restricted_hits_withheld": withheld,
        "unique_lesson_count": len(rows), "unique_lesson_ids": list(rows),
        "previously_archived_records": initial, "newly_collected_lessons": len(rows) - initial,
        "relevance": {key: relevance[key] for key in ("relevant", "uncertain", "irrelevant")},
        "review_ids": {status: [key for key, row in rows.items() if row["relevance"] == status]
                       for status in ("uncertain", "irrelevant")},
        "domain_distribution": {query["domain"]: domains[query["domain"]] for query in searches},
        "field_completeness": field_completeness(rows, (*FIELDS, *EXTRA)),
        "request_failures": [failure for run in runs for failure in run["request_failures"]],
        "search_pages_reused": sum(run.get("pages_reused", 0) for run in runs),
        "duration_seconds": round(sum(run["duration_seconds"] or 0 for run in runs), 3),
        "runs": runs,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with atomic_output(output) as stream:
        writer = csv.DictWriter(stream, fieldnames=(*FIELDS, *EXTRA))
        writer.writeheader()
        for row in rows.values():
            writer.writerow({key: (json.dumps(value, ensure_ascii=False) if value else "")
                             if isinstance(value, (dict, list)) else value
                             for key, value in row.items()})
    quality.parent.mkdir(parents=True, exist_ok=True)
    write_json(quality, report)
    return report


def expand(limit, size, max_pages, searches, *, client=None, raw=RAW, pilot=PILOT,
           pilot_report=REPORT, output=OUTPUT, quality=QUALITY, merge_only=False):
    if not 1 <= limit <= 100 or not 1 <= size <= 30 or not 1 <= max_pages <= 10:
        raise ValueError("limit must be 1–100, page size 1–30, pages per term 1–10")
    terms = list(dict.fromkeys(query["term"] for query in searches))
    if not terms or not all(term.strip() for term in terms):
        raise ValueError("At least one nonempty search term is required")
    client = client or HttpClient(user_agent=AGENT, opener=build_opener(NoRedirect()).open)
    if client.interval < 1:
        raise ValueError("LLIS requires at least one second between requests")
    with dataset_lock(raw, name="NASA LLIS collection"):
        baseline, history = read_pilot(pilot, pilot_report, raw)
        cached, archived, _ = read_archive(raw)
        initial = len(baseline.keys() | archived.keys())
        if not merge_only and initial < limit:
            collect_searches(client, raw, baseline.keys() | archived.keys(), cached, terms,
                             limit, size, max_pages)
        pages, archived, runs = read_archive(raw)
        records = {**archived, **baseline}
        return publish(records, history, pages, runs, searches, output, quality,
                       initial=initial, target=limit)


def collect_searches(client, raw, known, cached, terms, limit, size, max_pages):
    run = Path(mkdtemp(prefix="run-", dir=raw))
    start = monotonic()
    before = client.attempt_count
    errors_before = len(client.request_errors)
    write_json(run / "search_start.json", {"started_at": utc_timestamp(), "target": limit,
                                           "configured_search_terms": terms})
    status = "exhausted"
    failures = []
    used_cache = pages_fetched = selected = 0
    try:
        robots_body = request(client, "/robots.txt", "text/plain")
        (run / "robots.txt").write_bytes(robots_body)
        robots = RobotFileParser()
        robots.parse(robots_body.decode("utf-8-sig").splitlines())
        if not robots.can_fetch(client.user_agent, ORIGIN + SEARCH):
            raise LessonError("robots.txt disallows the search route")

        offsets = dict.fromkeys(terms, 0)
        buffers = {term: deque() for term in terms}
        active = deque(terms)
        while active and len(known) < limit:
            term = active.popleft()
            offset = offsets[term]
            if not buffers[term] and offset >= 0:
                key = term, offset, size
                if key in cached:
                    page, hits, total, _ = cached[key]
                    used_cache += 1
                else:
                    body = search_page(client, term, offset, size)
                    pages_fetched += 1
                    body_path = run / f"search-{pages_fetched:03d}.json"
                    try:
                        hits, total = decode_page(body, size)
                    except LessonError:
                        with atomic_output(body_path, binary=True) as stream:
                            stream.write(body)
                        raise
                    body, withheld = exclude_restricted(body, hits)
                    page = {"term": term, "offset": offset, "size": size,
                            "retrieved_at": utc_timestamp(), "validated": True,
                            "restricted_hits_withheld": withheld}
                    write_json(body_path.with_suffix(".meta.json"), page)
                    with atomic_output(body_path, binary=True) as stream:
                        stream.write(body)
                buffers[term].extend((hit, page["retrieved_at"]) for hit in hits)
                next_offset = offset + size
                offsets[term] = (next_offset if len(hits) == size and next_offset < total
                                 and next_offset < size * max_pages else -1)
            if buffers[term]:
                hit, timestamp = buffers[term].popleft()
                lesson_id = search_id(hit)
                if lesson_id and lesson_id not in known:
                    if not robots.can_fetch(client.user_agent, f"{ORIGIN}/lesson/{lesson_id}"):
                        raise LessonError("robots.txt disallows a discovered lesson route")
                    try:
                        record = parse_record(hit, lesson_id, timestamp, search_hit=True)
                    except RestrictedLesson:
                        raise
                    except LessonError:
                        pass
                    else:
                        write_json(run / f"selected-{lesson_id}.json", record)
                        known.add(lesson_id)
                        selected += 1
            if buffers[term] or offsets[term] >= 0:
                active.append(term)
        if len(known) >= limit:
            status = "completed"
    except KeyboardInterrupt:
        status = "interrupted"
    except (RequestError, LessonError, UnicodeError) as exc:
        status = "partial" if selected else "failed"
        failures.append({"error": str(exc)})
    write_json(run / "search_report.json", {
        "status": status, "finished_at": utc_timestamp(), "pages_reused": used_cache,
        "search_responses_received": pages_fetched, "committed_lessons": selected,
        "request_attempts": client.attempt_count - before, "request_failures": failures,
        "request_errors": client.request_errors[errors_before:],
        "duration_seconds": round(monotonic() - start, 3),
    })


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--page-size", type=int, default=15)
    parser.add_argument("--pages-per-term", type=int, default=4)
    parser.add_argument("--queries", type=Path, default=QUERIES)
    parser.add_argument("--interval", type=float, default=2)
    parser.add_argument("--timeout", type=float, default=25)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--merge-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        queries = json.loads(args.queries.read_text(encoding="utf-8"))
        client = HttpClient(user_agent=AGENT, interval=args.interval, timeout=args.timeout,
                            retries=args.retries, opener=build_opener(NoRedirect()).open)
        report = expand(args.limit, args.page_size, args.pages_per_term, queries,
                        client=client, merge_only=args.merge_only)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Could not update LLIS dataset: {exc}\n")
    print(f"{report['unique_lesson_count']} consolidated LLIS lessons. Report: {QUALITY}")
    if report["runs"] and report["runs"][-1]["status"] == "interrupted":
        return 130 if not args.merge_only and report["unique_lesson_count"] < args.limit else 0
    return int(not args.merge_only and report["unique_lesson_count"] < args.limit)


if __name__ == "__main__":
    raise SystemExit(main())
