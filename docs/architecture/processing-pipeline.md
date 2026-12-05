# Document Processing Pipeline

End-to-end execution sequence of `UnifiedProcessingPipeline` (`backend/app/services/processing_pipeline.py`), showing exact `PIPELINE_STAGES` weights, checkpoint reuse, lease fencing, and human-decision protection.

```mermaid
flowchart TD
    Claim["Worker Claims Job<br/>status=running, attempt_count+1"] --> Fence0["Lease & Cancellation Check"]
    Fence0 --> S1["Stage 1: document_validation (10%)<br/>Verify document ownership & file path;<br/>snapshot protected human edits/approvals"]

    S1 --> S2Check{"Existing raw_text<br/>and not force_reprocess?"}
    S2Check -- "Yes (Checkpoint Reuse)" --> S2Skip["Stage 2: text_extraction (30%)<br/>status=skipped"]
    S2Check -- "No" --> S2Run["Stage 2: text_extraction (30%)"]

    subgraph TextExtract["Text Extraction Routing (document_processor.py)"]
        S2Run --> MimeCheck{"PDF or Raster Image?"}
        MimeCheck -- "PDF" --> PyMuPDF["PyMuPDF extract_native_text"]
        PyMuPDF --> Enough{"len >= 50 chars?"}
        Enough -- "Yes" --> M1["method=pymupdf"]
        Enough -- "No (Scanned PDF)" --> OCRPages["Render PDF pages -> Tesseract OCR"] --> M2["method=pymupdf+tesseract"]
        MimeCheck -- "PNG / JPEG" --> OCRImg["EXIF transpose + Tesseract OCR<br/>(psm 3 -> psm 6 fallback)"] --> M3["method=tesseract"]
    end

    M1 & M2 & M3 --> UpsertExt["Upsert document_extractions + sync search index"]
    UpsertExt & S2Skip --> S3Check{"mode != rule_based<br/>and physical file present?"}

    S3Check -- "Yes" --> S3Run["Stage 3: layout_analysis (45%)<br/>Detect blocks, columns, and table structures"]
    S3Check -- "No" --> S3Skip["Stage 3: layout_analysis (45%)<br/>status=skipped"]

    S3Run & S3Skip --> S4Check{"Classification<br/>is_manually_reviewed?"}
    S4Check -- "Yes" --> S4Skip["Stage 4: classification (60%)<br/>Preserve human category override (skipped)"]
    S4Check -- "No" --> S4Run["Stage 4: classification (60%)<br/>8-category rule scorer + confidence_score"]

    S4Run & S4Skip --> S5["Stage 5: structured_extraction (85%)<br/>HybridExtractionOrchestrator; protect edited &<br/>approved fields during DB replace"]

    S5 --> S6["Stage 6: workflow_routing (100%)<br/>Route queue; compare post-reprocess snapshot;<br/>flag approved docs if underlying data changed"]

    S6 --> Done["Finalize Job: status=succeeded, active_lock_key=NULL"]
```
