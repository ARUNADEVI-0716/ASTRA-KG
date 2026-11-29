"""Collect a bounded set of public NASA LLIS lessons using the public web app's data route."""

import argparse
import csv
from html.parser import HTMLParser
import json
import re
from pathlib import Path
from tempfile import mkdtemp
from time import monotonic
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

from ._common import (
    ROOT, HttpClient, RequestError, artifact_path, atomic_output, dataset_lock,
    field_completeness, utc_timestamp, write_json,
)


ORIGIN = "https://llis.nasa.gov"
RAW = ROOT / "data/raw/nasa_llis"
OUTPUT = ROOT / "data/processed/nasa_llis_lessons.csv"
REPORT = ROOT / "data/evaluation/nasa_llis_collection_report.json"
SELECTION = ROOT / "pipeline/collectors/nasa_llis_selection.json"
AGENT = "ASTRA-KG/0.1 (public NASA LLIS research pilot)"
FIELDS = tuple("""
lesson_id lesson_date submitting_organization subject abstract driving_event lesson_learned
recommendations recurrence_control_effectiveness program_relation project_phase
mission_directorates topics attachments original_lesson_url retrieved_at
""".split())
LIST_FIELDS = {"mission_directorates", "topics", "attachments"}


class LessonError(ValueError):
    pass


