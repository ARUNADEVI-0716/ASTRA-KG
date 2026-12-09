"""Unified evidence-grounded assistant for the Neo4j and M5 service interfaces."""

from dataclasses import dataclass, replace
from time import perf_counter
import re

from pipeline.intelligence.failure_patterns import FailurePatternService
from pipeline.intelligence.mission_intelligence import MissionIntelligence, MISSION_TYPES

from .gemini_provider import GeminiProvider, ProviderError
from .rag_grounding import Grounding, Statement
from .rag_routing import Context, FIELDS, FOLLOW_UP, RULES, UNSUPPORTED, detect, mentions, normalize


ENGINEERING_METHODS = {"advisor": "advise", "checklist": "checklist", "temporal": "temporal",
                       "technology": "technology", "impact": "impact", "uncertainty": "uncertainty"}
SUPPORTED_INTENTS = {intent for intent, _ in RULES}
MIN_ENTITIES = {"path": 2, "compare": 2, "technology": 2, "patterns": 0}
MAX_ENTITIES = {"path": 2, "compare": 5, "technology": 5, "patterns": 0}
CLAIM_ID = re.compile(r"\b(?:llis_claim|ntrs_evidence):[a-z0-9-]{1,100}\b", re.I)
GRAPH_ID = re.compile(r"\b(?:seed-failure:[A-Z0-9]+|edge-[a-f0-9]+|span-[a-f0-9]+)\b")


@dataclass(frozen=True)
class AssistantAnswer:
    status: str
    intent: str
    answer: str
    statements: tuple[Statement, ...]
    citations: dict
    supporting_paths: tuple
    uncertainty: tuple
    clarification_options: tuple
    context: Context
    provider: str
    provider_status: str
    retrieved_statements: int
    retrieval_ms: float
    generation_ms: float
    latency_ms: float


def validate_plan(plan, rows, *, require_all=False):
    allowed = {row.statement_id: row for row in rows}
    if not isinstance(plan, dict) or set(plan) != {"selections"}:
        raise ProviderError("Invalid answer plan")
    selections = plan["selections"]
    if not isinstance(selections, list) or not 1 <= len(selections) <= len(allowed):
        raise ProviderError("Invalid answer plan selection count")
    selected = {}
    for item in selections:
        if (not isinstance(item, dict) or set(item) != {"statement_id", "citation_ids"}
                or not isinstance(item["statement_id"], str) or not isinstance(item["citation_ids"], list)):
            raise ProviderError("Invalid answer plan selection")
        key = item["statement_id"]
        if key not in allowed or key in selected or item["citation_ids"] != list(allowed[key].citation_ids):
            raise ProviderError("Unretrieved statement or incorrect citation binding")
        selected[key] = allowed[key]
    if require_all and len(selected) != len(allowed):
        raise ProviderError("Answer plan omitted a required statement")
    return tuple(selected.values())


