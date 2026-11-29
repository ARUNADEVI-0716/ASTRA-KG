"""Collect a bounded pilot from ISRO's public mission listings."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from tempfile import mkdtemp
from urllib.parse import urljoin, urlsplit
from urllib.request import Request

from ._common import ROOT, HttpClient, RequestError, artifact_path, atomic_output, dataset_lock, field_completeness, utc_timestamp, write_json


ORIGIN = "https://www.isro.gov.in/"
CONFIG = Path(__file__).with_name("isro_sources.json")
RAW = ROOT / "data/raw/isro"
OUTPUT = ROOT / "data/processed/isro_missions.csv"
REPORT = ROOT / "data/evaluation/isro_collection_report.json"
AGENT = "ASTRA-KG/0.1 (ISRO public mission metadata pilot)"
FIELDS = tuple("""isro_record_id mission_name mission_category launch_date launch_vehicle
payloads spacecraft operational_status mission_outcome remarks agency official_source_url
source_type retrieved_at detail_url source_date_text payload_text source_observations""".split())
FAILURE = re.compile(r"(?:mission unsuccessful|launch unsuccessful|not accomplished)", re.I)
STATUS = re.compile(r"(?:not |partially )?operational(?:\s*\([^)]*\))?", re.I)


def clean(text):
    return " ".join(text.split())


def official_url(path):
    if not path or path.startswith("#"):
        return ""
    url = urljoin(ORIGIN, path)
    parts = urlsplit(url)
    if (parts.scheme, parts.netloc) != ("https", "www.isro.gov.in"):
        return ""
    return parts._replace(fragment="").geturl()


class MissionHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.rows = []
        self.row = None
        self.cell = None
        self.link = None
        self.hidden = None
        self.prose = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"script", "style"}:
            self.hidden = tag
        if tag == "table":
            self.depth += 1
        elif self.depth == 1 and tag == "tr":
            self.row = []
        elif self.depth == 1 and tag in {"td", "th"} and self.row is not None:
            self.cell = {"parts": [], "links": [], "span": attrs.get("colspan")}
        elif self.cell is not None and tag == "a":
            self.link = [attrs.get("href", ""), []]
        if tag in {"p", "br", "div", "li", "tr", "td", "th", "h1", "h2", "h3"}:
            self.handle_data(" ")

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = None
        if tag == "a" and self.link is not None:
            if self.cell is not None:
                href, parts = self.link
                self.cell["links"].append((official_url(href), clean("".join(parts))))
            self.link = None
        elif self.depth == 1 and tag in {"td", "th"} and self.cell is not None:
            self.cell["text"] = clean("".join(self.cell.pop("parts")))
            self.row.append(self.cell)
            self.cell = None
        elif self.depth == 1 and tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None
        elif tag == "table":
            self.depth -= 1

    def handle_data(self, data):
        if self.hidden:
            return
        self.prose.append(data)
        if self.cell is not None:
            self.cell["parts"].append(data)
        if self.link is not None:
            self.link[1].append(data)


def decode(body):
    parser = MissionHTML()
    parser.feed(body.decode("utf-8-sig"))
    parser.close()
    return parser


def iso_date(value):
    normalized = re.sub(r"\bSept\b", "Sep", value)
    normalized = normalized.replace(",", "")
    for fmt in ("%d-%m-%Y", "%b %d %Y", "%B %d %Y"):
        try:
            return datetime.strptime(normalized, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def parse_listing(body, kind, url, retrieved_at):
    rows = decode(body).rows
    expected = ["name", "launch date", "launcher type", "payload", "remarks"] if kind == "launch" else [
        "satellite", "launch date", "launch vehicle", "status"]
    if not any([cell["text"].replace("⇅", "").strip().casefold()
                for cell in row[1:]] == expected for row in rows):
        raise ValueError(f"Expected ISRO {kind} table header")
    category = "Launch missions" if kind == "launch" else ""
    records, errors = [], []
    for row in rows:
        cells = [cell["text"] for cell in row]
        if kind == "spacecraft" and len(row) == 1 and row[0]["span"] == "5":
            category = cells[0]
            continue
        if not cells or not cells[0].isdigit():
            continue
        if len(row) != len(expected) + 1 or not cells[1]:
            errors.append({"row": cells[0], "error": "Unexpected row width or missing mission name"})
            continue
        name, date, vehicle = cells[1:4]
        remarks = cells[-1]
        normalized = iso_date(date)
        if date and not normalized:
            errors.append({"row": cells[0], "error": f"Unrecognized date {date!r}"})
        payload_text = cells[4] if kind == "launch" else ""
        links = [label for _, label in row[4]["links"] if label] if kind == "launch" else []
        payloads = links if len(links) > 1 else [part.strip() for part in payload_text.split(",") if part.strip()]
        records.append({
            "mission_name": name, "mission_category": category, "launch_date": normalized,
            "launch_vehicle": vehicle, "payloads": payloads, "payload_text": payload_text,
            "spacecraft": name if kind == "spacecraft" else "",
            "operational_status": remarks if kind == "spacecraft" and STATUS.fullmatch(remarks) else "",
            "mission_outcome": remarks if FAILURE.fullmatch(remarks) else "",
            "remarks": remarks, "agency": "ISRO", "official_source_url": url,
            "source_type": f"{kind}_listing", "retrieved_at": retrieved_at,
            "detail_url": next((href for href, _ in row[1]["links"] if href), ""),
            "source_date_text": date,
        })
    if not records:
        raise ValueError(f"ISRO {kind} table has no mission rows")
    return records, errors


def assign_ids(records):
    urls = Counter(row["detail_url"] for row in records if row["detail_url"])
    for row in records:
        detail = row["detail_url"]
        identity = [row["source_type"], detail] if detail and urls[detail] == 1 else [
            row["source_type"], row["mission_category"], row["mission_name"], row["source_date_text"],
        ]
        row["isro_record_id"] = "isro-" + sha256(json.dumps(identity).encode()).hexdigest()[:20]


def merge(records, observations):
    """Keep one primary row per stable key and preserve differing official values."""
    groups = {}
    duplicates = 0
    for row in records:
        key = row["isro_record_id"]
        if key in groups:
            duplicates += 1
            if row not in groups[key]["source_observations"]:
                groups[key]["source_observations"].append(row)
        else:
            groups[key] = {**row, "source_observations": [row]}
    for key, observation in observations:
        if key in groups and observation not in groups[key]["source_observations"]:
            groups[key]["source_observations"].append(observation)
    conflicts = []
    for key, row in groups.items():
        for field in ("launch_date", "launch_vehicle", "payloads", "operational_status", "mission_outcome"):
            values = {json.dumps(obs[field], ensure_ascii=False) for obs in row["source_observations"]
                      if obs.get(field)}
            if len(values) > 1:
                conflicts.append({"isro_record_id": key, "field": field,
                                  "values": [json.loads(val) for val in sorted(values)]})
        for field in ("mission_outcome",):
            values = {obs[field] for obs in row["source_observations"] if obs.get(field)}
            if not row[field] and len(values) == 1:
                row[field] = next(iter(values))
    return groups, duplicates, conflicts


def collect(config, *, client=None, raw=RAW, output=OUTPUT, report_path=REPORT):
    client = client or HttpClient(user_agent=AGENT)
    failures, records, observations = [], [], []
    sources = []
    with dataset_lock(raw, name="ISRO collection"):
        run = Path(mkdtemp(prefix="run-", dir=raw))

        def fetch(path):
            url = official_url(path)
            if not url:
                raise ValueError("Expected an official ISRO URL")
            body = client.request(Request(url, headers={"Accept": "text/html"}), stage=path)
            archive = run / f"{len(sources) + 1:02d}-{Path(urlsplit(url).path).name}"
            with atomic_output(archive, binary=True) as stream:
                stream.write(body)
            retrieved_at = utc_timestamp()
            sources.append({"url": url, "raw_response": artifact_path(archive),
                            "retrieved_at": retrieved_at})
            return body, url, retrieved_at

        def listing(spec):
            body, url, retrieved_at = fetch(spec["path"])
            rows, errors = parse_listing(body, spec["kind"], url, retrieved_at)
            sources[-1]["source_type"] = f"{spec['kind']}_listing"
            failures.extend({"source": url, **error} for error in errors)
            return rows

        for spec in config["listings"]:
            try:
                rows = listing(spec)
                assign_ids(rows)
                for name in spec["selection"]:
                    matches = [row for row in rows if row["mission_name"] == name]
                    if not matches:
                        failures.append({"source": spec["path"], "error": f"No exact match for {name}"})
                    records.extend(matches)
            except (RequestError, ValueError) as exc:
                failures.append({"source": spec["path"], "error": str(exc)})

        if path := config.get("additional_launch_listing"):
            try:
                supplemental = listing({"path": path, "kind": "launch"})
                primary = defaultdict(list)
                extra = defaultdict(list)
                for row in records:
                    if row["source_type"] == "launch_listing" and row["detail_url"] and row["launch_date"]:
                        primary[row["detail_url"], row["launch_date"]].append(row)
                for row in supplemental:
                    extra[row["detail_url"], row["launch_date"]].append(row)
                for locator, matches in primary.items():
                    if len(matches) == len(extra[locator]) == 1:
                        observations.append((matches[0]["isro_record_id"], extra[locator][0]))
            except (RequestError, ValueError) as exc:
                failures.append({"source": path, "error": str(exc)})

        for detail in config.get("details", []):
            matches = [row for row in records if row["source_type"] == f"{detail['kind']}_listing"
                       and row["mission_name"] == detail["name"]]
            if len(matches) != 1:
                continue
            try:
                body, url, retrieved_at = fetch(detail["path"])
                sources[-1]["source_type"] = "mission_detail"
                match = re.search(detail["pattern"], clean("".join(decode(body).prose)), re.I)
                if not match:
                    raise ValueError("Expected source wording was absent")
                field = detail["field"]
                observation = {"official_source_url": url, "source_type": "mission_detail",
                               "retrieved_at": retrieved_at, "source_excerpt": match[0]}
                if field == "launch_date":
                    observation.update(launch_date=iso_date(match[1]), source_date_text=match[1])
                elif field == "mission_outcome":
                    observation[field] = match[0]
                observations.append((matches[0]["isro_record_id"], observation))
            except (RequestError, ValueError) as exc:
                failures.append({"source": detail["path"], "error": str(exc)})

        groups, duplicates, conflicts = merge(records, observations)
        if groups:
            output.parent.mkdir(parents=True, exist_ok=True)
            with atomic_output(output) as stream:
                writer = csv.DictWriter(stream, fieldnames=FIELDS)
                writer.writeheader()
                for row in groups.values():
                    writer.writerow({key: (json.dumps(value, ensure_ascii=False) if value else "")
                                     if isinstance(value, list) else value for key, value in row.items()})
        report = {
            "unique_records": len(groups), "duplicate_rows": duplicates,
            "category_distribution": dict(Counter(r["mission_category"] for r in groups.values())),
            "source_types": dict(Counter(r["source_type"] for r in groups.values())),
            "outcome_counts": dict(Counter(
                "unsuccessful" if FAILURE.fullmatch(r["mission_outcome"]) else
                "successful" if r["mission_outcome"] else "unspecified" for r in groups.values()
            )),
            "field_completeness": field_completeness(groups, FIELDS),
            "conflicts": conflicts, "failures": failures, "source_responses": sources,
            "request_errors": client.request_errors, "archive": artifact_path(run),
        }
        report_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(run / "collection_report.json", report)
        write_json(report_path, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args(argv)
    try:
        report = collect(json.loads(args.config.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"ISRO collection error: {exc}\n")
    print(f"{report['unique_records']} ISRO records. Report: {REPORT}")
    return int(not report["unique_records"] or bool(report["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
