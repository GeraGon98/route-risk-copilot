import json
from pathlib import Path

from app.ingestion.usgs import normalize_feature
from app.matching.config import DEFAULT_CONFIG, DEMO_CALCULATED_AT
from app.matching.rule import match_event
from app.synthetic.generate import generate_shipments, write_shipments_json

_ROOT = Path(__file__).resolve().parents[1]


def test_shipments_regenerate_is_stable() -> None:
    path = _ROOT / "data" / "synthetic" / "shipments.json"
    committed = path.read_text(encoding="utf-8")
    payload = json.loads(committed)
    total = int(payload.get("shipment_count", len(payload["shipments"])))
    regenerated = json.dumps(
        {
            "synthetic": True,
            "seed": 42,
            "shipment_count": total,
            "reference_observed_at": payload["reference_observed_at"],
            "shipments": generate_shipments(42, total=total),
        },
        indent=2,
        sort_keys=True,
    ) + "\n"
    assert regenerated == committed


def test_commercial_context_does_not_change_links(tmp_path: Path) -> None:
    fixture = json.loads(
        (_ROOT / "data" / "fixtures" / "usgs-ingest-fixture.geojson").read_text(encoding="utf-8")
    )
    event = normalize_feature(fixture)
    shipments = json.loads(
        (_ROOT / "data" / "synthetic" / "shipments.json").read_text(encoding="utf-8")
    )["shipments"]
    baseline = match_event(event, shipments, DEFAULT_CONFIG, DEMO_CALCULATED_AT)

    mutated = json.loads(json.dumps(shipments))
    for item in mutated:
        item["order"] = {"order_id": "ORD-OVERRIDE", "lines": []}
        item["customer_name"] = "Changed Demo Customer"
        item["delivery_address"] = {"label": "different"}

    after = match_event(event, mutated, DEFAULT_CONFIG, DEMO_CALCULATED_AT)
    assert [link.to_dict() for link in after] == [link.to_dict() for link in baseline]


def test_write_shipments_matches_seed_flag(tmp_path: Path) -> None:
    out = write_shipments_json(seed=42, path=tmp_path / "shipments.json")
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["seed"] == 42