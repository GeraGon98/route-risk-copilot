"""Deterministic synthetic shipments for demo (seeded)."""

from __future__ import annotations

import json
import math
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

# USGS Minto fixture observed_at (fixed; not machine clock).
MINTO_OBSERVED_AT = datetime.fromisoformat("2026-12-11T05:00:44.616000+00:00")

DEFAULT_DEMO_SHIPMENT_COUNT = 150

_DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "synthetic"
_EVENT_ANCHORS_PATH = _DATA_DIR / "demo_event_anchors.json"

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


def _parse_dt(iso: str) -> datetime:
    return datetime.fromisoformat(iso).astimezone(UTC)


def _load_event_anchors() -> list[dict[str, Any]]:
    payload = json.loads(_EVENT_ANCHORS_PATH.read_text(encoding="utf-8"))
    events = payload.get("events")
    if not isinstance(events, list) or not events:
        raise ValueError(f"{_EVENT_ANCHORS_PATH.name} must contain a non-empty events array")
    return events


def _point_near(lat: float, lon: float, rng: random.Random, *, max_km: float = 32.0) -> dict[str, float]:
    """Deterministic jitter within ~max_km of a demo event epicenter."""
    km_per_deg_lat = 111.0
    dlat = max_km / km_per_deg_lat
    cos_lat = max(0.15, abs(math.cos(math.radians(lat))))
    dlon = max_km / (km_per_deg_lat * cos_lat)
    return _point(
        lat + rng.uniform(-dlat, dlat),
        lon + rng.uniform(-dlon, dlon),
    )


_ROUTE_NOTE_MARITIME = "maritime_demo"


def _maritime_waypoint(lat: float, lon: float, rng: random.Random, *, max_km: float = 14.0) -> dict[str, float]:
    """Waypoint on the alert geometry (often offshore) for rule matching."""
    return _point_near(lat, lon, rng, max_km=max_km)


def _route_for_event_anchor(
    anchor: dict[str, Any],
    rng: random.Random,
) -> tuple[dict[str, float], dict[str, float], list[dict[str, float]], str | None]:
    """Land origin/destination with optional offshore waypoints (demo maritime lanes)."""
    lat = float(anchor["latitude"])
    lon = float(anchor["longitude"])
    place = str(anchor.get("place") or "")
    event_id = str(anchor.get("event_id") or "")
    wp = [_maritime_waypoint(lat, lon, rng)]

    def corridor(
        o_lat: float,
        o_lon: float,
        d_lat: float,
        d_lon: float,
        *,
        extra: list[dict[str, float]] | None = None,
        note: str | None = _ROUTE_NOTE_MARITIME,
    ) -> tuple[dict[str, float], dict[str, float], list[dict[str, float]], str | None]:
        mid = list(extra or []) + wp
        return _point(o_lat, o_lon), _point(d_lat, d_lon), mid, note

    if event_id == "usgs#aka2026yltogv" or "Minto" in place:
        return corridor(
            64.564,
            -149.094,
            64.838,
            -147.716,
            extra=[_point(65.0, -148.5)],
            note=None,
        )
    if "Suchiate" in place or "Barra de Suchiate" in place:
        return corridor(14.9, -92.35, 15.8, -92.1)
    if "Mexico" in place or "Luque" in place:
        return corridor(16.853, -99.909, 17.073, -96.726)
    if "Reykjanes" in place or ("Ridge" in place and 55 < lat < 62):
        return corridor(64.146, -21.943, 63.985, -22.606)
    if "Japan" in place or "Tomioka" in place:
        return corridor(38.268, 141.022, 37.494, 141.007)
    if "Bukid" in place:
        return corridor(7.073, 125.612, 8.482, 124.647)
    if "Azerbaijan" in place or "Bank" in place:
        return corridor(40.366, 49.835, 39.761, 48.851)
    if "Shikotan" in place or ("Russia" in place and lat > 40):
        return corridor(43.116, 131.886, 46.349, 142.781)
    if "Mozambique" in place:
        return corridor(-11.667, 43.243, -12.974, 40.517)
    if "Timor" in place or "Lospalos" in place:
        return corridor(-8.556, 125.579, -8.521, 126.976)
    if "Macquarie" in place:
        return corridor(-42.882, 147.328, -43.605, 146.861)
    if "Vanuatu" in place:
        return corridor(-17.741, 168.315, -18.141, 168.422)
    if "Tonga" in place or "Houma" in place:
        return corridor(-18.012, -173.785, -21.134, -175.202)
    if "Adak" in place:
        return corridor(57.79, -152.407, 61.218, -149.9)
    if "Indonesia" in place or "Tobelo" in place or "Cilacap" in place:
        return corridor(-0.793, 127.385, 1.133, 127.823)
    if "Philippines" in place or "Sarangani" in place:
        return corridor(7.073, 125.612, 6.503, 124.844)
    if "Alaska" in place:
        return corridor(61.218, -149.9, 64.837, -147.711)
    if "India" in place:
        return corridor(26.144, 91.736, 27.084, 93.605)
    if "Chile" in place or "Ovalle" in place:
        return corridor(-30.6, -71.2, -30.1, -70.6)
    if "Italy" in place or "Malfa" in place:
        return corridor(38.58, 14.85, 38.75, 15.1)
    if "Alaska" in place and "Nikolski" in place:
        return corridor(52.94, -168.87, 53.0, -168.2)

    hub_a = rng.choice(_LAND_HUBS)
    hub_b = rng.choice(_LAND_HUBS)
    return _point(hub_a[1], hub_a[2]), _point(hub_b[1], hub_b[2]), wp, _ROUTE_NOTE_MARITIME


