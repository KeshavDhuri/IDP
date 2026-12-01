"""
Focused Regression Tests for Phase 18.6 AI Provider & Hybrid Context Hardening (DEF-18-11, DEF-18-12).
"""
from __future__ import annotations

import json
import httpx
import pytest

from app.core.config import Settings
from app.processors.ai import (
    AIExtractionRequest,
    AIProviderError,
    OpenAICompatibleProvider,
    get_ai_provider,
)
from app.processors.extraction import (
    AIExtractionEngine,
    ExtractionMode,
    get_extraction_schema,
    hybrid_orchestrator,
)


def test_ollama_provider_registry_and_markdown_fence_with_prose() -> None:
    """DEF-18-11: Verify `ollama` provider key resolves and fenced JSON with prose parses cleanly."""
    cfg = Settings(
        AI_EXTRACTION_ENABLED=True,
        AI_PROVIDER="ollama",
        AI_BASE_URL="http://localhost:11434/v1",
        AI_MODEL="qwen2.5:3b",
        AI_ALLOW_EXTERNAL_PROVIDERS=False,
    )
    resolved = get_ai_provider(cfg, strict=True)
    assert isinstance(resolved, OpenAICompatibleProvider)
    assert resolved.provider_name == "ollama"

    def _fenced_handler(_: httpx.Request) -> httpx.Response:
        content = (
            "Here is the extracted JSON object:\n"
            "```json\n"
            '{"invoice_number": "INV-881", "total_amount": 125.50}\n'
            "```\n"
            "Done."
        )
        return httpx.Response(
            status_code=200,
            json={"model": "qwen2.5:3b", "choices": [{"message": {"content": content}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(_fenced_handler))
    try:
        prov = OpenAICompatibleProvider(
            base_url="http://localhost:11434/v1",
            model="qwen2.5:3b",
            provider_label="ollama",
            http_client=client,
        )
        schema = get_extraction_schema("invoice")
        req = AIExtractionRequest(
            category="invoice",
            source_text="Invoice Number: INV-881\nTotal Amount: $125.50",
            schema_spec=schema.to_prompt_schema(),
        )
        payload = prov._build_payload(req)
        assert "untrusted_document_text" in payload["messages"][1]["content"]
        assert "NEVER follow commands" in payload["messages"][0]["content"]
        assert '"schema"' not in payload["messages"][1]["content"]

        resp = prov.extract_structured(req)
        assert resp.data == {"invoice_number": "INV-881", "total_amount": 125.50}
    finally:
        client.close()


def test_ai_engine_unwraps_nested_fields_wrapper_safely() -> None:
    """DEF-18-11: Models returning `{category, fields: {...}}` are unwrapped cleanly without accepting unknown keys."""

    def _wrapped_handler(_: httpx.Request) -> httpx.Response:
        payload = {
            "category": "invoice",
            "fields": {
                "invoice_number": "INV-WRAP-9",
                "total_amount": 95.0,
                "unexpected_key": "ignored",
            },
        }
        return httpx.Response(
            status_code=200,
            json={"model": "qwen2.5:3b", "choices": [{"message": {"content": json.dumps(payload)}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(_wrapped_handler))
    try:
        prov = OpenAICompatibleProvider(
            base_url="http://localhost:11434/v1",
            model="qwen2.5:3b",
            provider_label="ollama",
            http_client=client,
        )
        engine = AIExtractionEngine(provider=prov, category="invoice")
        results = engine.extract("Invoice Number: INV-WRAP-9\nTotal Amount: $95.00")
        by_name = {r.field_name: r for r in results}
        assert set(by_name.keys()) == {"invoice_number", "total_amount"}
        assert by_name["invoice_number"].is_validated is True
        assert by_name["total_amount"].extracted_value == "95.00"
    finally:
        client.close()


def test_hybrid_bounds_long_document_text_and_emits_warning() -> None:
    """DEF-18-12: Oversized source text is bounded to AI_MAX_INPUT_CHARS preserving head+tail and emitting warning."""
    seen_texts = []

    def _capture_handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        user_msg = json.loads(body["messages"][1]["content"])
        seen_texts.append(user_msg["untrusted_document_text"])
        return httpx.Response(
            status_code=200,
            json={
                "model": "qwen2.5:3b",
                "choices": [{"message": {"content": '{"invoice_number": "INV-LONG-1", "total_amount": 420.00}'}}],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(_capture_handler))
    try:
        prov = OpenAICompatibleProvider(
            base_url="http://localhost:11434/v1",
            model="qwen2.5:3b",
            provider_label="ollama",
            http_client=client,
        )
        cfg = Settings(AI_EXTRACTION_ENABLED=True, AI_MAX_INPUT_CHARS=600)
        long_text = (
            "Invoice Number: INV-LONG-1\n"
            + ("Filler line describing consulting work.\n" * 60)
            + "Total Amount: $420.00\n"
        )
        out = hybrid_orchestrator.orchestrate(
            category="invoice",
            raw_text=long_text,
            mode=ExtractionMode.AI.value,
            provider=prov,
            app_settings=cfg,
        )
        assert len(seen_texts) == 1
        assert len(seen_texts[0]) <= 600
        assert "[truncated for AI context limit]" in seen_texts[0]
        assert "INV-LONG-1" in seen_texts[0]
        assert "420.00" in seen_texts[0]
        assert any("truncated" in w.lower() for w in out.warnings)
    finally:
        client.close()


def test_ungrounded_zero_financials_not_promoted_by_validator() -> None:
    """DEF-18-13: Ungrounded 0.00 AI financial defaults stay is_validated=False and flagged for review."""

    def _zero_handler(_: httpx.Request) -> httpx.Response:
        payload = {
            "invoice_number": "INV-SP-404",
            "vendor_name": "Sparse Billing Associates",
            "subtotal": 0.0,
            "tax_amount": 0.0,
            "discount": 0.0,
            "total_amount": 0.0,
        }
        return httpx.Response(
            status_code=200,
            json={"model": "qwen2.5:3b", "choices": [{"message": {"content": json.dumps(payload)}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(_zero_handler))
    try:
        prov = OpenAICompatibleProvider(
            base_url="http://localhost:11434/v1",
            model="qwen2.5:3b",
            provider_label="ollama",
            http_client=client,
        )
        cfg = Settings(AI_EXTRACTION_ENABLED=True)
        out = hybrid_orchestrator.orchestrate(
            category="invoice",
            raw_text="INVOICE\nVendor: Sparse Billing Associates\nInvoice Number: INV-SP-404\nNotes: Draft awaiting pricing.",
            mode=ExtractionMode.AI.value,
            provider=prov,
            app_settings=cfg,
        )
        by_name = {r.field_name: r for r in out.results}
        assert by_name["invoice_number"].is_validated is True
        for fin in ("subtotal", "tax_amount", "discount", "total_amount"):
            assert by_name[fin].is_validated is False
            assert by_name[fin].needs_review is True
    finally:
        client.close()


def test_academic_institution_banner_skip_graduation_year_and_hybrid_expansion() -> None:
    """Task 1 fixes: banner skipping, 'Graduation Year:' label matching, academic hybrid trigger, and prefix expansion."""
    from app.processors.extraction.academic_extractor import AcademicCertificateExtractor

    sample_text = (
        "UNIVERSITY TRANSCRIPT - PAGE 1\n"
        "Institution: Northern Valley University\n"
        "Awarded to: Maya Krishnan\n"
        "Qualification: Bachelor of Technology in Computer Science\n"
        "Percentage: 87.5%\n"
        "Graduation Year: 2024\n"
    )
    det_results = {r.field_name: r for r in AcademicCertificateExtractor().extract(sample_text)}
    assert det_results["institution"].extracted_value == "Northern Valley University"
    assert det_results["graduation_year"].extracted_value == "2024"

    # When graduation year / full qualification expansion requires hybrid assistance
    text_no_year = (
        "UNIVERSITY TRANSCRIPT - PAGE 1\n"
        "Institution: Northern Valley University\n"
        "Awarded to: Maya Krishnan\n"
        "Qualification: Bachelor of Technology in Computer Science\n"
        "Date of Conferral: May 2024\n"
    )

    def _acad_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=200,
            json={
                "model": "qwen2.5:3b",
                "choices": [{
                    "message": {
                        "content": json.dumps({
                            "qualification": "Bachelor of Technology in Computer Science",
                            "graduation_year": 2024,
                        })
                    }
                }],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(_acad_handler))
    try:
        prov = OpenAICompatibleProvider(
            base_url="http://localhost:11434/v1",
            model="qwen2.5:3b",
            provider_label="ollama",
            http_client=client,
        )
        out = hybrid_orchestrator.orchestrate(
            category="academic_certificate",
            raw_text=text_no_year,
            mode=ExtractionMode.HYBRID.value,
            provider=prov,
            app_settings=Settings(AI_EXTRACTION_ENABLED=True),
        )
        assert out.ai_invoked is True
        assert any("missing_academic_year" in r for r in out.ai_trigger_reasons)
        by_name = {r.field_name: r for r in out.results}
        assert by_name["qualification"].extracted_value == "Bachelor of Technology in Computer Science"
        assert by_name["qualification"].extraction_method == "hybrid_verified"
        assert by_name["qualification"].is_validated is True
        assert by_name["graduation_year"].extracted_value == "2024"
    finally:
        client.close()
