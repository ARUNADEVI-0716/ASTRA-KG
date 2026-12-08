"""Score independently specified GraphRAG cases and keep metrics separate."""

from collections import Counter
from statistics import median
import re
from urllib.parse import urlsplit


def _valid_citations(answer):
    references = {key for statement in answer.statements for key in statement.citation_ids}
    if references != set(answer.citations):
        return False
    for key, row in answer.citations.items():
        if not re.fullmatch(r"C[1-9]\d*", key):
            return False
        url = urlsplit(row["url"] or "")
        if not (url.scheme in {"http", "https"} and url.hostname or any(
                row.get(field) for field in ("document_id", "source_record_id", "observation_id", "evidence_span_id"))):
            return False
    return all(row.citation_ids for row in answer.statements)


def evaluate(assistant, cases):
    rows, sessions = [], {}
    for case in cases:
        session = case.get("session")
        answer = assistant.answer(case["question"], sessions.get(session) if session else None)
        if session:
            sessions[session] = answer.context
        expected = case["expected"]
        returned_sources = {field for citation in answer.citations.values()
                            for field in (citation.get("url"), citation.get("document_id"), citation.get("source_record_id"))
                            if field}
        path_min = expected.get("min_hops")
        retrieval_ok = (answer.intent == expected["intent"]
                        and set(expected.get("entity_ids", ())) <= set(answer.context.entity_ids)
                        and set(expected.get("sources", ())) <= returned_sources
                        and (path_min is None or any(path.length >= path_min for path in answer.supporting_paths)))
        answer_ok = (answer.status == expected["status"]
                     and all(phrase.casefold() in answer.answer.casefold() for phrase in expected.get("contains", []))
                     and all(phrase.casefold() not in answer.answer.casefold() for phrase in expected.get("excludes", [])))
        citation_ok = _valid_citations(answer)
        rows.append({"id": case["id"], "category": case["category"], "status": answer.status,
                     "intent": answer.intent, "retrieval_passed": retrieval_ok, "answer_grounding_passed": answer_ok,
                     "citations_valid": citation_ok, "returned_citations": len(answer.citations),
                     "retrieval_ms": answer.retrieval_ms, "generation_ms": answer.generation_ms,
                     "latency_ms": answer.latency_ms, "provider_status": answer.provider_status})
    if not rows:
        raise ValueError("At least one independent benchmark case is required.")
    cited = [row for row in rows if row["returned_citations"]]
    return {"cases": rows, "metrics": {
        "retrieval_passed": sum(row["retrieval_passed"] for row in rows),
        "answer_grounding_passed": sum(row["answer_grounding_passed"] for row in rows),
        "total_cases": len(rows),
        "valid_cited_answers": sum(row["citations_valid"] for row in cited),
        "cited_answers": len(cited), "unexpected_citations_on_empty_answers":
        sum(not row["citations_valid"] for row in rows if not row["returned_citations"]),
        "provider_statuses": dict(Counter(row["provider_status"] for row in rows)),
        **{key: {"median": round(median(row[key] for row in rows), 3), "max": max(row[key] for row in rows)}
           for key in ("retrieval_ms", "generation_ms", "latency_ms")},
    }}
