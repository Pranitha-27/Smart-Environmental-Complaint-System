"""
Tests for the admin module: access control, user management (create /
deactivate / reset), departments, routing-rule editing and the overview.
"""
from app import db
from app.models import Complaint, Department, RoutingRule, StatusHistory, User
from config import Config


def make_user(name, email, role, department_id=None, password="Pass@123"):
    u = User(name=name, email=email, role=role, department_id=department_id)
    u.set_password(password)
    db.session.add(u)
    db.session.commit()
    return u


def login(client, email, password="Pass@123"):
    return client.post("/login", data={"email": email, "password": password})


# ---------------------------------------------------------------------------
# access control
# ---------------------------------------------------------------------------

def test_anonymous_redirected(app):
    r = app.test_client().get("/admin/")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_citizen_and_authority_get_403(app):
    with app.app_context():
        make_user("Cit", "c@t.in", "citizen")
        make_user("Staff", "s@t.in", "authority")
    for email in ("c@t.in", "s@t.in"):
        client = app.test_client()
        login(client, email)
        assert client.get("/admin/").status_code == 403


def test_admin_has_access(app):
    with app.app_context():
        make_user("Boss", "boss@t.in", "admin")
    client = app.test_client()
    login(client, "boss@t.in")
    assert client.get("/admin/").status_code == 200


# ---------------------------------------------------------------------------
# overview + department drill-down
# ---------------------------------------------------------------------------

def test_overview_lists_department_queues(app):
    with app.app_context():
        mcc = Department(name="Municipal Corporation")
        db.session.add(mcc)
        db.session.commit()
        make_user("Boss", "boss2@t.in", "admin")
        make_user("Officer", "off@t.in", "authority", mcc.id)
        cit = make_user("Cit", "c2@t.in", "citizen")
        c = Complaint(citizen_id=cit.id, description="d", latitude=12.9,
                      longitude=77.6, final_type="Waste Dumping",
                      status="Submitted", department_id=mcc.id, report_count=1)
        db.session.add(c)
        db.session.flush()
        c.code = f"ENV-{c.id:05d}"
        code = c.code
        db.session.commit()

    client = app.test_client()
    login(client, "boss2@t.in")
    html = client.get("/admin/").get_data(as_text=True)
    assert "Municipal Corporation" in html

    html2 = client.get(f"/admin/department/{1}").get_data(as_text=True)
    assert code in html2            # the department queue shows the complaint


# ---------------------------------------------------------------------------
# user management
# ---------------------------------------------------------------------------

def test_admin_can_create_authority_account(app):
    with app.app_context():
        db.session.add(Department(name="Pollution Control Board"))
        make_user("Boss", "boss3@t.in", "admin")
        db.session.commit()

    client = app.test_client()
    login(client, "boss3@t.in")
    r = client.post("/admin/users", data={
        "action": "create", "name": "New Officer",
        "email": "new.officer@demo.gov.in", "phone": "+91 90000 11111",
        "role": "authority", "department_id": "1", "password": "Secret@1",
    }, follow_redirects=True)
    assert r.status_code == 200
    with app.app_context():
        u = User.query.filter_by(email="new.officer@demo.gov.in").first()
        assert u and u.role == "authority" and u.department_id == 1
        assert u.check_password("Secret@1")

    # the new officer can actually log in and see the dashboard
    client2 = app.test_client()
    r2 = login(client2, "new.officer@demo.gov.in", "Secret@1")
    assert r2.status_code == 302
    assert client2.get("/authority/").status_code == 200


def test_deactivated_user_cannot_log_in(app):
    with app.app_context():
        make_user("Temp Cit", "temp@t.in", "citizen")
        make_user("Boss", "boss4@t.in", "admin")
        uid = User.query.filter_by(email="temp@t.in").first().id

    client = app.test_client()
    login(client, "boss4@t.in")
    r = client.post(f"/admin/users/{uid}/toggle", follow_redirects=True)
    assert r.status_code == 200

    client2 = app.test_client()
    r2 = login(client2, "temp@t.in")
    assert b"deactivated" in r2.get_data()
    # and protected pages stay closed
    assert client2.get("/my-complaints").status_code == 302


def test_password_reset(app):
    with app.app_context():
        make_user("Temp Cit", "reset@t.in", "citizen")
        make_user("Boss", "boss5@t.in", "admin")
        uid = User.query.filter_by(email="reset@t.in").first().id

    client = app.test_client()
    login(client, "boss5@t.in")
    client.post(f"/admin/users/{uid}/edit",
                data={"role": "citizen", "department_id": "",
                      "password": "NewPass@1"})
    client.get("/logout")
    r = login(client, "reset@t.in", "NewPass@1")
    assert r.status_code == 302          # login works with the new password


# ---------------------------------------------------------------------------
# routing rules
# ---------------------------------------------------------------------------

def test_routing_rule_change_affects_new_complaints(app):
    with app.app_context():
        db.session.add(Department(name="Municipal Corporation"))
        db.session.add(Department(name="Lake Cell"))
        make_user("Boss", "boss6@t.in", "admin")
        cit = make_user("Cit", "c3@t.in", "citizen")
        db.session.commit()

    client = app.test_client()
    login(client, "boss6@t.in")
    data = {"csrf_token": "x"}           # CSRF disabled in tests
    for ctype in Config.COMPLAINT_TYPES:
        data[f"dept_{ctype}"] = "2" if ctype == "Waste Dumping" else "1"
        data[f"note_{ctype}"] = ""
    r = client.post("/admin/routing", data=data, follow_redirects=True)
    assert r.status_code == 200

    with app.app_context():
        rule = RoutingRule.query.filter_by(complaint_type="Waste Dumping").first()
        assert rule.department_id == 2   # now the Lake Cell

        # a new complaint of that type must be routed to the Lake Cell
        from app.services.routing import resolve_department
        assert resolve_department(db.session, "Waste Dumping").name == "Lake Cell"


def test_sensitive_location_add_and_delete(app):
    with app.app_context():
        make_user("Boss", "boss7@t.in", "admin")

    client = app.test_client()
    login(client, "boss7@t.in")
    r = client.post("/admin/locations", data={
        "action": "create", "name": "New Govt School", "kind": "school",
        "latitude": "12.9600", "longitude": "77.6100",
    }, follow_redirects=True)
    assert r.status_code == 200
    with app.app_context():
        from app.models import SensitiveLocation
        loc = SensitiveLocation.query.filter_by(name="New Govt School").first()
        assert loc is not None
        lid = loc.id

    client.post("/admin/locations", data={"action": "delete", "loc_id": lid})
    with app.app_context():
        from app.models import SensitiveLocation
        assert db.session.get(SensitiveLocation, lid) is None
