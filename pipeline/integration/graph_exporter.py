"""Export deterministic, partitioned graph CSVs and verify their manifest."""

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path

from ..collectors._common import ROOT, atomic_output, write_json
from .graph_builder import build
from .graph_schema import load_schema
from .graph_validator import statistics, validate


IMPORT_ORDER = ("nodes.csv", "factual_edges.csv", "derived_edges.csv", "candidate_edges.csv")
SPECIAL_HEADERS = {"id": ":ID(ASTRA)", "start_id": ":START_ID(ASTRA)", "end_id": ":END_ID(ASTRA)",
                   "label": ":LABEL", "type": ":TYPE"}


def headers(fields):
    return [key + SPECIAL_HEADERS.get(datatype, ":string") for key, datatype in fields.items()]


def serialize(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "" if value is None else str(value)


def write_csv(path, records, fields):
    with atomic_output(path) as stream:
        writer = csv.writer(stream, lineterminator="\r\n")
        writer.writerow(headers(fields))
        writer.writerows([serialize(record[key]) for key in fields] for record in records)


def metadata(path, file, fields):
    is_node = file == "nodes.csv"
    key = "node_id" if is_node else "edge_id"
    category = "node_label" if is_node else "relationship_type"
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, None) != headers(fields):
            raise ValueError(f"Invalid export header: {file}")
        keys, kinds = [], Counter()
        for row in reader:
            if len(row) != len(fields):
                raise ValueError(f"Malformed export row: {file}")
            record = dict(zip(fields, row))
            keys.append(record[key])
            kinds[record[category]] += 1
            for field, datatype in fields.items():
                if datatype.startswith("json_"):
                    value = json.loads(record[field])
                    if not isinstance(value, list if datatype == "json_array" else dict):
                        raise ValueError(f"Invalid JSON type in {file}: {field}")
    if keys != sorted(set(keys)):
        raise ValueError(f"IDs are duplicated or noncanonical in {file}")
    return dict(filename=file, records=len(keys), sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                columns=dict(fields), **{"labels" if is_node else "relationship_types": dict(kinds)})


def export(graph, output):
    output.mkdir(parents=True, exist_ok=True)
    schema = graph.schema
    files = []
    for file in IMPORT_ORDER:
        is_node = file == "nodes.csv"
        fields = schema["node_properties" if is_node else "edge_properties"]
        records = ([record for _, record in sorted(graph.nodes.items())] if is_node else
                   [record for _, record in sorted(graph.edges.items())
                    if record["partition"] == file.removesuffix("_edges.csv")])
        write_csv(output / file, records, fields)
        files.append(metadata(output / file, file, fields))
    manifest = dict(schema_version=schema["schema_version"], encoding="UTF-8", delimiter=",",
                    null_encoding="empty scalar cell", array_encoding="JSON strings",
                    import_order=list(IMPORT_ORDER), default_trusted_files=list(IMPORT_ORDER[:2]), files=files)
    write_json(output / "import_manifest.json", manifest)
    return manifest


def verify_manifest(output, schema=None):
    schema = schema if schema is not None else load_schema()
    manifest = json.loads((output / "import_manifest.json").read_text(encoding="utf-8"))
    if (manifest["schema_version"] != schema["schema_version"]
            or tuple(manifest["import_order"]) != IMPORT_ORDER
            or tuple(manifest["default_trusted_files"]) != IMPORT_ORDER[:2]):
        raise ValueError("Unsupported manifest version or import order")
    expected = [metadata(output / file, file, schema["node_properties" if file == "nodes.csv"
                                                       else "edge_properties"]) for file in IMPORT_ORDER]
    if manifest["files"] != expected:
        raise ValueError("Manifest checksum, shape or record counts differ from the exports")
    return manifest


def run(processed, review, output, reports, schema=None):
    graph = build(processed, review, schema)
    report = validate(graph)
    reports.mkdir(parents=True, exist_ok=True)
    if not report["errors"]:
        export(graph, output)
        verify_manifest(output, graph.schema)
        report["manifest_verified"] = True
    else:
        report["manifest_verified"] = False
    write_json(reports / "graph_validation_report.json", report)
    write_json(reports / "graph_statistics.json", statistics(graph))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=ROOT / "data/processed")
    parser.add_argument("--review-dir", type=Path, default=ROOT / "data/evaluation")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data/processed/graph")
    parser.add_argument("--report-dir", type=Path, default=ROOT / "data/evaluation")
    options = parser.parse_args()
    try:
        report = run(options.input_dir, options.review_dir, options.output_dir, options.report_dir)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Graph export failed: {exc}\n")
    print(json.dumps(report, indent=2))
    return int(bool(report["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
