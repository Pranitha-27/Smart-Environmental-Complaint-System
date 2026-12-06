"""
Tests for the no-action escalation ladder:

  SLA levels -> L1 department reminder, L2 priority bump (audited),
  L3 move to the Escalation Desk; citizen reminders (cooldown, limit);
  the 100% delivery fallback department.
"""
from datetime import datetime, timedelta
from types import SimpleNamespace

from app import db
from app.models import (
    Complaint, Department, Notification, OverrideLog, RoutingRule,
    StatusHistory, User,
)
from app.services import escalation as esc
from config import Config

NOW = datetime(2026, 10, 13, 12, 0, 0)


def ignored_complaint(created_days_ago, priority="High"):
    """A duck-typed 'Submitted, never opened' complaint for pure functions."""
    created = NOW - timedelta(days=created_days_ago)
    return SimpleNamespace(
        priority_label=priority, status="Submitted", first_action_at=None,
        created_at=created,
    )


def make_complaint(citizen, days_ago=0, priority="High", ctype="Sewage Overflow",
                   status="Submitted"):
    c = Complaint(
        citizen_id=citizen.id, description="ignored complaint test",
        latitude=12.97, longitude=77.59, final_type=ctype,
        final_confidence=0.9, prediction_source="text_model", status=status,
        priority_label=priority, department_id=None, report_count=1,
        created_at=datetime.utcnow() - timedelta(days=days_ago))
    db.session.add(c)
    db.session.flush()
    c.code = f"ENV-{c.id:05d}"
    db.session.add(StatusHistory(complaint_id=c.id, status="Submitted",
                                 changed_by="system"))
    db.session.commit()
    return c


def make_user(email="e@t.in"):
    u = User(name="Esc Citizen", email=email, role="citizen")
    u.set_password("Pass@123")
    db.session.add(u)
    db.session.commit()
    return u


def login(client, email):
    return client.post("/login", data={"email": email, "password": "Pass@123"})


# ---------------------------------------------------------------------------
# pure level computation
# ---------------------------------------------------------------------------

def test_level_zero_while_within_sla():
    assert esc.level_for_elapsed(ignored_complaint(0.5), NOW) == 0


def test_level_progression_for_high_priority():
    # High SLA = 24 h -> L1 after 1 day, L2 after 2, L3 after 3
    assert esc.level_for_elapsed(ignored_complaint(1.5), NOW) == 1
    assert esc.level_for_elapsed(ignored_complaint(2.5), NOW) == 2
    assert esc.level_for_elapsed(ignored_complaint(3.5), NOW) == 3


def test_low_priority_has_longer_sla():
    # Low SLA = 168 h (7 days): 5 days -> nothing yet
    assert esc.level_for_elapsed(ignored_complaint(5, priority="Low"), NOW) == 0
    # 8 days -> first level only
    assert esc.level_for_elapsed(ignored_complaint(8, priority="Low"), NOW) == 1


def test_acknowledged_complaints_never_escalate():
    c = ignored_complaint(5)
    c.first_action_at = NOW - timedelta(days=1)      # staff opened it
    assert esc.level_for_elapsed(c, NOW) == 0
    assert not esc.is_overdue(c, NOW)


# ---------------------------------------------------------------------------
# sweep behaviour (database)
# ---------------------------------------------------------------------------

def test_sweep_l1_reminds_department(app):
    with app.app_context():
        cit = make_user("l1@t.in")
        c = make_complaint(cit, days_ago=1.2, priority="High")  # 1x SLA, not 2x
        cid = c.id

    with app.app_context():
        summary = esc.run_escalation_sweep()
        assert summary["reminded"] >= 1
        c2 = db.session.get(Complaint, cid)
        assert c2.escalation_level == 1
        assert c2.priority_label == "High"          # L1 does not bump priority
        notes = Notification.query.filter_by(complaint_id=cid).all()
        assert any("REMINDER" in n.subject for n in notes)


def test_sweep_l2_bumps_priority_and_audits(app):
    with app.app_context():
        cit = make_user("l2@t.in")
        c = make_complaint(cit, days_ago=2, priority="Medium")  # 2x SLA = 6 d
        db.session.update = None
        # force the complaint to be old enough for level 2 (Medium SLA=72h)
        c.created_at = datetime.utcnow() - timedelta(days=7)
        db.session.commit()
        cid, old_prio = c.id, c.priority_label

    with app.app_context():
        esc.run_escalation_sweep()
        c2 = db.session.get(Complaint, cid)
        assert c2.escalation_level == 2
        assert c2.priority_label == "High"          # bumped one step
        log = OverrideLog.query.filter_by(complaint_id=cid,
                                          field="priority").first()
        assert log is not None and "auto-escalation" in log.reason


