"""
Citizen complaint routes:

  GET  /submit                 - the complaint form (photo + description + GPS)
  POST /submit                 - run the AI pipeline and store the complaint
  GET  /my-complaints          - citizen's own complaints with status timeline
  GET  /complaint/<id>         - full detail page (owner or staff only)

The POST pipeline:
  1. validate form + abuse filter
  2. save photo (optional) and parse GPS coordinates
  3. text prediction (+ urgency keywords) -> spam check
  4. image prediction (may be None in demo mode) -> fusion
  5. duplicate check -> either group under parent, or compute priority + route
"""
from flask import (
    Blueprint, abort, current_app, flash, redirect, render_template, request, url_for,
)
from flask_login import current_user, login_required
from sqlalchemy.orm import joinedload

from config import Config
from app import db
from app.forms import ComplaintForm
from app.models import Complaint, StatusHistory, utcnow
from app.services import duplicates as dup_service
from app.services import events as event_service
from app.services import notifications as notif_service
from app.services import priority as prio_service
from app.services import routing as route_service
from app.services.abuse import clean_text, find_abusive_words
from app.services.ml_service import (
    combine, matched_urgency_keywords, predict_image, predict_text,
)
from app.services.uploads import UploadError, save_uploaded_photo

complaints_bp = Blueprint("complaints", __name__)


def _parse_coords(lat_raw, lng_raw):
    """Convert form strings to floats; return (lat, lng) or (None, None)."""
    try:
        lat, lng = float(lat_raw), float(lng_raw)
    except (TypeError, ValueError):
        return None, None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None, None
    return lat, lng


@complaints_bp.route("/submit", methods=["GET", "POST"])
@login_required
def submit():
    form = ComplaintForm()
    default_lat, default_lng = Config.CITY_CENTER
    start_type = request.args.get("type", "")

    if request.method == "POST":
        lat, lng = _parse_coords(request.form.get("latitude"),
                                 request.form.get("longitude"))

        # ---- 1. form validation + abuse filter -----------------------------
        if form.validate_on_submit() and lat is not None:
            description = clean_text(form.description.data)

            bad_words = find_abusive_words(description)
            if bad_words:
                flash("Your description contains abusive words ("
                      + ", ".join(bad_words[:3])
                      + "). Please rewrite it politely and resubmit.", "error")
                return render_template("complaints/submit.html", form=form,
                                       lat=lat, lng=lng)

            # ---- 2. photo + coordinates ------------------------------------
            try:
                photo_name = save_uploaded_photo(form.photo.data)
            except UploadError as exc:
                flash(str(exc), "error")
                return render_template("complaints/submit.html", form=form,
                                       lat=lat, lng=lng)

            # ---- 3. text AI + spam check ------------------------------------
            text_result = predict_text(description)
            if (text_result["type"] == "Irrelevant"
                    and text_result["confidence"] >= Config.SPAM_REJECT_CONFIDENCE):
                flash("This does not look like an environmental complaint, so it "
                      "was not submitted. Please describe an actual issue "
                      "(waste, water, air, noise or sewage).", "error")
                return render_template("complaints/submit.html", form=form,
                                       lat=lat, lng=lng)

            keywords = matched_urgency_keywords(description)

            # ---- 4. image AI + fusion ---------------------------------------
            image_result = None
            if photo_name:
                photo_path = current_app.config["UPLOAD_FOLDER"] / photo_name
                image_result = predict_image(str(photo_path))
            fused = combine(text_result, image_result)
            ctype, conf = fused["type"], fused["confidence"]

            # ---- 4b. time-sensitive noise: check the planned-events registry -
            # Noise is temporary and often permitted (festival, procession...).
            # If the report falls inside a registered event's radius + time
            # window, link it so the citizen learns the CAUSE and HOW LONG the
            # noise will last instead of expecting an officer to stop it.
            matched_event = None
            if ctype == "Noise Pollution":
                matched_event = event_service.find_active_event(lat, lng)

            # ---- 5. duplicate check ------------------------------------------
            parent = dup_service.find_duplicate_parent(db.session, ctype, lat, lng)
            if parent is not None:
                return _save_duplicate(form, description, photo_name, lat, lng,
                                       text_result, image_result, fused, parent)

            return _save_new_complaint(form, description, photo_name, lat, lng,
                                       text_result, keywords, fused, matched_event)

        if lat is None:
            flash("Location missing - press the location button or drop a pin "
                  "on the map.", "error")

    # GET (or failed POST): pre-fill centre of the city (+ quick-report hint)
    return render_template("complaints/submit.html", form=form,
                           lat=default_lat, lng=default_lng,
                           start_type=start_type)


