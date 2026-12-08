"""Conservative comparisons of recorded mission dates."""

from calendar import monthrange
from datetime import date
import re


DATE_FIELDS = ("launch_date", "planned_launch_date", "mission_end_date")


def date_interval(value):
    """Return a closed calendar interval without inventing precision or time zones."""
    if not isinstance(value, str):
        return None
    value = re.sub(r"T00:00:00Z$", "", value)
    if not re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", value):
        return None
    pieces = [int(part) for part in value.split("-")]
    try:
        year = pieces[0]
        if len(pieces) == 1:
            return date(year, 1, 1), date(year, 12, 31)
        month = pieces[1]
        if len(pieces) == 2:
            return date(year, month, 1), date(year, month, monthrange(year, month)[1])
        day = date(*pieces)
        return day, day
    except ValueError:
        return None


def ambiguous_date(raw):
    numeric = re.fullmatch(r"(\d{1,2})[-/](\d{1,2})[-/]\d{4}", raw or "")
    return bool(numeric and all(1 <= int(part) <= 12 for part in numeric.groups())
                and numeric[1] != numeric[2])


def compare_dates(field, left, right, *, identity_uncertain=False):
    if field == "planned_vs_actual_launch":
        return "different_event_scope"
    if ambiguous_date(left.get("source_date_text")) or ambiguous_date(right.get("source_date_text")):
        return "ambiguous_date_format"
    first, second = date_interval(left["value"]), date_interval(right["value"])
    if first is None or second is None:
        return "uncomparable_date"
    if first == second:
        return "consistent"
    if max(first[0], second[0]) <= min(first[1], second[1]):
        return "compatible_precision"
    same_source = (left.get("source_record_id") == right.get("source_record_id")
                   or left.get("url") == right.get("url"))
    if same_source:
        return "within_source_discrepancy"
    if field == "planned_launch_date":
        return "different_plan_observations"
    if (identity_uncertain or not all(row.get("source_record_id") and row.get("url") for row in (left, right))
            or left.get("scope") != right.get("scope")):
        return "scope_requires_review"
    if first[0] != first[1] or second[0] != second[1]:
        return "disjoint_intervals_requires_review"
    return "contradictory_observations"