_LAND_HUBS: tuple[tuple[str, float, float], ...] = (
    ("Seattle", 47.606, -122.332),
    ("Chicago", 41.878, -87.63),
    ("Houston", 29.76, -95.37),
    ("São Paulo", -23.55, -46.633),
    ("Mumbai", 19.076, 72.877),
    ("Sydney", -33.868, 151.21),
    ("Johannesburg", -26.204, 28.047),
    ("Frankfurt", 50.11, 8.682),
    ("Fairbanks", 64.837, -147.711),
    ("Reykjavik", 64.146, -21.943),
)


def _city_region_from_place(place: str | None) -> tuple[str, str]:
    if not place:
        return "Demoville", "XX"
    if "Alaska" in place:
        return "Fairbanks", "AK"
    if "Japan" in place:
        return "Sendai", "JP"
    if "Philippines" in place:
        return "Davao", "PH"
    if "Indonesia" in place:
        return "Makassar", "ID"
    if "Suchiate" in place or "Barra de Suchiate" in place:
        return "Tapachula", "MX"
    if "Mexico" in place:
        return "Oaxaca", "MX"
    if "Otsuchi" in place or "Ōtsuchi" in place:
        return "Ōtsuchi", "JP"
    if "Ovalle" in place and "Chile" in place:
        return "Ovalle", "CL"
    if "Malfa" in place and "Italy" in place:
        return "Milazzo", "IT"
    if "Nikolski" in place:
        return "Unalaska", "AK"
    if "Mozambique" in place:
        return "Pemba", "MZ"
    if "Tonga" in place or "Vanuatu" in place:
        return "Demo Bay", "PF"
    if "Russia" in place:
        return "Yuzhno", "RU"
    if "Iceland" in place or "Reykjanes" in place:
        return "Reykjavik", "IS"
    if "Azerbaijan" in place:
        return "Baku", "AZ"
    if "India" in place:
        return "Itanagar", "IN"
    if "Timor" in place:
        return "Dili", "TL"
    if "Macquarie" in place:
        return "Hobart", "AU"
    return "Demoville", "XX"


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


def count_active_shipments(shipments: list[dict[str, Any]]) -> int:
    return sum(1 for row in shipments if row.get("status") in ("in_transit", "scheduled"))


