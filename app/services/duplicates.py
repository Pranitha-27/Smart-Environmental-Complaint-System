"""
Duplicate detection.

A new complaint is a DUPLICATE of an existing open complaint when:
  * same complaint type, AND
  * within DUPLICATE_RADIUS_M (100 m, Haversine distance), AND
  * the existing complaint was created within DUPLICATE_WINDOW_DAYS (7 days).

Duplicates are grouped under the PARENT (the oldest such complaint) and the
parent's report_count is increased instead of opening a new case.
"""
from datetime import timedelta, timezone

from config import Config


def haversine_m(lat1, lng1, lat2, lng2):
    """Great-circle distance between two GPS points, in metres."""
    from math import asin, cos, radians, sin, sqrt

    r = 6371000.0  # Earth radius in metres
    phi1, phi2 = radians(lat1), radians(lat2)
    dphi = radians(lat2 - lat1)
    dlambda = radians(lng2 - lng1)
    a = sin(dphi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(dlambda / 2) ** 2
    return 2 * r * asin(sqrt(a))


def select_duplicate_parent(cand_type, cand_lat, cand_lng, cand_time, existing,
                            radius_m=None, window_days=None):
    """
    Pick the parent complaint for a candidate report.

    * cand_*      : the new complaint (type, latitude, longitude, created_at)
    * existing    : iterable of complaint-like objects that already have:
                    .final_type .latitude .longitude .created_at
                    .status .is_duplicate .report_count .id
    Returns the oldest matching complaint, or None.

    This function is pure (no DB) so tests can feed it simple fake objects.
    """
    radius_m = Config.DUPLICATE_RADIUS_M if radius_m is None else radius_m
    window_days = Config.DUPLICATE_WINDOW_DAYS if window_days is None else window_days
    window = timedelta(days=window_days)

    best = None
    for c in existing:
        if getattr(c, "is_duplicate", False):
            continue                                  # never attach to a duplicate
        if c.final_type != cand_type:
            continue                                  # must be the same type
        if c.status not in Config.OPEN_STATUSES:
            continue                                  # resolved cases are closed
        age = cand_time - c.created_at
        if age < timedelta(0) or age > window:
            continue                                  # older than 7 days
        if haversine_m(cand_lat, cand_lng, c.latitude, c.longitude) <= radius_m:
            if best is None or c.created_at < best.created_at:
                best = c                              # keep the OLDEST as parent
    return best


def find_duplicate_parent(session, complaint_type, lat, lng):
    """DB wrapper around select_duplicate_parent for a complaint being made now."""
    from datetime import datetime
    from app.models import Complaint

    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) \
        - timedelta(days=Config.DUPLICATE_WINDOW_DAYS)
    candidates = (
        Complaint.query
        .filter(Complaint.final_type == complaint_type,
                Complaint.is_duplicate.is_(False),
                Complaint.status.in_(Config.OPEN_STATUSES),
                Complaint.created_at >= cutoff)
        .all()
    )
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return select_duplicate_parent(complaint_type, lat, lng, now, candidates)


def nearby_report_load(session, complaint_type, lat, lng):
    """
    How many reports already exist near this point for this type?
    Sum of report_count over open parent complaints within the duplicate
    radius/window. Used by the prioritisation module.
    """
    parent = find_duplicate_parent(session, complaint_type, lat, lng)
    if parent is None:
        return 0
    # the parent itself plus any already-merged duplicates pointing to it
    return sum(c.report_count for c in [parent] + list(parent.duplicates))
