"""
Database models (SQLAlchemy).

Tables:
  User              - citizens and authority staff (hashed passwords)
  Department        - responsible departments (Municipal Corp., PCB, ...)
  Complaint         - one citizen report (photo, description, GPS, AI results,
                      priority breakdown, status, duplicate grouping)
  StatusHistory     - timeline entries (Submitted -> Verified -> ... -> Resolved)
  Notification      - simulated email/SMS/in-app messages
  SensitiveLocation - schools / hospitals / water bodies used for priority
  RoutingRule       - complaint type -> department mapping
  OverrideLog       - audit trail when staff override AI decisions
"""
from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from app import db


def utcnow():
    """Naive UTC timestamp (keeps SQLite storage simple and consistent)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    phone = db.Column(db.String(25), default="")             # for simulated SMS
    role = db.Column(db.String(20), default="citizen")       # citizen | authority
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    # last time this user loaded a page (drives the "new since your last
    # visit" banner that pulls citizens back into the app)
    last_seen_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=utcnow)

    department = db.relationship("Department", backref="staff")
    complaints = db.relationship("Complaint", backref="citizen", lazy="dynamic")

    # --- password helpers (never store plain text) ---
    def set_password(self, raw):
        self.password_hash = generate_password_hash(raw)

    def check_password(self, raw):
        return check_password_hash(self.password_hash, raw)

    @property
    def is_staff(self):
        return self.role == "authority"


def generate_join_code():
    """Random per-department invite code, e.g. 'K7Q2-M9XP'.

    Officers receive this code from their department and enter it at
    /register/authority - it is what keeps the authority portal closed
    to the public.
    """
    import secrets
    import string
    alphabet = string.ascii_uppercase + string.digits
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4))
                    for _ in range(2))


class Department(db.Model):
    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    email = db.Column(db.String(255), default="")
    phone = db.Column(db.String(30), default="")
    # Official invite code: authority accounts can only be created with this
    # code (issued/rotated by the admin) - keeps the portal free of fake
    # "official" signups.
    join_code = db.Column(db.String(20), unique=True)


class Complaint(db.Model):
    __tablename__ = "complaints"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(12), index=True)              # e.g. ENV-00042
    citizen_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    description = db.Column(db.Text, nullable=False)
    photo_filename = db.Column(db.String(255), default="")   # file inside static/uploads
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    # human-readable address reverse-geocoded from the pin (editable by the
    # citizen) - what the UI shows instead of raw coordinates
    address = db.Column(db.String(255), default="")

    # --- AI results ---
    predicted_type = db.Column(db.String(40))                # raw model output
    predicted_confidence = db.Column(db.Float)
    prediction_source = db.Column(db.String(30), default="text")  # text_model / text_rules / image / combined
    final_type = db.Column(db.String(40))                    # what the system uses
    final_confidence = db.Column(db.Float)
    needs_review = db.Column(db.Boolean, default=False)      # both AI parts < 0.5

    # --- Priority breakdown (stored so staff can see "why this priority") ---
    severity_score = db.Column(db.Float)
    location_sensitivity = db.Column(db.Float)
    report_count_factor = db.Column(db.Float)
    text_urgency = db.Column(db.Float)
    priority_score = db.Column(db.Float)
    priority_label = db.Column(db.String(10))                # High / Medium / Low
    matched_keywords = db.Column(db.String(255), default="")

    # --- Duplicate grouping ---
    is_duplicate = db.Column(db.Boolean, default=False)
    parent_id = db.Column(db.Integer, db.ForeignKey("complaints.id"), nullable=True)
    report_count = db.Column(db.Integer, default=1)          # on the parent case

    # --- Planned event (time-sensitive noise) ---
    event_id = db.Column(db.Integer, db.ForeignKey("planned_events.id"), nullable=True)

    # --- Acknowledgement & escalation (no-action protection) ---
    first_action_at = db.Column(db.DateTime, nullable=True)  # staff opened it
    acked_by = db.Column(db.String(120), default="")
    escalation_level = db.Column(db.Integer, default=0)
    # citizen resolution feedback (retention loop): None | confirmed | not_fixed
    resolution_feedback = db.Column(db.String(20))
    resolution_feedback_at = db.Column(db.DateTime)
    # proof-of-resolution: HOW the department fixed it + AFTER photo
    resolution_note = db.Column(db.Text)
    resolution_photo_filename = db.Column(db.String(255), default="")
    # citizen "nudge" pressure: how many times the citizen sent a reminder
    nudge_count = db.Column(db.Integer, default=0)
    last_nudge_at = db.Column(db.DateTime)
    reminder_count = db.Column(db.Integer, default=0)        # citizen nudges
    last_reminder_at = db.Column(db.DateTime, nullable=True)

    # --- Workflow ---
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=True)
    status = db.Column(db.String(20), default="Submitted", index=True)
    ai_override = db.Column(db.Boolean, default=False)       # staff overrode AI
    created_at = db.Column(db.DateTime, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)
    resolved_at = db.Column(db.DateTime, nullable=True)

    # --- Relationships ---
    department = db.relationship("Department", backref="complaints")
    parent = db.relationship("Complaint", remote_side=[id], backref="duplicates")
    history = db.relationship(
        "StatusHistory", backref="complaint", lazy="dynamic",
        cascade="all, delete-orphan", order_by="StatusHistory.created_at",
    )

    @property
    def photo_url(self):
        if self.photo_filename:
            from flask import url_for
            return url_for("static", filename=f"uploads/{self.photo_filename}")
        return None

    @property
    def resolution_photo_url(self):
        if self.resolution_photo_filename:
            from flask import url_for
            return url_for("static", filename=f"uploads/{self.resolution_photo_filename}")
        return None


class StatusHistory(db.Model):
    __tablename__ = "status_history"

    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"), nullable=False)
    status = db.Column(db.String(20), nullable=False)
    remark = db.Column(db.Text, default="")
    changed_by = db.Column(db.String(120), default="system")  # name of staff or "system"
    created_at = db.Column(db.DateTime, default=utcnow)


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"), nullable=True)
    channel = db.Column(db.String(10), nullable=False)       # in_app | email | sms
    subject = db.Column(db.String(200), default="")
    body = db.Column(db.Text, default="")
    # sent | failed | simulated | no_phone | no_email | delivered(in-app)
    delivery_status = db.Column(db.String(20), default="simulated")
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=utcnow)

    user = db.relationship("User", backref="notifications")
    complaint = db.relationship("Complaint", backref="notifications")


class SensitiveLocation(db.Model):
    """Schools / hospitals / water bodies that raise location sensitivity."""
    __tablename__ = "sensitive_locations"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    kind = db.Column(db.String(20), nullable=False)          # school | hospital | water_body
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)


class RoutingRule(db.Model):
    """Maps a complaint type to a department. Admin-editable at runtime."""
    __tablename__ = "routing_rules"

    id = db.Column(db.Integer, primary_key=True)
    complaint_type = db.Column(db.String(40), unique=True, nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=False)
    note = db.Column(db.String(255), default="")

    department = db.relationship("Department")


class OfficialReferral(db.Model):
    """
    Proof trail that a complaint has been registered and referred to the real
    government channels (GBA / KSPCB / Police). One row per agency per
    complaint. The reference (e.g. GBA-ENV-00010) is what the citizen quotes
    on the official portal / helpline; status shows how far the referral went:
      prepared  - referral created at registration (links + reference ready)
      forwarded - department took up the case and the referral was sent/flagged
      acknowledged - agency contact recorded / citizen confirmed follow-up
    """
    __tablename__ = "official_referrals"

    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"),
                             nullable=False, index=True)
    agency = db.Column(db.String(160), nullable=False)
    prefix = db.Column(db.String(10), nullable=False, default="REF")
    reference = db.Column(db.String(40), nullable=False, unique=True)
    portal_url = db.Column(db.String(255), default="")
    helpline = db.Column(db.String(160), default="")
    note = db.Column(db.String(255), default="")
    status = db.Column(db.String(20), default="prepared")
    created_at = db.Column(db.DateTime, default=utcnow)
    forwarded_at = db.Column(db.DateTime)

    complaint = db.relationship("Complaint", backref="official_referrals")


class OverrideLog(db.Model):
    """Audit trail: when authority/admin overrides the AI type or priority."""
    __tablename__ = "override_logs"

    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"), nullable=False)
    staff_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    field = db.Column(db.String(30), nullable=False)         # type | priority | status
    old_value = db.Column(db.String(120))
    new_value = db.Column(db.String(120))
    reason = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=utcnow)

    complaint = db.relationship("Complaint", backref="overrides")
    staff = db.relationship("User", backref="overrides")


class PlannedEvent(db.Model):
    """
    A registered planned event that explains temporary noise
    (festival, procession, public event, construction work...).

    Times are stored in SERVER-LOCAL time (IST on the demo machine) because
    citizens and staff think in local time; this keeps the student project
    simple. A noise complaint that falls inside the event's radius AND time
    window is linked to the event so the citizen can be told the cause and
    how long the noise is expected to last.
    """
    __tablename__ = "planned_events"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(30), nullable=False)      # festival | procession | ...
    notes = db.Column(db.Text, default="")
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    radius_m = db.Column(db.Integer, default=500)
    start_time = db.Column(db.DateTime, nullable=False)      # local time
    end_time = db.Column(db.DateTime, nullable=False)        # local time
    created_by = db.Column(db.String(120), default="system")
    created_at = db.Column(db.DateTime, default=utcnow)
    swept = db.Column(db.Boolean, default=False)             # end-of-event sweep done

    complaints = db.relationship("Complaint", backref="event")
