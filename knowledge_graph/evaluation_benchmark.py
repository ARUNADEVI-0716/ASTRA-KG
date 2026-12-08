"""Execute independently specified query cases and compare stable responses."""

from dataclasses import asdict
import hashlib
import json
from statistics import median

from .connection import DatabaseError
from .import_validator import canonical_json

OPERATIONS = {"search", "profile", "neighbours", "path", "compare", "failures",
              "evidence", "provenance", "conflicts"}
CHECKS = {"eq", "length", "contains", "all_eq", "absent"}


def load_cases(path):
    source = json.loads(path.read_text(encoding="utf-8-sig"))
    if source.get("format_version") != 1:
        raise ValueError("Unsupported benchmark fixture format.")
    cases = source["cases"]
    ids = set()
    if not cases:
        raise ValueError("The benchmark needs at least one case.")
    for case in cases:
        key = case["id"]
        if not key or key in ids or case["operation"] not in OPERATIONS:
            raise ValueError("Duplicate benchmark case ID or unsupported operation.")
        ids.add(key)
        if not case["expect"] or any(check["op"] not in CHECKS for check in case["expect"]):
            raise ValueError("Unsupported or missing benchmark assertion.")
    return cases


def select(value, path):
    """Resolve a dotted field or flatten lists through a wildcard."""
    values = [value]
    for part in path.split("."):
        next_values = []
        for value in values:
            if part == "*" and isinstance(value, (list, tuple)):
                next_values.extend(value)
            elif isinstance(value, (list, tuple)) and part.isdigit() and int(part) < len(value):
                next_values.append(value[int(part)])
            elif isinstance(value, dict) and part in value:
                next_values.append(value[part])
        values = next_values
    return values


def evaluate(response, rule):
    op, path = rule["op"], rule["path"]
    values = select(response, path)
    actual = values if "*" in path or len(values) != 1 else values[0]
    expected = rule.get("value")
    if op == "absent":
        return not values, {"present": bool(values)}
    if not values:
        return False, {"missing_field": True}
    if op == "length":
        length = len(actual) if isinstance(actual, (tuple, list, dict, str)) else None
        return length == expected, length
    if op == "contains":
        return isinstance(actual, (tuple, list, dict, str)) and expected in actual, actual
    if op == "all_eq":
        return all(value == expected for value in values), actual
    return canonical_json(actual) == canonical_json(expected), actual


def invoke(service, case):
    return getattr(service, case["operation"])(*case.get("args", []), **case.get("kwargs", {}))


def execute_case(service, case):
    try:
        response = asdict(invoke(service, case))
        response["metadata"].pop("elapsed_ms", None)
    except ValueError:
        response = {"status": "invalid_request"}
    except DatabaseError as error:
        response = {"status": "execution_error", "category": error.category}
    checks = []
    for rule in case["expect"]:
        passed, actual = evaluate(response, rule)
        checks.append({"expected": rule, "actual": actual, "passed": passed,
                       "explanation": None if passed else f"Assertion {rule['op']} failed for {rule['path']}."})
    return {"id": case["id"], "category": case["category"], "operation": case["operation"],
            "status": response["status"], "passed": all(check["passed"] for check in checks),
            "checks": checks, "response_sha256": hashlib.sha256(canonical_json(response).encode()).hexdigest()}


def benchmark(service, cases):
    return [execute_case(service, case) for case in cases]


def performance(service, cases, repetitions=5):
    timings = {}
    for case in cases:
        if not case.get("timed"):
            continue
        invoke(service, case)
        samples = [invoke(service, case).metadata.elapsed_ms for _ in range(repetitions)]
        timings[case["id"]] = {"samples_ms": samples, "median_ms": round(median(samples), 3),
                               "min_ms": min(samples), "max_ms": max(samples)}
    return {"warmups_per_case": 1, "runs_per_case": repetitions, "cases": timings}
