"""
Time-sensitive noise handling via the planned-events registry.

Why: noise is temporary and often has a *known, permitted* cause (a festival,
a procession, a public event). Instead of treating every noise complaint as a
case an officer must dispatch, the system:

  1. INFORMS - if a complaint falls inside a registered event's radius and
     time window, the citizen is told the CAUSE and HOW LONG it will last.
  2. AUTO-RESOLVES - when an event ends, a sweep resolves all linked open
     complaints and notifies the citizens ("the event has ended").
  3. RETRO-LINKS - if the noise was unexpected (no event registered), the
     complaints are handled normally; but as soon as an authority registers
     the cause afterwards, the sweep links all matching open complaints and
     the citizens receive the explanation.

The sweep is a "lazy cron": it runs whenever staff open the dashboard or the
events page - no scheduler is needed in a student project.

NOTE ON TIME ZONES: event times are SERVER-LOCAL (IST on the demo machine).
"""
from datetime import datetime, timedelta

from config import Config


# ---------------------------------------------------------------------------
# Night-time boost (quiet hours)
# ---------------------------------------------------------------------------

def is_night_now(now=None):
    """True between NOISE_NIGHT_START (22:00) and NOISE_NIGHT_END (06:00)."""
    now = now or datetime.now()
    hour = now.hour
    return hour >= Config.NOISE_NIGHT_START or hour < Config.NOISE_NIGHT_END


def noise_time_boost(complaint_type, now=None):
    """Severity boost for noise reported during quiet hours (0 otherwise)."""
    if complaint_type == "Noise Pollution" and is_night_now(now):
        return Config.NOISE_NIGHT_BOOST
    return 0.0


# ---------------------------------------------------------------------------
# Event matching
# ---------------------------------------------------------------------------

def find_active_event(lat, lng, now=None):
    """
    Return the nearest planned event whose radius covers (lat, lng) and whose
    time window contains *now*, or None.
    """
    from app.models import PlannedEvent
    from app.services.duplicates import haversine_m

    now = now or datetime.now()
    best, best_d = None, None
    for ev in PlannedEvent.query.filter(PlannedEvent.start_time <= now,
                                        PlannedEvent.end_time > now).all():
        d = haversine_m(lat, lng, ev.latitude, ev.longitude)
        if d <= ev.radius_m and (best_d is None or d < best_d):
            best, best_d = ev, d
    return best


def remaining_text(event, now=None):
    """Human-friendly 'how much longer' text, e.g. 'about 2h 15m more'."""
    now = now or datetime.now()
    secs = (event.end_time - now).total_seconds()
    if secs <= 0:
        return "the event window has ended"
    mins = int(secs // 60)
    h, m = divmod(mins, 60)
    if h and m:
        return f"about {h}h {m}m more"
    if h:
        return f"about {h}h more"
    return f"about {m}m more"


def event_info_for(complaint):
    """
    Everything the templates need to show the event banner, or None.
    {name, category, notes, end, remaining, active}
    """
    ev = complaint.event
    if ev is None:
        return None
    now = datetime.now()
    return {
        "name": ev.name,
        "category": ev.category,
        "notes": ev.notes,
        "end": ev.end_time,
        "remaining": remaining_text(ev, now),
        "active": now < ev.end_time,
    }


# ---------------------------------------------------------------------------
# The end-of-event sweep (lazy cron)
# ---------------------------------------------------------------------------

def sweep_events():
    """
    Process every event whose end time has passed and that was not swept yet:
      1. resolve linked open complaints + notify their citizens,
      2. retro-link still-open noise complaints that arrived during the event
         inside its radius (unexpected noise that later got a known cause) and
         notify those citizens too.
    Returns a small summary dict for flash messages/logs.
    """
    from app import db
    from app.models import Complaint, PlannedEvent, StatusHistory, utcnow
    from app.services import notifications as notif_service
    from app.services.duplicates import haversine_m

    now = datetime.now()
    summary = {"resolved": 0, "linked": 0, "events": 0}

    events = PlannedEvent.query.filter(PlannedEvent.end_time <= now,
                                       PlannedEvent.swept.is_(False)).all()
    for ev in events:
        # 1) resolve complaints already linked to this event
        linked = Complaint.query.filter(
            Complaint.event_id == ev.id,
            Complaint.status.in_(Config.OPEN_STATUSES)).all()
        for c in linked:
            c.status = "Resolved"
            c.resolved_at = utcnow()
            db.session.add(StatusHistory(
                complaint_id=c.id, status="Resolved", changed_by="system",
                remark=f"Registered event '{ev.name}' ended at "
                       f"{ev.end_time.strftime('%d %b %H:%M')}. Noise should "
                       f"have stopped; fresh reports will be escalated."))
            notif_service.notify_event_ended(c, ev)
            summary["resolved"] += 1

        # 2) retro-link open noise complaints that arrived during the event
        candidates = Complaint.query.filter(
            Complaint.final_type == "Noise Pollution",
            Complaint.event_id.is_(None),
            Complaint.is_duplicate.is_(False),
            Complaint.status.in_(Config.OPEN_STATUSES),
            Complaint.created_at >= ev.start_time - timedelta(hours=1),
            Complaint.created_at <= ev.end_time).all()
        for c in candidates:
            if haversine_m(c.latitude, c.longitude, ev.latitude, ev.longitude) \
                    <= ev.radius_m:
                c.event_id = ev.id
                notif_service.notify_event_identified(c, ev)
                summary["linked"] += 1

        ev.swept = True
        summary["events"] += 1

    db.session.commit()
    return summary
