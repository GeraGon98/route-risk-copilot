"""HTTP fetch for live USGS GeoJSON (Lambda / local)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from app.ingestion.usgs import UsgsParseError, normalize_geojson

DEFAULT_USGS_QUERY_URL = (
    "https://earthquake.usgs.gov/fdsnws/event/1/query"
    "?format=geojson&minmagnitude=4.5&limit=10&orderby=time"
)
DEFAULT_USGS_FEED_URL = (
    "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson"
)
DEFAULT_TIMEOUT_SEC = 8
DEFAULT_MAX_BYTES = 512_000


class UsgsFetchError(RuntimeError):
    """USGS request failed or payload invalid."""


def _query_url() -> str:
    return os.environ.get("USGS_QUERY_URL", DEFAULT_USGS_QUERY_URL).strip()


def _feed_url() -> str:
    return os.environ.get("USGS_FEED_URL", DEFAULT_USGS_FEED_URL).strip()


def _timeout_sec() -> float:
    raw = os.environ.get("USGS_TIMEOUT_SEC", str(DEFAULT_TIMEOUT_SEC)).strip()
    return float(raw)


def _max_bytes() -> int:
    raw = os.environ.get("USGS_MAX_BYTES", str(DEFAULT_MAX_BYTES)).strip()
    return int(raw)


def fetch_geojson_from_url(url: str) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "route-risk-copilot/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=_timeout_sec()) as response:
            body = response.read(_max_bytes() + 1)
    except urllib.error.HTTPError as exc:
        raise UsgsFetchError(f"USGS HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise UsgsFetchError(f"USGS unreachable: {exc.reason}") from exc
    except TimeoutError as exc:
        raise UsgsFetchError("USGS request timed out") from exc

    if len(body) > _max_bytes():
        raise UsgsFetchError("USGS response too large")

    try:
        payload = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise UsgsFetchError("USGS response is not JSON") from exc
    if not isinstance(payload, dict):
        raise UsgsFetchError("USGS response must be an object")
    return payload


def fetch_geojson() -> dict[str, Any]:
    return fetch_geojson_from_url(_query_url())


def fetch_scheduled_feed_geojson() -> dict[str, Any]:
    return fetch_geojson_from_url(_feed_url())


def fetch_normalized_live(max_events: int):
    try:
        payload = fetch_geojson()
        events = normalize_geojson(payload)
    except UsgsParseError as exc:
        raise UsgsFetchError(str(exc)) from exc
    if max_events < 1:
        return []
    return events[:max_events]