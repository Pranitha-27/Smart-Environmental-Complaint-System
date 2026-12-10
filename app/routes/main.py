"""
Main pages: home page and the notifications inbox.
"""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import login_required, current_user
from flask_login import current_user, login_required

from app import db
from sqlalchemy.orm import joinedload

from app.models import Complaint, Notification, User

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    """Public landing page with live statistics and the authority directory
    (which department is responsible for each complaint type)."""
    from config import Config
    from app.models import RoutingRule

    rules = {r.complaint_type: r for r in RoutingRule.query.all()}
    directory = []
    for ctype in Config.COMPLAINT_TYPES:
        rule = rules.get(ctype)
        directory.append({
            "type": ctype,
            "dept": (rule.department.name if rule and rule.department
                     else Config.DEFAULT_ROUTES.get(ctype, "Unassigned")),
            "note": rule.note if rule else "",
        })

    total = Complaint.query.filter_by(is_duplicate=False).count()
    resolved = Complaint.query.filter_by(status="Resolved").count()
    high_open = Complaint.query.filter(
        Complaint.priority_label == "High",
        Complaint.status.in_(["Submitted", "Verified", "In Progress"]),
    ).count()
    citizens = User.query.filter_by(role="citizen").count()

    # average time from registration to the department's FIRST action
    acted = Complaint.query.filter(Complaint.first_action_at.isnot(None)).all()
    gaps = [(c.first_action_at - c.created_at).total_seconds() / 3600.0
            for c in acted if c.first_action_at and c.created_at
            and c.first_action_at >= c.created_at]
    avg_first_action = round(sum(gaps) / len(gaps), 1) if gaps else None

    # success wall: most recently resolved (and ideally citizen-confirmed) cases
    successes = []
    for c in (Complaint.query
              .filter_by(status="Resolved", is_duplicate=False)
              .order_by(Complaint.resolved_at.desc())
              .limit(6).all()):
        successes.append({
            "code": c.code,
            "type": c.final_type,
            "excerpt": (c.description[:110] + "...") if len(c.description) > 110
                       else c.description,
            "confirmed": c.resolution_feedback == "confirmed",
            "area": c.address or _area_name(c.latitude, c.longitude),
            "when": c.resolved_at.strftime("%d %b %Y") if c.resolved_at else "",
        })
    successes = successes[:3]
    # ---- engagement context (retention loop) ----
    from app.services import engagement
    impact = updates = None
    leaderboard = []
    if current_user.is_authenticated and current_user.role == "citizen":
        impact = engagement.impact_profile(current_user)
        # progress toward the next badge, for the SVG ring (0-100)
        nb = impact.get("next_badge")
        if nb:
            total = (nb["threshold_file"] + nb["threshold_conf"]) or 1
            remaining = nb["need_file"] + nb["need_conf"]
            impact["ring_pct"] = int(round(100 * (1 - min(1.0, remaining / total))))
        else:
            impact["ring_pct"] = 100   # every badge earned
        updates = engagement.updates_since_last_visit(current_user)
    leaders = []
    for u in User.query.filter_by(role="citizen").all():
        s = engagement.citizen_stats(u.id)
        if s["filed"]:
            leaders.append((u.name, engagement.points_for(s), s["filed"]))
    leaderboard = sorted(leaders, key=lambda x: -x[1])[:5]

    return render_template("index.html", directory=directory, stats={
        "total": total, "resolved": resolved, "high_open": high_open,
        "citizens": citizens, "avg_first_action": avg_first_action,
    }, impact=impact, updates=updates, leaderboard=leaderboard,
    successes=successes)


def _area_name(lat, lng):
    """Rough neighbourhood label for public display (no exact house location)."""
    return f"{lat:.3f}° N, {lng:.3f}° E"


@main_bp.route("/api/reverse-geocode")
def api_reverse_geocode():
    """
    Pin position -> address text for the submit form (free OSM Nominatim).
    Returns JSON {address: str|null, coords: str}; the client falls back to
    the coordinate string when address is null.
    """
    from app.services.geocode import format_coords, reverse_geocode

    try:
        lat = float(request.args.get("lat", ""))
        lng = float(request.args.get("lng", ""))
    except ValueError:
        return {"address": None, "coords": None}, 400
    addr = reverse_geocode(lat, lng)
    return {"address": addr, "coords": format_coords(lat, lng)}


@main_bp.route("/my-impact")
@login_required
def my_impact():
    """The citizen's engagement page: points, badges, city rank and the
    impact their reports made — the reason to keep reporting."""
    from app.services import engagement
    profile = engagement.impact_profile(current_user)
    recent = (Complaint.query
              .options(joinedload(Complaint.department))
              .filter_by(citizen_id=current_user.id, is_duplicate=False)
              .order_by(Complaint.created_at.desc()).limit(5).all())
    return render_template("my_impact.html", profile=profile, recent=recent,
                           engagement=engagement)


@main_bp.route("/track", methods=["GET", "POST"])
def track():
    """Public tracking search — the citizen can share the code with anyone
    (media, officials, family) to prove the complaint exists and is moving."""
    code = (request.values.get("code") or "").strip().upper()
    if request.method == "POST" or code:
        if code:
            complaint = Complaint.query.filter(
                db.func.upper(Complaint.code) == code).first()
            if complaint:
                return redirect(url_for("main.track_code", code=complaint.code))
            flash(f"No complaint found with code {code}. Check the ENV-XXXXX "
                  f"code on your acknowledgement or receipt.", "error")
    return render_template("track.html", found=None)


@main_bp.route("/track/<code>")
def track_code(code):
    """Public, no-login proof page: status, department, acknowledgement and
    the official agency referrals (GBA / KSPCB / Police) for this complaint."""
    complaint = Complaint.query.filter(
        db.func.upper(Complaint.code) == (code or "").strip().upper()).first()
    if complaint is None:
        abort(404)
    return render_template("track.html", found=complaint)


@main_bp.route("/track/<code>/qr.png")
def track_qr(code):
    """Public QR image for the tracking receipt (encodes only the public URL)."""
    import io

    import qrcode
    from flask import send_file

    from urllib.parse import quote as url_quote

    complaint = Complaint.query.filter(
        db.func.upper(Complaint.code) == (code or "").strip().upper()).first()
    if complaint is None:
        abort(404)
    track_url = url_for("main.track_code", code=complaint.code, _external=True)
    img = qrcode.make(track_url)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return send_file(buf, mimetype="image/png", max_age=3600)


@main_bp.route("/notifications")
@login_required
def notifications():
    """The citizen's notification inbox (simulated email/SMS land here too)."""
    items = (Notification.query.filter_by(user_id=current_user.id)
             .order_by(Notification.created_at.desc())
             .limit(100).all())
    return render_template("notifications.html", items=items)


@main_bp.route("/notifications/read", methods=["POST"])
@login_required
def mark_notifications_read():
    """Mark every notification of the current user as read."""
    Notification.query.filter_by(user_id=current_user.id, is_read=False) \
                      .update({"is_read": True})
    db.session.commit()
    flash("All notifications marked as read.", "success")
    return redirect(url_for("main.notifications"))
