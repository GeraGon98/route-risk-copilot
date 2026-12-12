"""SQS consumer: match normalized events and persist to DynamoDB."""

from __future__ import annotations

import json
import logging
from typing import Any

from app.ingestion.process import process_normalized_event
from app.storage.dynamodb import RouteRiskStore, StorageError, TransactionTooLargeError
from app.workers.messages import parse_match_message

logger = logging.getLogger(__name__)
if not logger.handlers:
    logging.basicConfig(level=logging.INFO)


def _process_record(body: str, store: RouteRiskStore) -> str:
    event = parse_match_message(body)
    outcome = process_normalized_event(event, store)
    return outcome.status


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    del context
    store = RouteRiskStore()
    failures: list[dict[str, str]] = []

    for record in event.get("Records", []):
        message_id = record.get("messageId", "")
        body = record.get("body", "")
        try:
            status = _process_record(body, store)
            logger.info(
                json.dumps(
                    {
                        "event": "match_record",
                        "message_id": message_id,
                        "status": status,
                    }
                )
            )
        except (ValueError, TypeError, TransactionTooLargeError) as exc:
            logger.warning(
                json.dumps(
                    {
                        "event": "match_record_failed",
                        "message_id": message_id,
                        "error": str(exc),
                        "retryable": False,
                    }
                )
            )
            if message_id:
                failures.append({"itemIdentifier": message_id})
        except StorageError as exc:
            logger.error(
                json.dumps(
                    {
                        "event": "match_record_failed",
                        "message_id": message_id,
                        "error": str(exc),
                        "retryable": True,
                    }
                )
            )
            if message_id:
                failures.append({"itemIdentifier": message_id})
        except Exception:
            logger.exception("match_record_failed message_id=%s", message_id)
            if message_id:
                failures.append({"itemIdentifier": message_id})

    return {"batchItemFailures": failures}