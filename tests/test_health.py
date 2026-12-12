import json

from app.api import router


def test_health_returns_200_json() -> None:
    event = {
        "requestContext": {"http": {"method": "GET"}, "requestId": "h1"},
        "rawPath": "/health",
    }
    result = router.handler(event, None)

    assert result["statusCode"] == 200
    assert result["headers"]["content-type"] == "application/json"

    body = json.loads(result["body"])
    assert body["status"] == "ok"
    assert body["rule_version"] == "v1.0"
    assert body["service"] == "route-risk-copilot"
    assert "time" in body


def test_unknown_route_returns_404() -> None:
    event = {
        "requestContext": {"http": {"method": "GET"}, "requestId": "h2"},
        "rawPath": "/nope",
    }
    result = router.handler(event, None)

    assert result["statusCode"] == 404
    assert json.loads(result["body"]) == {"error": "not_found"}