"""
Real-world access flows (admin role REMOVED by design):
  * the system has NO admin portal - /admin and /setup are gone (404)
  * authorities register ONLY with the department invite code
  * each role logs in at its own entrance and lands in its own workspace
  * the login page shows the two portals and no demo credentials
"""
from app import db
from app.models import Complaint, Department, StatusHistory, User


def make_user(name, email, role, department_id=None):
    u = User(name=name, email=email, role=role, department_id=department_id)
    u.set_password("Pass@123")
    db.session.add(u)
    db.session.commit()
    return u


def login(client, email, password="Pass@123", **kwargs):
    return client.post("/login", data={"email": email, "password": password}, **kwargs)


def test_admin_portal_and_setup_are_gone(app):
    """The admin role was removed entirely - both doors answer 404."""
    client = app.test_client()
    for url in ("/admin", "/admin/login", "/setup"):
        r = client.get(url)
        assert r.status_code == 404, f"{url} should be gone"


def test_authority_registration_needs_valid_invite_code(app):
    with app.app_context():
        dept = Department(name="Smart City Corp", join_code="SCC-XYZ12")
        db.session.add(dept)
        db.session.commit()
        did = dept.id

    client = app.test_client()

    # wrong code -> rejected, no account
    client.post("/register/authority", data={
        "name": "Officer Ravi", "email": "ravi@city.gov.in",
        "department": str(did), "invite_code": "WRONG-999",
        "password": "Pass@123", "confirm": "Pass@123",
    })
    with app.app_context():
        assert User.query.filter_by(email="ravi@city.gov.in").first() is None

    # right code -> official authority account with the department attached
    r = client.post("/register/authority", data={
        "name": "Officer Ravi", "email": "ravi@city.gov.in",
        "department": str(did), "invite_code": "scc-xyz12",   # case-insensitive
        "password": "Pass@123", "confirm": "Pass@123",
    }, follow_redirects=False)
    assert r.status_code == 302
    with app.app_context():
        u = User.query.filter_by(email="ravi@city.gov.in").first()
        assert u is not None and u.role == "authority"
        assert u.department_id == did


def test_role_based_landing_after_login(app):
    with app.app_context():
        dept = Department(name="Works Department")
        db.session.add(dept)
        db.session.commit()
        make_user("Auth Off", "authoff@t.in", "authority", dept.id)
        make_user("Cit One", "cit1@t.in", "citizen")

    client = app.test_client()
    r = login(client, "authoff@t.in", follow_redirects=False)
    assert r.status_code == 302 and "/authority" in r.headers["Location"]

    client2 = app.test_client()
    r2 = login(client2, "cit1@t.in", follow_redirects=False)
    assert r2.status_code == 302 and "/my-complaints" in r2.headers["Location"]


def test_login_page_shows_portals_not_demo_credentials(app):
    client = app.test_client()
    html = client.get("/login").get_data(as_text=True)
    assert "Citizen" in html and "Authority" in html
    assert "Administrator" not in html
    assert "Pass@123" not in html and "demo.gov.in" not in html
    assert "register/authority" in html               # official onboarding visible


def test_new_authority_lands_in_own_dashboard(app):
    """End-to-end: register via invite code -> immediately sees their queue."""
    with app.app_context():
        dept = Department(name="Drainage Cell", join_code="DRN-77777")
        db.session.add(dept)
        db.session.commit()
        cit = make_user("C", "c9@t.in", "citizen")
        c = Complaint(citizen_id=cit.id, description="blocked drain flooding street",
                      latitude=12.97, longitude=77.62, final_type="Sewage Overflow",
                      final_confidence=0.9, prediction_source="text_model",
                      status="Submitted", priority_label="High",
                      department_id=dept.id, report_count=1)
        db.session.add(c)
        db.session.flush()
        c.code = f"ENV-{c.id:05d}"
        db.session.add(StatusHistory(complaint_id=c.id, status="Submitted",
                                     changed_by="system"))
        db.session.commit()
        code = c.code
        did = dept.id

    client = app.test_client()
    client.post("/register/authority", data={
        "name": "Drain Officer", "email": "drain@t.in",
        "department": str(did),
        "invite_code": "DRN-77777",
        "password": "Pass@123", "confirm": "Pass@123",
    }, follow_redirects=True)
    # registration logs the user in and redirects to their dashboard
    html = client.get("/authority/").get_data(as_text=True)
    assert code in html and "Drainage Cell" in html


def test_codeless_department_explains_itself(app):
    """A department without a code (old DB) now produces a precise message."""
    with app.app_context():
        dept = Department(name="No Code Dept", join_code=None)
        db.session.add(dept)
        db.session.commit()
        did = dept.id

    client = app.test_client()
    html = client.post("/register/authority", data={
        "name": "Lost Officer", "email": "lost@t.in",
        "department": str(did), "invite_code": "WHATEVER-1",
        "password": "Pass@123", "confirm": "Pass@123",
    }).get_data(as_text=True)
    assert "no invite code issued yet" in html
    with app.app_context():
        assert User.query.filter_by(email="lost@t.in").first() is None


def test_mismatched_code_names_the_department(app):
    """Using dept A's code while selecting dept B names the mismatch."""
    with app.app_context():
        d1 = Department(name="Dept Alpha", join_code="AAA-1111")
        d2 = Department(name="Dept Beta", join_code="BBB-2222")
        db.session.add_all([d1, d2])
        db.session.commit()
        d2id = d2.id

    client = app.test_client()
    html = client.post("/register/authority", data={
        "name": "Confused", "email": "conf@t.in",
        "department": str(d2id), "invite_code": "AAA-1111",
        "password": "Pass@123", "confirm": "Pass@123",
    }).get_data(as_text=True)
    assert "does not match Dept Beta" in html
