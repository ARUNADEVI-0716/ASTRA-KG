"""Collect a bounded catalog from ESA's public mission pages."""

import argparse
from collections import Counter
import csv
from datetime import datetime
import json
from pathlib import Path
import re
from tempfile import mkdtemp
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

from ._common import (
    ROOT, HttpClient, RequestError, artifact_path, atomic_output, dataset_lock,
    field_completeness, utc_timestamp, write_json,
)
from .isro_collector import clean, decode


ORIGIN = "https://www.esa.int/"
AGENT = "ASTRA-KG/0.1 (public ESA mission metadata pilot)"
CONFIG = Path(__file__).with_name("esa_sources.json")
RAW = ROOT / "data/raw/esa"
OUTPUT = ROOT / "data/processed/esa_missions.csv"
REPORT = ROOT / "data/evaluation/esa_collection_report.json"
FIELDS = tuple("""esa_record_id mission_name mission_category mission_description launch_date
planned_launch_date mission_end_date mission_status mission_outcome destination spacecraft
launch_vehicle participating_agencies agency_role official_source_url source_type retrieved_at
source_observations""".split())
DATE_FIELDS = {"launch_date", "planned_launch_date", "mission_end_date"}
CONFLICT_FIELDS = DATE_FIELDS | {"mission_status", "mission_outcome", "launch_vehicle",
                                 "agency_role", "destination"}


class SameOriginRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_esa_url(newurl):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def is_esa_url(url):
    parts = urlsplit(url)
    return (parts.scheme, parts.netloc) == ("https", "www.esa.int")


def new_client():
    return HttpClient(user_agent=AGENT, opener=build_opener(SameOriginRedirect()).open)


