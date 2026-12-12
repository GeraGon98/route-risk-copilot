import json

import health


def test_health_returns_200_json() -> None:
    event = {
        "requestContext": {"http": {"method": "GET"}},
        "rawPath": "/health",
    }
    result = health.handler(event, None)

    assert result["statusCode"] == 200
    assert result["headers"]["content-type"] == "application/json"

    body = json.loads(result["body"])
    assert body["status"] == "ok"
    assert body["rule_version"] is None
    assert body["service"] == "route-risk-copilot"
    assert "time" in body


def test_unknown_route_returns_404() -> None:
    event = {
        "requestContext": {"http": {"method": "GET"}},
        "rawPath": "/nope",
    }
    result = health.handler(event, None)

    assert result["statusCode"] == 404
    assert json.loads(result["body"]) == {"error": "not_found"}