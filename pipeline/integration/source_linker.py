"""Link literal source references while retaining engineering review status."""

from collections import defaultdict
import re

from .normalization import name, values


def link_sources(entities, sources):
    aliases = defaultdict(set)
    for entity in entities:
        if entity["entity_type"] in {"agency", "launch_vehicle", "launch_event"}:
            continue
        for alias in [entity["canonical_name"], *entity["aliases"]]:
            key = name(alias)
            if len(key) >= 4:
                aliases[key].add(entity["canonical_entity_id"])
    patterns = {alias: re.compile(r"(?<!\w)" + re.escape(alias) + r"(?!\w)")
                for alias in sorted(aliases)}
    links = []
    unresolved = []
    for record in sources:
        found = defaultdict(list)
        for field, content in record["fields"].items():
            for entry in values(content):
                normalized = name(entry)
                for alias, pattern in patterns.items():
                    if not pattern.search(normalized):
                        continue
                    explicit = (normalized == alias or
                                ((" " in alias or any(c.isdigit() for c in alias))
                                 and alias not in {"launch mission", "space mission"}))
                    for entity_id in sorted(aliases[alias]):
                        found[entity_id].append((field, alias, explicit and len(aliases[alias]) == 1))
        if not found:
            unresolved.append(record["source_record_id"])
        for entity_id, mentions in sorted(found.items()):
            confirmed = any(item[2] for item in mentions)
            links.append(dict(source_record_id=record["source_record_id"],
                              canonical_entity_id=entity_id, relationship_type="mentions_entity",
                              matching_method="literal_name_or_alias",
                              evidence_reference=[dict(field=field, normalized_mention=alias,
                                                       url=record["url"]) for field, alias, _ in mentions],
                              link_status="confirmed" if confirmed else "ambiguous",
                              decision_rationale=("Unique explicit name in the indexed fields" if confirmed
                                                  else "Shared name or insufficient literal context"),
                              source_review_status=record.get("review_status", "")))
    return links, unresolved
