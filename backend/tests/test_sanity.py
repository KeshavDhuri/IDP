"""
Sanity tests for Phase 1 verification.
Verifies that FastAPI imports correctly and the health endpoint returns 200 OK.
"""
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health_check():
    """Test that the system health check endpoint is operational."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["database"] == "MySQL"
    assert "Intelligent Document Processing" in data["service"]