def _store_common_fields(c, form, description, photo_name, lat, lng,
                         text_result, fused):
    """Columns identical for normal complaints and duplicates."""
    c.citizen_id = current_user.id
    c.description = description
    c.photo_filename = photo_name or ""
    c.latitude, c.longitude = lat, lng
    # human-readable address: auto-filled by reverse geocoding, editable by
    # the citizen on the submit form
    c.address = (request.form.get("address") or "").strip()[:255]
    c.predicted_type = text_result["type"]
    c.predicted_confidence = round(text_result["confidence"], 4)
    c.prediction_source = fused["source"]
    c.final_type = fused["type"]
    c.final_confidence = round(fused["confidence"], 4)
    c.needs_review = fused["needs_review"]


def _save_duplicate(form, description, photo_name, lat, lng, text_result,
                    image_result, fused, parent):
    """The report matches an open complaint nearby -> group under the parent."""
    c = Complaint(status="Duplicate", is_duplicate=True, parent_id=parent.id,
                  department_id=parent.department_id)
    _store_common_fields(c, form, description, photo_name, lat, lng,
                         text_result, fused)
    db.session.add(c)

    # raise the parent's report count and refresh its priority score
    parent.report_count = (parent.report_count or 1) + 1
    prio_service.recompute_priority_for(parent)

    db.session.flush()
    c.code = f"ENV-{c.id:05d}"
    db.session.add(StatusHistory(
        complaint_id=c.id, status="Duplicate",
        remark=f"Matched existing case {parent.code} ({parent.final_type}) "
               f"reported within {Config.DUPLICATE_RADIUS_M} m in the last "
               f"{Config.DUPLICATE_WINDOW_DAYS} days.",
    ))
    db.session.commit()

    notif_service.notify_duplicate_merged(c, parent)
    db.session.commit()

    flash(f"Your report matches existing complaint {parent.code} nearby, so it "
          f"was grouped with it (that case now has {parent.report_count} "
          f"reports).", "success")
    return redirect(url_for("complaints.detail", complaint_id=c.id))


def _save_new_complaint(form, description, photo_name, lat, lng, text_result,
                        keywords, fused, matched_event=None):
    """A genuinely new case: compute priority, route it, save it."""
    ctype, conf = fused["type"], fused["confidence"]
    nearby = dup_service.nearby_report_load(db.session, ctype, lat, lng)

    # Night-time noise is more serious (CPCB quiet hours) -> severity boost.
    time_boost = event_service.noise_time_boost(ctype)
    breakdown = prio_service.compute_priority(ctype, conf, lat, lng, keywords,
                                              nearby, time_boost)
    department = route_service.resolve_department(db.session, ctype)
    if department is None:
        # 100% delivery guarantee: never leave a complaint without an owner
        from app.services.escalation import fallback_department
        department = fallback_department(db.session)

    c = Complaint(
        status="Submitted", report_count=1,
        severity_score=round(breakdown["severity"], 4),
        location_sensitivity=round(breakdown["location_sensitivity"], 4),
        report_count_factor=round(breakdown["report_count_factor"], 4),
        text_urgency=round(breakdown["text_urgency"], 4),
        priority_score=breakdown["priority_score"],
        priority_label=breakdown["priority_label"],
        matched_keywords=",".join(breakdown["matched_keywords"][:8]),
        department_id=department.id if department else None,
        event_id=matched_event.id if matched_event else None,
    )
    _store_common_fields(c, form, description, photo_name, lat, lng,
                         text_result, fused)
    db.session.add(c)
    db.session.flush()
    c.code = f"ENV-{c.id:05d}"
    db.session.add(StatusHistory(
        complaint_id=c.id, status="Submitted",
        remark="Complaint registered automatically by the system.",
    ))
    db.session.commit()

    # official referrals (GBA / KSPCB / Police) - proof trail for the citizen
    from app.services import official_referrals
    official_referrals.create_referrals(c)

    notif_service.notify_submitted(
        c, department.name if department else "Unassigned")

    # Time-sensitive noise: tell the citizen the cause + how long it will last.
    if matched_event is not None:
        remaining = event_service.remaining_text(matched_event)
        db.session.add(StatusHistory(
            complaint_id=c.id, status="Submitted", changed_by="system",
            remark=f"Noise matches registered {matched_event.category} "
                   f"'{matched_event.name}' - permitted until "
                   f"{matched_event.end_time.strftime('%I:%M %p')} ({remaining})."))
        notif_service.notify_event_linked(c, matched_event, remaining)
    db.session.commit()

    flash(f"Complaint {c.code} registered! AI detected: {ctype} "
          f"({conf:.0%} confidence), priority {breakdown['priority_label']} "
          f"(score {breakdown['priority_score']:.2f}).", "success")
    if matched_event is not None:
        flash(f"\U0001F3B6 Your noise report matches the registered "
              f"{matched_event.category} '{matched_event.name}'. Permitted until "
              f"{matched_event.end_time.strftime('%I:%M %p')} - "
              f"{event_service.remaining_text(matched_event)}.", "info")
    return redirect(url_for("complaints.detail", complaint_id=c.id))


