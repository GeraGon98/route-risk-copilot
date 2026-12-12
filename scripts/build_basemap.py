"""Generate web/js/basemap-data.js from Natural Earth (public domain).

Run: uv run --no-project --with shapely python scripts/build_basemap.py
Source: https://www.naturalearthdata.com/ (via github.com/nvkelso/natural-earth-vector).
"""

from __future__ import annotations

import json
import tempfile
import urllib.request
from pathlib import Path

from shapely.geometry import box, shape
from shapely.ops import unary_union

_ROOT = Path(__file__).resolve().parents[1]
_OUT = _ROOT / "web" / "js" / "basemap-data.js"
_CACHE = Path(tempfile.gettempdir()) / "ne-cache"
_BASE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"

REGION_BOUNDS = {"minLat": 48, "maxLat": 74, "west": 165, "east": -122}
REGION = unary_union(
    [
        box(REGION_BOUNDS["west"], REGION_BOUNDS["minLat"], 180, REGION_BOUNDS["maxLat"]),
        box(-180, REGION_BOUNDS["minLat"], REGION_BOUNDS["east"], REGION_BOUNDS["maxLat"]),
    ]
)

EXTRA_PLACES = [
    ("Minto", 64.884, -149.187),
    ("Nenana", 64.564, -149.093),
    ("Healy", 63.857, -148.966),
    ("Delta Junction", 64.038, -145.732),
    ("Tok", 63.336, -142.986),
    ("North Pole", 64.751, -147.349),
    ("Livengood", 65.524, -148.545),
    ("Adak", 51.880, -176.658),
]


def _load(name: str) -> dict:
    _CACHE.mkdir(exist_ok=True)
    path = _CACHE / name
    if not path.exists():
        print(f"downloading {name}")
        urllib.request.urlretrieve(_BASE + name, path)
    return json.loads(path.read_text(encoding="utf-8"))


def _flat(coords, digits: int) -> list[float]:
    out: list[float] = []
    for x, y, *_ in coords:
        out.extend((round(x, digits), round(y, digits)))
    return out


def _rings(geom, digits: int, min_area: float) -> list[list[float]]:
    if geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        if geom.area < min_area:
            return []
        rings = [geom.exterior, *geom.interiors]
        return [_flat(r.coords, digits) for r in rings if len(r.coords) >= 4]
    if hasattr(geom, "geoms"):
        return [r for g in geom.geoms for r in _rings(g, digits, min_area)]
    return []


def _lines(geom, digits: int) -> list[list[float]]:
    if geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [_flat(geom.coords, digits)] if len(geom.coords) >= 2 else []
    if hasattr(geom, "geoms"):
        return [r for g in geom.geoms for r in _lines(g, digits)]
    return []


def polygons(name: str, clip, tolerance: float, digits: int, min_area: float) -> list:
    rings: list[list[float]] = []
    for feat in _load(name)["features"]:
        geom = shape(feat["geometry"])
        if clip is not None:
            geom = geom.intersection(clip)
        geom = geom.simplify(tolerance, preserve_topology=True)
        rings.extend(_rings(geom, digits, min_area))
    return rings


def lines(name: str, clip, tolerance: float, digits: int, keep=None) -> list:
    out: list[list[float]] = []
    for feat in _load(name)["features"]:
        if keep and not keep(feat["properties"]):
            continue
        geom = shape(feat["geometry"]).intersection(clip)
        out.extend(_lines(geom.simplify(tolerance), digits))
    return out


def places() -> list:
    rows = []
    names = set()
    for feat in _load("ne_10m_populated_places_simple.geojson")["features"]:
        p = feat["properties"]
        lat, lng = float(p["latitude"]), float(p["longitude"])
        pt = shape(feat["geometry"])
        if REGION.contains(pt):
            rank = int(p.get("scalerank", 10))
            rows.append([p["name"], round(lat, 3), round(lng, 3), rank])
            names.add(p["name"])
    for name, lat, lng in EXTRA_PLACES:
        if name not in names:
            rows.append([name, lat, lng, 9])
    rows.sort(key=lambda r: r[3])
    return rows


def world_land() -> list:
    return [
        r
        for r in polygons("ne_110m_land.geojson", None, 0.05, 2, 0.5)
        if max(r[1::2]) > -60
    ]


def main() -> None:
    data = {
        "REGION_LAND": polygons("ne_50m_land.geojson", REGION, 0.01, 3, 0.002),
        "REGION_LAKES": polygons("ne_50m_lakes.geojson", REGION, 0.01, 3, 0.01),
        "REGION_BORDERS": lines("ne_50m_admin_0_boundary_lines_land.geojson", REGION, 0.01, 3),
        "REGION_STATES": lines(
            "ne_50m_admin_1_states_provinces_lines.geojson", REGION, 0.01, 3
        ),
        "REGION_RIVERS": lines("ne_50m_rivers_lake_centerlines.geojson", REGION, 0.01, 3),
        "REGION_ROADS": lines(
            "ne_10m_roads.geojson",
            REGION,
            0.01,
            3,
            keep=lambda p: p.get("type") in {"Major Highway", "Secondary Highway"},
        ),
        "WORLD_LAND": world_land(),
        "PLACES": places(),
    }
    header = (
        "/* Generado por scripts/build_basemap.py — Natural Earth (dominio público), "
        "naturalearthdata.com. No editar a mano. */\n"
        f"export const REGION_BOUNDS = {json.dumps(REGION_BOUNDS)};\n"
    )
    body = "".join(
        f"export const {key} = {json.dumps(value, separators=(',', ':'))};\n"
        for key, value in data.items()
    )
    _OUT.write_text(header + body, encoding="utf-8")
    sizes = {k: len(v) for k, v in data.items()}
    print(f"wrote {_OUT} ({_OUT.stat().st_size // 1024} KB) {sizes}")


if __name__ == "__main__":
    main()