def generate_shipments(seed: int = 42, *, total: int = DEFAULT_DEMO_SHIPMENT_COUNT) -> list[dict[str, Any]]:
    if total < 25:
        raise ValueError("total must be at least 25 (fixed demo rows)")
    rng = random.Random(seed)
    base = MINTO_OBSERVED_AT
    remote = list(_LAND_HUBS)
    event_anchors = _load_event_anchors()
    anchor_assign_start = 26
    anchor_assign_end = anchor_assign_start + len(event_anchors) - 1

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
        city, lat, lon = rng.choice(remote)
        jitter_lat = lat + rng.uniform(-0.4, 0.4)
        jitter_lon = lon + rng.uniform(-0.6, 0.6)
        _dest_city, dest_lat, dest_lon = rng.choice(remote)
        specs.append(
            {
                "shipment_id": f"SHP-{1000 + idx}",
                "status": rng.choice(["in_transit", "scheduled", "in_transit", "delivered"]),
                "eta_hours": rng.choice([8, 18, 24, 36, 40, 20, 15]),
                "origin": _point(jitter_lat, jitter_lon),
                "destination": _point(dest_lat + rng.uniform(-0.2, 0.2), dest_lon + rng.uniform(-0.2, 0.2)),
                "route_points": [],
                "corridor": False,
            }
        )

    for anchor_idx, anchor in enumerate(event_anchors, start=anchor_assign_start):
        if anchor_idx > total:
            break
        origin, destination, route_points, route_note = _route_for_event_anchor(anchor, rng)
        specs.append(
            {
                "shipment_id": f"SHP-{1000 + anchor_idx}",
                "status": rng.choice(["in_transit", "scheduled", "in_transit"]),
                "eta_hours": rng.randint(6, 36),
                "event_anchor": anchor,
                "origin": origin,
                "destination": destination,
                "route_points": route_points,
                "route_note": route_note,
                "corridor": False,
            }
        )

    filler_start = anchor_assign_end + 1
    for idx in range(filler_start, total + 1):
        city, lat, lon = rng.choice(remote)
        jitter_lat = lat + rng.uniform(-0.5, 0.5)
        jitter_lon = lon + rng.uniform(-0.8, 0.8)
        _dest_city, dest_lat, dest_lon = rng.choice(remote)
        specs.append(
            {
                "shipment_id": f"SHP-{1000 + idx}",
                "status": rng.choice(
                    ["in_transit", "scheduled", "in_transit", "in_transit", "delivered"]
                ),
                "eta_hours": rng.choice([8, 18, 24, 36, 48, 72, 20, 15, 96]),
                "origin": _point(jitter_lat, jitter_lon),
                "destination": _point(
                    dest_lat + rng.uniform(-0.3, 0.3),
                    dest_lon + rng.uniform(-0.3, 0.3),
                ),
                "route_points": [],
                "corridor": False,
            }
        )

    shipments: list[dict[str, Any]] = []
    for order_idx, spec in enumerate(specs, start=1):
        eta_base = (
            _parse_dt(spec["event_anchor"]["observed_at"])
            if spec.get("event_anchor")
            else base
        )
        eta = eta_base + timedelta(hours=spec["eta_hours"])
        if spec.get("corridor"):
            city, region = "Fairbanks", "AK"
        elif spec.get("event_anchor"):
            city, region = _city_region_from_place(spec["event_anchor"].get("place"))
        else:
            city, region = "Demoville", "XX"
        delivery = _delivery(rng, city, region)
        row: dict[str, Any] = {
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
        if spec.get("route_note"):
            row["route_note"] = spec["route_note"]
        shipments.append(row)

    shipments.sort(key=lambda item: item["shipment_id"])
    return shipments


def write_shipments_json(
    seed: int = 42,
    path: Path | None = None,
    *,
    total: int = DEFAULT_DEMO_SHIPMENT_COUNT,
) -> Path:
    target = path or (_DATA_DIR / "shipments.json")
    payload = {
        "synthetic": True,
        "seed": seed,
        "shipment_count": total,
        "reference_observed_at": _iso(MINTO_OBSERVED_AT),
        "shipments": generate_shipments(seed, total=total),
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target