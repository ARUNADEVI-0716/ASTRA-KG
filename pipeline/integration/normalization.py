"""Loss-aware normalization for entity resolution."""

from datetime import date, datetime
import json
import re
import unicodedata


def name(value):
    """Preserve token boundaries and separate numeric designations."""
    value = unicodedata.normalize("NFKC", value).casefold()
    value = re.sub(r"[^\w]+|_", " ", value)
    value = re.sub(r"(?<=[^\W\d_])(?=\d)", " ", value)
    return " ".join(value.split())


def identifier(value):
    value = unicodedata.normalize("NFKC", value).strip()
    if match := re.fullmatch(r"(?:https?://www\.wikidata\.org/entity/)?(Q[1-9]\d*)", value, re.I):
        return match[1].upper()
    return value


def values(value):
    """Unpack scalar and collector JSON values without dropping alternatives."""
    if isinstance(value, str) and value.startswith("["):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            pass
    if not isinstance(value, list):
        value = [value]
    return [str(item.get("label") or item["value"]) if isinstance(item, dict)
            else str(item).strip() for item in value if item]


def agency(value):
    normalized = name(value)
    return {
        "national aeronautics and space administration": "nasa",
        "indian space research organisation": "isro",
        "indian space research organization": "isro",
        "european space agency": "esa",
        "japan aerospace exploration agency": "jaxa",
    }.get(normalized, normalized)


def vehicle(value):
    normalized = name(value)
    return re.sub(r"^(?:gslv (?:mk|mark) iii|launch vehicle mark iii)(?= |$)", "lvm 3", normalized)


def category(value):
    return name(value)


def date_value(value):
    """Return ISO text at source precision, or blank for unsupported dates."""
    if re.fullmatch(r"[1-9]\d{3}(?:-\d{2})?", value):
        try:
            date.fromisoformat(value + ("-01-01" if len(value) == 4 else "-01"))
            return value
        except ValueError:
            return ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T.*)?", value):
        try:
            if "T" in value:
                datetime.fromisoformat(value)
            return date.fromisoformat(value[:10]).isoformat()
        except ValueError:
            return ""
    for pattern in ("%B %d, %Y", "%d %B %Y"):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            continue
    return ""


def dates_overlap(left, right):
    return bool(left and right and (left == right or left.startswith(right + "-")
                                    or right.startswith(left + "-")))