def test_sweep_l3_moves_to_escalation_desk(app):
    with app.app_context():
        cit = make_user("l3@t.in")
        c = make_complaint(cit, days_ago=4, priority="High")   # > 3x SLA
        cid = c.id

    with app.app_context():
        summary = esc.run_escalation_sweep()
        assert summary["moved"] >= 1
        c2 = db.session.get(Complaint, cid)
        assert c2.escalation_level == 3
        assert c2.department.name == Config.ESCALATION_DESK_NAME
        assert any("Escalated to" in h.remark for h in c2.history if h.remark)
        notes = Notification.query.filter_by(complaint_id=cid).all()
        assert any("Escalation Desk" in n.subject for n in notes)


def test_sweep_does_not_touch_acknowledged_or_handled(app):
    with app.app_context():
        cit = make_user("ack@t.in")
        c = make_complaint(cit, days_ago=5, priority="High")
        c.first_action_at = datetime.utcnow()          # staff opened it
        db.session.commit()
        cid = c.id

    with app.app_context():
        esc.run_escalation_sweep()
        c2 = db.session.get(Complaint, cid)
        assert c2.escalation_level == 0 and c2.status == "Submitted"


# ---------------------------------------------------------------------------
# citizen reminders
# ---------------------------------------------------------------------------

def test_reminder_flow_escalates_at_limit(app):
    with app.app_context():
        cit = make_user("rem@t.in")
        c = make_complaint(cit, days_ago=1, priority="High")
        cid = c.id

    client = app.test_client()
    login(client, "rem@t.in")
    for i in range(Config.REMINDER_LIMIT):
        r = client.post(f"/complaint/{cid}/remind", follow_redirects=True)
        assert r.status_code == 200
        if i < Config.REMINDER_LIMIT - 1:              # bypass the 48h cooldown
            with app.app_context():
                c2 = db.session.get(Complaint, cid)
                c2.last_reminder_at = datetime.utcnow() - timedelta(hours=49)
                db.session.commit()

    with app.app_context():
        c3 = db.session.get(Complaint, cid)
        assert c3.reminder_count == Config.REMINDER_LIMIT
        assert c3.escalation_level == 3                # forced escalation
        assert c3.department.name == Config.ESCALATION_DESK_NAME


def test_reminder_cooldown_blocks_spam(app):
    with app.app_context():
        cit = make_user("cool@t.in")
        c = make_complaint(cit, days_ago=1, priority="High")
        cid = c.id

    client = app.test_client()
    login(client, "cool@t.in")
    client.post(f"/complaint/{cid}/remind", follow_redirects=True)
    client.post(f"/complaint/{cid}/remind", follow_redirects=True)  # too soon
    with app.app_context():
        assert db.session.get(Complaint, cid).reminder_count == 1


def test_cannot_remind_someone_elses_complaint(app):
    with app.app_context():
        cit = make_user("mine@t.in")
        other = make_user("other@t.in")
        c = make_complaint(other, days_ago=1, priority="High")
        cid = c.id

    client = app.test_client()
    login(client, "mine@t.in")
    r = client.post(f"/complaint/{cid}/remind", follow_redirects=True)
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# 100% delivery guarantee
# ---------------------------------------------------------------------------

def test_fallback_department_guarantees_owner(app):
    """No routing rules at all -> the fallback department still owns it."""
    with app.app_context():
        db.session.add(Department(name=Config.FALLBACK_DEPARTMENT_NAME))
        make_user("fb@t.in")
        db.session.commit()

    client = app.test_client()
    login(client, "fb@t.in")
    r = client.post("/submit", data={
        "description": "Garbage dumped on the road corner near the park, "
                       "very bad smell for one week",
        "latitude": "12.9600", "longitude": "77.6100",
    }, follow_redirects=True)
    assert r.status_code == 200
    with app.app_context():
        c = Complaint.query.order_by(Complaint.id.desc()).first()
        assert c.department is not None                        # ALWAYS owned
        assert c.department.name == Config.FALLBACK_DEPARTMENT_NAME
