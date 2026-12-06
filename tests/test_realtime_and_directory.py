"""
Tests for:
  * the live-update JSON feed (real-time citizen updates)
  * the authority directory on the home page
  * the responsible department shown on My Complaints cards
  * every authority reaching their OWN dashboard
"""
import re

from app import db
from app.models import Complaint, Department, StatusHistory, User


def make_user(name, email, role, department_id=None):
    u = User(name=name, email=email, role=role, department_id=department_id)
    u.set_password("Pass@123")
    db.session.add(u)
    db.session.commit()
    return u


def make_complaint(citizen, department_id, lat=12.9815, lng=77.6220):
    c = Complaint(citizen_id=citizen.id, description="garbage on the corner",
                  latitude=lat, longitude=lng, final_type="Waste Dumping",
                  final_confidence=0.9, prediction_source="text_model",
                  status="Submitted", priority_label="Medium",
                  department_id=department_id, report_count=1)
    db.session.add(c)
    db.session.flush()
    c.code = f"ENV-{c.id:05d}"
    db.session.add(StatusHistory(complaint_id=c.id, status="Submitted",
                                 changed_by="system"))
    db.session.commit()
    return c


def login(client, email):
    return client.post("/login", data={"email": email, "password": "Pass@123"})


# ---------------------------------------------------------------------------
# live updates feed
# ---------------------------------------------------------------------------

def test_updates_feed_owner_ok_and_shows_history(app):
    with app.app_context():
        cit = make_user("Own", "ow@t.in", "citizen")
        c = make_complaint(cit, None)
        cid, code = c.id, c.code

    client = app.test_client()
    login(client, "ow@t.in")
    r = client.get(f"/complaint/{cid}/updates")
    assert r.status_code == 200
    data = r.get_json()
    assert data["code"] == code
    assert data["status"] == "Submitted"
    assert data["latest_id"] > 0
    assert any(e["status"] == "Submitted" for e in data["entries"])
    assert "notifications" in data


def test_updates_feed_blocked_for_strangers(app):
    with app.app_context():
        owner = make_user("O2", "ow2@t.in", "citizen")
        stranger = make_user("S2", "st2@t.in", "citizen")
        c = make_complaint(owner, None)
        cid = c.id

    client = app.test_client()
    login(client, "st2@t.in")
    assert client.get(f"/complaint/{cid}/updates").status_code == 403


def test_status_change_appears_in_feed(app):
    """The authority updates the status -> the feed the citizen polls
    immediately reflects it (this is what the live panel renders)."""
    with app.app_context():
        cit = make_user("O3", "ow3@t.in", "citizen")
        mcc = Department(name="Municipal Corporation")
        db.session.add(mcc)
        db.session.commit()
        c = make_complaint(cit, mcc.id)
        cid = c.id

    with app.app_context():
        from app.models import utcnow
        c2 = db.session.get(Complaint, cid)
        c2.status = "In Progress"
        db.session.add(StatusHistory(complaint_id=cid, status="In Progress",
                                     remark="Field team assigned",
                                     changed_by="Meena Rao"))
        db.session.commit()

    client = app.test_client()
    login(client, "ow3@t.in")
    data = client.get(f"/complaint/{cid}/updates").get_json()
    assert data["status"] == "In Progress"
    assert data["department"] == "Municipal Corporation"
    last = data["entries"][-1]
    assert last["status"] == "In Progress" and last["by"] == "Meena Rao"
    assert any("Field team" in e["remark"] for e in data["entries"])


# ---------------------------------------------------------------------------
# home page authority directory + my-complaints department badge
# ---------------------------------------------------------------------------

def test_home_page_shows_authority_directory(app):
    """Users can see which authority is responsible for each complaint type
    directly on the home page."""
    client = app.test_client()
    html = client.get("/").get_data(as_text=True)
    assert "responsible" in html.lower()
    assert "Waste Dumping" in html and "Municipal Corporation" in html
    assert "Pollution Control Board" in html


def test_home_directory_prefers_db_rules(app):
    with app.app_context():
        dept = Department(name="Lake Restoration Cell")
        db.session.add(dept)
        db.session.commit()
        from app.models import RoutingRule
        db.session.add(RoutingRule(complaint_type="Water Pollution",
                                   department_id=dept.id))
        db.session.commit()

    client = app.test_client()
    html = client.get("/").get_data(as_text=True)
    assert "Lake Restoration Cell" in html          # DB rule wins on the page


def test_my_complaints_show_responsible_department(app):
    with app.app_context():
        cit = make_user("O4", "ow4@t.in", "citizen")
        mcc = Department(name="Municipal Corporation")
        db.session.add(mcc)
        db.session.commit()
        c = make_complaint(cit, mcc.id)
        cid = c.id

    client = app.test_client()
    login(client, "ow4@t.in")
    html = client.get("/my-complaints").get_data(as_text=True)
    assert "Municipal Corporation" in html          # badge on the card


# ---------------------------------------------------------------------------
# each authority reaches its OWN dashboard
# ---------------------------------------------------------------------------

def test_each_authority_sees_own_dashboard(app):
    with app.app_context():
        mcc = Department(name="Municipal Corporation")
        pcb = Department(name="Pollution Control Board")
        db.session.add_all([mcc, pcb])
        db.session.commit()
        cit = make_user("O5", "ow5@t.in", "citizen")
        make_user("MCC Officer", "mcc@t.in", "authority", mcc.id)
        make_user("PCB Officer", "pcb@t.in", "authority", pcb.id)
        c_mcc = make_complaint(cit, mcc.id)
        c_pcb = make_complaint(cit, pcb.id)
        mcc_code, pcb_code = c_mcc.code, c_pcb.code

    # the MCC officer lands on a working, scoped dashboard
    client = app.test_client()
    login(client, "mcc@t.in")
    r = client.get("/authority/")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert mcc_code in html and pcb_code not in html

    # ...and the PCB officer on theirs
    client2 = app.test_client()
    login(client2, "pcb@t.in")
    html2 = client2.get("/authority/").get_data(as_text=True)
    assert pcb_code in html2 and mcc_code not in html2
