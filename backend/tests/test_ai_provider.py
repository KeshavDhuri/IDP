"""
Unit Tests for Phase 13.2: Provider-Independent AI Abstraction.
Covers NullAIProvider, OpenAICompatibleProvider (with mocked httpx transport),
AIProviderRegistry configuration resolution, error/timeout handling, secret & document
text redaction in logs/exceptions, and backward compatibility.
"""
import json
import logging
import httpx
import pytest

from app.core.config import Settings
from app.processors.ai import (
    AIExtractionRequest,
    AIExtractionResponse,
    AIProviderError,
    AIProviderRegistry,
    BaseAIProvider,
    NullAIProvider,
    OpenAICompatibleProvider,
    get_ai_provider,
)


def _sample_request() -> AIExtractionRequest:
    return AIExtractionRequest(
        category="invoice",
        source_text="CONFIDENTIAL_DOC_TEXT_9911 Invoice INV-101 Total: $250.00",
        schema_spec={"invoice_number": "string", "total_amount": "number"},
        layout_context={"pages": 1},
        metadata={"document_id": 42},
    )


def test_1_null_provider_reports_unavailable():
    provider = NullAIProvider()
    assert provider.provider_name == "null"
    assert provider.is_available() is False


def test_2_null_provider_performs_no_network_requests(monkeypatch: pytest.MonkeyPatch):
    def _forbid_client(*args, **kwargs):
        raise AssertionError("NullAIProvider must never instantiate httpx.Client or make network calls")

    monkeypatch.setattr(httpx, "Client", _forbid_client)
    provider = NullAIProvider()
    response = provider.extract_structured(_sample_request())

    assert isinstance(response, AIExtractionResponse)
    assert response.data == {}
    assert response.provider_name == "null"
    assert response.response_metadata["disabled"] is True


def test_3_disabled_ai_config_resolves_to_null_provider():
    default_settings = Settings()
    assert default_settings.AI_EXTRACTION_ENABLED is False
    assert default_settings.AI_PROVIDER == "null"

    provider = get_ai_provider(default_settings)
    assert isinstance(provider, NullAIProvider)
    assert provider.is_available() is False


def test_4_enabled_config_resolves_to_openai_compatible_provider():
    cfg = Settings(
        AI_EXTRACTION_ENABLED=True,
        AI_PROVIDER="openai_compatible",
        AI_BASE_URL="http://localhost:11434/v1",
        AI_MODEL="llama3.1:8b",
        AI_API_KEY="",
        AI_TIMEOUT_SECONDS=15.0,
    )
    provider = get_ai_provider(cfg)
    assert isinstance(provider, OpenAICompatibleProvider)
    assert provider.is_available() is True
    assert provider.provider_name == "openai_compatible"


def test_5_missing_configuration_fails_safely():
    incomplete_cfg = Settings(
        AI_EXTRACTION_ENABLED=True,
        AI_PROVIDER="openai_compatible",
        AI_BASE_URL="",
        AI_MODEL="",
    )
    # Default safe resolution returns NullAIProvider without crashing
    safe_provider = get_ai_provider(incomplete_cfg)
    assert isinstance(safe_provider, NullAIProvider)
    assert safe_provider.is_available() is False

    # Strict resolution raises AIProviderError
    with pytest.raises(AIProviderError) as exc_info:
        get_ai_provider(incomplete_cfg, strict=True)
    assert exc_info.value.error_code == "AI_CONFIGURATION_INCOMPLETE"

    # Direct provider call with missing config raises AIProviderError
    direct = OpenAICompatibleProvider(base_url="", model="", enabled=True)
    assert direct.is_available() is False
    with pytest.raises(AIProviderError) as direct_exc:
        direct.extract_structured(_sample_request())
    assert direct_exc.value.error_code == "AI_PROVIDER_UNAVAILABLE"


def test_6_successful_http_request_returns_structured_json():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("Authorization")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            status_code=200,
            json={
                "model": "mock-gpt",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": '```json\n{"invoice_number": "INV-101", "total_amount": 250.0}\n```',
                        },
                    }
                ],
                "usage": {"prompt_tokens": 50, "completion_tokens": 18, "total_tokens": 68},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        base_url="https://mock.ai.local/v1",
        model="mock-gpt",
        api_key="sk-test-secret-999",
        http_client=client,
    )

    res = provider.extract_structured(_sample_request())
    assert captured["url"] == "https://mock.ai.local/v1/chat/completions"
    assert captured["auth"] == "Bearer sk-test-secret-999"
    assert captured["body"]["response_format"] == {"type": "json_object"}
    assert res.data == {"invoice_number": "INV-101", "total_amount": 250.0}
    assert res.model_name == "mock-gpt"
    assert res.token_usage == {"prompt_tokens": 50, "completion_tokens": 18, "total_tokens": 68}
    assert res.processing_time_ms >= 0.0


