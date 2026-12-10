"""
Proof-of-resolution + citizen nudge pressure:

  * marking Resolved REQUIRES a "how was it fixed" note (rejected otherwise)
  * the note + optional AFTER photo are stored and shown on the citizen page
    and the PUBLIC track receipt (before/after proof)
  * the citizen can send reminder nudges to the department (48 h cooldown)
    - officers are notified, the timeline records it, misuse is rate-limited
"""
import io

from app import db
from app.models import Complaint, Department, Notification, StatusHistory, User


def make_user(email, role="citizen", department_id=None):
    u = User(name=f"T {email.split('@')[0]}", email=email, role=role,
             department_id=department_id)
    u.set_password("Pass@123")
    db.session.add(u)
    db.session.commit()
    return u


def login(client, email):
    return client.post("/login", data={"email": email, "password": "Pass@123"})


def make_complaint(email="pr1@t.in", status="In Progress"):
    cit = make_user(email)
    c = Complaint(citizen_id=cit.id, description="garbage pile near the school gate",
                  latitude=12.97, longitude=77.62, final_type="Waste Dumping",
                  final_confidence=0.91, prediction_source="text_model",
                  status=status, priority_label="High", report_count=1)
    db.session.add(c)
    db.session.flush()
    c.code = f"ENV-{c.id:05d}"
    db.session.add(StatusHistory(complaint_id=c.id, status="Submitted",
                                 changed_by="system"))
    db.session.commit()
    return c


def png_bytes():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (60, 40), (20, 120, 60)).save(buf, "PNG")
    buf.seek(0)
    return buf


def test_resolve_requires_how_note(app):
    with app.app_context():
        make_complaint("r1@t.in", status="In Progress")
        d = Department(name="Res Dept 1")
        db.session.add(d)
        db.session.commit()
        make_user("off1@t.in", role="authority", department_id=d.id)
        cid = Complaint.query.order_by(Complaint.id.desc()).first().id
        did = d.id
    with app.app_context():
        Complaint.query.order_by(Complaint.id.desc()).first().department_id = did
        db.session.commit()
    client = app.test_client()
    login(client, "off1@t.in")

    # no note -> rejected, status unchanged
    r = client.post(f"/authority/complaint/{cid}/status",
                    data={"status": "Resolved", "remark": "done"},
                    follow_redirects=True)
    html = r.get_data(as_text=True)
    with app.app_context():
        c = db.session.get(Complaint, cid)
        assert c.status == "In Progress" and not c.resolution_note
    assert "describe HOW the problem was fixed" in html

    # short note -> rejected too
    r = client.post(f"/authority/complaint/{cid}/status",
                    data={"status": "Resolved", "remark": "done",
                          "resolution_note": "ok"},
                    follow_redirects=True)
    with app.app_context():
        assert db.session.get(Complaint, cid).status == "In Progress"


def test_resolve_stores_note_and_photo_and_shows_publicly(app):
    with app.app_context():
        make_complaint("r2@t.in", status="Verified")
        d = Department(name="Res Dept 2")
        db.session.add(d)
        db.session.commit()
        make_user("off2@t.in", role="authority", department_id=d.id)
        c = Complaint.query.order_by(Complaint.id.desc()).first()
        c.department_id = d.id
        # give it a BEFORE photo reference (simulated existing upload)
        c.photo_filename = ""
        db.session.commit()
        cid, code = c.id, c.code

    officer = app.test_client()
    login(officer, "off2@t.in")
    r = officer.post(f"/authority/complaint/{cid}/status",
                     data={"status": "Resolved", "remark": "site cleared",
                           "resolution_note": "Two truckloads of waste cleared, "
                           "drain jetted and disinfectant sprayed; site "
                           "re-inspected after two days.",
                           "resolution_photo": (png_bytes(), "after.png")},
                     content_type="multipart/form-data",
                     follow_redirects=True)
    assert r.status_code == 200

    with app.app_context():
        c = db.session.get(Complaint, cid)
        assert c.status == "Resolved"
        assert "truckloads" in (c.resolution_note or "")
        assert c.resolution_photo_filename          # saved + re-encoded .jpg
        assert c.resolution_photo_filename.endswith(".jpg")

    # citizen page shows the resolution note
    cit = app.test_client()
    login(cit, "r2@t.in")
    html = cit.get(f"/complaint/{cid}").get_data(as_text=True)
    assert "How it was resolved" in html and "truckloads" in html
    assert "AFTER" in html

    # PUBLIC track receipt shows note + before/after block (QR opens this)
    pub = app.test_client()
    html = pub.get(f"/track/{code}").get_data(as_text=True)
    assert "How it was fixed" in html and "truckloads" in html
    assert "proof of resolution" in html.lower()
    assert "url_for" not in html


