"""
Engagement & retention engine.

Gives citizens a reason to come back:
  * Impact points for every report (and for confirming fixes)
  * Badges for milestones
  * City rank among reporters
  * "New since your last visit" update counts

All numbers are computed live from the database (no extra tables), so they
can never drift out of sync with reality.
"""
from datetime import timedelta

from app.models import Complaint, StatusHistory, utcnow

POINTS_SUBMIT = 10
POINTS_DUPLICATE = 5       # a merged duplicate still strengthens the case
POINTS_CONFIRM_FIX = 10

BADGES = [
    {"key": "first_report", "name": "First Report", "icon": "🌱",
     "test": lambda s: s["filed"] >= 1,
     "desc": "Filed your first complaint"},
    {"key": "rising_voice", "name": "Rising Voice", "icon": "📣",
     "test": lambda s: s["filed"] >= 3,
     "desc": "Filed 3 complaints"},
    {"key": "guardian", "name": "Community Guardian", "icon": "🛡️",
     "test": lambda s: s["filed"] >= 5,
     "desc": "Filed 5 complaints"},
    {"key": "city_hero", "name": "City Hero", "icon": "🏅",
     "test": lambda s: s["filed"] >= 10,
     "desc": "Filed 10 complaints"},
    {"key": "closer", "name": "Closer", "icon": "✅",
     "test": lambda s: s["confirmed"] >= 1,
     "desc": "Confirmed a real fix"},
    {"key": "watchdog", "name": "Trusted Watchdog", "icon": "👁️",
     "test": lambda s: s["confirmed"] >= 3,
     "desc": "Confirmed 3 fixes"},
]


def citizen_stats(user_id):
    """Aggregate one citizen's engagement numbers."""
    q = Complaint.query.filter_by(citizen_id=user_id)
    filed = q.filter_by(is_duplicate=False).count()
    duplicates = q.filter_by(is_duplicate=True).count()
    confirmed = q.filter(Complaint.resolution_feedback == "confirmed").count()
    resolved_open = q.filter(Complaint.status == "Resolved",
                             Complaint.resolution_feedback.is_(None)).count()
    return {
        "filed": filed,
        "duplicates": duplicates,
        "confirmed": confirmed,
        "resolved_open": resolved_open,     # awaiting the citizen's verdict
    }


def points_for(stats):
    return (POINTS_SUBMIT * stats["filed"]
            + POINTS_DUPLICATE * stats["duplicates"]
            + POINTS_CONFIRM_FIX * stats["confirmed"])


def badges_for(stats):
    return [{"name": b["name"], "icon": b["icon"], "desc": b["desc"],
             "earned": bool(b["test"](stats))}
            for b in BADGES]


def city_rank(user_id):
    """Rank of this citizen among all citizens by impact points."""
    from app.models import User
    citizens = User.query.filter_by(role="citizen").all()
    scores = []
    mine = 0
    for u in citizens:
        s = citizen_stats(u.id)
        p = points_for(s)
        scores.append(p)
        if u.id == user_id:
            mine = p
    better = sum(1 for p in scores if p > mine)
    return better + 1, len(scores)


def impact_profile(user):
    stats = citizen_stats(user.id)
    return {
        "stats": stats,
        "points": points_for(stats),
        "badges": badges_for(stats),
        "rank": city_rank(user.id),
        "next_badge": _next_badge(stats),
    }


def _next_badge(stats):
    """The closest un-earned badge, so the user always sees the next goal."""
    for b in BADGES:
        if not b["test"](stats):
            return {"name": b["name"], "icon": b["icon"],
                    "need_file": max(0, _badge_threshold(b["key"]) - stats["filed"]),
                    "need_conf": max(0, _confirm_threshold(b["key"]) - stats["confirmed"]),
                    "threshold_file": _badge_threshold(b["key"]),
                    "threshold_conf": _confirm_threshold(b["key"])}
    return None


def _badge_threshold(key):
    return {"first_report": 1, "rising_voice": 3,
            "guardian": 5, "city_hero": 10}.get(key, 0)


def _confirm_threshold(key):
    return {"closer": 1, "watchdog": 3}.get(key, 0)


def updates_since_last_visit(user):
    """
    Status-history entries on the citizen's complaints newer than their
    last visit — the hook that brings them back.
    """
    since = user.last_seen_at or (utcnow() - timedelta(days=365))
    rows = (StatusHistory.query
            .join(Complaint, StatusHistory.complaint_id == Complaint.id)
            .filter(Complaint.citizen_id == user.id,
                    Complaint.is_duplicate.is_(False),
                    StatusHistory.created_at > since,
                    StatusHistory.changed_by != "system")
            .order_by(StatusHistory.id.desc())
            .all())
    return rows