class RestrictedLesson(LessonError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class LessonText(HTMLParser):
    """Keep source wording and delimit visible HTML blocks and list items."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden = tag
        if not self.hidden and tag in {"p", "br", "li", "div", "tr", "blockquote", "h2", "h3", "h4"}:
            self.parts.append("\n")
        if not self.hidden and tag in {"td", "th"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = None
        if not self.hidden and tag in {"p", "li", "div", "tr", "blockquote", "h2", "h3", "h4"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def text_value(value):
    if not isinstance(value, str):
        return ""
    if re.search(r"</?[a-zA-Z][^>]*>", value):
        parser = LessonText()
        parser.feed(value)
        parser.close()
        value = "\n".join(line.strip() for line in "".join(parser.parts).splitlines() if line.strip())
    value = value.strip()
    return "" if value.casefold() in {"none", "n/a", "not applicable", "null"} else value


def labels(value):
    if isinstance(value, dict):
        value = value.get("name")
    if not isinstance(value, list):
        value = [value]
    return list(filter(None, map(text_value, value)))


def attachments(source):
    results = []
    modern = source.get("attachments")
    if isinstance(modern, list):
        for item in modern:
            if isinstance(item, dict):
                results.append(item)
            elif text_value(item):
                results.append({"value": item})
    # Older records carry numbered attachment fields outside the modern array.
    indexes = {int(match[1]) for key in source
               if (match := re.fullmatch(r"document(?:Name|Description|Url)(\d+)", key))}
    for index in sorted(indexes):
        item = {key.lower(): value for key in ("Name", "Description", "Url")
                if (value := text_value(source.get(f"document{key}{index}")))}
        if item:
            results.append(item)
    normalized = []
    for item in results:
        item = item.copy()
        if isinstance(item.get("url"), str):
            url = urljoin(ORIGIN, item["url"])
            if urlsplit(url).scheme in {"https", "http"}:
                item["url"] = url
        if item and item not in normalized:
            normalized.append(item)
    return normalized


def parse_lesson(body, requested, retrieved_at):
    try:
        payload = json.loads(body)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise LessonError("Invalid JSON lesson response or unexpected HTML") from exc
    return parse_record(payload, requested, retrieved_at)


def parse_record(payload, requested, retrieved_at, *, search_hit=False):
    """Parse the same public lesson fields from a detail response or a search hit."""
    try:
        source = payload["_source"]
        if (not search_hit and payload.get("found") is not True) or not isinstance(source, dict):
            raise LessonError("Lesson is unavailable")
        actual = str(source.get("lesson_number"))
        if actual != requested or str(payload.get("_id")) != requested:
            raise LessonError("Returned lesson ID does not match the requested ID")
        restriction = text_value(source.get("restriction"))
        if restriction and restriction.casefold() not in {"public", "unrestricted"}:
            raise RestrictedLesson("Source declares a use restriction")
        title = text_value(source.get("title"))
        if not title:
            raise LessonError("Lesson has no subject")
        org = labels(source.get("organization"))
        return {
            "lesson_id": actual, "lesson_date": text_value(source.get("lesson_date")),
            "submitting_organization": "; ".join(org), "subject": title,
            "abstract": text_value(source.get("lessonAbstract")),
            "driving_event": text_value(source.get("drivingEvent")) or text_value(source.get("description_event")),
            "lesson_learned": text_value(source.get("lesson_learned")) or text_value(source.get("lesson")),
            "recommendations": text_value(source.get("recommendation")),
            "recurrence_control_effectiveness": text_value(source.get("evidence")),
            "program_relation": text_value(source.get("programRelation")),
            "project_phase": text_value(source.get("programPhase")),
            "mission_directorates": labels(source.get("missionDirectorate")),
            "topics": labels(source.get("categories")),
            "attachments": attachments(source),
            "original_lesson_url": f"{ORIGIN}/lesson/{actual}", "retrieved_at": retrieved_at,
        }
    except (KeyError, TypeError, AttributeError) as exc:
        raise LessonError("Unexpected LLIS lesson structure") from exc


def request(client, route, accept):
    return client.request(Request(f"{ORIGIN}{route}", headers={"Accept": accept}), stage=route)


def collect(selection, *, client=None, raw_dir=RAW, output=OUTPUT, report_path=REPORT):
    if len(selection) < 1 or len(selection) > 10:
        raise ValueError("Select one to ten lesson entries")
    for item in selection:
        if not re.fullmatch(r"[1-9][0-9]*", item["lesson_id"]) or not item["rationale"].strip():
            raise ValueError("Each lesson requires a numeric ID and selection rationale")
    client = client or HttpClient(user_agent=AGENT, opener=build_opener(NoRedirect()).open)
    if client.interval < 1:
        raise ValueError("LLIS requires at least one second between requests")
    began = monotonic()
    inspected = 0
    attempts_before = client.attempt_count
    errors_before = len(client.request_errors)
    duplicates = 0
    failures = []
    records = {}
    seen = set()
    with dataset_lock(raw_dir, name="NASA LLIS pilot"):
        run = Path(mkdtemp(prefix="run-", dir=raw_dir))
        try:
            robots_body = request(client, "/robots.txt", "text/plain")
            (run / "robots.txt").write_bytes(robots_body)
            robots = RobotFileParser()
            robots.parse(robots_body.decode("utf-8-sig").splitlines())
            first = f"/lesson/{selection[0]['lesson_id']}"
            if not robots.can_fetch(client.user_agent, f"{ORIGIN}{first}"):
                raise LessonError("robots.txt disallows the lesson route")
            (run / "lesson-shell.html").write_bytes(request(client, first, "text/html"))
            for item in selection:
                lesson_id = item["lesson_id"]
                if lesson_id in seen:
                    duplicates += 1
                    continue
                seen.add(lesson_id)
                route = f"/llis/lesson/{lesson_id}"
                if not all(robots.can_fetch(client.user_agent, f"{ORIGIN}{path}")
                           for path in (route, f"/lesson/{lesson_id}")):
                    raise LessonError("robots.txt disallows a lesson or record route")
                try:
                    body = request(client, route, "application/json")
                except RequestError as exc:
                    failures.append({"lesson_id": lesson_id, "stage": "request", "error": str(exc)})
                    if not str(exc).startswith("HTTP 404"):
                        break
                    continue
                inspected += 1
                try:
                    record = parse_lesson(body, lesson_id, utc_timestamp())
                except RestrictedLesson as exc:
                    failures.append({"lesson_id": lesson_id, "stage": "restriction", "error": str(exc)})
                    break
                except LessonError as exc:
                    (run / f"{lesson_id}.response").write_bytes(body)
                    failures.append({"lesson_id": lesson_id, "stage": "parse", "error": str(exc)})
                    if body.lstrip().startswith(b"<"):
                        break
                else:
                    (run / f"{lesson_id}.json").write_bytes(body)
                    records[lesson_id] = record
        except (RequestError, LessonError, UnicodeError) as exc:
            failures.append({"stage": "preflight", "error": str(exc)})

        report = {
            "retrieval_method": "public Ember application data route",
            "archive": artifact_path(run), "selection": selection,
            "lesson_pages_inspected": inspected, "records_extracted": len(records),
            "unique_lesson_ids": list(records), "duplicate_records": duplicates,
            "request_attempts": client.attempt_count - attempts_before,
            "request_errors": client.request_errors[errors_before:], "failures": failures,
            "failed_requests": sum(f["stage"] in {"preflight", "request"} for f in failures),
            "parsing_failures": sum(f["stage"] == "parse" for f in failures),
            "records_with_attachments": sum(bool(r["attachments"]) for r in records.values()),
            "field_completeness": field_completeness(records, FIELDS),
            "duration_seconds": round(monotonic() - began, 3), "finished_at": utc_timestamp(),
        }
        if records:
            output.parent.mkdir(parents=True, exist_ok=True)
            with atomic_output(output) as stream:
                writer = csv.DictWriter(stream, fieldnames=FIELDS)
                writer.writeheader()
                for record in records.values():
                    writer.writerow({
                        field: (json.dumps(value, ensure_ascii=False) if value else "")
                        if field in LIST_FIELDS else value for field, value in record.items()
                    })
        report_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(run / "collection_report.json", report)
        write_json(report_path, report)
        return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, default=SELECTION)
    parser.add_argument("--interval", type=float, default=2)
    args = parser.parse_args(argv)
    try:
        selections = json.loads(args.selection.read_text(encoding="utf-8"))
        client = HttpClient(user_agent=AGENT, interval=args.interval,
                            opener=build_opener(NoRedirect()).open)
        report = collect(selections, client=client,
                         output=OUTPUT.with_name("nasa_llis_manual_selection.csv"),
                         report_path=REPORT.with_name("nasa_llis_manual_selection_report.json"))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"LLIS collection could not start: {exc}\n")
    print(f"{report['records_extracted']} lessons extracted. Report: {REPORT}")
    return int(bool(report["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