def test_citizen_nudge_notifies_officers_and_is_rate_limited(app):
    with app.app_context():
        make_complaint("r3@t.in", status="Submitted")
        d = Department(name="Res Dept 3")
        db.session.add(d)
        db.session.commit()
        make_user("off3@t.in", role="authority", department_id=d.id)
        c = Complaint.query.order_by(Complaint.id.desc()).first()
        c.department_id = d.id
        db.session.commit()
        cid, did = c.id, d.id

    cit = app.test_client()
    login(cit, "r3@t.in")

    # nudge #1 works and notifies the officer
    r = cit.post(f"/complaint/{cid}/nudge", follow_redirects=True)
    html = r.get_data(as_text=True)
    with app.app_context():
        c = db.session.get(Complaint, cid)
        assert c.nudge_count == 1 and c.last_nudge_at is not None
        officer = User.query.filter_by(email="off3@t.in").first()
        notes = Notification.query.filter_by(user_id=officer.id).all()
        assert any("citizen reminder #1" in n.subject for n in notes)
        hist = (StatusHistory.query.filter_by(complaint_id=cid)
                .order_by(StatusHistory.id.desc()).first())
        assert "nudge #1" in hist.remark

    # immediate nudge #2 is blocked by the 48 h cooldown
    r2 = cit.post(f"/complaint/{cid}/nudge", follow_redirects=True)
    with app.app_context():
        assert db.session.get(Complaint, cid).nudge_count == 1

    # after the cooldown window it works again
    from datetime import timedelta
    with app.app_context():
        c = db.session.get(Complaint, cid)
        c.last_nudge_at = c.last_nudge_at - timedelta(hours=49)
        db.session.commit()
    cit.post(f"/complaint/{cid}/nudge", follow_redirects=True)
    with app.app_context():
        assert db.session.get(Complaint, cid).nudge_count == 2


def test_nudge_owner_only_and_open_only(app):
    with app.app_context():
        make_complaint("r4@t.in", status="Submitted")
        make_user("other4@t.in")
        make_user("off4@t.in", role="authority")
        cid = Complaint.query.order_by(Complaint.id.desc()).first().id
        did = None
    client = app.test_client()
    login(client, "other4@t.in")
    assert client.post(f"/complaint/{cid}/nudge").status_code == 403

    # resolved complaints cannot be nudged
    with app.app_context():
        c = db.session.get(Complaint, cid)
        c.status = "Resolved"
        db.session.commit()
    owner = app.test_client()
    login(owner, "r4@t.in")
    r = owner.post(f"/complaint/{cid}/nudge", follow_redirects=True)
    assert "while the complaint is still open" in r.get_data(as_text=True)


def test_nudge_badge_visible_on_officer_form(app):
    with app.app_context():
        make_complaint("r5@t.in", status="Submitted")
        d = Department(name="Res Dept 5")
        db.session.add(d)
        db.session.commit()
        make_user("off5@t.in", role="authority", department_id=d.id)
        c = Complaint.query.order_by(Complaint.id.desc()).first()
        c.department_id = d.id
        c.nudge_count = 3
        db.session.commit()
        cid = c.id
    officer = app.test_client()
    login(officer, "off5@t.in")
    html = officer.get(f"/authority/complaint/{cid}").get_data(as_text=True)
    assert "3</b> reminder" in html
    assert "resolution_note" in html and "How was it fixed?" in html
