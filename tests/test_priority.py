"""Unit tests for the priority scoring module."""
from app.services import priority as prio


def test_severity_combines_type_and_confidence():
    # 0.6 * 0.9 (sewage base) + 0.4 * 1.0 (full confidence) = 0.94
    assert abs(prio.severity_score(0.9, 1.0) - 0.94) < 1e-6


def test_severity_is_higher_for_sewage_than_noise():
    """Sewage Overflow must outrank Noise Pollution at equal confidence."""
    sewage = prio.severity_score(0.90, 0.8)
    noise = prio.severity_score(0.50, 0.8)
    assert sewage > noise


def test_severity_stays_in_0_1_range():
    assert prio.severity_score(1.0, 1.0) <= 1.0
    assert prio.severity_score(0.0, 0.0) >= 0.0


def test_location_sensitivity_distance_steps():
    assert prio.location_sensitivity_score(150) == 1.0   # <= 200 m: near
    assert prio.location_sensitivity_score(350) == 0.6   # <= 500 m: far
    assert prio.location_sensitivity_score(2000) == 0.1  # nothing nearby
    assert prio.location_sensitivity_score(None) == 0.1


def test_report_count_factor_is_capped():
    assert prio.report_count_factor_score(0) == 0.0
    assert abs(prio.report_count_factor_score(2, cap=5) - 0.4) < 1e-6
    assert prio.report_count_factor_score(10, cap=5) == 1.0   # capped


def test_urgency_counts_distinct_keywords():
    assert prio.urgency_score([]) == 0.0
    assert prio.urgency_score(["overflow"]) == 1.0 / 3.0
    assert prio.urgency_score(["overflow", "overflow", "smoke", "children"]) == 1.0


def test_total_priority_uses_config_weights():
    # 0.40*sev + 0.30*loc + 0.20*rep + 0.10*urg
    total = prio.total_priority(1.0, 1.0, 1.0, 1.0)
    assert abs(total - 1.0) < 1e-6
    assert abs(prio.total_priority(0.5, 0.5, 0.5, 0.5) - 0.5) < 1e-6


def test_priority_labels_thresholds():
    assert prio.priority_label(0.75) == "High"
    assert prio.priority_label(0.70) == "High"     # boundary inclusive
    assert prio.priority_label(0.55) == "Medium"
    assert prio.priority_label(0.39) == "Low"
    assert prio.priority_label(0.10) == "Low"


def test_full_breakpoint_example():
    """A realistic example: confident sewage report next to a school."""
    sev = prio.severity_score(0.90, 0.9)             # 0.9
    loc = prio.location_sensitivity_score(120)       # 1.0 (very close to school)
    rep = prio.report_count_factor_score(3, cap=5)   # 0.6
    urg = prio.urgency_score(["overflow", "children"])  # 2/3
    total = prio.total_priority(sev, loc, rep, urg)
    assert total > 0.70 and prio.priority_label(total) == "High"