def parse_date(value):
    if re.fullmatch(r"\d{4}", value):
        return value
    for pattern in ("%d.%m.%Y", "%d/%m/%Y", "%d %B %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            continue
    return ""


def catalog_rows(body, kind):
    """Parse only the observed mission table layouts."""
    result = []
    stage = ""
    columns = []
    recognized = False
    for row in decode(body).rows:
        cells = [cell["text"] for cell in row]
        if kind == "navigator":
            if cells == ["Sun", "Solar System", "Astrophysics", "Fundamental Physics"]:
                columns = cells
                recognized = True
            elif len(cells) == 1 and cells[0] in {
                "Operations/Post-Operations", "Implementation", "Legacy",
                "Missions of Opportunity and Collaborative Missions",
            }:
                stage = cells[0]
            elif columns and stage and len(cells) == 4:
                for category, cell in zip(columns, cells):
                    match = re.fullmatch(r"(.+?)\s*\[(\d{4})\]", cell)
                    if match:
                        name, year = match.groups()
                        values = {"mission_category": category}
                        if stage == "Implementation":
                            values.update(planned_launch_date=year, mission_status="Planned")
                        elif stage == "Legacy":
                            values.update(launch_date=year)
                        else:
                            values["launch_date"] = year
                        result.append((name, values, stage))
        elif kind == "history":
            if cells[2:] == ["Purpose", "Launch date", "Note", "Mission duration"]:
                recognized = True
            elif recognized and len(cells) == 6:
                _, name, category, raw_date, note, duration = cells
                values = {"mission_category": category}
                if date := parse_date(raw_date):
                    values["launch_date"] = date
                if duration.casefold() == "ongoing":
                    values["mission_status"] = "Ongoing"
                elif re.search(r"\bcomplete\b", note, re.I):
                    values["mission_status"] = "Complete"
                result.append((name, values, raw_date))
        elif kind == "operations":
            if cells[:3] == ["Name", "Programme", "Description"]:
                stage = "Ongoing" if len(cells) == 5 else "Planned"
                recognized = True
            elif stage and (len(cells) == 5 if stage == "Ongoing" else len(cells) == 3):
                name, category, *_ = cells
                values = {"mission_category": category, "mission_status": stage}
                if stage == "Ongoing" and (date := parse_date(cells[-1])):
                    values["launch_date"] = date
                result.append((name.rstrip("*").strip(), values, stage))
    if not recognized:
        raise ValueError(f"ESA {kind} table header was missing")
    return result


def summarize(missions, observations):
    records = {}
    conflicts = []
    for key, config in missions.items():
        sources = observations.get(key, [])
        if not sources:
            continue
        row = dict.fromkeys(FIELDS, "")
        row.update(esa_record_id=f"esa-{key}", mission_name=config["name"],
                   source_observations=sources)
        row.update({field: sources[0][field] for field in
                    ("official_source_url", "source_type", "retrieved_at")})
        for field in FIELDS[2:-4]:
            values = []
            for source in sources:
                value = source["fields"].get(field)
                if value and value not in values:
                    values.append(value)
            if field in DATE_FIELDS:
                values = [value for value in values if not any(
                    other.startswith(value + "-") for other in values)]
            if len(values) > 1 and field in CONFLICT_FIELDS:
                conflicts.append({"esa_record_id": row["esa_record_id"], "field": field,
                                  "values": values})
            elif values:
                row[field] = values[0]
        # A source-specific plan is historical evidence when an actual launch is documented.
        if row["launch_date"] or any(source["fields"].get("launch_date") for source in sources):
            row["planned_launch_date"] = ""
        records[row["esa_record_id"]] = row
    return records, conflicts


def collect(config, *, client=None, raw=RAW, output=OUTPUT, report_path=REPORT):
    missions = config["missions"]
    if not 1 <= len(missions) <= 30 or not all(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", key)
                                               for key in missions):
        raise ValueError("Configure one to thirty missions with stable slugs")
    client = client or new_client()
    if client.interval < 1:
        raise ValueError("Use a request interval of at least one second")
    failures, responses = [], []
    observations = {}
    duplicates = 0
    with dataset_lock(raw, name="ESA mission collection"):
        run = Path(mkdtemp(prefix="run-", dir=raw))

        def fetch(path, kind, robots=None):
            url = urljoin(ORIGIN, path)
            if not is_esa_url(url) or (robots is not None and not robots.can_fetch(AGENT, url)):
                raise ValueError("URL is outside the allowed ESA routes")
            body = client.request(Request(url, headers={"Accept": "text/html, text/plain"}),
                                  stage=kind)
            suffix = "txt" if kind == "robots" else "html"
            archive = run / f"{len(responses) + 1:02d}-{kind}.{suffix}"
            with atomic_output(archive, binary=True) as stream:
                stream.write(body)
            response = {"official_source_url": url, "source_type": kind,
                        "raw_response": artifact_path(archive), "retrieved_at": utc_timestamp()}
            responses.append(response)
            return body, response

        def add(key, response, fields, locator):
            nonlocal duplicates
            entry = {**response, "fields": fields, "locator": locator}
            entries = observations.setdefault(key, [])
            if entry in entries:
                duplicates += 1
            else:
                entries.append(entry)

        robots = RobotFileParser()
        try:
            body, _ = fetch("robots.txt", "robots")
            robots.parse(body.decode("utf-8-sig").splitlines())
        except (RequestError, ValueError) as exc:
            failures.append({"source": "robots.txt", "error": str(exc)})
        if not failures:
            for kind, url in config["catalogs"].items():
                try:
                    body, response = fetch(url, kind, robots)
                    for name, fields, locator in catalog_rows(body, kind):
                        for key, mission in missions.items():
                            if mission.get(kind, mission["name"]).casefold() != name.casefold():
                                continue
                            if kind == "history" and mission.get("history_event"):
                                fields = {k: v for k, v in fields.items() if k != "launch_date"}
                            add(key, response, fields, {"listed_name": name, "source_cell": locator})
                except (RequestError, ValueError) as exc:
                    failures.append({"source": url, "error": str(exc)})
            for path, specs in config.get("details", []):
                try:
                    body, response = fetch(path, "detail", robots)
                    prose = clean("".join(decode(body).prose))
                    for key, rules in specs.items():
                        for field, pattern, *fixed in rules:
                            match = re.search(pattern, prose, re.I)
                            if not match:
                                failures.append({"source": path, "mission": key,
                                                 "field": field, "error": "Expected wording absent"})
                                continue
                            value = fixed[0] if fixed else match[1]
                            if field in DATE_FIELDS and not (value := parse_date(value)):
                                failures.append({"source": path, "field": field,
                                                 "error": "Unsupported date format"})
                                continue
                            add(key, response, {field: value}, {"matched_rule": pattern})
                except (RequestError, ValueError) as exc:
                    failures.append({"source": path, "error": str(exc)})

        records, conflicts = summarize(missions, observations)
        output.parent.mkdir(parents=True, exist_ok=True)
        if records:
            with atomic_output(output) as stream:
                writer = csv.DictWriter(stream, fieldnames=FIELDS)
                writer.writeheader()
                for row in records.values():
                    writer.writerow({field: json.dumps(value, ensure_ascii=False)
                                     if isinstance(value, list) else value for field, value in row.items()})
        report = {
            "target": len(missions), "unique_records": len(records), "duplicate_observations": duplicates,
            "missing_missions": [mission["name"] for key, mission in missions.items()
                                 if f"esa-{key}" not in records],
            "category_distribution": dict(Counter(row["mission_category"] or "Unspecified"
                                                   for row in records.values())),
            "field_completeness": field_completeness(records, FIELDS),
            "conflicts": conflicts, "failures": failures, "request_errors": client.request_errors,
            "sources": responses, "archive": artifact_path(run),
        }
        report_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(run / "collection_report.json", report)
        write_json(report_path, report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args()
    try:
        report = collect(json.loads(args.config.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"ESA collection error: {exc}\n")
    print(f"{report['unique_records']} ESA mission records. Report: {REPORT}")
    return int(bool(report["failures"] or report["missing_missions"]))


if __name__ == "__main__":
    raise SystemExit(main())
