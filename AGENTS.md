# ASTRA-KG development instructions

- Target Python 3.11 and follow the milestone authorized by the user. Keep modules focused and dependencies limited to implemented functionality.
- Inspect the current workspace and project scope before editing. Preserve user changes and avoid unrelated files, placeholder modules, and service setup.
- Treat the CSVs in `data/processed/` as a small prototype dataset. Preserve existing records unless the user explicitly authorizes a data change. Never fabricate records or source citations.
- Carry source identifiers and supporting references through transformations. Preserve uncertainty and review status. Label derived relationships, recommendations, checklist items, and hypothetical results explicitly.
- Keep raw inputs, processed records, source metadata, and evaluation materials in their designated directories. Keep credentials outside version control and use placeholders in `.env.example`.
- Add tests when needed to verify implemented behavior. When preserving data is part of a task, compare file hashes before and after editing.
- Keep documentation aligned with implemented capabilities and identify planned work. Avoid claims of worldwide originality or validated aerospace decision-making.
- Leave package installation, external service startup, Git commits, and pushes to the user unless they explicitly authorize those actions.
