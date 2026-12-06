"""Unit tests for duplicate detection (Haversine + grouping rules)."""
from datetime import datetime, timedelta
from types import SimpleNamespace

from app.services.duplicates import haversine_m, select_duplicate_parent

NOW = datetime(2026, 10, 10, 12, 0, 0)


def existing(cid, ctype, lat, lng, days_ago, status="Submitted", is_dup=False):
    return SimpleNamespace(
        id=cid, final_type=ctype, latitude=lat, longitude=lng,
        created_at=NOW - timedelta(days=days_ago),
        status=status, is_duplicate=is_dup, report_count=1,
    )


# ---------------------------------------------------------------------------
# Haversine distance
# ---------------------------------------------------------------------------

def test_haversine_zero_distance():
    assert haversine_m(12.9716, 77.5946, 12.9716, 77.5946) < 0.01


def test_haversine_short_distance_bengaluru_streets():
    # MG Road -> Brigade Road area, roughly 300-400 m apart.
    d = haversine_m(12.9752, 77.6068, 12.9727, 77.6078)
    assert 150 < d < 700


def test_haversine_city_distance():
    # Bengaluru -> Chennai is about 290 km.
    d = haversine_m(12.9716, 77.5946, 13.0827, 80.2707)
    assert 270_000 < d < 310_000


# ---------------------------------------------------------------------------
# Duplicate grouping rules
# ---------------------------------------------------------------------------

def test_duplicate_same_type_nearby_recent():
    """Same type, 80 m away, 3 days old -> duplicate of that complaint."""
    parent = existing(1, "Waste Dumping", 12.9784, 77.6405, 3)
    best = select_duplicate_parent(
        "Waste Dumping", 12.9789, 77.6408, NOW, [parent])  # ~60-70 m
    assert best is not None and best.id == 1


def test_not_duplicate_if_different_type():
    parent = existing(1, "Waste Dumping", 12.9784, 77.6405, 1)
    best = select_duplicate_parent("Noise Pollution", 12.9784, 77.6405, NOW, [parent])
    assert best is None


def test_not_duplicate_if_too_far():
    parent = existing(1, "Waste Dumping", 12.9784, 77.6405, 1)
    best = select_duplicate_parent(
        "Waste Dumping", 12.9834, 77.6455, NOW, [parent])   # ~700 m away
    assert best is None


def test_not_duplicate_if_outside_7_day_window():
    parent = existing(1, "Waste Dumping", 12.9784, 77.6405, 9)   # 9 days old
    best = select_duplicate_parent("Waste Dumping", 12.9784, 77.6405, NOW, [parent])
    assert best is None


def test_not_duplicate_if_already_resolved():
    parent = existing(1, "Waste Dumping", 12.9784, 77.6405, 2, status="Resolved")
    best = select_duplicate_parent("Waste Dumping", 12.9784, 77.6405, NOW, [parent])
    assert best is None


def test_duplicates_are_never_chosen_as_parent():
    """A complaint already grouped under a parent cannot become a parent."""
    dup = existing(2, "Waste Dumping", 12.9784, 77.6405, 1, is_dup=True)
    best = select_duplicate_parent("Waste Dumping", 12.9784, 77.6405, NOW, [dup])
    assert best is None


def test_oldest_matching_complaint_becomes_parent():
    a = existing(1, "Water Pollution", 12.9257, 77.6662, 5)
    b = existing(2, "Water Pollution", 12.9257, 77.6662, 2)
    best = select_duplicate_parent("Water Pollution", 12.9258, 77.6663, NOW, [a, b])
    assert best is not None and best.id == 1
