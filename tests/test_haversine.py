import pytest
from app.matching.geo import haversine_km

# NYC to London (reference ~5570 km)
_NYC = (40.7128, -74.0060)
_LONDON = (51.5074, -0.1278)


def test_haversine_known_cities() -> None:
    distance = haversine_km(*_NYC, *_LONDON)
    assert distance == pytest.approx(5570, rel=0.02)


def test_haversine_zero_distance() -> None:
    assert haversine_km(0.0, 0.0, 0.0, 0.0) == 0.0


def test_haversine_antipodal_half_earth() -> None:
    distance = haversine_km(0.0, 0.0, 0.0, 180.0)
    assert distance == pytest.approx(20015.1, rel=0.01)