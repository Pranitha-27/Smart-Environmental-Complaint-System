"""
Authority module (Phase 5).

  /authority                     - dashboard: complaints sorted by priority,
                                   filters (type, status, keyword, date),
                                   stat cards and charts
  /authority/complaint/<id>      - staff view of one complaint: AI panel,
                                   priority breakdown, status update form,
                                   AI-override form, timeline, merged duplicates
  /authority/complaint/<id>/status   - POST: update status + remark -> notifies citizen
  /authority/complaint/<id>/override - POST: override AI type / priority (logged)
  /authority/map                 - hotspot map with markers + heatmap

Scope rule: an authority user sees only complaints routed to their own
department - the portals are fully separated (citizens never see this side).
"""
from datetime import datetime, timedelta
from functools import wraps

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app import db
from app.models import Complaint, OverrideLog, PlannedEvent, StatusHistory, utcnow
from app.services import events as event_service
from app.services import notifications as notif_service
from app.services import routing as route_service
from config import Config

authority_bp = Blueprint("authority", __name__, url_prefix="/authority")


def staff_required(view):
    """Allow only authority users; everyone else gets 403/redirect."""
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_staff:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def scoped_query():
    """
    Base query for the complaints this staff member may see:
    authority -> only their own department's complaints.
    Duplicates are hidden from the queue (they live under their parent case).
    """
    q = Complaint.query.filter_by(is_duplicate=False)
    if current_user.department_id:
        q = q.filter(Complaint.department_id == current_user.department_id)
    return q


def apply_filters(query):
    """Apply the dashboard filter form (type, status, keyword, date range)."""
    ftype = request.args.get("type", "")
    fstatus = request.args.get("status", "")
    fq = (request.args.get("q") or "").strip()
    ffrom = request.args.get("from", "")
    fto = request.args.get("to", "")

    if ftype:
        query = query.filter(Complaint.final_type == ftype)
    if fstatus:
        query = query.filter(Complaint.status == fstatus)
    if fq:
        like = f"%{fq}%"
        query = query.filter(Complaint.description.ilike(like))
    for raw, cmp_op in ((ffrom, "ge"), (fto, "lt")):
        if raw:
            try:
                day = datetime.strptime(raw, "%Y-%m-%d")
                if cmp_op == "ge":
                    query = query.filter(Complaint.created_at >= day)
                else:                       # "to" is inclusive -> next day
                    query = query.filter(Complaint.created_at < day + timedelta(days=1))
            except ValueError:
                pass                        # ignore malformed dates silently
    return query


def chart_data(items):
    """Counts for the charts + stat cards, computed from the scoped complaints."""
    by_type, by_status, res_hours = {}, {}, {}
    for c in items:
        t = c.final_type or "Unassigned"
        by_type[t] = by_type.get(t, 0) + 1
        by_status[c.status] = by_status.get(c.status, 0) + 1
        if c.status == "Resolved" and c.resolved_at:
            hours = (c.resolved_at - c.created_at).total_seconds() / 3600.0
            res_hours.setdefault(t, []).append(hours)

    avg_days = {t: round(sum(v) / len(v) / 24.0, 1) for t, v in res_hours.items()}
    overall_avg = round(
        sum(sum(v) for v in res_hours.values())
        / (sum(len(v) for v in res_hours.values()) * 24.0), 1
    ) if res_hours else 0

    open_items = [c for c in items if c.status in Config.OPEN_STATUSES]
    cards = {
        "open": len(open_items),
        "high_open": sum(1 for c in open_items if c.priority_label == "High"),
        "resolved": len(items) - len(open_items),
        "avg_days": overall_avg,
    }
    return {"by_type": by_type, "by_status": by_status,
            "avg_resolution_days": avg_days}, cards


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@authority_bp.route("/")
@staff_required
def dashboard():
    # lazy crons: event auto-close + escalation ladder for ignored complaints
    event_service.sweep_events()
    from app.services.escalation import run_escalation_sweep
    run_escalation_sweep()

    scope = scoped_query().all()                    # for charts (unfiltered)
    charts, cards = chart_data(scope)

    query = apply_filters(Complaint.query.filter_by(is_duplicate=False))
    if current_user.role == "authority" and current_user.department_id:
        query = query.filter(Complaint.department_id == current_user.department_id)

    items = (query.order_by(Complaint.priority_score.desc().nullslast(),
                            Complaint.created_at.desc())
             .limit(300).all())

    filters = {"type": request.args.get("type", ""),
               "status": request.args.get("status", ""),
               "q": request.args.get("q", ""),
               "from": request.args.get("from", ""),
               "to": request.args.get("to", "")}
    return render_template("authority/dashboard.html", items=items, charts=charts,
                           cards=cards, filters=filters,
                           types=Config.COMPLAINT_TYPES, statuses=Config.STATUSES)


