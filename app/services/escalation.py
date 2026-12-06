"""
Escalation ladder - what happens when the authority does NOTHING.

Real grievance systems (e.g. CPGRAMS) escalate unattended complaints
automatically. This module implements the same idea:

  Acknowledgement = a staff member OPENED the complaint (first_action_at).
  While a complaint is still "Submitted" and unacknowledged:

    after 1x SLA  -> level 1: reminder notification to the department
    after 2x SLA  -> level 2: priority bumped one step (audited) + dept told
    after 3x SLA  -> level 3: case moved to the Escalation Desk department

  Citizens can hurry this up with the "Remind" button (1 per 48 h):
    after REMINDER_LIMIT reminders the case jumps straight to level 3.

SLA hours come from config.SLA_HOURS per priority (High 24, Medium 72, Low 168).
The sweep is a lazy cron - it runs when staff open the dashboards.

Delivery guarantee (100%): complaints that match no routing rule are assigned
a fallback department (config.FALLBACK_DEPARTMENT_NAME) so every complaint
always has an owner.
"""
from datetime import datetime, timedelta

from sqlalchemy.orm import joinedload

from config import Config


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def sla_deadline(complaint):
    """When the FIRST staff action was due (created + SLA hours)."""
    hours = Config.SLA_HOURS.get(complaint.priority_label or "Low", 168)
    return complaint.created_at + timedelta(hours=hours)


def is_unacknowledged(complaint):
    return complaint.first_action_at is None and complaint.status == "Submitted"


def is_overdue(complaint, now=None):
    """SLA for the first action has passed and nobody looked at it yet."""
    if not is_unacknowledged(complaint):
        return False
    return (now or datetime.now()) > sla_deadline(complaint)


def level_for_elapsed(complaint, now=None):
    """Escalation level (1..3) implied by how long the complaint was ignored.
    L1 after 1x SLA hours, L2 after 2x, L3 after 3x (measured from creation)."""
    if not is_unacknowledged(complaint):
        return 0
    now = now or datetime.now()
    sla = timedelta(hours=Config.SLA_HOURS.get(complaint.priority_label or "Low",
                                               168))
    elapsed = now - complaint.created_at
    if elapsed >= 3 * sla:
        return 3
    if elapsed >= 2 * sla:
        return 2
    if elapsed > sla:
        return 1
    return 0


def fallback_department(session):
    """Never leave a complaint without an owner (100% delivery guarantee)."""
    from app.models import Department
    dept = Department.query.filter_by(
        name=Config.FALLBACK_DEPARTMENT_NAME).first()
    if dept is None:
        dept = Department.query.first()          # whatever exists
    return dept


def _bump_priority(complaint):
    """Raise the priority one step (Low->Medium->High) and audit the change."""
    from app.models import OverrideLog
    order = ["Low", "Medium", "High"]
    old = complaint.priority_label or "Low"
    new = order[min(order.index(old) + 1, 2)]
    if new != old:
        complaint.priority_label = new
        complaint.ai_override = True
        db = _db()
        db.session.add(OverrideLog(
            complaint_id=complaint.id, staff_id=_system_staff_id(),
            field="priority", old_value=old, new_value=new,
            reason="auto-escalation: authority did not act within SLA"))
    return old, new


def _system_staff_id():
    """System actions (auto priority bumps) are attributed to the first
    authority account, falling back to user id 1."""
    from app.models import User
    staff = User.query.filter_by(role="authority").first()
    return staff.id if staff else 1


def _db():
    from app import db
    return db


# ---------------------------------------------------------------------------
# the sweep (lazy cron)
# ---------------------------------------------------------------------------

def run_escalation_sweep():
    """
    Advance every ignored complaint up the ladder.
    Returns a summary dict for flash messages.
    """
    from app import db
    from app.models import Complaint, Department, StatusHistory, utcnow
    from app.services import notifications as notif_service

    now = datetime.now()
    summary = {"reminded": 0, "bumped": 0, "moved": 0}

    desk = Department.query.filter_by(name=Config.ESCALATION_DESK_NAME).first()
    pending = (Complaint.query
               .options(joinedload(Complaint.citizen),
                        joinedload(Complaint.department))
               .filter(Complaint.status == "Submitted",
                       Complaint.is_duplicate.is_(False),
                       Complaint.first_action_at.is_(None),
                       Complaint.escalation_level < 3)
               .all())

    for c in pending:
        target = level_for_elapsed(c, now)
        if c.reminder_count >= Config.REMINDER_LIMIT:
            target = max(target, 3)
        if target <= c.escalation_level:
            continue

        # ---- level 1: department reminder -------------------------------
        if target >= 1 and c.escalation_level < 1:
            notif_service.notify_department_reminder(c)
            summary["reminded"] += 1

        # ---- level 2: priority bump + department alert -------------------
        if target >= 2 and c.escalation_level < 2:
            order = ["Low", "Medium", "High"]
            new_p = order[min(order.index(c.priority_label or "Low") + 1, 2)]
            notif_service.notify_escalated(c, 2, new_p)   # message: old -> new
            _bump_priority(c)
            summary["bumped"] += 1

        # ---- level 3: move to the Escalation Desk ------------------------
        if target >= 3 and c.escalation_level < 3:
            if desk is None:
                desk = Department(name=Config.ESCALATION_DESK_NAME,
                                  email="escalations@demo.gov.in")
                db.session.add(desk)
                db.session.flush()
            c.department = desk
            db.session.add(StatusHistory(
                complaint_id=c.id, status="Submitted", changed_by="system",
                remark=f"Escalated to {desk.name}: the responsible department "
                       f"did not act within the SLA"
                       f"{' or after ' + str(c.reminder_count) + ' citizen reminders' if c.reminder_count else ''}."))
            notif_service.notify_escalated(c, 3, None)
            summary["moved"] += 1

        c.escalation_level = target

    db.session.commit()
    return summary