@complaints_bp.route("/complaint/<int:complaint_id>/qr.png")
@login_required
def qr_code(complaint_id):
    """QR code image that opens the PUBLIC tracking page for this complaint —
    printable proof the citizen can stick anywhere / send to anyone."""
    import io

    import qrcode
    from flask import send_file

    from urllib.parse import quote as url_quote

    c = db.get_or_404(Complaint, complaint_id)
    if not current_user.is_staff and c.citizen_id != current_user.id:
        abort(403)
    track_url = url_for("main.track_code", code=c.code, _external=True)
    img = qrcode.make(track_url)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return send_file(buf, mimetype="image/png", max_age=3600)


@complaints_bp.route("/complaint/<int:complaint_id>/nudge", methods=["POST"])
@login_required
def nudge(complaint_id):
    """
    Citizen pressure, politely: the reporter can send a reminder nudge to the
    responsible department (max once per NUDGE_COOLDOWN_HOURS). Every nudge
    notifies the department's officers in-app + via the SMS/e-mail gateway and
    is written to the public timeline - ignored cases keep ringing.
    """
    c = db.get_or_404(Complaint, complaint_id)
    if c.citizen_id != current_user.id:
        abort(403)
    if c.is_duplicate or c.status not in ("Submitted", "Verified", "In Progress"):
        flash("A reminder can only be sent while the complaint is still open.",
              "info")
        return redirect(url_for("complaints.detail", complaint_id=c.id))

    from datetime import timedelta
    from config import Config
    if (c.last_nudge_at and utcnow() - c.last_nudge_at
            < timedelta(hours=Config.NUDGE_COOLDOWN_HOURS)):
        flash("You already sent a reminder recently - the department has "
              "time to act before the next one. The SLA escalation ladder "
              "keeps running in the background.", "info")
        return redirect(url_for("complaints.detail", complaint_id=c.id))

    c.nudge_count = (c.nudge_count or 0) + 1
    c.last_nudge_at = utcnow()
    n = c.nudge_count
    db.session.add(StatusHistory(
        complaint_id=c.id, status=c.status,
        remark=f"Citizen sent reminder nudge #{n} to the department.",
        changed_by=current_user.name))
    db.session.commit()

    from app.models import User
    officers = []
    if c.department:
        officers = (User.query
                    .filter_by(role="authority", department_id=c.department.id,
                               is_active=True).all())
    for officer in officers:
        notif_service.send_notification(
            officer, c, f"⏰ {c.code}: citizen reminder #{n}",
            f"The citizen reminded you about this {c.priority_label or ''} "
            f"priority case (nudge #{n}). It is waiting for your action - "
            "unacted complaints escalate automatically to the Escalation Desk.")
    if officers:
        flash(f"⏰ Reminder #{n} sent to the {c.department.name} "
              f"({len(officers)} officer{'' if len(officers) == 1 else 's'} "
              f"notified). If nobody acts, the SLA ladder escalates it "
              f"automatically.", "success")
    else:
        flash("Reminder recorded. No department officers are registered yet "
              "for this department.", "warning")
    return redirect(url_for("complaints.detail", complaint_id=c.id))