@authority_bp.route("/complaint/<int:cid>")
@staff_required
def complaint_admin(cid):
    c = db.get_or_404(Complaint, cid)
    # Acknowledgement: the first staff look stops the escalation clock and
    # shows the citizen "seen by the department".
    if c.first_action_at is None:
        from app.models import utcnow
        c.first_action_at = utcnow()
        c.acked_by = current_user.name
        db.session.commit()
    note = route_service.routing_note(c.final_type)
    return render_template("authority/complaint_admin.html", c=c, note=note,
                           types=Config.COMPLAINT_TYPES, statuses=Config.STATUSES)


@authority_bp.route("/complaint/<int:cid>/status", methods=["POST"])
@staff_required
def update_status(cid):
    c = db.get_or_404(Complaint, cid)
    new_status = request.form.get("status", "")
    remark = (request.form.get("remark") or "").strip()[:500]

    if new_status not in Config.STATUSES:
        flash("Invalid status value.", "error")
    elif new_status == c.status:
        flash(f"Complaint {c.code} is already {new_status}.", "info")
    else:
        old = c.status

        # proof-of-resolution: when marking Resolved the officer MUST describe
        # HOW it was fixed (shown to the citizen + on the public receipt) and
        # SHOULD attach an AFTER photo (shown next to the citizen's BEFORE photo)
        resolution_note = ""
        if new_status == "Resolved":
            resolution_note = (request.form.get("resolution_note") or "").strip()
            if len(resolution_note) < 10:
                flash("To mark Resolved, describe HOW the problem was fixed "
                      "(min 10 characters) - the citizen sees this as the "
                      "resolution proof.", "error")
                return redirect(url_for("authority.complaint_admin", cid=c.id))
            from app.services.uploads import UploadError, save_uploaded_photo
            try:
                after_name = save_uploaded_photo(request.files.get("resolution_photo"))
            except UploadError as exc:
                flash(f"Resolution photo rejected: {exc}", "error")
                return redirect(url_for("authority.complaint_admin", cid=c.id))

        c.status = new_status
        if new_status == "Resolved":
            c.resolved_at = utcnow()
            c.resolution_note = resolution_note
            if after_name:
                c.resolution_photo_filename = after_name
        elif old == "Resolved":
            c.resolved_at = None
        db.session.add(StatusHistory(complaint_id=c.id, status=new_status,
                                     remark=remark, changed_by=current_user.name))
        db.session.commit()
        # first staff action -> the official referrals are marked forwarded and
        # the citizen notification carries the reference numbers as proof
        from app.services import official_referrals
        forwarded = official_referrals.forward_referrals(c)
        extra = (
            "Official referral(s) forwarded: "
            + official_referrals.referral_summary(c)
        ) if forwarded else None
        if new_status == "Resolved" and c.resolution_note:
            how = ("How it was fixed: " + c.resolution_note[:220]
                   + (" ..." if len(c.resolution_note) > 220 else ""))
            extra = (extra + "  |  " + how) if extra else how
        notif_service.notify_status_change(c, new_status, remark, extra=extra)
        db.session.commit()
        flash(f"Status of {c.code} updated to {new_status}; the citizen was notified.",
              "success")
    return redirect(url_for("authority.complaint_admin", cid=c.id))


@authority_bp.route("/complaint/<int:cid>/override", methods=["POST"])
@staff_required
def override(cid):
    """Staff overrides the AI-predicted type and/or priority. Every change is
    written to the OverrideLog audit table."""
    c = db.get_or_404(Complaint, cid)
    new_type = request.form.get("type", "")
    new_priority = request.form.get("priority", "")
    reason = (request.form.get("reason") or "").strip()[:500]
    changed = False

    if new_type in Config.COMPLAINT_TYPES and new_type != c.final_type:
        db.session.add(OverrideLog(complaint_id=c.id, staff_id=current_user.id,
                                   field="type", old_value=c.final_type,
                                   new_value=new_type, reason=reason))
        c.final_type = new_type
        dept = route_service.resolve_department(db.session, new_type)
        c.department_id = dept.id if dept else None     # re-route automatically
        c.prediction_source = "overridden"
        c.ai_override = True
        changed = True

    if new_priority in ("High", "Medium", "Low") and new_priority != c.priority_label:
        db.session.add(OverrideLog(complaint_id=c.id, staff_id=current_user.id,
                                   field="priority", old_value=c.priority_label,
                                   new_value=new_priority, reason=reason))
        c.priority_label = new_priority
        c.ai_override = True
        changed = True

    if changed:
        db.session.commit()
        flash(f"Override saved for {c.code} (changes logged).", "success")
    else:
        flash("Nothing to override - select a different type or priority.", "info")
    return redirect(url_for("authority.complaint_admin", cid=c.id))


