"""
Notifications: in-app + REAL SMS & e-mail (with simulated fallback).

Every message is stored in the notifications table (shown on the citizen's
"Notifications" page). EMAIL and SMS additionally go through the pluggable
gateway layer (app/services/gateways.py):

  * if real gateway credentials are configured (environment variables),
    the message is delivered to the user's actual phone / mailbox and the
    delivery status is stored ("sent" / "failed");
  * otherwise it is recorded as "simulated" and appended to
    logs/notifications.log so the gateway traffic is still auditable.
"""
from flask import current_app

from app import db
from app.models import Notification
from app.services import gateways


CHANNELS = ("in_app", "email", "sms")


def _masked(phone):
    """Mask phone numbers in logs: +91 90000 00001 -> +91-9000*****01"""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) < 6:
        return "+91-XXXXXXXXXX"
    return f"+91-{digits[:4]}*****{digits[-2:]}"


def _append_log(channel, user, complaint_code, subject, body, status="simulated"):
    """Append one line per channel to logs/notifications.log."""
    log_path = current_app.config["LOG_DIR"] / "notifications.log"
    stamp = __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    to = user.email if channel == "email" else _masked(user.phone)
    line = (f"{stamp} | {channel.upper():5s} | to={to} | complaint={complaint_code or '-'} "
            f"| status={status} | subject={subject} | body={body}\n")
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(line)


def send_notification(user, complaint, subject, body):
    """
    Store the message in all channels (in-app + e-mail + SMS) and really
    deliver the remote ones when gateway credentials are configured.
    """
    code = complaint.code if complaint else None
    for channel in CHANNELS:
        if channel == "in_app":
            status = "delivered"
        elif channel == "email":
            status, detail = gateways.send_email(user.email, subject, body)
        else:  # sms - to the user's ACTUAL mobile number when a provider is set
            status, detail = gateways.send_sms(user.phone, f"{subject}: {body}")
        db.session.add(Notification(
            user_id=user.id,
            complaint_id=complaint.id if complaint else None,
            channel=channel,
            subject=subject,
            body=body,
            delivery_status=status,
        ))
        if channel in ("email", "sms"):
            _append_log(channel, user, code, subject, body, status)
            if status in ("sent", "failed"):
                current_app.logger.info("GATEWAY %s -> %s [%s] %s",
                                        channel, user.email, status, detail)


# ---------------------------------------------------------------------------
# Ready-made messages for common events
# ---------------------------------------------------------------------------

def maps_link(lat, lng):
    """One-tap Google Maps link - the standard way to share a location."""
    return f"https://www.google.com/maps?q={lat:.6f},{lng:.6f}"


def notify_submitted(complaint, department_name):
    from app.services.official_referrals import referral_summary
    subject = f"Complaint {complaint.code} registered"
    refs = referral_summary(complaint)
    body = (f"Your {complaint.final_type} complaint {complaint.code} has been registered. "
            f"Priority: {complaint.priority_label}. Routed to: {department_name}. "
            f"Location: {maps_link(complaint.latitude, complaint.longitude)} "
            + (f"Official referral(s): {refs}. " if refs else "")
            + "Track it under My Complaints.")
    send_notification(complaint.citizen, complaint, subject, body)


def notify_duplicate_merged(complaint, parent):
    subject = f"Your report was merged with {parent.code}"
    body = (f"Thanks! Your report matches an existing complaint {parent.code} "
            f"({parent.final_type}) reported nearby. It has been added to that case, "
            f"which now has {parent.report_count} report(s).")
    send_notification(complaint.citizen, complaint, subject, body)


def notify_status_change(complaint, new_status, remark="", extra=None):
    subject = f"Complaint {complaint.code} is now {new_status}"
    body = f"Your complaint {complaint.code} ({complaint.final_type}) status changed to {new_status}."
    if remark:
        body += f" Remarks: {remark}"
    if extra:                      # e.g. forwarded official-referral references
        body += f" {extra}"
    send_notification(complaint.citizen, complaint, subject, body)


# --- time-sensitive noise messages ----------------------------------------

def notify_event_linked(complaint, event, remaining):
    """Citizen learns the CAUSE and HOW LONG the noise will last."""
    subject = f"{complaint.code}: your noise report matches a planned event"
    body = (f"Your noise complaint {complaint.code} matches the registered "
            f"{event.category} '{event.name}'. Permitted until "
            f"{event.end_time.strftime('%d %b, %I:%M %p')} ({remaining}). "
            f"It will be auto-closed at the end time unless the noise continues.")
    send_notification(complaint.citizen, complaint, subject, body)


def notify_event_identified(complaint, event):
    """Retro-active explanation for unexpected noise."""
    subject = f"{complaint.code}: cause of the noise identified"
    body = (f"The noise you reported in {complaint.code} has been identified: "
            f"registered {event.category} '{event.name}'. It ended at "
            f"{event.end_time.strftime('%d %b, %I:%M %p')}. If the noise "
            f"continues, please report again - it will be escalated.")
    send_notification(complaint.citizen, complaint, subject, body)


def notify_event_ended(complaint, event):
    subject = f"{complaint.code}: event ended, complaint auto-closed"
    body = (f"The registered event '{event.name}' linked to your complaint "
            f"{complaint.code} has ended. The complaint is now marked Resolved. "
            f"If the noise continues, please submit a new report - it will be "
            f"treated as a fresh violation and escalated.")
    send_notification(complaint.citizen, complaint, subject, body)


# --- escalation (no-action protection) --------------------------------------

def notify_department_reminder(complaint):
    """Simulated reminder e-mail to the department that owns the complaint."""
    dept = complaint.department
    subject = (f"REMINDER: {complaint.code} ({complaint.priority_label} "
               f"priority) is waiting past its SLA")
    body = (f"Complaint {complaint.code} ({complaint.final_type}) was reported "
            f"{complaint.created_at.strftime('%d %b')} and has not been "
            f"acknowledged. SLA: {__import__('config').Config.SLA_HOURS.get(complaint.priority_label, 168)}h "
            f"for first action. It will be escalated automatically if no "
            f"action is taken. Citizen reminders so far: {complaint.reminder_count}.")
    # store a copy the citizen can also see in notifications
    send_notification(complaint.citizen, complaint, subject, body)
    # and a department copy in the simulated gateway log
    if dept is not None:
        _append_log("email", type("U", (), {"email": dept.email or dept.name.lower().replace(" ", ".") + "@demo.gov.in",
                                            "phone": dept.phone}), complaint.code, subject, body)


def notify_escalated(complaint, level, new_priority):
    """Tell the citizen the case was escalated (and to where)."""
    desk = __import__("config").Config.ESCALATION_DESK_NAME
    if level == 2:
        subject = f"{complaint.code} escalated - priority raised to {new_priority}"
        body = (f"No action was taken on {complaint.code} within the SLA, so "
                f"its priority was automatically raised from "
                f"{complaint.priority_label} to {new_priority} and the "
                f"the Escalation Desk was alerted.")
    else:
        subject = f"{complaint.code} escalated to the {desk}"
        body = (f"Your complaint {complaint.code} received no action within the "
                f"SLA{' (after ' + str(complaint.reminder_count) + ' of your reminders)' if complaint.reminder_count else ''}. "
                f"It has been moved to the {desk}, which will handle it "
                f"directly. You can keep tracking it here.")
    send_notification(complaint.citizen, complaint, subject, body)
