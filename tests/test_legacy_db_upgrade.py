"""
REGRESSION TEST for the exact failure the user hit:

An app.db carried over from an older version keeps departments that either
have no join_code column values or RANDOM codes, plus the old
"Escalation Desk (Admin)" department row. Registering with the published
test code MCC-DEMO1 failed with "That invite code does not match ...".

The app must SELF-HEAL such a database on the next start:
  * the three demo departments answer their published test codes
  * the old desk row is renamed and hidden from registration
  * an officer can then register with MCC-DEMO1 on that very database
"""
from app import create_app, db
from app.models import Department, User
from config import Config


def _old_style_database(tmp_path):
    """Create a database the way OLDER versions of this project did."""
    old_cfg = type("OldCfg", (Config,), {
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///" + str(tmp_path / "old.db"),
    })
    app = create_app(old_cfg)
    with app.app_context():
        # departments WITHOUT codes (pre-invite-code era) + the old desk row
        db.session.add(Department(name="Municipal Corporation",
                                  email="mcc@demo.gov.in"))
        db.session.add(Department(name="Pollution Control Board",
                                  email="pcb@demo.gov.in"))
        db.session.add(Department(name="Police Department", email="pol@demo.gov.in"))
        db.session.add(Department(name="Escalation Desk (Admin)",
                                  email="esc@demo.gov.in"))
        db.session.commit()
        # ...and one department with an old RANDOM code (invite-code era)
        db.session.add(Department(name="Lake Restoration Cell",
                                  join_code="R4ND-0M99"))
        db.session.commit()
    return str(tmp_path / "old.db")


def test_old_database_selfheals_and_accepts_test_codes(tmp_path):
    uri = _old_style_database(tmp_path)

    # ---- restart the app on that very database (what the user does) ------
    new_cfg = type("NewCfg", (Config,), {
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///" + uri,
    })
    app = create_app(new_cfg)

    with app.app_context():
        mcc = Department.query.filter_by(name="Municipal Corporation").first()
        pcb = Department.query.filter_by(name="Pollution Control Board").first()
        pol = Department.query.filter_by(name="Police Department").first()
        assert mcc.join_code == "MCC-DEMO1"
        assert pcb.join_code == "PCB-DEMO1"
        assert pol.join_code == "POL-DEMO1"
        # the old desk row is renamed and has no joinable code
        desk = Department.query.filter_by(name="Escalation Desk").first()
        assert desk is not None
        assert desk.join_code is None
        assert Department.query.filter_by(
            name="Escalation Desk (Admin)").first() is None
        # unrelated departments keep their existing code
        lrc = Department.query.filter_by(name="Lake Restoration Cell").first()
        assert lrc.join_code == "R4ND-0M99"

    # ---- the user's action: register an officer with MCC-DEMO1 ----------
    client = app.test_client()
    client.get("/register/authority")
    with app.app_context():
        mcc_id = Department.query.filter_by(
            name="Municipal Corporation").first().id
    r = client.post("/register/authority", data={
        "name": "Anushka", "email": "anushka@mcc.gov.in",
        "department": str(mcc_id), "invite_code": "MCC-DEMO1",
        "password": "Str0ng!Pass", "confirm": "Str0ng!Pass",
    }, follow_redirects=False)
    assert r.status_code == 302, "registration with MCC-DEMO1 must succeed"

    with app.app_context():
        u = User.query.filter_by(email="anushka@mcc.gov.in").first()
        assert u is not None and u.role == "authority"


def test_registration_dropdown_hides_escalation_desk(tmp_path):
    cfg = type("Cfg", (Config,), {
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///" + str(tmp_path / "d.db"),
    })
    app = create_app(cfg)
    with app.app_context():
        db.session.add(Department(name="Municipal Corporation",
                                  join_code="MCC-DEMO1"))
        db.session.add(Department(name="Escalation Desk"))
        db.session.commit()
    client = app.test_client()
    html = client.get("/register/authority").get_data(as_text=True)
    assert "Municipal Corporation" in html
    assert ">Escalation Desk<" not in html        # internal desk hidden
