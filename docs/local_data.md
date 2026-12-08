# Local data regeneration

Use Python 3.11 in a local virtual environment. Install the dependencies in requirements.txt, then run the offline tests and validate the synthetic five-table seed fixture.

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python -m pipeline.validate_data --data-dir tests/fixtures/synthetic_seed
```

From the repository root, run only the workflows you need, subject to source terms and document-level permissions.

```powershell
python -m pipeline.collectors.wikidata_dataset --limit 100 --page-size 10 --interval 2
python -m pipeline.collectors.nasa_ntrs_collector --limit 20 --page-size 2 --interval 2
python -m pipeline.collectors.nasa_llis_dataset --limit 100 --page-size 15 --interval 2
python -m pipeline.collectors.isro_collector
python -m pipeline.collectors.esa_collector
```

The ESA default uses three catalog entries. The original pilot also used detailed press-page rules. Those rules and the historical dataset are private. See the [ESA guide](esa_collection.md) for the source layouts.

For cleared NASA documents, the [PDF guide](nasa_pdf_processing.md) explains how to select citations and run the evidence processor. Run the [LLIS extractor](nasa_llis_knowledge_extraction.md) after collecting the LLIS dataset locally, then start a fresh [review workflow](nasa_llis_human_review.md).

Archives and generated outputs belong under data/raw, data/processed, and data/evaluation. The ignore rules cover these local outputs except for the distributed Wikidata snapshot. The Wikidata command can update that tracked CSV. Review its diff before staging. Merge-only modes require local raw runs or checkpoints. Live results may differ from the historical counts. Keep source identifiers, timestamps, hashes and rights metadata with local outputs. See [data sources and reuse](../DATA_SOURCES.md).
