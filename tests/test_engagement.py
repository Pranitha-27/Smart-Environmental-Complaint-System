"""
Engagement & retention: impact points, badges, resolution feedback loop,
"new since your last visit" banner, quick-report prefill.
"""
from app import db
from app.models import Complaint, Department, Notification, StatusHistory, User
from app.services import engagement


def make_user(email, role="citizen", department_id=None):
    u = User(name=f"Test {email.split('@')[0]}", email=email, role=role,
             department_id=department_id)
    u.set_password("Pass@123")
    db.session.add(u)
    db.session.commit()
    return u


def login(client, email):
    return client.post("/login", data={"email": email, "password": "Pass@123"})


def submit(client, description, lat="12.9800", lng="77.6100"):
    return client.post("/submit", data={
        "description": description, "latitude": lat, "longitude": lng,
    }, follow_redirects=True)


def latest():
    return Complaint.query.order_by(Complaint.id.desc()).first()


def test_points_and_badges_after_first_report(app):
    with app.app_context():
        u = make_user("e1@t.in")
        s = engagement.citizen_stats(u.id)
        assert s["filed"] == 0 and engagement.points_for(s) == 0
        db.session.remove()

    client = app.test_client()
    login(client, "e1@t.in")
    submit(client, "Garbage dumped near the playground every evening")

    with app.app_context():
        u = User.query.filter_by(email="e1@t.in").first()
        profile = engagement.impact_profile(u)
        assert profile["points"] == engagement.POINTS_SUBMIT
        earned = {b["name"] for b in profile["badges"] if b["earned"]}
        assert "First Report" in earned
        assert profile["rank"][0] >= 1


def test_duplicate_report_gives_points_too(app):
    with app.app_context():
        make_user("e2a@t.in")
        make_user("e2b@t.in")
    c1 = app.test_client(); login(c1, "e2a@t.in")
    submit(c1, "Overflowing garbage bin near the market road daily", "12.9700", "77.6200")
    c2 = app.test_client(); login(c2, "e2b@t.in")
    submit(c2, "Overflowing garbage bin near the market road again today", "12.9702", "77.6202")
    with app.app_context():
        u = User.query.filter_by(email="e2b@t.in").first()
        s = engagement.citizen_stats(u.id)
        assert s["duplicates"] == 1
        assert engagement.points_for(s) == engagement.POINTS_DUPLICATE


def test_resolution_feedback_confirm(app):
    with app.app_context():
        make_user("e3@t.in")
        d = Department(name="Eng Dept")
        db.session.add(d); db.session.commit()
        make_user("e3off@t.in", role="authority", department_id=d.id)
    client = app.test_client(); login(client, "e3@t.in")
    submit(client, "Broken sewer pipe leaking on the street corner")
    with app.app_context():
        cid = latest().id
    off = app.test_client(); login(off, "e3off@t.in")
    off.post(f"/authority/complaint/{cid}/status",
             data={"status": "Resolved", "remark": "Pipe replaced",
          "resolution_note": "Broken pipe section replaced and sealed."})
    r = client.post(f"/complaint/{cid}/feedback",
                    data={"verdict": "confirmed"}, follow_redirects=True)
    assert "confirmed" in r.get_data(as_text=True)
    with app.app_context():
        c = db.session.get(Complaint, cid)
        assert c.status == "Resolved" and c.resolution_feedback == "confirmed"
        u = User.query.filter_by(email="e3@t.in").first()
        profile = engagement.impact_profile(u)
        assert profile["stats"]["confirmed"] == 1
        assert profile["points"] >= engagement.POINTS_SUBMIT + engagement.POINTS_CONFIRM_FIX
        earned = {b["name"] for b in profile["badges"] if b["earned"]}
        assert "Closer" in earned


def test_resolution_feedback_not_fixed_reopens_and_notifies(app):
    with app.app_context():
        make_user("e4@t.in")
        d = Department(name="Eng Dept 2")
        db.session.add(d); db.session.commit()
        make_user("e4off@t.in", role="authority", department_id=d.id)
    client = app.test_client(); login(client, "e4@t.in")
    submit(client, "Burnt street light, entire lane dark at night")
    with app.app_context():
        cid = latest().id
    off = app.test_client(); login(off, "e4off@t.in")
    off.post(f"/authority/complaint/{cid}/status",
             data={"status": "Resolved", "remark": "Repaired",
          "resolution_note": "Street light repaired and tested at night."})
    r = client.post(f"/complaint/{cid}/feedback",
                    data={"verdict": "not_fixed"}, follow_redirects=True)
    assert "reopened" in r.get_data(as_text=True).lower()
    with app.app_context():
        c = db.session.get(Complaint, cid)
        assert c.status == "In Progress" and c.resolution_feedback == "not_fixed"
        assert c.resolved_at is None
        assert c.first_action_at is None and c.acked_by is None   # SLA re-armed
        hist = StatusHistory.query.filter_by(complaint_id=cid) \
            .order_by(StatusHistory.id.desc()).first()
        assert "NOT fixed" in hist.remark
        from app.models import User as U
        officer = U.query.filter_by(email="e4off@t.in").first()
        notes = Notification.query.filter_by(user_id=officer.id).all()
        assert any("REOPENED" in n.subject for n in notes)


def test_feedback_owner_only(app):
    with app.app_context():
        make_user("e5a@t.in")
        make_user("e5b@t.in")
    c1 = app.test_client(); login(c1, "e5a@t.in")
    submit(c1, "Illegal dumping of construction debris on the corner")
    with app.app_context():
        cid = latest().id
    c2 = app.test_client(); login(c2, "e5b@t.in")
    assert c2.post(f"/complaint/{cid}/feedback",
                   data={"verdict": "confirmed"}).status_code == 403


def test_updates_since_last_visit_banner(app):
    with app.app_context():
        make_user("e6@t.in")
        d = Department(name="Eng Dept 3")
        db.session.add(d); db.session.commit()
        make_user("e6off@t.in", role="authority", department_id=d.id)
    client = app.test_client(); login(client, "e6@t.in")
    submit(client, "Chemical waste water flowing behind the school compound")
    with app.app_context():
        cid = latest().id
    off = app.test_client(); login(off, "e6off@t.in")
    off.post(f"/authority/complaint/{cid}/status",
             data={"status": "Verified", "remark": "Samples collected"})
    # citizen loads the home page -> sees the banner + last_seen updates
    home = client.get("/")
    html = home.get_data(as_text=True)
    assert "While you were away" in html and "Verified" in html
    with app.app_context():
        u = User.query.filter_by(email="e6@t.in").first()
        assert u.last_seen_at is not None
        # a second load right after shows nothing new again
        assert engagement.updates_since_last_visit(u) == []


def test_impact_page_renders(app):
    with app.app_context():
        make_user("e7@t.in")
    client = app.test_client(); login(client, "e7@t.in")
    submit(client, "Dead animals dumped near the water body edge")
    r = client.get("/my-impact")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "impact pts" in html and "First Report" in html


def test_quick_report_prefill_hint(app):
    with app.app_context():
        make_user("e8@t.in")
    client = app.test_client(); login(client, "e8@t.in")
    r = client.get("/submit?type=Noise%20Pollution")
    assert "Quick report started" in r.get_data(as_text=True)
