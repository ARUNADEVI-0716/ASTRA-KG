"""Ask the read-only ASTRA-KG assistant a question or start an interactive session."""

from argparse import ArgumentParser
from dataclasses import asdict
import json
from pathlib import Path

from knowledge_graph.config import ConfigError, ENV_FILE
from knowledge_graph.connection import DatabaseError, Neo4jConnection
from knowledge_graph.health_check import failure
from knowledge_graph.query_service import QueryService
from knowledge_graph.schema_manager import local_config

from .gemini_provider import gemini_from_env
from .graph_rag import GraphRAGAssistant
from .rag_evaluation import evaluate


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=ENV_FILE)
    parser.add_argument("--gemini", action="store_true", help="Send questions and grounded option summaries to Gemini.")
    parser.add_argument("--benchmark", type=Path, help="Evaluate an independently specified local JSON suite.")
    parser.add_argument("question", nargs="?")
    args = parser.parse_args(argv)
    try:
        provider = gemini_from_env(args.env_file) if args.gemini else None
        with Neo4jConnection(local_config(args.env_file)) as connection:
            assistant = GraphRAGAssistant(QueryService(connection), provider=provider)
            if args.benchmark:
                if args.question is not None:
                    parser.error("Choose a benchmark or one question.")
                try:
                    cases = json.loads(args.benchmark.read_text(encoding="utf-8-sig"))
                    report = evaluate(assistant, cases)
                except (OSError, KeyError, TypeError) as error:
                    raise ValueError("Invalid or unreadable benchmark specification.") from error
                print(json.dumps(report, ensure_ascii=True, indent=2))
                metrics = report["metrics"]
                return int(metrics["retrieval_passed"] != metrics["total_cases"]
                           or metrics["answer_grounding_passed"] != metrics["total_cases"]
                           or metrics["valid_cited_answers"] != metrics["cited_answers"]
                           or bool(metrics["unexpected_citations_on_empty_answers"]))
            if args.question is not None:
                print(json.dumps(asdict(assistant.answer(args.question)), ensure_ascii=True, indent=2))
                return 0
            context = None
            while True:
                try:
                    question = input("ASTRA-KG> ").strip()
                except (EOFError, KeyboardInterrupt):
                    return 0
                if question == "/exit":
                    return 0
                if question == "/reset":
                    context = None
                    continue
                if not question:
                    continue
                try:
                    response = assistant.answer(question, context)
                except ValueError as error:
                    print(json.dumps({"status": "invalid_request", "message": str(error)}))
                    continue
                print(json.dumps(asdict(response), ensure_ascii=True, indent=2))
                context = response.context
    except (ConfigError, DatabaseError) as error:
        report, code = failure(error)
    except ValueError as error:
        report, code = {"status": "invalid_request", "message": str(error)}, 2
    print(json.dumps(report, ensure_ascii=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
