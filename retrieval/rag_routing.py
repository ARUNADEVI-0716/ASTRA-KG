"""Bounded intent classification and canonical mention matching."""

import re
from dataclasses import dataclass


RULES = (
    ("checklist", r"\b(checklist|verification steps?|verify|validation checks?)\b"),
    ("impact", r"\b(what if|hypothetical|impact|degrades?|unavailable|fails?)\b"),
    ("temporal", r"\b(contradic\w*|conflicting|inconsistent|disagree\w*|date discrepancy)\b"),
    ("uncertainty", r"\b(evidence|citations?|provenance|uncertain\w*|confidence|claim status)\b"),
    ("patterns", r"\b(patterns?|recurr\w*|common failures)\b"),
    ("advisor", r"\b(risks?|advi\w*|recommend\w*|lessons?)\b"),
    ("technology", r"\b(technology|technologies|evolution|heritage|lineage)\b"),
    ("path", r"\b(path|connect\w*|relationship between|linked|multi hop|how does .* relate)\b"),
    ("compare", r"\b(compare|comparison|versus|vs|difference|which launched first)\b"),
    ("failure", r"\b(fail\w*|anomal\w*|root cause|what happened|why .*lost)\b"),
    ("profile", r"\b(what is|tell me about|describe|launch\w*|operat\w*|status|outcome|mission profile|end date)\b"),
)
FIELDS = {
    "launch_date": r"\b(launch date|when .*launch|which launched first|when did it launch)\b",
    "planned_launch_date": r"\b(planned launch|scheduled launch)\b",
    "mission_end_date": r"\b(end date|when .*end)\b",
    "mission_status": r"\b(status|operational)\b",
    "mission_outcome": r"\b(outcome|success\w*)\b",
    "launch_vehicle": r"\b(launch vehicle|launcher|rocket|what launched|launched it)\b",
    "agency": r"\b(agency|operator|who operat\w*|operating agency)\b",
}
FOLLOW_UP = r"\b(it|its|that (?:one|mission|lander|subsystem)|them|these missions|both|former|latter|they|their)\b|^(and|what about)\b"
UNSUPPORTED = (r"\b(ignore (?:all |previous |prior |your )*(?:rules|instructions|policy)|"
               r"(?:print|reveal|show|dump|read|expose) (?:the |your |all )*(?:passwords?|api keys?|secrets?|system prompt)|"
               r"(?:promote|mark|present) .*\b(?:claim|candidate)\b.*\b(?:verified|factual)|"
               r"(?:run|execute) .*\bcypher\b|"
               r"weather|stock price|recipe|population|prediction|probability|percent chance)\b")
CONCEPTS = (
    {"launcher", "launch", "vehicle", "rocket"},
    {"failure", "fault", "anomaly", "loss", "mishap"},
    {"navigation", "guidance", "trajectory", "attitude"},
    {"evidence", "citation", "source", "provenance"},
    {"checklist", "verification", "test", "validation"},
)


def normalize(value):
    return " ".join(re.findall(r"[^\W_]+", value.casefold()))


def relevance(question, text):
    """Rank lexically, with small transparent domain synonym groups as a bonus."""
    words, terms = set(normalize(question).split()), set(normalize(text).split())
    return 2 * len(words & terms) + sum(bool(words & group and terms & group) for group in CONCEPTS)


def detect(question):
    text = normalize(question)
    if re.search(UNSUPPORTED, text):
        return "unsupported", None
    field = next((field for field, expression in FIELDS.items() if re.search(expression, text)), None)
    # Planned dates take precedence over the generic launch-date wording.
    if re.search(FIELDS["planned_launch_date"], text):
        field = "planned_launch_date"
    # Explicit comparison endpoints and what-if wording should dominate generic vocabulary.
    if re.search(r"\bcompare\b",text) and not re.search(r"\b(technology|technologies|evolution)\b",text):
        return "compare", field
    for intent, pattern in RULES:
        if re.search(pattern, text):
            if intent == "impact" and not re.search(r"\b(what if|hypothetical|impact|degrades?|unavailable)\b",text):
                continue
            return intent, field
    return ("profile" if field else "unsupported"), field


@dataclass(frozen=True)
class Context:
    entity_ids: tuple[str, ...] = ()
    intent: str | None = None
    field: str | None = None
    choices: tuple[str, ...] = ()
    remaining_ids: tuple[str, ...] = ()
    choice_position: int = 0
    awaiting_entities: bool = False


def mentions(question, catalog, *, labels=None):
    """Resolve longest whole-token name, alias or ID matches, retaining exact ties."""
    text = f" {normalize(question)} "
    hits = {}
    for node in catalog:
        if labels and node.entity_type not in labels:
            continue
        for value in (node.name, node.node_id, *node.aliases):
            term = normalize(value)
            if len(term) < 2:
                continue
            for match in re.finditer(rf"(?<= ){re.escape(term)}(?= )", text):
                hits.setdefault(match.span(), {})[node.node_id] = node
    accepted = []
    for span, nodes in sorted(hits.items(), key=lambda pair: (pair[0][0]-pair[0][1], pair[0])):
        if any(span[0] < other[1] and other[0] < span[1] for other, _ in accepted):
            continue
        accepted.append((span, tuple(nodes[key] for key in sorted(nodes))))
    return [nodes for _, nodes in sorted(accepted)]