def test_7_malformed_json_handled_as_ai_provider_error():
    def bad_json_content(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=200,
            json={"choices": [{"message": {"content": "{not valid json"}}]},
        )

    provider = OpenAICompatibleProvider(
        base_url="https://mock.ai.local/v1",
        model="mock-gpt",
        http_client=httpx.Client(transport=httpx.MockTransport(bad_json_content)),
    )
    with pytest.raises(AIProviderError) as exc_info:
        provider.extract_structured(_sample_request())
    assert exc_info.value.error_code == "AI_MALFORMED_JSON"

    def non_json_body(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code=200, text="<html>not json</html>")

    provider2 = OpenAICompatibleProvider(
        base_url="https://mock.ai.local/v1",
        model="mock-gpt",
        http_client=httpx.Client(transport=httpx.MockTransport(non_json_body)),
    )
    with pytest.raises(AIProviderError) as exc_info2:
        provider2.extract_structured(_sample_request())
    assert exc_info2.value.error_code == "AI_MALFORMED_RESPONSE"


def test_8_http_error_handling():
    def unauthorized_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code=401, json={"error": "Invalid key"})

    provider = OpenAICompatibleProvider(
        base_url="https://mock.ai.local/v1",
        model="mock-gpt",
        api_key="sk-secret-abc",
        http_client=httpx.Client(transport=httpx.MockTransport(unauthorized_handler)),
    )
    with pytest.raises(AIProviderError) as exc_info:
        provider.extract_structured(_sample_request())
    assert exc_info.value.error_code == "AI_HTTP_ERROR"
    assert exc_info.value.status_code == 401


def test_9_connection_failure_handling():
    def conn_error_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Failed to connect to upstream", request=request)

    provider = OpenAICompatibleProvider(
        base_url="https://unreachable.local/v1",
        model="mock-gpt",
        http_client=httpx.Client(transport=httpx.MockTransport(conn_error_handler)),
    )
    with pytest.raises(AIProviderError) as exc_info:
        provider.extract_structured(_sample_request())
    assert exc_info.value.error_code == "AI_CONNECTION_ERROR"


def test_10_timeout_handling():
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out", request=request)

    provider = OpenAICompatibleProvider(
        base_url="https://slow.local/v1",
        model="mock-gpt",
        timeout_seconds=5.0,
        http_client=httpx.Client(transport=httpx.MockTransport(timeout_handler)),
    )
    with pytest.raises(AIProviderError) as exc_info:
        provider.extract_structured(_sample_request())
    assert exc_info.value.error_code == "AI_TIMEOUT"


def test_11_api_keys_and_document_contents_never_exposed_in_logs_or_errors(caplog: pytest.LogCaptureFixture):
    caplog.set_level(logging.DEBUG)
    secret_key = "sk-super-secret-value-12345"
    req = _sample_request()

    def error_echo_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=500,
            text=f"Upstream failure for Bearer {secret_key} with text {req.source_text}",
        )

    provider = OpenAICompatibleProvider(
        base_url="https://mock.ai.local/v1",
        model="mock-gpt",
        api_key=secret_key,
        http_client=httpx.Client(transport=httpx.MockTransport(error_echo_handler)),
    )
    with pytest.raises(AIProviderError) as exc_info:
        provider.extract_structured(req)

    err_msg = str(exc_info.value)
    assert secret_key not in err_msg
    assert "CONFIDENTIAL_DOC_TEXT_9911" not in err_msg
    for record in caplog.records:
        msg = record.getMessage()
        assert secret_key not in msg
        assert "CONFIDENTIAL_DOC_TEXT_9911" not in msg


def test_12_provider_creation_can_be_mocked_cleanly():
    class CustomMockProvider(BaseAIProvider):
        @property
        def provider_name(self) -> str:
            return "custom_mock"

        def is_available(self) -> bool:
            return True

        def extract_structured(self, request: AIExtractionRequest) -> AIExtractionResponse:
            return AIExtractionResponse(
                data={"ok": True, "category": request.category},
                provider_name=self.provider_name,
                model_name="mock-v1",
            )

    registry = AIProviderRegistry()
    registry.register("custom_mock", lambda _cfg: CustomMockProvider())

    cfg = Settings(AI_EXTRACTION_ENABLED=True, AI_PROVIDER="custom_mock")
    provider = registry.create_provider(cfg)
    assert provider.provider_name == "custom_mock"
    assert provider.is_available() is True
    out = provider.extract_structured(_sample_request())
    assert out.data == {"ok": True, "category": "invoice"}

