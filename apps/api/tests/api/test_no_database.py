"""Without a database the service still starts; data endpoints say why they cannot answer."""

import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize("path", ["/v1/documents", "/v1/review-queue", "/v1/policies"])
def test_data_endpoints_answer_503_when_no_database_is_configured(
    client: TestClient, path: str
) -> None:
    response = client.get(path)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_not_configured"


def test_health_does_not_need_the_database(client: TestClient) -> None:
    assert client.get("/health").status_code == 200


def test_the_workbench_origin_may_send_if_match_and_read_the_etag(client: TestClient) -> None:
    response = client.options(
        "/v1/documents/x/fields/total_price",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "if-match, content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "If-Match" in response.headers["access-control-allow-headers"]
