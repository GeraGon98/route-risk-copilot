import json
from pathlib import Path

import pytest
from app.ingestion.usgs import UsgsParseError, normalize_feature, normalize_geojson

_FIXTURES = Path(__file__).resolve().parents[1] / "data" / "fixtures"


def test_normalize_minto_fixture() -> None:
    raw = json.loads((_FIXTURES / "usgs-ingest-fixture.geojson").read_text(encoding="utf-8"))
    event = normalize_feature(raw)
    assert event.event_id == "usgs#aka2026yltogv"
    assert event.severity == "medium"
    assert event.latitude == pytest.approx(65.228)
    assert event.longitude == pytest.approx(-149.4)
    assert event.observed_at.year == 2026
    assert event.magnitude == pytest.approx(5.2)
    assert "Minto" in (event.place or "")


def test_normalize_query_sample_collection() -> None:
    raw = json.loads((_FIXTURES / "usgs-query-sample.geojson").read_text(encoding="utf-8"))
    events = normalize_geojson(raw)
    assert len(events) == 5
    assert events[-1].event_id == "usgs#aka2026yltogv"


def test_missing_magnitude_raises() -> None:
    raw = json.loads((_FIXTURES / "usgs-ingest-fixture.geojson").read_text(encoding="utf-8"))
    del raw["properties"]["mag"]
    with pytest.raises(UsgsParseError, match="mag"):
        normalize_feature(raw)


def test_invalid_geometry_type_raises() -> None:
    with pytest.raises(UsgsParseError, match="Point"):
        normalize_feature(
            {
                "type": "Feature",
                "id": "x",
                "geometry": {"type": "Polygon", "coordinates": []},
                "properties": {"url": "https://example.com", "time": 0, "mag": 5.0},
            }
        )


def test_unexpected_root_type_raises() -> None:
    with pytest.raises(UsgsParseError, match="Feature"):
        normalize_geojson({"type": "GeometryCollection", "geometries": []})