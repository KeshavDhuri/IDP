# IDP Phase 18 Evaluation Suite

Reproducible evaluation dataset, source-derived ground-truth manifest, automated benchmark runner, defect register, and manual browser acceptance checklist for the Intelligent Document Processing (IDP) platform.

## Directory Layout

- `dataset/`: Synthetic evaluation documents grouped by expected category (`resumes/`, `invoices/`, `receipts/`, `identity_documents/`, `academic_certificates/`, `bank_statements/`, `legal_documents/`, `unknown/`) plus `edge_cases/`.
- `ground_truth/manifest.json`: Independently authored ground-truth expectations (category, normalized reference text, expected scalar fields, nested records, validation error expectations, masking behavior, and edge-case behaviors).
- `scripts/generate_dataset.py`: Deterministic generator producing all primary (50) and edge-case (14) documents directly from source specifications. **Never invokes IDP extractors to produce ground truth.**
- `scripts/run_evaluation.py`: End-to-end automated evaluator running against isolated test tenants and temporary storage directories (never mutates user data or resets `idp_db`).
- `results/`: Generated evaluation metrics (`classification_metrics.json`, `extraction_metrics.csv`, `ocr_metrics.csv`, `ai_benchmark.csv`, `defect_register.md`, `manual_acceptance_checklist.md`, `phase18_report.md`).

## How to Rerun

From `backend/` (repository root's `backend/` directory):

```powershell
# 1. Regenerate synthetic dataset & ground-truth manifest (optional, deterministic)
.\.venv\Scripts\python.exe ..\evaluation\scripts\generate_dataset.py

# 2. Run full Phase 18 evaluation harness (uses isolated test accounts & tmp storage)
.\.venv\Scripts\python.exe ..\evaluation\scripts\run_evaluation.py
```

## Safety & Data Privacy Notes

- All identity and financial fixtures use clearly labeled synthetic specimens (`SPECIMEN`, fictional domains `@example.test`, non-valid serial numbers).
- Do not commit real personal documents or production credentials into `evaluation/`.


## Held-Out Dataset Regeneration

Generated evaluation datasets are excluded from version control to keep the repository lightweight.

From the `backend/` directory, run:

```powershell
# Generate the held-out synthetic dataset
.\.venv\Scripts\python.exe ..\evaluation\scripts\generate_heldout_dataset.py

# Run held-out quality validation
.\.venv\Scripts\python.exe ..\evaluation\scripts\run_heldout_validation.py
```

Ground-truth manifests, evaluation scripts, and benchmark results are retained in version control for reproducibility.