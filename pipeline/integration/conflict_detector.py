"""Compare observations at their recorded scope and precision."""

from itertools import combinations
import re

from .normalization import agency, category, date_value, dates_overlap, name, vehicle

FIELDS = ("launch_date", "planned_launch_date", "mission_end_date", "mission_status",
          "mission_outcome", "launch_vehicle", "agency", "classification")


def finding(field, left, right):
    a, b = left["value"], right["value"]
    if field in {"launch_date", "planned_launch_date", "mission_end_date", "launch_timing"}:
        x, y = date_value(a), date_value(b)
        if field == "launch_timing":
            return "planned_vs_actual" if x and y and x != y else ""
        if not x or not y:
            return "ambiguous_format" if a != b else ""
        if x == y:
            return ""
        if dates_overlap(x, y):
            return "precision_difference"
        if any(re.fullmatch(r"\d{2}[-/]\d{2}[-/]\d{4}", item.get("source_date_text", ""))
               and x[:4] == y[:4] and x[5:7] == y[8:] and y[5:7] == x[8:] for item in (left, right)):
            return "ambiguous_format"
        return "potential_contradiction"
    normalize = {"agency": agency, "launch_vehicle": vehicle, "classification": category}.get(field, name)
    x, y = normalize(a), normalize(b)
    if x == y:
        return ""
    if field == "agency":
        return "role_difference" if left.get("role") != right.get("role") else "participation_difference"
    if field == "launch_vehicle" and (x.startswith(y + " ") or y.startswith(x + " ")):
        return "designation_specificity"
    if field == "mission_outcome" and {x, y} == {"unsuccessful landing", "landing failed"}:
        return ""
    if field == "classification":
        return "classification_scope_difference"
    if field == "mission_status" and left.get("retrieved_at") != right.get("retrieved_at"):
        return "status_at_different_retrieval_times"
    return "potential_contradiction"


def detect(observations):
    issues = []
    for entity_id, fields in sorted(observations.items()):
        pairs = [(field, a, b) for field in FIELDS
                 for a, b in combinations(fields.get(field, []), 2)]
        pairs.extend(("launch_timing", a, b) for a in fields.get("planned_launch_date", [])
                     for b in fields.get("launch_date", []))
        seen = set()
        for field, left, right in pairs:
            if field in {"agency", "classification"} and left["observation_id"] == right["observation_id"]:
                continue
            kind = finding(field, left, right)
            key = (field, kind, *sorted((left["value"], right["value"])))
            if kind and key not in seen:
                seen.add(key)
                issues.append(dict(canonical_entity_id=entity_id, field=field, finding=kind,
                                   left=left, right=right))
    return issues
