"""Tests for the authority module: access control, department scoping,
status updates with citizen notifications, and logged AI overrides.

Pattern used everywhere: short app contexts. Data is created inside one
context (needed IDs are captured as plain values), requests run OUTSIDE any
app context (so each request pushes a fresh one), and assertions re-enter a
fresh context.
"""
from app import db
from app.models import Complaint, Notification, OverrideLog, StatusHistory, User
from config import Config


# ---------------------------------------------------------------------------
# helpers (must be called inside an app context)
# ---------------------------------------------------------------------------

def make_user(name, email, role, department_id=None):
    u = User(name=name, email=email, role=role, department_id=department_id)
    u.set_password("Pass@123")
    db.session.add(u)
    db.session.commit()
    return u


def make_complaint(citizen, final_type, department_id, priority="High",
                   score=0.8, lat=12.97, lng=77.59):
    c = Complaint(
        citizen_id=citizen.id, description="A test complaint description",
        latitude=lat, longitude=lng, final_type=final_type, final_confidence=0.9,
        prediction_source="text_model", status="Submitted", priority_label=priority,
        priority_score=score, department_id=department_id, report_count=1,
        severity_score=0.8, location_sensitivity=0.5, report_count_factor=0.0,
        text_urgency=0.0,
    )
    db.session.add(c)
    db.session.flush()
    c.code = f"ENV-{c.id:05d}"
    db.session.add(StatusHistory(complaint_id=c.id, status="Submitted",
                                 changed_by="system"))
    db.session.commit()
    return c


def make_departments():
    from app.models import Department
    mcc = Department(name="Municipal Corporation")
    pcb = Department(name="Pollution Control Board")
    db.session.add_all([mcc, pcb])
    db.session.commit()
    return mcc, pcb


def login(client, email):
    return client.post("/login", data={"email": email, "password": "Pass@123"})


# ---------------------------------------------------------------------------
# tests
# ---------------------------------------------------------------------------

def test_anonymous_is_redirected(app):
    r = app.test_client().get("/authority/")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_citizen_gets_403(app):
    with app.app_context():
        make_user("Cit", "c@t.in", "citizen")
    client = app.test_client()
    login(client, "c@t.in")
    assert client.get("/authority/").status_code == 403


def test_authority_sees_only_own_department(app):
    with app.app_context():
        mcc, pcb = make_departments()
        citizen = make_user("Cit", "c2@t.in", "citizen")
        make_user("MCC Staff", "mcc@t.in", "authority", mcc.id)
        make_user("PCB Staff", "pcb@t.in", "authority", pcb.id)
        c_mcc = make_complaint(citizen, "Waste Dumping", mcc.id)
        c_pcb = make_complaint(citizen, "Air Pollution", pcb.id)
        mcc_code, pcb_code = c_mcc.code, c_pcb.code

    client = app.test_client()
    login(client, "mcc@t.in")
    html = client.get("/authority/").get_data(as_text=True)
    assert mcc_code in html and pcb_code not in html

    client2 = app.test_client()
    login(client2, "pcb@t.in")
    html2 = client2.get("/authority/").get_data(as_text=True)
    assert pcb_code in html2 and mcc_code not in html2



def test_dashboard_sorted_by_priority(app):
    with app.app_context():
        mcc, _ = make_departments()
        citizen = make_user("Cit", "c4@t.in", "citizen")
        make_user("MCC Staff", "mcc2@t.in", "authority", mcc.id)
        low = make_complaint(citizen, "Waste Dumping", mcc.id, priority="Low", score=0.2)
        high = make_complaint(citizen, "Sewage Overflow", mcc.id, priority="High", score=0.9)
        low_code, high_code = low.code, high.code

    client = app.test_client()
    login(client, "mcc2@t.in")
    html = client.get("/authority/").get_data(as_text=True)
    assert html.find(high_code) < html.find(low_code)   # high priority first


def test_status_update_notifies_citizen(app):
    with app.app_context():
        mcc, _ = make_departments()
        citizen = make_user("Cit", "c5@t.in", "citizen")
        make_user("MCC Staff", "mcc3@t.in", "authority", mcc.id)
        c = make_complaint(citizen, "Waste Dumping", mcc.id)
        cid = c.id

    client = app.test_client()
    login(client, "mcc3@t.in")
    r = client.post(f"/authority/complaint/{cid}/status",
                    data={"status": "In Progress", "remark": "Team assigned"},
                    follow_redirects=True)
    assert r.status_code == 200

    with app.app_context():
        c2 = db.session.get(Complaint, cid)
        assert c2.status == "In Progress"
        hist = StatusHistory.query.filter_by(complaint_id=cid).all()
        assert hist[-1].status == "In Progress" and hist[-1].remark == "Team assigned"
        notes = Notification.query.filter_by(complaint_id=cid).all()
        assert any("In Progress" in n.subject for n in notes)
        assert sum(1 for n in notes if n.channel == "sms") >= 1


def test_resolve_sets_resolved_at(app):
    with app.app_context():
        mcc, _ = make_departments()
        citizen = make_user("Cit", "c6@t.in", "citizen")
        make_user("MCC Staff", "mcc4@t.in", "authority", mcc.id)
        c = make_complaint(citizen, "Waste Dumping", mcc.id)
        cid = c.id

    client = app.test_client()
    login(client, "mcc4@t.in")
    client.post(f"/authority/complaint/{cid}/status",
                data={"status": "Resolved", "remark": "Cleaned",
                      "resolution_note": "Site cleared and disinfected by the crew."})
    with app.app_context():
        assert db.session.get(Complaint, cid).resolved_at is not None


def test_override_type_reroutes_and_logs(app):
    with app.app_context():
        mcc, pcb = make_departments()
        from app.models import RoutingRule
        db.session.add(RoutingRule(complaint_type="Waste Dumping", department_id=mcc.id))
        db.session.add(RoutingRule(complaint_type="Water Pollution", department_id=pcb.id))
        citizen = make_user("Cit", "c7@t.in", "citizen")
        make_user("MCC Staff", "mcc5@t.in", "authority", mcc.id)
        c = make_complaint(citizen, "Waste Dumping", mcc.id, priority="Medium")
        cid, pcb_id = c.id, pcb.id

    client = app.test_client()
    login(client, "mcc5@t.in")
    r = client.post(f"/authority/complaint/{cid}/override",
                    data={"type": "Water Pollution", "priority": "High",
                          "reason": "Image shows lake foaming"},
                    follow_redirects=True)
    assert r.status_code == 200

    with app.app_context():
        c2 = db.session.get(Complaint, cid)
        assert c2.final_type == "Water Pollution"
        assert c2.department_id == pcb_id          # re-routed automatically
        assert c2.ai_override is True
        logs = OverrideLog.query.filter_by(complaint_id=cid).all()
        assert {l.field for l in logs} == {"type", "priority"}
        assert logs[0].reason == "Image shows lake foaming"