@complaints_bp.route("/complaint/<int:complaint_id>/feedback", methods=["POST"])
@login_required
def feedback(complaint_id):
    """
    The citizen's verdict on a 'Resolved' complaint — the loop that keeps the
    platform honest and pulls citizens back in:
      confirmed  -> thank the reporter (+impact points, badge progress)
      not_fixed  -> reopen the case (status back to In Progress, department
                    notified, SLA clock re-armed so escalation applies again)
    """
    c = db.get_or_404(Complaint, complaint_id)
    if c.citizen_id != current_user.id:
        abort(403)
    verdict = request.form.get("verdict")
    if c.status != "Resolved" or c.resolution_feedback is not None:
        flash("Feedback already recorded for this complaint.", "info")
        return redirect(url_for("complaints.detail", complaint_id=c.id))
    if verdict == "confirmed":
        c.resolution_feedback = "confirmed"
        c.resolution_feedback_at = utcnow()
        db.session.add(StatusHistory(
            complaint_id=c.id, status="Resolved",
            remark=f"{current_user.name} confirmed the issue is fixed. Thank you!",
            changed_by=current_user.name))
        db.session.commit()
        notif_service.send_notification(
            c.citizen, c, f"Thank you for confirming {c.code}!",
            "Your confirmation strengthens the case record and earns you impact "
            "points. Report the next problem you see — your city is listening.")
        flash("🎉 Thank you! Your confirmation was recorded — it keeps the "
              "departments accountable.", "success")
    elif verdict == "not_fixed":
        c.resolution_feedback = "not_fixed"
        c.resolution_feedback_at = utcnow()
        c.status = "In Progress"
        c.resolved_at = None
        # re-arm the accountability clock: the case is un-acknowledged again so
        # the SLA sweep escalates it if nobody acts
        c.first_action_at = None
        c.acked_by = None
        db.session.add(StatusHistory(
            complaint_id=c.id, status="In Progress",
            remark="Citizen reopened this complaint: the issue is NOT fixed. "
                   "SLA clock restarted.",
            changed_by=current_user.name))
        db.session.commit()
        # inform every officer of the owning department
        dept = c.department
        if dept:
            from app.models import User
            officers = User.query.filter_by(role="authority",
                                            department_id=dept.id).all()
            for officer in officers:
                notif_service.send_notification(
                    officer, c, f"{c.code} REOPENED by the citizen",
                    "The citizen marked this resolved complaint as NOT fixed. "
                    "It is back In Progress with a fresh SLA clock - please act.")
        flash("The complaint is reopened and back with the department with a "
              "fresh deadline. We will keep you updated.", "warning")
    else:
        flash("Unknown feedback value.", "error")
    return redirect(url_for("complaints.detail", complaint_id=c.id))


@complaints_bp.route("/complaint/<int:complaint_id>/updates")
@login_required
def updates(complaint_id):
    """
    JSON feed for the live-update panel: the citizen's page polls this every
    few seconds, so a status change made by the authority (which instantly
    creates SMS + email + in-app notifications) appears WITHOUT refreshing.
    """
    from app.models import Notification

    c = db.get_or_404(Complaint, complaint_id)
    if not current_user.is_staff and c.citizen_id != current_user.id:
        abort(403)
    entries = [
        {"id": h.id, "status": h.status, "remark": h.remark or "",
         "by": h.changed_by, "at": h.created_at.strftime("%d %b, %H:%M")}
        for h in c.history
    ]
    return {
        "code": c.code,
        "status": c.status,
        "department": c.department.name if c.department else None,
        "latest_id": entries[-1]["id"] if entries else 0,
        "entries": entries,
        "notifications": Notification.query.filter_by(complaint_id=c.id).count(),
    }


@complaints_bp.route("/my-complaints")
@login_required
def my_complaints():
    # joinedload parent (for duplicate badges) -> one query, no N+1
    items = (Complaint.query
             .options(joinedload(Complaint.parent),
                      joinedload(Complaint.department))
             .filter_by(citizen_id=current_user.id)
             .order_by(Complaint.created_at.desc()).all())
    return render_template("complaints/my_complaints.html", items=items)


