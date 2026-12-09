# Evidence-grounded GraphRAG

The assistant accepts a supported natural-language question and returns a
structured answer with statements, citations, graph paths, uncertainty,
clarification options and optional follow-up context. It reuses read-only
Neo4j query, provenance and trust policies and all seven M5 intelligence
operations.

## Retrieval and grounding

1. Route supported intents with deterministic phrase and field rules.
   Match the longest canonical name, alias or ID in a bounded graph catalog.
   Quoted partial names can use the existing lexical search. Tied matches
   produce explicit choices. Follow-ups reuse prior resolved IDs and
   clarification state. They do not reuse earlier answer prose as evidence.
2. Read source observations, documented failures, trusted paths or the
   appropriate M5 feature. Rank the resulting statement candidates with
   token overlap and a small set of domain synonym groups. This hybrid
   retrieval uses structured graph relationships, lexical matching and
   concept expansion. It uses no embedding index or vector service.
3. Assemble a cited answer locally. The optional Gemini provider can select
   and order retrieved statements with a JSON answer plan. It cannot supply
   answer text, add sources or run tools. Validate each selected statement
   and its exact list of citation IDs against the local retrieval allowlist.
   An invalid plan, timeout, HTTP error or missing configuration uses the
   deterministic local ordering.

The assistant treats questions, graph text and provider output as data.
The provider receives the question and bounded option summaries when
explicitly enabled. It receives no raw evidence excerpts, citation URLs,
database credentials or graph tools. Option summaries can contain local
source-derived facts. Enable external processing only for questions and
summaries you are authorized to transmit. Gemini uses the documented
`generateContent` REST operation and JSON output. [Gemini API reference](https://ai.google.dev/api/generate-content) · [Structured output guide](https://ai.google.dev/gemini-api/docs/structured-output)

Trusted paths require a resolvable citation on every edge. Candidate claims
can appear in a labelled audit with their stored review status and are
excluded from factual traversal. Derived advice, checklist drafts and
hypotheses retain their labels. A citation locator identifies retrieved
support. It does not certify that the original publisher's assertion is
correct.

## Use

Run from the project root with a locally populated graph and loopback Neo4j
configuration. Replace the fictional names with entities from your graph.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m retrieval.graph_rag_cli 'When did Fixture Survey launch?'
& $python -m retrieval.graph_rag_cli 'What path connects Fixture Survey and Fixture Relay?'
& $python -m retrieval.graph_rag_cli 'Give a verification checklist for Fixture Survey.'
& $python -m retrieval.graph_rag_cli
```

In interactive mode, a numeric choice selects a returned clarification
option. A question such as “And what launch vehicle launched it?” reuses the
prior mission. Use `/reset` to clear context and `/exit` to quit. For Python
integration create `GraphRAGAssistant(QueryService(connection))` and pass
`answer.context` to `answer(next_question, context)`. Serialize outputs with
`dataclasses.asdict`. An integration should keep conversation state scoped
to its own session.

To opt in to Gemini, set `GEMINI_API_KEY` and `GEMINI_MODEL` to your key and an
available Gemini model ID in the ignored `.env`, then add `--gemini` to the
CLI command. The key is sent in the HTTPS authentication header. A missing
key or model leaves local composition enabled.

## Evaluation and limitations

An independently specified benchmark is a JSON list. Each case has an
`id`, `category`, `question` and `expected` object with `intent` and `status`.
Optional expectations include `entity_ids`, `sources`, `min_hops`,
`contains` and `excludes`. A top-level `session` groups sequential turns.
Keep real cases in the Git-ignored directory.

```powershell
& $python -m retrieval.graph_rag_cli --benchmark data/evaluation/graphrag_local/benchmark.json
& $python -m unittest discover -s tests
```

The benchmark reports retrieval expectations, answer grounding expectations,
citation structure and latency independently. It checks source membership
where specified and uses predeclared expected answer fragments. It is a
bounded regression evaluation and does not establish factual accuracy or
general question coverage. Paths capped at four and clipped searches produce
partial answers. An unresolved entity may require clarification before the
assistant can determine whether a path exists. Implicit entities, broad
questions and unmodelled relations can require reformulation. Terminology
expansion does not provide language-model embedding recall. The provider
tests mock HTTP and model output. Actual Gemini evaluation requires a
configured key and model.

The bounded live answer-grounding benchmark passed **14 of 16 cases** using local deterministic generation against a development graph. One path result was partial because retrieval was capped. One unresolved endpoint prompted clarification where the benchmark expected abstention. Gemini validation is mocked. Embedding retrieval is not implemented. The benchmark inputs and live outputs are excluded from this checkout.

M9 validated Gemini with fictional content. Configure `GEMINI_TIMEOUT_SECONDS` from 1 to 30 seconds. The local default is 10 seconds and 25 seconds was validated. See the [deployment guide](deployment_readiness.md#validation-summary).

## Publication manifest

Eligible for review are `retrieval/graph_rag.py`, `retrieval/graph_rag_cli.py`,
`retrieval/gemini_provider.py`, `retrieval/rag_routing.py`,
`retrieval/rag_grounding.py` and `retrieval/rag_evaluation.py`, the canonical
catalog additions to `knowledge_graph/entity_queries.py` and
`knowledge_graph/query_service.py`, the optional configuration key filter
in `knowledge_graph/config.py`, `tests/test_graph_rag.py`, this guide, and the
README, environment template and relevant ignore updates. The fixtures in
the tests and examples in this guide are fictional.

Keep real benchmark cases, private graph data, actual source excerpts,
run outputs, candidate decisions, `.env` files and credentials local.
Preserve applicable attribution and publication restrictions.