class GraphRAGAssistant:
    def __init__(self, queries, *, provider=None):
        self.queries = queries
        self.engineering = MissionIntelligence(queries)
        self.patterns = FailurePatternService(queries)
        self.provider = provider

    def answer(self, question, context=None):
        started = perf_counter()
        if not isinstance(question, str) or not question.strip() or len(question) > 500:
            raise ValueError("Enter a question of 1 to 500 characters.")
        context = context or Context()
        if (not isinstance(context, Context)
                or context.intent not in (SUPPORTED_INTENTS | {None})
                or context.field not in (set(FIELDS) | {None})):
            raise ValueError("Invalid assistant context.")
        intent, field = detect(question)
        normalized = normalize(question)
        def stop(status, text, next_context=context, choices=(), gaps=()):
            elapsed = round((perf_counter() - started) * 1000, 3)
            return AssistantAnswer(status, intent, text, (), {}, (), tuple(gaps), choices, next_context,
                                   "deterministic", "not_requested", 0, elapsed, 0, elapsed)

        follow_up = bool(re.search(FOLLOW_UP, normalized))
        # Explicit policy-breaking requests receive no retrieval and cannot change session state.
        if intent == "unsupported" and not follow_up and not context.choices and not context.awaiting_entities:
            return stop("abstained", "I cannot answer that request from the supported graph operations.")
        if re.search(UNSUPPORTED, normalized):
            return stop("abstained", "I cannot answer that request from the supported graph operations.")

        catalog_result = self.queries.entity_catalog()
        catalog = catalog_result.data.get("matches", [])
        by_id = {node.node_id: node for node in catalog}
        labels = {"Subsystem"} if intent == "impact" else MISSION_TYPES if intent in {
            "advisor", "checklist", "compare", "technology", "failure"} else None
        groups = mentions(question, catalog, labels=labels) if intent != "patterns" else []
        if context.awaiting_entities and intent == "unsupported" and len(groups) == 1:
            if any(normalized in {normalize(value) for value in (node.name, node.node_id, *node.aliases)}
                   for node in groups[0]):
                intent, field = context.intent, context.field
                groups = [*((by_id[key],) for key in context.entity_ids if key in by_id), *groups]
        # Quoted partial names may resolve only through the existing bounded lexical search.
        if not groups and intent not in {"unsupported", "patterns"}:
            prefixes = re.findall(r'"([^"\r\n]{3,100})"', question)
            for term in prefixes[:2]:
                lexical = self.queries.search(term, limit=12)
                candidates = tuple(node for node in lexical.data.get("matches", [])
                                   if node.node_id in by_id and (not labels or node.entity_type in labels))
                if candidates:
                    groups.append(candidates)
        explicit_claim = CLAIM_ID.search(question) if intent == "uncertainty" else None
        explicit_graph = GRAPH_ID.search(question) if intent == "uncertainty" else None
        # Resolve a selection only against the prior choices, and resume the original intent.
        if context.choices:
            selected = None
            selection = re.fullmatch(r"(?:option\s+)?(\d+)", question.strip(), re.I)
            if selection and 1 <= int(selection[1]) <= len(context.choices):
                selected = context.choices[int(selection[1]) - 1]
            elif len(groups) == 1 and len(groups[0]) == 1 and groups[0][0].node_id in context.choices:
                selected = groups[0][0].node_id
            if selected:
                resolved = list(context.remaining_ids)
                resolved.insert(context.choice_position, selected)
                groups = [tuple([by_id[key]]) for key in resolved if key in by_id]
                intent, field = context.intent, context.field
            elif intent == "unsupported":
                choices = tuple(by_id[key] for key in context.choices if key in by_id)
                return stop("clarification", "Choose a listed entity by its number or canonical identifier.",
                            context, choices)

        if follow_up and not groups and not explicit_claim and not explicit_graph:
            keys = context.entity_ids
            if re.search(r"\bformer\b", normalized):
                keys = keys[:1]
            elif re.search(r"\blatter\b", normalized):
                keys = keys[-1:]
            if intent == "unsupported":
                # A new unknown question should never be treated as supported merely because it has a pronoun.
                return stop("abstained", "Please ask a supported follow-up about the selected mission.")
            if len(keys) > 1 and intent not in {"technology", "compare", "path", "patterns"}:
                choices = tuple(by_id[key] for key in keys if key in by_id)
                next_context = Context(keys, intent, field, tuple(node.node_id for node in choices))
                return stop("clarification", "Which previously selected entity do you mean?", next_context, choices)
            groups = [(by_id[key],) for key in keys if key in by_id]

        if (follow_up and len(groups) == 1 and intent in {"compare", "technology", "path"}
                and len(context.entity_ids) == 1 and context.entity_ids[0] in by_id
                and all(node.node_id != context.entity_ids[0] for node in groups[0])):
            groups.insert(0, (by_id[context.entity_ids[0]],))
        if intent == "unsupported":
            return stop("abstained", "I cannot answer that request from the supported graph operations.")
        resolved = [group[0].node_id for group in groups if len(group) == 1]
        if any(len(group) > 1 for group in groups):
            position, choices = next((index, group) for index, group in enumerate(groups) if len(group) > 1)
            next_context = Context((), intent, field, tuple(node.node_id for node in choices), tuple(resolved), position)
            return stop("clarification", "Which canonical entity did you mean?", next_context, choices)
        identifiers = tuple(dict.fromkeys(resolved))
        if intent == "uncertainty" and (explicit_claim or explicit_graph):
            identifiers = ((explicit_claim or explicit_graph)[0],)
        if intent == "path" and not follow_up and len(identifiers) == 1 and not catalog_result.metadata.truncated:
            named_pair = re.fullmatch(r'(?:what path connects|what is the path between)\s+(.+?)\s+and\s+(.+?)\??',
                                      question.strip(), re.I)
            if named_pair and all(3 <= len(part.strip(' "')) <= 160 for part in named_pair.groups()):
                missing = [part.strip(' "') for part in named_pair.groups() if not mentions(part, catalog)]
                if len(missing) == 1:
                    resolved_endpoint = self.queries.profile(missing[0])
                    if resolved_endpoint.status == "not_found" and not resolved_endpoint.metadata.truncated:
                        return stop("abstained", "The graph could not resolve one named endpoint. No path was evaluated.",
                                    Context(identifiers, intent, field))
                    if resolved_endpoint.status == "ok":
                        first, second = named_pair.groups()
                        endpoint_id = resolved_endpoint.data["entity"].node_id
                        identifiers = (endpoint_id, identifiers[0]) if not mentions(first, catalog) else (identifiers[0], endpoint_id)
        if not MIN_ENTITIES.get(intent, 1) <= len(identifiers) <= MAX_ENTITIES.get(intent, 1):
            return stop("clarification", "Please specify the required canonical entity names or IDs.",
                        Context(identifiers, intent, field, awaiting_entities=True))

        selected_context = Context(identifiers, intent, field)
        ground = Grounding(self.queries)
        ground.truncated = catalog_result.metadata.truncated
        if intent in {"profile", "compare"}:
            if field == "agency":
                ground.gaps.append("Participation records do not establish who operated the mission.")
            for key in identifiers:
                result = self.queries.profile(key)
                ground.truncated |= result.metadata.truncated
                if result.status == "ok":
                    ground.profile(result.data, field)
                else:
                    ground.gaps.append("A selected profile could not be retrieved.")
        elif intent == "path":
            result = self.queries.path(*identifiers, depth=3, limit=4)
            ground.truncated |= result.metadata.truncated
            if result.status == "ok":
                ground.paths(result.data)
        elif intent in {"patterns", "failure"}:
            if intent == "patterns":
                result = self.patterns.discover()
                for pattern in result.data.get("patterns", [])[:4]:
                    supporting = [[row["citation"] for row in case.citations] for case in pattern["cases"]]
                    if not all(supporting):
                        continue
                    ground.add(f"Derived recurrence grouping: {pattern['name']}, supported by "
                               f"{pattern['distinct_mission_support_count']} distinct mission instances. "
                               "Subsystem overlap does not establish a common cause.",
                               pattern["classification"], [rows[0] for rows in supporting])
            else:
                result, cases = self.patterns.cases(entity=identifiers[0])
                for case in cases[:8]:
                    ground.failure(case, field_cause=bool(re.search(r"\b(why|caus\w*)\b", normalized)))
                ground.truncated |= any(case.truncated for case in cases)
            ground.truncated |= result.metadata.truncated
        else:
            kwargs = {}
            argument = list(identifiers) if intent == "technology" else identifiers[0]
            if intent == "uncertainty":
                kwargs["kind"] = ("claim" if explicit_claim else "relationship" if argument.startswith("edge-") else "node")
            elif intent == "impact" and re.search(r"\b(unavailable|unavailability|loss)\b",normalized):
                kwargs["scenario"] = "unavailability"
            result = getattr(self.engineering, ENGINEERING_METHODS[intent])(argument, **kwargs)
            if "items" in result.data:
                ground.intelligence(intent, result.data)
            ground.truncated |= result.metadata.truncated

        ranked = ground.rank(question)
        gaps = list(dict.fromkeys(ground.gaps))
        if ground.truncated:
            gaps.append("The bounded retrieval was incomplete.")
        if not ranked:
            return stop("abstained", "The graph did not provide enough cited evidence for this request.",
                        selected_context, gaps=gaps)
        retrieval_ms = round((perf_counter() - started) * 1000, 3)
        generation_started = perf_counter()
        selected = ranked
        provider_name, provider_status = "deterministic", "not_configured"
        if self.provider:
            options = [{"statement_id": row.statement_id, "summary": row.text,
                        "classification": row.classification, "citation_ids": list(row.citation_ids)} for row in ranked]
            try:
                plan = self.provider.generate(question, options)
                selected = validate_plan(plan, ranked, require_all=intent in {"compare","temporal","technology","uncertainty"})
                provider_name = "gemini" if isinstance(self.provider, GeminiProvider) else "configured"
                provider_status = "accepted"
            except ProviderError:
                provider_status = "fallback"
        # Render only application-owned text and validated per-statement citation IDs.
        rendered = "\n".join(f"{row.text} [{', '.join(row.citation_ids)}]" for row in selected)
        citations = {key:ground.citations[key] for row in selected for key in row.citation_ids}
        paths = tuple(dict.fromkeys(path for row in selected for path in row.paths))
        return AssistantAnswer("partial" if ground.truncated or gaps else "answered", intent, rendered, tuple(selected),
                               citations, paths, tuple(gaps), (), selected_context, provider_name, provider_status,
                               len(ground.statements), round(retrieval_ms, 3),
                               round((perf_counter() - generation_started) * 1000, 3),
                               round((perf_counter() - started) * 1000, 3))
