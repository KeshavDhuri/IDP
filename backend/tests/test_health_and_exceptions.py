"""
Unit and Integration tests for Health Endpoints, Middleware, and Global Exception Handling.
"""
from fastapi.testclient import TestClient
from app.main import app
from app.core.exceptions import ResourceNotFoundError, ValidationException

client = TestClient(app)


def test_root_endpoint():
    """Verify that root endpoint returns system metadata and docs links."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert "message" in data
    assert data["environment"] == "development"
    assert data["health_check"] == "/health"
    assert data["status_check"] == "/status"


def test_health_check_endpoints():
    """Verify that both top-level and v1 health check endpoints return healthy status."""
    for path in ["/health", "/api/v1/system/health"]:
        response = client.get(path)
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["database_target"] == "MySQL"
        assert "timestamp" in data


def test_detailed_system_status():
    """Verify that /status returns structured diagnostic metadata."""
    response = client.get("/status")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "operational"
    assert data["database"]["engine"] == "MySQL"
    assert data["storage"]["storage_ready"] is True
    assert data["storage"]["temp_ready"] is True
    assert "allowed_origins" in data["cors"]


def test_request_id_and_timing_headers():
    """Verify that middleware attaches X-Request-ID and X-Process-Time-MS headers."""
    response = client.get("/health")
    assert "X-Request-ID" in response.headers
    assert "X-Process-Time-MS" in response.headers
    assert float(response.headers["X-Process-Time-MS"]) >= 0.0


def test_custom_request_id_propagation():
    """Verify that incoming X-Request-ID header is preserved and returned."""
    custom_id = "custom-test-trace-id-12345"
    response = client.get("/health", headers={"X-Request-ID": custom_id})
    assert response.headers["X-Request-ID"] == custom_id


def test_404_not_found_handling():
    """Verify that 404 errors return our structured JSON error envelope."""
    response = client.get("/non-existent-path-for-testing")
    assert response.status_code == 404
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "HTTP_404"
    assert "request_id" in data["error"]


def test_cors_headers_present():
    """Verify that CORS middleware returns allowed origin headers."""
    response = client.get(
        "/health",
        headers={"Origin": "http://localhost:5173"}
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_custom_app_exception_handling():
    """Verify that custom domain exceptions return the standardized error envelope."""
    from fastapi import APIRouter

    test_router = APIRouter()

    @test_router.get("/test-custom-error")
    def trigger_error():
        raise ResourceNotFoundError(resource_name="Document", resource_id=999)

    app.include_router(test_router)

    response = client.get("/test-custom-error")
    assert response.status_code == 404
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert "Document with identifier '999' was not found" in data["error"]["message"]
    assert "request_id" in data["error"]

