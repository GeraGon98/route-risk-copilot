"""Deterministic synthetic shipments for demo (seeded)."""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

# USGS Minto fixture observed_at (fixed; not machine clock).
MINTO_OBSERVED_AT = datetime.fromisoformat("2026-12-11T05:00:44.616000+00:00")

_DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "synthetic"

_PRODUCTS = [
    ("SKU-410", "Arctic field rations", 12),
    ("SKU-220", "Insulated cargo blankets", 6),
    ("SKU-118", "Hydraulic hose kit", 3),
    ("SKU-905", "LED beacon lights", 24),
    ("SKU-331", "Cold-chain temp logger", 8),
]

_CUSTOMERS = [
    ("CUS-701", "Northline Demo Supply"),
    ("CUS-702", "Aurora Test Logistics"),
    ("CUS-703", "Frontier Sample Co-op"),
    ("CUS-704", "Polar Ridge Trading (demo)"),
    ("CUS-705", "Tanana Valley Wholesale Demo"),
]

_STREETS = [
    "100 Demo Industrial Rd",
    "250 Sample Logistics Way",
    "88 Fictional Freight Ave",
    "401 Synthetic Harbor Ln",
    "12 Mock Carrier Blvd",
]


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _point(lat: float, lon: float) -> dict[str, float]:
    return {"latitude": lat, "longitude": lon}


def _order(rng: random.Random, order_idx: int) -> dict[str, Any]:
    sku, name, max_qty = rng.choice(_PRODUCTS)
    lines = [
        {
            "sku": sku,
            "product_name": name,
            "quantity": rng.randint(1, max_qty),
        }
    ]
    if rng.random() < 0.35:
        sku2, name2, max2 = rng.choice(_PRODUCTS)
        lines.append(
            {
                "sku": sku2,
                "product_name": name2,
                "quantity": rng.randint(1, max2),
            }
        )
    return {"order_id": f"ORD-{order_idx:04d}", "lines": lines}


def _delivery(rng: random.Random, city: str, region: str) -> dict[str, Any]:
    customer_id, customer_name = rng.choice(_CUSTOMERS)
    return {
        "customer_id": customer_id,
        "customer_name": customer_name,
        "delivery_address": {
            "label": f"{rng.choice(_STREETS)}, {city}, {region} (demo)",
            "city": city,
            "region": region,
        },
    }


def generate_shipments(seed: int = 42) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    base = MINTO_OBSERVED_AT
    corridor = [
        ("Minto", 65.15, -149.35),
        ("Fairbanks", 64.838, -147.716),
        ("Nenana", 64.564, -149.094),
        ("Healy", 63.867, -148.982),
        ("Tok", 63.337, -142.987),
    ]
    remote = [
        ("Adak", 51.634, 179.936),
        ("Mutsu", 41.664, 141.998),
        ("Seattle", 47.606, -122.332),
        ("Anchorage", 61.218, -149.9),
    ]

    specs: list[dict[str, Any]] = []
    specs.append(
        {
            "shipment_id": "SHP-1001",
            "status": "in_transit",
            "eta_hours": 12,
            "origin": _point(65.15, -149.35),
            "destination": _point(64.838, -147.716),
            "route_points": [_point(65.0, -148.5), _point(64.95, -148.0)],
            "corridor": True,
        }
    )
    specs.append(
        {
            "shipment_id": "SHP-1002",
            "status": "scheduled",
            "eta_hours": 30,
            "origin": _point(64.564, -149.094),
            "destination": _point(65.15, -149.35),
            "route_points": [_point(65.228, -149.4)],
            "corridor": True,
        }
    )
    specs.append(
        {
            "shipment_id": "SHP-1003",
            "status": "delivered",
            "eta_hours": 6,
            "origin": _point(65.2, -149.38),
            "destination": _point(64.838, -147.716),
            "route_points": [],
            "corridor": True,
        }
    )
    specs.append(
        {
            "shipment_id": "SHP-1004",
            "status": "in_transit",
            "eta_hours": -2,
            "origin": _point(65.18, -149.32),
            "destination": _point(64.838, -147.716),
            "route_points": [],
            "corridor": True,
        }
    )
    specs.append(
        {
            "shipment_id": "SHP-1005",
            "status": "in_transit",
            "eta_hours": 49,
            "origin": _point(65.18, -149.32),
            "destination": _point(64.838, -147.716),
            "route_points": [],
            "corridor": True,
        }
    )

    for idx in range(6, 26):
        city, lat, lon = rng.choice(corridor if rng.random() < 0.55 else remote)
        jitter_lat = lat + rng.uniform(-0.4, 0.4)
        jitter_lon = lon + rng.uniform(-0.6, 0.6)
        _dest_city, dest_lat, dest_lon = rng.choice(corridor)
        specs.append(
            {
                "shipment_id": f"SHP-{1000 + idx}",
                "status": rng.choice(["in_transit", "scheduled", "in_transit", "delivered"]),
                "eta_hours": rng.choice([8, 18, 24, 36, 40, 20, 15]),
                "origin": _point(jitter_lat, jitter_lon),
                "destination": _point(dest_lat + rng.uniform(-0.2, 0.2), dest_lon + rng.uniform(-0.2, 0.2)),
                "route_points": [
                    _point(jitter_lat + rng.uniform(-0.1, 0.1), jitter_lon + rng.uniform(-0.1, 0.1))
                    for _ in range(rng.randint(0, 2))
                ],
                "corridor": city in {c[0] for c in corridor},
            }
        )

    shipments: list[dict[str, Any]] = []
    for order_idx, spec in enumerate(specs, start=1):
        eta = base + timedelta(hours=spec["eta_hours"])
        if spec.get("corridor"):
            city, region = "Fairbanks", "AK"
        else:
            city, region = "Demoville", "XX"
        delivery = _delivery(rng, city, region)
        shipments.append(
            {
                "shipment_id": spec["shipment_id"],
                "status": spec["status"],
                "eta": _iso(eta),
                "origin": spec["origin"],
                "destination": spec["destination"],
                "route_points": spec["route_points"],
                "order": _order(rng, order_idx),
                "customer_id": delivery["customer_id"],
                "customer_name": delivery["customer_name"],
                "delivery_address": delivery["delivery_address"],
            }
        )

    shipments.sort(key=lambda item: item["shipment_id"])
    return shipments


def write_shipments_json(seed: int = 42, path: Path | None = None) -> Path:
    target = path or (_DATA_DIR / "shipments.json")
    payload = {
        "synthetic": True,
        "seed": seed,
        "reference_observed_at": _iso(MINTO_OBSERVED_AT),
        "shipments": generate_shipments(seed),
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target