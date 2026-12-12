"""Phase 6 — SQS ingest producer and match consumer."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import boto3
import pytest
from app.api import router
from app.api.ingest import run_ingest
from app.ingestion.usgs import normalize_feature
from app.storage.dynamodb import RouteRiskStore, StorageError
from app.workers import ingest as ingest_worker
from app.workers import match as match_worker
from app.workers.messages import message_body
from moto import mock_aws
from scripts.seed_shipments import seed
from tests.demo_data import minto_fixture_link_count, shipment_file_rows
from tests.conftest import TABLE_NAME

_ROOT = Path(__file__).resolve().parents[1]
_FIXTURE = _ROOT / "data" / "fixtures" / "usgs-ingest-fixture.geojson"
_SHIPMENTS = _ROOT / "data" / "synthetic" / "shipments.json"
EVENT_ID = "usgs#aka2026yltogv"


def _http_event(method: str, path: str, body: dict | None = None) -> dict:
    return {
        "requestContext": {"http": {"method": method, "path": path}},
        "rawPath": path,
        "body": json.dumps(body) if body is not None else None,
        "isBase64Encoded": False,
    }


def _seed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TABLE_NAME", TABLE_NAME)
    monkeypatch.setenv("TTL_DAYS", "30")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-2")
    inserted, skipped = seed(_SHIPMENTS, table_name=TABLE_NAME)
    assert inserted == shipment_file_rows() and skipped == 0


def _sqs_queue(monkeypatch: pytest.MonkeyPatch) -> str:
    client = boto3.client("sqs", region_name="us-east-2")
    url = client.create_queue(QueueName="match-test")["QueueUrl"]
    monkeypatch.setenv("INGEST_QUEUE_URL", url)
    return url


@pytest.fixture
def phase6_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TABLE_NAME", TABLE_NAME)
    monkeypatch.setenv("TTL_DAYS", "30")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-2")
    monkeypatch.setenv("MAX_SCHEDULED_EVENTS", "10")
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-2")
        client.create_table(
            TableName=TABLE_NAME,
            BillingMode="PAY_PER_REQUEST",
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
                {"AttributeName": "GSI1PK", "AttributeType": "S"},
                {"AttributeName": "GSI1SK", "AttributeType": "S"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "GSI1",
                    "KeySchema": [
                        {"AttributeName": "GSI1PK", "KeyType": "HASH"},
                        {"AttributeName": "GSI1SK", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        )
        yield


def test_producer_publishes_new_and_skips_existing_meta(
    monkeypatch: pytest.MonkeyPatch, phase6_env: None
) -> None:
    _seed(monkeypatch)
    queue_url = _sqs_queue(monkeypatch)
    sqs = boto3.client("sqs", region_name="us-east-2")

    feature = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    feed = {"type": "FeatureCollection", "features": [feature]}

    with patch(
        "app.workers.ingest.fetch_scheduled_feed_geojson", return_value=feed
    ) as fetch_mock:
        first = ingest_worker.run_scheduled_ingest()
        fetch_mock.assert_called_once()
    assert first["published"] == 1
    assert first["skipped_existing_meta"] == 0

    msgs = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=10)
    assert len(msgs.get("Messages", [])) == 1
    assert EVENT_ID in msgs["Messages"][0]["Body"]

    run_ingest("fixture")

    with patch("app.workers.ingest.fetch_scheduled_feed_geojson", return_value=feed):
        second = ingest_worker.run_scheduled_ingest()
    assert second["published"] == 0
    assert second["skipped_existing_meta"] == 1


def test_send_failure_does_not_mark_processed(
    monkeypatch: pytest.MonkeyPatch, phase6_env: None
) -> None:
    _seed(monkeypatch)
    _sqs_queue(monkeypatch)
    feature = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    feed = {"type": "FeatureCollection", "features": [feature]}

    from botocore.exceptions import ClientError

    class _FakeSqs:
        def send_message(self, **kwargs):
            raise ClientError({"Error": {"Code": "ServiceUnavailable"}}, "SendMessage")

    with patch("app.workers.ingest.fetch_scheduled_feed_geojson", return_value=feed):
        stats = ingest_worker.run_scheduled_ingest(sqs_client=_FakeSqs())  # type: ignore[arg-type]

    assert stats["published"] == 0
    assert stats["send_failures"] == 1
    assert RouteRiskStore().has_event_meta(EVENT_ID) is False


def test_match_batch_valid_invalid_and_transient(
    monkeypatch: pytest.MonkeyPatch, phase6_env: None
) -> None:
    _seed(monkeypatch)
    feature = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    normalized = normalize_feature(feature)
    valid_body = message_body(normalized)

    transient_called = {"ok": False}

    def _flaky_process(body: str, store: RouteRiskStore) -> str:
        if body != valid_body:
            return match_worker._process_record(body, store)
        if not transient_called["ok"]:
            transient_called["ok"] = True
            raise StorageError("throttled")
        return match_worker._process_record(body, store)

    sqs_event = {
        "Records": [
            {"messageId": "good-1", "body": valid_body},
            {"messageId": "bad-1", "body": "{}"},
        ]
    }

    with patch.object(match_worker, "_process_record", side_effect=_flaky_process):
        out = match_worker.handler(sqs_event, None)

    assert out["batchItemFailures"] == [{"itemIdentifier": "good-1"}, {"itemIdentifier": "bad-1"}]

    out2 = match_worker.handler(
        {"Records": [{"messageId": "good-1", "body": valid_body}]},
        None,
    )
    assert out2["batchItemFailures"] == []
    store = RouteRiskStore()
    assert store.has_event_meta(EVENT_ID)
    assert len(store.get_event_detail(EVENT_ID)["links"]) == minto_fixture_link_count()


def test_duplicate_delivery_is_success(monkeypatch: pytest.MonkeyPatch, phase6_env: None) -> None:
    _seed(monkeypatch)
    run_ingest("fixture")

    body = message_body(normalize_feature(json.loads(_FIXTURE.read_text(encoding="utf-8"))))
    out = match_worker.handler({"Records": [{"messageId": "dup", "body": body}]}, None)
    assert out["batchItemFailures"] == []
    assert len(RouteRiskStore().get_event_detail(EVENT_ID)["links"]) == minto_fixture_link_count()


def test_concurrent_match_only_one_write(monkeypatch: pytest.MonkeyPatch, phase6_env: None) -> None:
    _seed(monkeypatch)
    body = message_body(normalize_feature(json.loads(_FIXTURE.read_text(encoding="utf-8"))))
    first = match_worker.handler({"Records": [{"messageId": "m-first", "body": body}]}, None)
    assert first["batchItemFailures"] == []

    def _once(_: int) -> list[dict[str, str]]:
        return match_worker.handler(
            {"Records": [{"messageId": f"m-{_}", "body": body}]},
            None,
        )["batchItemFailures"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        failures = list(pool.map(_once, range(4)))

    assert sum(len(f) for f in failures) == 0
    assert len(RouteRiskStore().get_event_detail(EVENT_ID)["links"]) == minto_fixture_link_count()


def test_p0_p1_ingest_and_summary_unchanged(monkeypatch: pytest.MonkeyPatch, phase6_env: None) -> None:
    _seed(monkeypatch)
    ingest_resp = router.handler(
        _http_event("POST", "/demo/ingest", body={"mode": "fixture"}),
        None,
    )
    assert ingest_resp["statusCode"] == 200
    payload = json.loads(ingest_resp["body"])
    assert payload["events_ingested"] == 1
    assert payload["links_created"] == minto_fixture_link_count()

    dup_resp = router.handler(
        _http_event("POST", "/demo/ingest", body={"mode": "fixture"}),
        None,
    )
    dup = json.loads(dup_resp["body"])
    assert dup["events_duplicate"] == 1