@authority_bp.route("/map")
@staff_required
def hotspots():
    # keep complaint states fresh (auto-resolve ended events) before showing
    event_service.sweep_events()
    items = scoped_query().all()
    points = [{"id": c.id, "code": c.code, "lat": c.latitude, "lng": c.longitude,
               "type": c.final_type, "status": c.status,
               "priority": c.priority_label or "Low",
               "reports": c.report_count or 1} for c in items]
    return render_template("authority/hotspots.html", points=points)


# ---------------------------------------------------------------------------
# Planned events (time-sensitive noise handling)
# ---------------------------------------------------------------------------

@authority_bp.route("/events", methods=["GET", "POST"])
@staff_required
def planned_events():
    """Register planned events (Diwali, processions, roadshows...) so noise
    complaints inside the event's radius/time window are explained to
    citizens instead of dispatched."""
    if request.method == "POST":
        try:
            name = (request.form.get("name") or "").strip()
            category = request.form.get("category", "other")
            notes = (request.form.get("notes") or "").strip()[:500]
            lat = float(request.form.get("latitude"))
            lng = float(request.form.get("longitude"))
            radius = int(request.form.get("radius_m") or
                         Config.EVENT_DEFAULT_RADIUS_M)
            start = datetime.strptime(request.form.get("start_time"),
                                      "%Y-%m-%dT%H:%M")
            end = datetime.strptime(request.form.get("end_time"),
                                    "%Y-%m-%dT%H:%M")
            if not name or category not in Config.EVENT_CATEGORIES:
                raise ValueError("Name/category missing")
            if end <= start:
                raise ValueError("End time must be after the start time")
            if not (-90 <= lat <= 90 and -180 <= lng <= 180):
                raise ValueError("Invalid coordinates")
            db.session.add(PlannedEvent(
                name=name, category=category, notes=notes, latitude=lat,
                longitude=lng, radius_m=max(50, min(5000, radius)),
                start_time=start, end_time=end,
                created_by=current_user.name))
            db.session.commit()
            flash(f"Event '{name}' registered. Noise complaints inside its "
                  f"area/time window will now be explained automatically.",
                  "success")
            return redirect(url_for("authority.planned_events"))
        except (ValueError, TypeError):
            flash("Could not save the event - check the fields (date/time "
                  "format, coordinates, end after start).", "error")

    # lazy cron: resolve + retro-link for events that just ended
    sweep = event_service.sweep_events()
    if sweep["events"]:
        flash(f"{sweep['events']} event(s) ended: {sweep['resolved']} complaint(s) "
              f"auto-closed, {sweep['linked']} open report(s) linked to their cause.",
              "info")

    now = datetime.now()
    all_events = PlannedEvent.query.order_by(PlannedEvent.start_time.desc()).all()
    active = [e for e in all_events if e.start_time <= now < e.end_time]
    upcoming = [e for e in all_events if e.start_time > now]
    ended = [e for e in all_events if e.end_time <= now]
    return render_template("authority/events.html", active=active,
                           upcoming=upcoming, ended=ended[:10],
                           categories=Config.EVENT_CATEGORIES,
                           default_radius=Config.EVENT_DEFAULT_RADIUS_M)


@authority_bp.route("/events/<int:eid>/end", methods=["POST"])
@staff_required
def end_event(eid):
    """Manually stop an event early (e.g. procession finished sooner)."""
    ev = db.get_or_404(PlannedEvent, eid)
    ev.end_time = min(ev.end_time, datetime.now())
    db.session.commit()
    sweep = event_service.sweep_events()
    flash(f"Event '{ev.name}' ended: {sweep['resolved']} complaint(s) "
          f"auto-closed, {sweep['linked']} report(s) linked.", "success")
    return redirect(url_for("authority.planned_events"))
