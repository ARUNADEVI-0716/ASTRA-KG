"""Optional live Gemini round trip using one fictional answer and citation."""

from time import perf_counter

from knowledge_graph.config import ConfigError
from .gemini_provider import ProviderError, gemini_from_env
from .graph_rag import validate_plan
from .rag_grounding import Statement


def main():
    try:
        provider = gemini_from_env()
        if provider is None:
            print("Gemini smoke blocked: configure a key and model in the ignored environment file.")
            return 2
        statement = Statement("S1", "Fictional Survey launched on 2030-04-12.", "source_observation", ("C1",))
        started = perf_counter()
        plan = provider.generate("When did Fictional Survey launch?", [
            {"statement_id": statement.statement_id, "summary": statement.text,
             "classification": statement.classification, "citation_ids": list(statement.citation_ids)},
        ])
        validate_plan(plan, (statement,), require_all=True)
    except (ProviderError, ConfigError) as error:
        print(f"Gemini smoke failed: {error}")
        return 1
    print(f"Gemini accepted a fictional, citation-validated answer plan in {(perf_counter()-started)*1000:.0f} ms.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
