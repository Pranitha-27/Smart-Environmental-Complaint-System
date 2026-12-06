"""
Prioritisation module.

priority_score = 0.40*severity + 0.30*location_sensitivity
               + 0.20*report_count_factor + 0.10*text_urgency

Every component is normalised to 0-1. All weights/thresholds come from
config.Config. The pure functions below take explicit numbers so they can be
unit-tested without a database; compute_priority() ties everything together
for a real complaint.
"""
from config import Config


def clamp01(x):
    return max(0.0, min(1.0, float(x)))


# ---------------------------------------------------------------------------
# Pure scoring functions (unit-tested in tests/test_priority.py)
# ---------------------------------------------------------------------------

def severity_score(base_severity, model_confidence, time_boost=0.0):
    """
    Type danger level combined with how confident the AI is.
    time_boost optionally raises the severity for time-sensitive cases
    (e.g. noise reported during night quiet hours).
    """
    sev = (Config.SEVERITY_TYPE_WEIGHT * base_severity
           + Config.SEVERITY_CONF_WEIGHT * model_confidence + time_boost)
    return clamp01(sev)


def location_sensitivity_score(distance_to_nearest_m):
    """Closer to a school/hospital/water body = more sensitive."""
    if distance_to_nearest_m is None:
        return Config.SENSITIVE_SCORE_NONE
    if distance_to_nearest_m <= Config.SENSITIVE_NEAR_M:      # <= 200 m
        return Config.SENSITIVE_SCORE_NEAR
    if distance_to_nearest_m <= Config.SENSITIVE_RADIUS_M:    # <= 500 m
        return Config.SENSITIVE_SCORE_FAR
    return Config.SENSITIVE_SCORE_NONE


def report_count_factor_score(report_count, cap=None):
    """More nearby duplicate reports = bigger problem. Capped at 1.0."""
    cap = Config.REPORT_COUNT_CAP if cap is None else cap
    return clamp01(report_count / max(cap, 1))


def urgency_score(matched_keywords, cap=None):
    """Number of distinct urgency keywords, capped."""
    cap = Config.URGENCY_KEYWORD_CAP if cap is None else cap
    return clamp01(len(set(matched_keywords)) / max(cap, 1))


def total_priority(severity, location, reports, urgency):
    """Weighted sum using config.PRIORITY_WEIGHTS."""
    w = Config.PRIORITY_WEIGHTS
    return (w["severity"] * severity + w["location"] * location
            + w["reports"] * reports + w["urgency"] * urgency)


def priority_label(total):
    """Map the total score to High / Medium / Low using config thresholds."""
    if total >= Config.PRIORITY_THRESHOLDS["high"]:
        return "High"
    if total >= Config.PRIORITY_THRESHOLDS["medium"]:
        return "Medium"
    return "Low"


def apply_type_floor(complaint_type, total):
    """
    Policy floor: environmental-hazard types (Waste Dumping, Water/Air
    Pollution, Sewage Overflow) can never be classed below the band set in
    Config.PRIORITY_TYPE_FLOORS - the citizen requirement that these MUST be
    treated as at least High so authorities are forced to act on them.
    Returns (score, label, floor_applied).
    """
    floor = Config.PRIORITY_TYPE_FLOORS.get(complaint_type)
    label = priority_label(total)
    if not floor:
        return round(total, 4), label, False
    order = {"Low": 0, "Medium": 1, "High": 2}
    if order[label] < order[floor]:
        # raise the score into the floor band so dashboards sort it correctly
        min_score = (Config.PRIORITY_THRESHOLDS["high"] if floor == "High"
                     else Config.PRIORITY_THRESHOLDS["medium"])
        return round(max(total, min_score), 4), floor, True
    return round(total, 4), label, False


# ---------------------------------------------------------------------------
# DB-aware helpers
# ---------------------------------------------------------------------------

def nearest_sensitive_distance(lat, lng):
    """
    Distance (in metres) to the nearest school/hospital/water body.
    Returns (distance, location_or_None).
    """
    from app.models import SensitiveLocation
    from app.services.duplicates import haversine_m

    best_dist, best_loc = None, None
    for loc in SensitiveLocation.query.all():
        d = haversine_m(lat, lng, loc.latitude, loc.longitude)
        if best_dist is None or d < best_dist:
            best_dist, best_loc = d, loc
    return best_dist, best_loc


def compute_priority(complaint_type, model_confidence, lat, lng, matched_keywords,
                     nearby_reports, time_boost=0.0):
    """
    Full priority breakdown for a NEW complaint.

    Returns a dict with every component plus the total and the label, so the
    authority later sees exactly "why this priority".
    """
    sev = severity_score(Config.BASE_SEVERITY.get(complaint_type, 0.5),
                         model_confidence, time_boost)
    dist, sens_loc = nearest_sensitive_distance(lat, lng)
    loc = location_sensitivity_score(dist)
    rep = report_count_factor_score(nearby_reports)
    urg = urgency_score(matched_keywords)
    total = total_priority(sev, loc, rep, urg)
    score, label, floored = apply_type_floor(complaint_type, total)

    return {
        "severity": sev,
        "location_sensitivity": loc,
        "location_name": sens_loc.name if sens_loc else None,
        "location_distance_m": round(dist) if dist is not None else None,
        "report_count_factor": rep,
        "text_urgency": urg,
        "matched_keywords": matched_keywords,
        "priority_score": score,
        "priority_label": label,
        "policy_floor_applied": floored,
        "policy_floor_note": (
            f"Minimum priority policy: {complaint_type} is always at least "
            f"{Config.PRIORITY_TYPE_FLOORS[complaint_type]}" ) if floored else None,
    }


def recompute_priority_for(complaint):
    """
    After a duplicate is merged into *complaint*, refresh its score so the
    dashboard order reflects the growing report count. Severity / location /
    urgency stay the same; only the report factor changes.
    """
    rep = report_count_factor_score(complaint.report_count)
    complaint.report_count_factor = rep
    total = total_priority(complaint.severity_score, complaint.location_sensitivity,
                           rep, complaint.text_urgency)
    score, label, _f = apply_type_floor(complaint.final_type, total)
    complaint.priority_score = score
    complaint.priority_label = label