@complaints_bp.route("/complaint/<int:complaint_id>")
@login_required
def detail(complaint_id):
    c = db.get_or_404(Complaint, complaint_id)
    if not current_user.is_staff and c.citizen_id != current_user.id:
        abort(403)   # citizens may only view their own complaints
    note = route_service.routing_note(c.final_type)
    event_info = event_service.event_info_for(c)

    from datetime import datetime
    from app.services.escalation import sla_deadline, is_overdue
    sla_due = sla_deadline(c) if (c.status == "Submitted"
                                  and c.first_action_at is None) else None
    overdue = is_overdue(c)

    from app.models import OfficialReferral
    referrals = (OfficialReferral.query.filter_by(complaint_id=c.id)
                 .order_by(OfficialReferral.id).all())

    # citizen nudge availability (48 h cooldown, open complaints only)
    from datetime import timedelta
    from config import Config
    can_nudge = (c.citizen_id == current_user.id and not c.is_duplicate
                 and c.status in ("Submitted", "Verified", "In Progress"))
    nudge_wait_h = 0
    if (can_nudge and c.last_nudge_at
            and utcnow() - c.last_nudge_at < timedelta(
                hours=Config.NUDGE_COOLDOWN_HOURS)):
        can_nudge = False
        nudge_wait_h = Config.NUDGE_COOLDOWN_HOURS - int(
            (utcnow() - c.last_nudge_at).total_seconds() // 3600) + 1
    return render_template("complaints/detail.html", c=c, routing_note=note,
                           can_nudge=can_nudge, nudge_wait_h=nudge_wait_h,
                           referrals=referrals,
                           event_info=event_info,
                           noise_sla_hours=current_app.config["NOISE_SLA_HOURS"],
                           sla_due=sla_due, sla_overdue=overdue,
                           reminder_limit=current_app.config["REMINDER_LIMIT"],
                           reminder_cooldown_h=current_app.config["REMINDER_COOLDOWN_HOURS"],
                           latest_history_id=(StatusHistory.query
                                              .filter_by(complaint_id=c.id)
                                              .order_by(StatusHistory.id.desc())
                                              .first().id
                                              if StatusHistory.query
                                                 .filter_by(complaint_id=c.id)
                                                 .first() else 0))


@complaints_bp.route("/complaint/<int:complaint_id>/remind", methods=["POST"])
@login_required
def remind(complaint_id):
    """
    Citizen "nudge": remind the department that the complaint is still
    untouched. Limited to once per 48 h. After REMINDER_LIMIT reminders the
    case is escalated automatically (level 3 - Escalation Desk).
    """
    from datetime import datetime, timedelta
    from app.models import Notification
    from app.services.escalation import run_escalation_sweep
    from config import Config as C

    c = db.get_or_404(Complaint, complaint_id)
    if c.citizen_id != current_user.id:
        abort(403)
    now = datetime.now()
    cooldown = timedelta(hours=C.REMINDER_COOLDOWN_HOURS)
    if (c.last_reminder_at and now - c.last_reminder_at < cooldown):
        flash("You already reminded them recently - please wait 48 hours "
              "between reminders.", "info")
    elif c.status != "Submitted" or c.first_action_at is not None:
        flash("Your complaint is already being handled - no reminder needed.",
              "info")
    else:
        c.reminder_count = (c.reminder_count or 0) + 1
        c.last_reminder_at = now
        dept = c.department
        dept_line = dept.name if dept else "the responsible department"
        subject = (f"Reminder #{c.reminder_count} for {c.code} from the "
                   f"citizen")
        body = (f"{current_user.name} reminds {dept_line} about {c.code} "
                f"({c.final_type}, reported "
                f"{c.created_at.strftime('%d %b')}) - still untouched. "
                f"Reminder {c.reminder_count} of {C.REMINDER_LIMIT}; at "
                f"{C.REMINDER_LIMIT} the case is escalated to the "
                f"{C.ESCALATION_DESK_NAME}.")
        db.session.add(Notification(user_id=current_user.id,
                                    complaint_id=c.id, channel="email",
                                    subject=subject, body=body))
        if dept is not None and dept.email:
            from app.services.notifications import _append_log
            _append_log("email", type("U", (), {"email": dept.email,
                                                "phone": dept.phone}),
                        c.code, subject, body)
        db.session.commit()
        flash(f"Reminder {c.reminder_count}/{C.REMINDER_LIMIT} sent to "
              f"{dept_line}.", "success")
        run_escalation_sweep()      # may escalate immediately at the limit
    return redirect(url_for("complaints.detail", complaint_id=c.id))
