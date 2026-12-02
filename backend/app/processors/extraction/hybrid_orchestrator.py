"""
Hybrid Extraction Orchestrator (Phase 13.5).

Coordinates Phase 12 deterministic category extractors, Phase 13.4 layout structures,
Phase 13.3 AI extraction engine (behind Phase 13 privacy safeguards), Phase 13.6
centralized evidence verification & confidence scoring, and Phase 13.7 shared domain
validation across three explicit execution modes: `rule_based`, `ai`, and `hybrid`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple

from app.core.config import Settings, get_settings
from app.processors.ai import (
    AIProviderError,
    BaseAIProvider,
    enforce_ai_privacy_policy,
    get_ai_provider,
)
from app.processors.extraction.ai_extractor import AIExtractionEngine
from app.processors.extraction.evidence_verifier import EvidenceVerifier, evidence_verifier
from app.processors.extraction.extraction_router import ExtractionRouter, extraction_router
from app.processors.extraction.schemas_registry import CategorySchemaSpec, get_extraction_schema
from app.processors.extraction.validators import SharedDomainValidator, shared_validator
from app.processors.field_extractors import section_detector
from app.processors.field_extractors.base import ExtractionResult
from app.processors.layout_extractor import LayoutDocument

logger = logging.getLogger("idp.processors.extraction.hybrid_orchestrator")

REDACTED_PLACEHOLDER_MARKERS = {
    "[REDACTED_ID]",
    "[REDACTED_ACCOUNT]",
    "[REDACTED_SSN]",
    "[REDACTED_CARD]",
}

CATEGORY_CORE_SCALAR_FIELDS: Dict[str, Set[str]] = {
    "resume": {"full_name", "email", "skills"},
    "invoice": {"invoice_number", "vendor_name", "total_amount"},
    "receipt": {"merchant_name", "transaction_date", "total_amount"},
    "identity_document": {"identity_document_type", "document_number", "full_name"},
    "academic_certificate": {"student_name", "institution", "qualification"},
    "bank_statement": {"bank_name", "account_number", "closing_balance"},
    "legal_document": {"legal_document_type", "title", "effective_date"},
    "unknown": set(),
}

CATEGORY_TABLE_FIELDS: Dict[str, str] = {
    "resume": "work_experience",
    "invoice": "line_items",
    "receipt": "purchased_items",
    "academic_certificate": "grades",
    "bank_statement": "transactions",
}


class ExtractionMode(str, Enum):
    """Supported execution modes for structured extraction."""
    RULE_BASED = "rule_based"
    AI = "ai"
    HYBRID = "hybrid"


SUPPORTED_EXTRACTION_MODES: Tuple[str, ...] = tuple(m.value for m in ExtractionMode)


@dataclass
class HybridExtractionOutcome:
    """Complete result and diagnostic summary from HybridExtractionOrchestrator."""
    results: List[ExtractionResult] = field(default_factory=list)
    mode_requested: str = ExtractionMode.RULE_BASED.value
    mode_executed: str = ExtractionMode.RULE_BASED.value
    ai_invoked: bool = False
    ai_succeeded: bool = False
    ai_trigger_reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    layout_used: bool = False
    summary_message: str = ""


class HybridExtractionOrchestrator:
    """
    Orchestrates rule-based, AI, and hybrid extraction modes with selective
    AI invocation, privacy enforcement, evidence verification, and shared validation.
    """

    def __init__(
        self,
        *,
        router: Optional[ExtractionRouter] = None,
        verifier: Optional[EvidenceVerifier] = None,
        validator: Optional[SharedDomainValidator] = None,
    ) -> None:
        self._router = router or extraction_router
        self._verifier = verifier or evidence_verifier
        self._validator = validator or shared_validator

    @staticmethod
    def normalize_mode(mode: Optional[str], *, cfg: Settings) -> str:
        if mode is None or not str(mode).strip():
            if getattr(cfg, "AI_EXTRACTION_ENABLED", False):
                default_m = (getattr(cfg, "AI_DEFAULT_MODE", ExtractionMode.HYBRID.value) or ExtractionMode.HYBRID.value).strip().lower()
                return default_m if default_m in SUPPORTED_EXTRACTION_MODES else ExtractionMode.HYBRID.value
            return ExtractionMode.RULE_BASED.value

        normalized = str(mode).strip().lower()
        if normalized not in SUPPORTED_EXTRACTION_MODES:
            raise ValueError(
                f"Unsupported extraction mode '{mode}'. Allowed: {', '.join(SUPPORTED_EXTRACTION_MODES)}"
            )
        return normalized

    @staticmethod
    def _layout_has_tables(layout_doc: Optional[LayoutDocument]) -> bool:
        if not layout_doc or not layout_doc.pages:
            return False
        return any(bool(page.tables) for page in layout_doc.pages)

    @staticmethod
    def _layout_indicates_rich_structure(layout_doc: Optional[LayoutDocument]) -> bool:
        if not layout_doc or not layout_doc.pages:
            return False
        total_blocks = sum(len(p.blocks) for p in layout_doc.pages)
        multi_col = any(len(p.columns) >= 2 for p in layout_doc.pages)
        return total_blocks >= 3 or multi_col

    def _analyze_deterministic_gaps(
        self,
        category: str,
        det_results: List[ExtractionResult],
        raw_text: str,
        layout_doc: Optional[LayoutDocument],
        threshold: float,
    ) -> List[str]:
        """Determines conservatively whether AI assistance is genuinely justified."""
        reasons: List[str] = []
        by_name = {r.field_name: r for r in det_results}

        core_fields = CATEGORY_CORE_SCALAR_FIELDS.get(category, set())
        missing_core = sorted(core_fields - set(by_name.keys()))
        if missing_core:
            reasons.append(f"missing_core_fields:{','.join(missing_core)}")

        low_or_invalid = [
            r.field_name
            for r in det_results
            if (not r.is_validated) or (r.confidence_score < threshold)
        ]
        if low_or_invalid:
            reasons.append(f"low_confidence_or_invalid:{','.join(sorted(low_or_invalid))}")

        expected_table = CATEGORY_TABLE_FIELDS.get(category)
        if expected_table:
            tbl_res = by_name.get(expected_table)
            if tbl_res is not None and (not tbl_res.is_validated or not tbl_res.structured_value):
                reasons.append(f"incomplete_table:{expected_table}")
            elif tbl_res is None and self._layout_has_tables(layout_doc):
                reasons.append(f"layout_table_missed:{expected_table}")

        if category == "academic_certificate":
            if "graduation_year" not in by_name:
                reasons.append("missing_academic_year:graduation_year")
            if "cgpa" not in by_name and "percentage" not in by_name:
                if any(tok in raw_text.lower() for tok in ("cgpa", "gpa", "%", "percent", "marks", "score", "aggregate")):
                    reasons.append("missing_academic_score")

        if len(det_results) < 2 and (
            self._layout_indicates_rich_structure(layout_doc) or len(raw_text.strip()) >= 80
        ):
            reasons.append("insufficient_deterministic_coverage")

        return reasons

    @staticmethod
    def _is_redacted_placeholder(res: ExtractionResult) -> bool:
        val = (res.extracted_value or "").strip()
        return any(marker in val for marker in REDACTED_PLACEHOLDER_MARKERS)

    @staticmethod
    def _bound_ai_input_text(text: str, max_chars: int) -> Tuple[str, bool]:
        """Truncates oversized documents cleanly while preserving head and tail context."""
        if max_chars <= 0 or len(text) <= max_chars:
            return text, False
        marker = "\n\n...[truncated for AI context limit]...\n\n"
        usable = max(200, max_chars - len(marker))
        head_len = int(usable * 0.70)
        tail_len = max(0, usable - head_len)
        bounded = f"{text[:head_len]}{marker}{text[-tail_len:] if tail_len else ''}"
        return bounded, True

    def _run_ai_pass(
        self,
        *,
        category: str,
        raw_text: str,
        schema: CategorySchemaSpec,
        provider: BaseAIProvider,
        layout_doc: Optional[LayoutDocument],
        cfg: Settings,
        reject_ungrounded: bool,
        warnings_out: Optional[List[str]] = None,
    ) -> List[ExtractionResult]:
        if not provider.is_available():
            raise AIProviderError(
                f"AI provider '{provider.provider_name}' is unavailable or disabled.",
                provider_name=provider.provider_name,
                error_code="AI_PROVIDER_UNAVAILABLE",
            )

        safe_text, _privacy_audit = enforce_ai_privacy_policy(
            provider,
            raw_text,
            category=schema.category,
            settings=cfg,
        )
        max_input_chars = int(getattr(cfg, "AI_MAX_INPUT_CHARS", 9000))
        bounded_text, was_truncated = self._bound_ai_input_text(safe_text, max_input_chars)
        if was_truncated and warnings_out is not None:
            warnings_out.append(
                f"Document text truncated from {len(safe_text)} to {len(bounded_text)} chars for AI context window."
            )

        engine = AIExtractionEngine(
            provider=provider,
            category=schema.category,
            reject_ungrounded=False,
        )
        layout_ctx = layout_doc.to_context_dict() if layout_doc is not None else None
        raw_ai_results = engine.extract(
            bounded_text,
            category=schema.category,
            layout_context=layout_ctx,
        )

        # Re-verify against ORIGINAL raw_text and layout_doc so redaction on outbound
        # requests never causes valid real values to look ungrounded, while dropping placeholders.
        verified_results: List[ExtractionResult] = []
        threshold = float(getattr(cfg, "DEFAULT_CONFIDENCE_THRESHOLD", 0.70))
        for res in raw_ai_results:
            if self._is_redacted_placeholder(res):
                continue

            spec = schema.fields.get(res.field_name)
            ev = self._verifier.verify_extraction_result(
                res,
                raw_text,
                spec=spec,
                layout_doc=layout_doc,
            )
            if reject_ungrounded and not ev.is_grounded and not ev.partial_grounding:
                if ev.injection_tainted and warnings_out is not None:
                    warnings_out.append(
                        f"Ignored AI candidate for '{res.field_name}' matching prompt-injection text."
                    )
                continue

            self._verifier.enrich_single_result(
                res,
                raw_text,
                spec=spec,
                layout_doc=layout_doc,
                source_kind="ai",
                threshold=threshold,
            )
            if ev.injection_tainted and warnings_out is not None:
                warnings_out.append(
                    f"AI candidate for '{res.field_name}' matched prompt-injection text and was marked unvalidated for review."
                )

            # Sensitive identifiers recovered by AI require explicit human confirmation
            if spec and spec.is_sensitive:
                res.is_sensitive = True
                res.needs_review = True
                if res.confidence_score >= threshold:
                    res.confidence_score = min(0.68, threshold - 0.02)
                if res.is_validated:
                    res.validation_message = (
                        "AI-extracted sensitive identifier masked; human confirmation required."
                    )
            verified_results.append(res)

        return verified_results

    def orchestrate(
        self,
        *,
        category: Optional[str],
        raw_text: str,
        sections: Optional[Dict[str, str]] = None,
        layout_doc: Optional[LayoutDocument] = None,
        mode: Optional[str] = None,
        provider: Optional[BaseAIProvider] = None,
        protected_field_names: Optional[Set[str]] = None,
        app_settings: Optional[Settings] = None,
    ) -> HybridExtractionOutcome:
        """
        Executes structured extraction in `rule_based`, `ai`, or `hybrid` mode.
        Protected human-edited/approved fields are never overwritten.
        """
        cfg = app_settings if app_settings is not None else get_settings()
        threshold = float(getattr(cfg, "DEFAULT_CONFIDENCE_THRESHOLD", 0.70))
        active_mode = self.normalize_mode(mode, cfg=cfg)
        schema = get_extraction_schema(category)
        active_cat = schema.category
        protected = set(protected_field_names or ())

        if not raw_text or not raw_text.strip():
            return HybridExtractionOutcome(
                results=[],
                mode_requested=active_mode,
                mode_executed=active_mode,
                summary_message="Empty document text provided.",
            )

        secs = sections if sections is not None else section_detector.detect_sections(raw_text)
        active_provider = provider if provider is not None else get_ai_provider(cfg, strict=False)
        ai_enabled = bool(getattr(cfg, "AI_EXTRACTION_ENABLED", False))

        # ------------------------------------------------------------------
        # Mode 1: Rule-Based Only (Zero AI Invocation)
        # ------------------------------------------------------------------
        if active_mode == ExtractionMode.RULE_BASED.value:
            det_results = self._router.extract_for_category(active_cat, raw_text, secs)
            for res in det_results:
                spec = schema.fields.get(res.field_name)
                if layout_doc is not None and res.source_page is None:
                    ev = self._verifier.verify_extraction_result(res, raw_text, spec=spec, layout_doc=layout_doc)
                    if ev.source_page is not None:
                        res.source_page = ev.source_page
            filtered = [r for r in det_results if r.field_name not in protected]
            return HybridExtractionOutcome(
                results=filtered,
                mode_requested=active_mode,
                mode_executed=ExtractionMode.RULE_BASED.value,
                ai_invoked=False,
                ai_succeeded=False,
                layout_used=layout_doc is not None,
                summary_message=f"Deterministic extraction produced {len(filtered)} field(s).",
            )

        # ------------------------------------------------------------------
        # Mode 2: AI-Only Mode (Fail Clearly When Disabled / Unavailable)
        # ------------------------------------------------------------------
        if active_mode == ExtractionMode.AI.value:
            if not ai_enabled and provider is None:
                raise AIProviderError(
                    "AI extraction mode requested, but AI extraction is disabled by configuration.",
                    provider_name=active_provider.provider_name,
                    error_code="AI_DISABLED",
                )
            if not active_provider.is_available():
                raise AIProviderError(
                    f"AI extraction mode requested, but provider '{active_provider.provider_name}' is unavailable.",
                    provider_name=active_provider.provider_name,
                    error_code="AI_PROVIDER_UNAVAILABLE",
                )

            ai_warnings: List[str] = []
            ai_results = self._run_ai_pass(
                category=active_cat,
                raw_text=raw_text,
                schema=schema,
                provider=active_provider,
                layout_doc=layout_doc,
                cfg=cfg,
                reject_ungrounded=False,
                warnings_out=ai_warnings,
            )
            ai_filtered = [r for r in ai_results if r.field_name not in protected]
            report = self._validator.validate(active_cat, ai_filtered)
            return HybridExtractionOutcome(
                results=report.results,
                mode_requested=active_mode,
                mode_executed=ExtractionMode.AI.value,
                ai_invoked=True,
                ai_succeeded=True,
                warnings=list(dict.fromkeys(ai_warnings + report.warnings)),
                layout_used=layout_doc is not None,
                summary_message=f"AI-assisted extraction produced {len(report.results)} field(s).",
            )

        # ------------------------------------------------------------------
        # Mode 3: Hybrid Mode (Deterministic First + Selective AI + Reconcile)
        # ------------------------------------------------------------------
        det_results = self._router.extract_for_category(active_cat, raw_text, secs)
        for res in det_results:
            spec = schema.fields.get(res.field_name)
            if layout_doc is not None:
                ev = self._verifier.verify_extraction_result(res, raw_text, spec=spec, layout_doc=layout_doc)
                if ev.source_page is not None:
                    res.source_page = ev.source_page
                if ev.source_snippet and not res.source_snippet:
                    res.source_snippet = ev.source_snippet

        trigger_reasons = self._analyze_deterministic_gaps(
            active_cat, det_results, raw_text, layout_doc, threshold
        )
        warnings: List[str] = []
        ai_results: List[ExtractionResult] = []
        ai_invoked = False
        ai_succeeded = False
        executed_mode = ExtractionMode.HYBRID.value

        # Decide whether AI invocation is needed and allowed
        ai_allowed = ai_enabled or (provider is not None and active_provider.is_available())
        if trigger_reasons:
            if not ai_allowed:
                warnings.append("AI assistance skipped because AI extraction is disabled.")
                executed_mode = "hybrid_fallback_rule_based"
            elif not active_provider.is_available():
                warnings.append(
                    f"AI provider '{active_provider.provider_name}' unavailable; preserved deterministic results."
                )
                executed_mode = "hybrid_fallback_rule_based"
            else:
                try:
                    ai_invoked = True
                    ai_results = self._run_ai_pass(
                        category=active_cat,
                        raw_text=raw_text,
                        schema=schema,
                        provider=active_provider,
                        layout_doc=layout_doc,
                        cfg=cfg,
                        reject_ungrounded=True,
                        warnings_out=warnings,
                    )
                    ai_succeeded = True
                except AIProviderError as ai_err:
                    logger.warning(
                        "Hybrid AI invocation failed safely (%s): %s",
                        ai_err.error_code,
                        ai_err.message,
                    )
                    warnings.append(
                        f"AI extraction fallback triggered ({ai_err.error_code}): deterministic results preserved."
                    )
                    executed_mode = "hybrid_fallback_rule_based"
                except Exception as exc:
                    logger.warning("Unexpected hybrid AI error handled safely: %s", type(exc).__name__)
                    warnings.append("AI extraction failed unexpectedly; deterministic results preserved.")
                    executed_mode = "hybrid_fallback_rule_based"
        else:
            # Deterministic pass already complete and confident: skip unnecessary AI call
            executed_mode = ExtractionMode.HYBRID.value

        # Field-by-field merge preserving priority & human edits/approvals
        det_map: Dict[str, ExtractionResult] = {r.field_name: r for r in det_results}
        ai_map: Dict[str, ExtractionResult] = {r.field_name: r for r in ai_results}
        merged_results: List[ExtractionResult] = []
        seen_names: Set[str] = set()

        for fname, det_res in det_map.items():
            if fname in protected:
                seen_names.add(fname)
                continue
            seen_names.add(fname)
            spec = schema.fields.get(fname)
            ai_res = ai_map.get(fname)

            if ai_res is not None:
                merged = self._verifier.reconcile_pair(
                    det_res,
                    ai_res,
                    raw_text,
                    spec=spec,
                    layout_doc=layout_doc,
                    threshold=threshold,
                )
                merged_results.append(merged)
            else:
                merged_results.append(det_res)

        # Recover missing fields discovered by AI
        for fname, ai_res in ai_map.items():
            if fname in seen_names or fname in protected:
                continue
            seen_names.add(fname)
            merged_results.append(ai_res)

        # Shared domain validation & arithmetic reconciliation across merged results
        validation_report = self._validator.validate(active_cat, merged_results)
        warnings.extend(validation_report.warnings)

        # Final threshold check across all emitted results
        for res in validation_report.results:
            if (not res.is_validated) or (res.confidence_score < threshold):
                res.needs_review = True

        return HybridExtractionOutcome(
            results=validation_report.results,
            mode_requested=active_mode,
            mode_executed=executed_mode,
            ai_invoked=ai_invoked,
            ai_succeeded=ai_succeeded,
            ai_trigger_reasons=trigger_reasons,
            warnings=list(dict.fromkeys(w for w in warnings if w)),
            layout_used=layout_doc is not None,
            summary_message=(
                f"Hybrid extraction ({executed_mode}) produced {len(validation_report.results)} field(s)"
                + (" with AI assistance." if ai_succeeded else " using deterministic pipeline.")
            ),
        )


hybrid_orchestrator = HybridExtractionOrchestrator()
