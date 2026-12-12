"""Single-table DynamoDB access (§3.4)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import boto3
from botocore.exceptions import ClientError

from app.ingestion.usgs import NormalizedEvent
from app.matching.config import DEFAULT_CONFIG
from app.matching.rule import MatchLink, match_event
from app.storage.serialize import hydrate_item, prepare_value, to_decimal, to_dynamo_item

PK_SHIPMENT = "SHIPMENT"
PK_CONFIG = "CONFIG"
GSI1_NAME = "GSI1"
SK_META = "META"
MAX_TRANSACT_ITEMS = 100
DEFAULT_TTL_DAYS = 30
DEFAULT_BEDROCK_DAILY_LIMIT = 40
DEFAULT_RESERVATION_SECONDS = 90


class StorageError(Exception):
    """Unexpected DynamoDB failure."""


class EventNotFoundError(Exception):
    """No event META for this id."""


class QuotaExceededError(Exception):
    """Bedrock daily invocation cap reached."""


class SummaryInProgressError(Exception):
    """Another request holds the summary reservation."""


class SummaryRaceError(Exception):
    """Reservation lost while saving summary."""


class ResolutionInProgressError(Exception):
    """Another request holds the resolution reservation."""


class ResolutionRaceError(Exception):
    """Reservation lost while saving resolution."""


class TransactionTooLargeError(ValueError):
    """Event + links exceed TransactWrite limit."""


@dataclass(frozen=True, slots=True)
class SaveEventOutcome:
    status: Literal["ingested", "duplicate"]
    link_count: int


@dataclass(frozen=True, slots=True)
class EventListItem:
    event_id: str
    source: str
    source_url: str
    event_type: str
    severity: str
    latitude: float
    longitude: float
    observed_at: str
    review_status: str
    link_count: int
    ingested_at: str
    magnitude: float | None = None
    place: str | None = None


def _table_name() -> str:
    name = os.environ.get("TABLE_NAME", "").strip()
    if not name:
        raise StorageError("TABLE_NAME is not configured")
    return name


def _ttl_days() -> int:
    raw = os.environ.get("TTL_DAYS", str(DEFAULT_TTL_DAYS)).strip()
    try:
        days = int(raw)
    except ValueError as exc:
        raise StorageError("TTL_DAYS must be an integer") from exc
    if days < 1:
        raise StorageError("TTL_DAYS must be >= 1")
    return days


def event_pk(event_id: str) -> str:
    return f"EVENT#{event_id}"


def link_sk(shipment_id: str) -> str:
    return f"LINK#{shipment_id}"


def summary_sk(rule_version: str) -> str:
    return f"SUMMARY#{rule_version}"


def summary_reserve_sk(rule_version: str) -> str:
    return f"SUMMARY#{rule_version}#RESERVE"


def resolution_sk(rule_version: str) -> str:
    return f"RESOLUTION_SUGGEST#{rule_version}"


def resolution_reserve_sk(rule_version: str) -> str:
    return f"RESOLUTION_SUGGEST#{rule_version}#RESERVE"


def decision_sk(shipment_id: str) -> str:
    return f"DECISION#{shipment_id}"


def bedrock_quota_sk(day: datetime) -> str:
    return f"BEDROCK#{day.astimezone(UTC).date().isoformat()}"


def _ttl_epoch(anchor: datetime) -> int:
    expires = anchor + timedelta(days=_ttl_days())
    return int(expires.timestamp())


def _bedrock_daily_limit() -> int:
    raw = os.environ.get("BEDROCK_DAILY_INVOCATION_LIMIT", str(DEFAULT_BEDROCK_DAILY_LIMIT)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise StorageError("BEDROCK_DAILY_INVOCATION_LIMIT must be an integer") from exc
    if value < 1:
        raise StorageError("BEDROCK_DAILY_INVOCATION_LIMIT must be >= 1")
    return value


def _reservation_seconds() -> int:
    raw = os.environ.get("BEDROCK_RESERVATION_SECONDS", str(DEFAULT_RESERVATION_SECONDS)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise StorageError("BEDROCK_RESERVATION_SECONDS must be an integer") from exc
    if value < 10:
        raise StorageError("BEDROCK_RESERVATION_SECONDS must be >= 10")
    return value


def _is_expired(item: dict[str, Any], now: datetime) -> bool:
    ttl = item.get("ttl")
    if ttl is None:
        return False
    try:
        ttl_int = int(ttl)
    except (TypeError, ValueError):
        return False
    return ttl_int <= int(now.timestamp())


def _aws_region() -> str:
    return (
        os.environ.get("AWS_REGION", "").strip()
        or os.environ.get("AWS_DEFAULT_REGION", "").strip()
        or "us-east-2"
    )


def _client():
    return boto3.client("dynamodb", region_name=_aws_region())


def _dynamo_resource():
    return boto3.resource("dynamodb", region_name=_aws_region())


class RouteRiskStore:
    def __init__(self, table_name: str | None = None) -> None:
        self.table_name = table_name or _table_name()
        self._resource = _dynamo_resource()
        self._table = self._resource.Table(self.table_name)
        self._client = _client()

    @staticmethod
    def _shipment_item(shipment: dict[str, Any]) -> dict[str, Any]:
        shipment_id = shipment.get("shipment_id")
        if not isinstance(shipment_id, str):
            raise TypeError("shipment_id must be a string")
        item: dict[str, Any] = {
            "PK": PK_SHIPMENT,
            "SK": shipment_id,
            "shipment_id": shipment_id,
            "status": shipment["status"],
            "origin": shipment["origin"],
            "destination": shipment["destination"],
            "eta": shipment["eta"],
            "route_points": shipment.get("route_points", []),
            "order": shipment.get("order"),
            "customer_id": shipment.get("customer_id"),
            "customer_name": shipment.get("customer_name"),
            "delivery_address": shipment.get("delivery_address"),
        }
        if shipment.get("route_note"):
            item["route_note"] = shipment["route_note"]
        return prepare_value(item)

    def put_shipment(self, shipment: dict[str, Any]) -> None:
        try:
            self._table.put_item(Item=self._shipment_item(shipment))
        except ClientError as exc:
            raise StorageError(str(exc)) from exc

    def put_shipment_if_absent(self, shipment: dict[str, Any]) -> bool:
        item = self._shipment_item(shipment)
        try:
            self._table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(SK)",
            )
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise StorageError(str(exc)) from exc

    def update_shipment_display(self, shipment: dict[str, Any]) -> None:
        shipment_id = shipment.get("shipment_id")
        if not isinstance(shipment_id, str):
            raise TypeError("shipment_id must be a string")
        try:
            self._table.update_item(
                Key={"PK": PK_SHIPMENT, "SK": shipment_id},
                UpdateExpression=(
                    "SET #ord = :ord, customer_id = :cid, customer_name = :cname, "
                    "delivery_address = :addr"
                ),
                ConditionExpression="attribute_exists(SK)",
                ExpressionAttributeNames={"#ord": "order"},
                ExpressionAttributeValues=prepare_value(
                    {
                        ":ord": shipment.get("order"),
                        ":cid": shipment.get("customer_id"),
                        ":cname": shipment.get("customer_name"),
                        ":addr": shipment.get("delivery_address"),
                    }
                ),
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise StorageError(f"shipment not found: {shipment_id}") from exc
            raise StorageError(str(exc)) from exc

    def update_event_labels(
        self,
        event_id: str,
        *,
        magnitude: float | None,
        place: str | None,
    ) -> None:
        values: dict[str, Any] = {}
        parts: list[str] = []
        if magnitude is not None:
            parts.append("magnitude = :mag")
            values[":mag"] = to_decimal(magnitude)
        if place is not None:
            parts.append("place = :place")
            values[":place"] = place
        if not parts:
            return
        try:
            self._table.update_item(
                Key={"PK": event_pk(event_id), "SK": SK_META},
                UpdateExpression="SET " + ", ".join(parts),
                ConditionExpression="attribute_exists(PK)",
                ExpressionAttributeValues=prepare_value(values),
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise EventNotFoundError(event_id) from exc
            raise StorageError(str(exc)) from exc

    def has_event_meta(self, event_id: str) -> bool:
        now = datetime.now(UTC)
        response = self._table.get_item(
            Key={"PK": event_pk(event_id), "SK": SK_META},
            ConsistentRead=True,
        )
        item = response.get("Item")
        if not item:
            return False
        return not _is_expired(item, now)

    def list_active_shipments(self, active_statuses: frozenset[str]) -> list[dict[str, Any]]:
        now = datetime.now(UTC)
        response = self._table.query(
            KeyConditionExpression="PK = :pk",
            ExpressionAttributeValues={":pk": PK_SHIPMENT},
        )
        items: list[dict[str, Any]] = []
        for raw in response.get("Items", []):
            if _is_expired(raw, now):
                continue
            status = raw.get("status")
            if status not in active_statuses:
                continue
            items.append(hydrate_item(raw))
        items.sort(key=lambda row: row["shipment_id"])
        return items

    def list_all_shipments_for_seed(self) -> list[dict[str, Any]]:
        response = self._table.query(
            KeyConditionExpression="PK = :pk",
            ExpressionAttributeValues={":pk": PK_SHIPMENT},
        )
        rows = [hydrate_item(item) for item in response.get("Items", [])]
        rows.sort(key=lambda row: row["shipment_id"])
        return rows

    def save_event_with_links(
        self,
        event: NormalizedEvent,
        links: list[MatchLink],
        ingested_at: datetime,
    ) -> SaveEventOutcome:
        total_items = 1 + len(links)
        if total_items > MAX_TRANSACT_ITEMS:
            raise TransactionTooLargeError(
                f"event needs {total_items} transact items (max {MAX_TRANSACT_ITEMS})"
            )

        pk = event_pk(event.event_id)
        ttl = _ttl_epoch(ingested_at)
        observed_iso = event.observed_at.astimezone(UTC).isoformat()
        ingested_iso = ingested_at.astimezone(UTC).isoformat()

        meta_item: dict[str, Any] = {
            "PK": {"S": pk},
            "SK": {"S": SK_META},
            "event_id": {"S": event.event_id},
            "source": {"S": event.source},
            "source_url": {"S": event.source_url},
            "event_type": {"S": event.event_type},
            "severity": {"S": event.severity},
            "latitude": {"N": str(to_decimal(event.latitude))},
            "longitude": {"N": str(to_decimal(event.longitude))},
            "observed_at": {"S": observed_iso},
            "ingested_at": {"S": ingested_iso},
            "review_status": {"S": "pending"},
            "link_count": {"N": str(len(links))},
            "GSI1PK": {"S": "EVENTS"},
            "GSI1SK": {"S": observed_iso},
            "ttl": {"N": str(ttl)},
        }
        if event.magnitude is not None:
            meta_item["magnitude"] = {"N": str(to_decimal(event.magnitude))}
        if event.place is not None:
            meta_item["place"] = {"S": event.place}

        transact_items: list[dict[str, Any]] = [
            {
                "Put": {
                    "TableName": self.table_name,
                    "Item": meta_item,
                    "ConditionExpression": "attribute_not_exists(SK)",
                }
            }
        ]

        for link in links:
            transact_items.append(
                {
                    "Put": {
                        "TableName": self.table_name,
                        "Item": {
                            "PK": {"S": pk},
                            "SK": {"S": link_sk(link.shipment_id)},
                            "event_id": {"S": link.event_id},
                            "shipment_id": {"S": link.shipment_id},
                            "distance_km": {"N": str(to_decimal(link.distance_km))},
                            "match_reason": {"S": link.match_reason},
                            "rule_version": {"S": link.rule_version},
                            "created_at": {"S": link.created_at.astimezone(UTC).isoformat()},
                            "ttl": {"N": str(ttl)},
                        },
                    }
                }
            )

        try:
            self._client.transact_write_items(TransactItems=transact_items)
            return SaveEventOutcome(status="ingested", link_count=len(links))
        except ClientError as exc:
            code = exc.response["Error"]["Code"]
            if code == "TransactionCanceledException":
                reasons = exc.response.get("CancellationReasons") or []
                for reason in reasons:
                    if reason.get("Code") == "ConditionalCheckFailed":
                        return SaveEventOutcome(status="duplicate", link_count=0)
                raise StorageError(f"transaction canceled: {reasons}") from exc
            raise StorageError(str(exc)) from exc

    def list_events(self, limit: int = 200) -> list[EventListItem]:
        now = datetime.now(UTC)
        events: list[EventListItem] = []
        exclusive_start: dict[str, Any] | None = None
        page_size = min(100, limit)

        while len(events) < limit:
            kwargs: dict[str, Any] = {
                "IndexName": GSI1_NAME,
                "KeyConditionExpression": "GSI1PK = :pk",
                "ExpressionAttributeValues": {":pk": "EVENTS"},
                "ScanIndexForward": False,
                "Limit": page_size,
            }
            if exclusive_start is not None:
                kwargs["ExclusiveStartKey"] = exclusive_start
            response = self._table.query(**kwargs)
            for raw in response.get("Items", []):
                if len(events) >= limit:
                    break
                if _is_expired(raw, now):
                    continue
                if raw.get("SK") != SK_META:
                    continue
                item = hydrate_item(raw)
                mag_raw = item.get("magnitude")
                magnitude = float(mag_raw) if mag_raw is not None else None
                place_val = item.get("place")
                place = place_val if isinstance(place_val, str) else None
                events.append(
                    EventListItem(
                        event_id=item["event_id"],
                        source=item["source"],
                        source_url=item["source_url"],
                        event_type=item["event_type"],
                        severity=item["severity"],
                        latitude=float(item["latitude"]),
                        longitude=float(item["longitude"]),
                        observed_at=item["observed_at"],
                        review_status=item.get("review_status", "pending"),
                        link_count=int(item.get("link_count", 0)),
                        ingested_at=item.get("ingested_at", item["observed_at"]),
                        magnitude=magnitude,
                        place=place,
                    )
                )
            exclusive_start = response.get("LastEvaluatedKey")
            if not exclusive_start:
                break
        return events

    def get_event_detail(self, event_id: str) -> dict[str, Any]:
        now = datetime.now(UTC)
        pk = event_pk(event_id)
        response = self._table.query(
            KeyConditionExpression="PK = :pk",
            ExpressionAttributeValues={":pk": pk},
            ConsistentRead=True,
        )
        meta: dict[str, Any] | None = None
        links: list[dict[str, Any]] = []
        summaries_by_sk: dict[str, dict[str, Any]] = {}
        resolutions_by_sk: dict[str, dict[str, Any]] = {}
        decisions: list[dict[str, Any]] = []

        for raw in response.get("Items", []):
            if _is_expired(raw, now):
                continue
            sk = raw.get("SK", "")
            if sk == SK_META:
                meta = hydrate_item(raw)
            elif isinstance(sk, str) and sk.startswith("LINK#"):
                links.append(hydrate_item(raw))
            elif isinstance(sk, str) and sk.startswith("SUMMARY#") and "#RESERVE" not in sk:
                summaries_by_sk[sk] = hydrate_item(raw)
            elif isinstance(sk, str) and sk.startswith("RESOLUTION_SUGGEST#") and "#RESERVE" not in sk:
                resolutions_by_sk[sk] = hydrate_item(raw)
            elif isinstance(sk, str) and sk.startswith("DECISION#"):
                decisions.append(hydrate_item(raw))

        if meta is None:
            raise EventNotFoundError(event_id)

        links.sort(key=lambda row: row["shipment_id"])
        decisions.sort(key=lambda row: str(row.get("shipment_id", "")))
        payload: dict[str, Any] = {"event": meta, "links": links, "decisions": decisions}
        rule_versions = {str(row.get("rule_version", "")) for row in links}
        rule_versions.discard("")
        if len(rule_versions) == 1:
            rule_version = next(iter(rule_versions))
            sk = summary_sk(rule_version)
            candidate = summaries_by_sk.get(sk)
            if candidate and candidate.get("status") == "complete":
                from app.summarization.stale import summary_record_is_stale

                stale = summary_record_is_stale(
                    candidate,
                    rule_version=rule_version,
                    severity=str(meta["severity"]),
                    links=links,
                )
                payload["summary"] = {**candidate, "stale": stale}
            from app.resolution.batch import select_links_for_resolution
            from app.resolution.fingerprint import compute_resolution_fingerprint

            res_sk = resolution_sk(rule_version)
            res_candidate = resolutions_by_sk.get(res_sk)
            if res_candidate and res_candidate.get("status") == "complete":
                batch_links, truncated = select_links_for_resolution(links)
                current_fp = compute_resolution_fingerprint(
                    rule_version=rule_version,
                    severity=str(meta["severity"]),
                    links=batch_links,
                )
                stored_fp = res_candidate.get("fingerprint")
                stale = stored_fp != current_fp
                payload["resolutions"] = {
                    **res_candidate,
                    "stale": stale,
                    "truncated": truncated,
                }
            else:
                payload["resolutions"] = None
        else:
            payload["resolutions"] = None
        return payload

    def delete_event(self, event_id: str) -> int:
        pk = event_pk(event_id)
        deleted = 0
        exclusive_start: dict[str, Any] | None = None
        while True:
            kwargs: dict[str, Any] = {
                "KeyConditionExpression": "PK = :pk",
                "ExpressionAttributeValues": {":pk": pk},
            }
            if exclusive_start is not None:
                kwargs["ExclusiveStartKey"] = exclusive_start
            response = self._table.query(**kwargs)
            for raw in response.get("Items", []):
                sk = raw.get("SK")
                if not sk:
                    continue
                self._table.delete_item(Key={"PK": pk, "SK": sk})
                deleted += 1
            exclusive_start = response.get("LastEvaluatedKey")
            if exclusive_start is None:
                break
        return deleted

    def reset_event_resolution_state(
        self,
        event_id: str,
        *,
        include_summary: bool = False,
        reset_review_status: bool = True,
    ) -> dict[str, int]:
        """Remove DECISION#, RESOLUTION_SUGGEST#, optional SUMMARY#, and reopen review."""
        pk = event_pk(event_id)
        try:
            self.get_event_detail(event_id)
        except EventNotFoundError as exc:
            raise StorageError(f"event not found: {event_id}") from exc

        counts = {
            "decisions_deleted": 0,
            "resolution_rows_deleted": 0,
            "summaries_deleted": 0,
            "review_reset": 0,
        }
        exclusive_start: dict[str, Any] | None = None
        while True:
            kwargs: dict[str, Any] = {
                "KeyConditionExpression": "PK = :pk",
                "ExpressionAttributeValues": {":pk": pk},
            }
            if exclusive_start is not None:
                kwargs["ExclusiveStartKey"] = exclusive_start
            response = self._table.query(**kwargs)
            for raw in response.get("Items", []):
                sk = raw.get("SK")
                if not isinstance(sk, str):
                    continue
                if sk.startswith("DECISION#"):
                    self._table.delete_item(Key={"PK": pk, "SK": sk})
                    counts["decisions_deleted"] += 1
                elif sk.startswith("RESOLUTION_SUGGEST#"):
                    self._table.delete_item(Key={"PK": pk, "SK": sk})
                    counts["resolution_rows_deleted"] += 1
                elif include_summary and sk.startswith("SUMMARY#"):
                    self._table.delete_item(Key={"PK": pk, "SK": sk})
                    counts["summaries_deleted"] += 1
            exclusive_start = response.get("LastEvaluatedKey")
            if exclusive_start is None:
                break

        if reset_review_status:
            try:
                self._table.update_item(
                    Key={"PK": pk, "SK": SK_META},
                    UpdateExpression="SET review_status = :status",
                    ConditionExpression="attribute_exists(PK)",
                    ExpressionAttributeValues={":status": "pending"},
                )
                counts["review_reset"] = 1
            except ClientError as exc:
                raise StorageError(str(exc)) from exc

        return counts

    @staticmethod
    def _normalized_from_meta(meta: dict[str, Any]) -> NormalizedEvent:
        observed_raw = meta.get("observed_at")
        if not isinstance(observed_raw, str):
            raise StorageError("event meta missing observed_at")
        observed_at = datetime.fromisoformat(observed_raw)
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=UTC)
        mag_raw = meta.get("magnitude")
        magnitude = float(mag_raw) if mag_raw is not None else None
        place_val = meta.get("place")
        place = place_val if isinstance(place_val, str) else None
        severity = meta.get("severity")
        if severity not in ("low", "medium", "high", "critical"):
            raise StorageError(f"invalid severity on event meta: {severity!r}")
        return NormalizedEvent(
            event_id=str(meta["event_id"]),
            source="usgs",
            source_url=str(meta["source_url"]),
            event_type="earthquake",
            latitude=float(meta["latitude"]),
            longitude=float(meta["longitude"]),
            observed_at=observed_at,
            severity=severity,  # type: ignore[arg-type]
            magnitude=magnitude,
            place=place,
        )

    def reconcile_event_links(self, event_id: str, *, calculated_at: datetime | None = None) -> int:
        """Replace LINK items for one event from current active shipments (demo backfill)."""
        detail = self.get_event_detail(event_id)
        meta = detail["event"]
        event = self._normalized_from_meta(meta)
        at = calculated_at or datetime.now(UTC)
        ingested_raw = meta.get("ingested_at") or meta["observed_at"]
        if not isinstance(ingested_raw, str):
            raise StorageError("event meta missing ingested_at")
        ingested_at = datetime.fromisoformat(ingested_raw)
        if ingested_at.tzinfo is None:
            ingested_at = ingested_at.replace(tzinfo=UTC)

        shipments = self.list_active_shipments(DEFAULT_CONFIG.active_statuses)
        links = match_event(event, shipments, DEFAULT_CONFIG, at)
        ttl = _ttl_epoch(ingested_at)
        pk = event_pk(event_id)
        created_iso = at.astimezone(UTC).isoformat()
        new_ids = {link.shipment_id for link in links}

        for old in detail["links"]:
            shipment_id = old.get("shipment_id")
            if not isinstance(shipment_id, str) or shipment_id in new_ids:
                continue
            try:
                self._table.delete_item(Key={"PK": pk, "SK": link_sk(shipment_id)})
                self._table.delete_item(Key={"PK": pk, "SK": decision_sk(shipment_id)})
            except ClientError as exc:
                raise StorageError(str(exc)) from exc

        for link in links:
            item: dict[str, Any] = {
                "PK": pk,
                "SK": link_sk(link.shipment_id),
                "event_id": link.event_id,
                "shipment_id": link.shipment_id,
                "distance_km": link.distance_km,
                "match_reason": link.match_reason,
                "rule_version": link.rule_version,
                "created_at": created_iso,
                "ttl": ttl,
            }
            self._table.put_item(Item=prepare_value(item))

        try:
            self._table.update_item(
                Key={"PK": pk, "SK": SK_META},
                UpdateExpression="SET link_count = :c",
                ExpressionAttributeValues={":c": len(links)},
                ConditionExpression="attribute_exists(PK)",
            )
        except ClientError as exc:
            raise StorageError(str(exc)) from exc
        return len(links)

    def mark_reviewed(self, event_id: str) -> dict[str, Any]:
        pk = event_pk(event_id)
        now = datetime.now(UTC)
        try:
            response = self._table.update_item(
                Key={"PK": pk, "SK": SK_META},
                UpdateExpression="SET review_status = :status",
                ConditionExpression="attribute_exists(PK)",
                ExpressionAttributeValues={":status": "reviewed"},
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise EventNotFoundError(event_id) from exc
            raise StorageError(str(exc)) from exc

        item = response.get("Attributes") or {}
        if _is_expired(item, now):
            raise EventNotFoundError(event_id)
        return hydrate_item(item)

    def get_completed_summary(self, event_id: str, rule_version: str) -> dict[str, Any] | None:
        response = self._table.get_item(
            Key={"PK": event_pk(event_id), "SK": summary_sk(rule_version)},
            ConsistentRead=True,
        )
        item = response.get("Item")
        if not item:
            return None
        hydrated = hydrate_item(item)
        if hydrated.get("status") != "complete":
            return None
        if _is_expired(item, datetime.now(UTC)):
            return None
        return hydrated

    def delete_completed_summary(self, event_id: str, rule_version: str) -> None:
        try:
            self._table.delete_item(
                Key={"PK": event_pk(event_id), "SK": summary_sk(rule_version)},
            )
        except ClientError as exc:
            raise StorageError(str(exc)) from exc

    def try_acquire_summary_reservation(
        self,
        event_id: str,
        rule_version: str,
        holder_id: str,
    ) -> bool:
        now = datetime.now(UTC)
        expires = now + timedelta(seconds=_reservation_seconds())
        pk = event_pk(event_id)
        reserve_sk = summary_reserve_sk(rule_version)

        existing = self.get_completed_summary(event_id, rule_version)
        if existing is not None:
            return False

        reserve_item: dict[str, Any] = prepare_value(
            {
                "PK": pk,
                "SK": reserve_sk,
                "holder_id": holder_id,
                "expires_at": expires.isoformat(),
                "ttl": int(expires.timestamp()) + 60,
            }
        )
        try:
            self._table.put_item(
                Item=reserve_item,
                ConditionExpression="attribute_not_exists(SK)",
            )
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise StorageError(str(exc)) from exc

        response = self._table.get_item(Key={"PK": pk, "SK": reserve_sk}, ConsistentRead=True)
        current = response.get("Item")
        if not current:
            return False
        hydrated = hydrate_item(current)
        exp_raw = hydrated.get("expires_at")
        if isinstance(exp_raw, str):
            try:
                exp_dt = datetime.fromisoformat(exp_raw)
            except ValueError:
                exp_dt = now - timedelta(seconds=1)
        else:
            exp_dt = now - timedelta(seconds=1)
        if exp_dt > now:
            return hydrated.get("holder_id") == holder_id

        try:
            self._table.delete_item(
                Key={"PK": pk, "SK": reserve_sk},
                ConditionExpression="expires_at < :now",
                ExpressionAttributeValues={":now": now.isoformat()},
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise StorageError(str(exc)) from exc
            return False

        try:
            self._table.put_item(
                Item=reserve_item,
                ConditionExpression="attribute_not_exists(SK)",
            )
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise StorageError(str(exc)) from exc

    def release_summary_reservation(
        self,
        event_id: str,
        rule_version: str,
        holder_id: str,
    ) -> None:
        try:
            self._table.delete_item(
                Key={"PK": event_pk(event_id), "SK": summary_reserve_sk(rule_version)},
                ConditionExpression="holder_id = :holder",
                ExpressionAttributeValues={":holder": holder_id},
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return
            raise StorageError(str(exc)) from exc

    def reserve_bedrock_quota(self) -> int:
        now = datetime.now(UTC)
        limit = _bedrock_daily_limit()
        key = {"PK": PK_CONFIG, "SK": bedrock_quota_sk(now)}
        try:
            response = self._table.update_item(
                Key=key,
                UpdateExpression="SET #c = if_not_exists(#c, :zero) + :one",
                ConditionExpression="attribute_not_exists(#c) OR #c < :limit",
                ExpressionAttributeNames={"#c": "count"},
                ExpressionAttributeValues={":zero": 0, ":one": 1, ":limit": limit},
                ReturnValues="UPDATED_NEW",
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise QuotaExceededError() from exc
            raise StorageError(str(exc)) from exc
        attrs = response.get("Attributes") or {}
        return int(attrs.get("count", 0))

    def save_completed_summary(
        self,
        event_id: str,
        rule_version: str,
        *,
        summary_fields: dict[str, Any],
        model_id: str,
        prompt_version: str,
        fingerprint: str,
        latency_ms: int,
        input_tokens: int,
        output_tokens: int,
        created_at: datetime,
        holder_id: str,
    ) -> dict[str, Any]:
        pk = event_pk(event_id)
        now_iso = created_at.astimezone(UTC).isoformat()
        ttl_anchor = created_at
        item: dict[str, Any] = {
            "PK": pk,
            "SK": summary_sk(rule_version),
            "status": "complete",
            "rule_version": rule_version,
            "model_id": model_id,
            "prompt_version": prompt_version,
            "fingerprint": fingerprint,
            "latency_ms": latency_ms,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "created_at": now_iso,
            "ttl": _ttl_epoch(ttl_anchor),
            **summary_fields,
        }
        transact = [
            {
                "Put": {
                    "TableName": self.table_name,
                    "Item": to_dynamo_item(item),
                    "ConditionExpression": "attribute_not_exists(SK)",
                }
            },
            {
                "Delete": {
                    "TableName": self.table_name,
                    "Key": {
                        "PK": {"S": pk},
                        "SK": {"S": summary_reserve_sk(rule_version)},
                    },
                    "ConditionExpression": "holder_id = :holder",
                    "ExpressionAttributeValues": {":holder": {"S": holder_id}},
                },
            },
        ]

        try:
            self._client.transact_write_items(TransactItems=transact)
        except ClientError as exc:
            code = exc.response["Error"]["Code"]
            if code == "TransactionCanceledException":
                existing = self.get_completed_summary(event_id, rule_version)
                if existing is not None:
                    return existing
                raise SummaryRaceError(event_id) from exc
            raise StorageError(str(exc)) from exc
        return hydrate_item(item)

    def get_completed_resolution(self, event_id: str, rule_version: str) -> dict[str, Any] | None:
        response = self._table.get_item(
            Key={"PK": event_pk(event_id), "SK": resolution_sk(rule_version)},
            ConsistentRead=True,
        )
        item = response.get("Item")
        if not item:
            return None
        hydrated = hydrate_item(item)
        if hydrated.get("status") != "complete":
            return None
        if _is_expired(item, datetime.now(UTC)):
            return None
        return hydrated

    def try_acquire_resolution_reservation(
        self,
        event_id: str,
        rule_version: str,
        holder_id: str,
    ) -> bool:
        now = datetime.now(UTC)
        expires = now + timedelta(seconds=_reservation_seconds())
        pk = event_pk(event_id)
        reserve_sk = resolution_reserve_sk(rule_version)

        reserve_item: dict[str, Any] = prepare_value(
            {
                "PK": pk,
                "SK": reserve_sk,
                "holder_id": holder_id,
                "expires_at": expires.isoformat(),
                "ttl": int(expires.timestamp()) + 60,
            }
        )
        try:
            self._table.put_item(
                Item=reserve_item,
                ConditionExpression="attribute_not_exists(SK)",
            )
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise StorageError(str(exc)) from exc

        response = self._table.get_item(Key={"PK": pk, "SK": reserve_sk}, ConsistentRead=True)
        current = response.get("Item")
        if not current:
            return False
        hydrated = hydrate_item(current)
        exp_raw = hydrated.get("expires_at")
        if isinstance(exp_raw, str):
            try:
                exp_dt = datetime.fromisoformat(exp_raw)
            except ValueError:
                exp_dt = now - timedelta(seconds=1)
        else:
            exp_dt = now - timedelta(seconds=1)
        if exp_dt > now:
            return hydrated.get("holder_id") == holder_id

        try:
            self._table.delete_item(
                Key={"PK": pk, "SK": reserve_sk},
                ConditionExpression="expires_at < :now",
                ExpressionAttributeValues={":now": now.isoformat()},
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise StorageError(str(exc)) from exc
            return False

        try:
            self._table.put_item(
                Item=reserve_item,
                ConditionExpression="attribute_not_exists(SK)",
            )
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise StorageError(str(exc)) from exc

    def release_resolution_reservation(
        self,
        event_id: str,
        rule_version: str,
        holder_id: str,
    ) -> None:
        try:
            self._table.delete_item(
                Key={"PK": event_pk(event_id), "SK": resolution_reserve_sk(rule_version)},
                ConditionExpression="holder_id = :holder",
                ExpressionAttributeValues={":holder": holder_id},
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return
            raise StorageError(str(exc)) from exc

    def save_completed_resolution(
        self,
        event_id: str,
        rule_version: str,
        *,
        resolution_fields: dict[str, Any],
        fingerprint: str,
        model_id: str,
        prompt_version: str,
        latency_ms: int,
        input_tokens: int,
        output_tokens: int,
        created_at: datetime,
        holder_id: str,
    ) -> dict[str, Any]:
        pk = event_pk(event_id)
        now_iso = created_at.astimezone(UTC).isoformat()
        item: dict[str, Any] = {
            "PK": pk,
            "SK": resolution_sk(rule_version),
            "status": "complete",
            "rule_version": rule_version,
            "fingerprint": fingerprint,
            "model_id": model_id,
            "prompt_version": prompt_version,
            "latency_ms": latency_ms,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "created_at": now_iso,
            "ttl": _ttl_epoch(created_at),
            **resolution_fields,
        }
        transact = [
            {
                "Put": {
                    "TableName": self.table_name,
                    "Item": to_dynamo_item(item),
                }
            },
            {
                "Delete": {
                    "TableName": self.table_name,
                    "Key": {
                        "PK": {"S": pk},
                        "SK": {"S": resolution_reserve_sk(rule_version)},
                    },
                    "ConditionExpression": "holder_id = :holder",
                    "ExpressionAttributeValues": {":holder": {"S": holder_id}},
                },
            },
        ]
        try:
            self._client.transact_write_items(TransactItems=transact)
        except ClientError as exc:
            code = exc.response["Error"]["Code"]
            if code == "TransactionCanceledException":
                existing = self.get_completed_resolution(event_id, rule_version)
                if existing is not None:
                    return existing
                raise ResolutionRaceError(event_id) from exc
            raise StorageError(str(exc)) from exc
        return hydrate_item(item)

    def save_decision(
        self,
        event_id: str,
        *,
        shipment_id: str,
        chosen_action: str,
        suggested_action: str | None,
        operator_note: str | None,
        status: Literal["decided", "auto_no_action"] = "decided",
        decided_at: datetime | None = None,
    ) -> dict[str, Any]:
        at = decided_at or datetime.now(UTC)
        pk = event_pk(event_id)
        item: dict[str, Any] = {
            "PK": pk,
            "SK": decision_sk(shipment_id),
            "event_id": event_id,
            "shipment_id": shipment_id,
            "chosen_action": chosen_action,
            "suggested_action": suggested_action,
            "status": status,
            "operator_note": operator_note,
            "decided_at": at.astimezone(UTC).isoformat(),
            "ttl": _ttl_epoch(at),
        }
        self._table.put_item(Item=prepare_value(item))
        return hydrate_item(item)

    def pending_decision_shipment_ids(
        self,
        event_id: str,
        links: list[dict[str, Any]],
    ) -> list[str]:
        detail = self.get_event_detail(event_id)
        decided = {
            str(row["shipment_id"])
            for row in (detail.get("decisions") or [])
            if row.get("shipment_id")
        }
        pending: list[str] = []
        for link in links:
            sid = str(link.get("shipment_id", ""))
            if sid and sid not in decided:
                pending.append(sid)
        pending.sort()
        return pending

    def auto_no_action_for_pending(
        self,
        event_id: str,
        shipment_ids: list[str],
        *,
        suggested_by_id: dict[str, str | None] | None = None,
    ) -> int:
        suggested_by_id = suggested_by_id or {}
        written = 0
        for shipment_id in shipment_ids:
            self.save_decision(
                event_id,
                shipment_id=shipment_id,
                chosen_action="no_action",
                suggested_action=suggested_by_id.get(shipment_id),
                operator_note=None,
                status="auto_no_action",
            )
            written += 1
        return written