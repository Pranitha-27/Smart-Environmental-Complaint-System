"""
Real-gateway notification layer, dedicated role portals and priority floors.
"""
import pytest

from app import db
from app.models import Complaint, Department, Notification, StatusHistory, User
from app.services import gateways
from app.services import priority as prio


# ---------------------------------------------------------------------------
# gateways
# ---------------------------------------------------------------------------

def test_normalize_phone():
    assert gateways.normalize_phone("9900112233") == "+919900112233"
    assert gateways.normalize_phone("+91 99001 12233") == "+919900112233"
    assert gateways.normalize_phone("919900112233") == "+919900112233"
    assert gateways.normalize_phone("") is None
    assert gateways.normalize_phone("12345") is None


def test_sms_falls_back_to_simulated_without_keys(app):
    with app.app_context():
        for var in ("FAST2SMS_API_KEY", "TWILIO_ACCOUNT_SID", "MSG91_AUTH_KEY"):
            app.config[var] = None
        app.config["TWILIO_AUTH_TOKEN"] = None
        status, _ = gateways.send_sms("9900112233", "test message")
        assert status == "simulated"


def test_sms_via_fast2sms(app, monkeypatch):
    called = {}

    def fake_post(url, headers=None, data=None, timeout=None):
        called["url"] = url
        called["data"] = data
        class R:
            status_code = 200
        return R()

    monkeypatch.setattr(gateways.requests, "post", fake_post)
    with app.app_context():
        app.config["FAST2SMS_API_KEY"] = "TESTKEY123"
        status, detail = gateways.send_sms("9900112233", "ENV-00001 is now Verified")
        assert status == "sent"
        assert "fast2sms" in detail
        assert called["data"]["numbers"] == "9900112233"          # 10-digit for fast2sms
        assert "ENV-00001" in called["data"]["message"]


def test_sms_via_twilio(app, monkeypatch):
    called = {}

    def fake_post(url, data=None, auth=None, timeout=None):
        called["url"] = url
        called["data"] = data
        called["auth"] = auth
        class R:
            status_code = 201
        return R()

    monkeypatch.setattr(gateways.requests, "post", fake_post)
    with app.app_context():
        app.config["TWILIO_ACCOUNT_SID"] = "AC-test"
        app.config["TWILIO_AUTH_TOKEN"] = "tok"
        app.config["TWILIO_FROM_NUMBER"] = "+15550001"
        status, _ = gateways.send_sms("9900112233", "hello")
        assert status == "sent"
        assert "AC-test" in called["url"]
        assert called["data"]["To"] == "+919900112233"            # normalised E.164
        assert called["auth"] == ("AC-test", "tok")


def test_email_smtp_real_send(app, monkeypatch):
    recorded = {}

    class FakeServer:
        def __init__(self, host, port, timeout=None):
            recorded["host"] = host
        def starttls(self):
            recorded["tls"] = True
        def login(self, u, p):
            recorded["login"] = u
        def send_message(self, msg):
            recorded["msg"] = msg
        def quit(self):
            pass

    monkeypatch.setattr(gateways.smtplib, "SMTP", FakeServer)
    with app.app_context():
        app.config["SMTP_HOST"] = "smtp.gmail.com"
        app.config["SMTP_PORT"] = "587"
        app.config["SMTP_USER"] = "me@gmail.com"
        app.config["SMTP_PASSWORD"] = "app-pass"
        app.config["SMTP_USE_TLS"] = "1"
        status, detail = gateways.send_email("citizen@x.in", "Update", "body text")
        assert status == "sent"
        assert recorded["host"] == "smtp.gmail.com" and recorded["tls"]
        assert recorded["login"] == "me@gmail.com"
        assert recorded["msg"]["To"] == "citizen@x.in"


def test_notifications_record_delivery_status(app):
    """Submission creates in-app (delivered) + sms/email rows with a status."""
    client = app.test_client()
    client.post("/register", data={
        "name": "Sms Citizen", "email": "smsc@t.in", "phone": "9900112233",
        "password": "Pass@123", "confirm": "Pass@123", "agree": True,
    })
    client.post("/submit", data={
        "description": "Garbage dumped near the bus stop, very bad smell",
        "latitude": "12.9700", "longitude": "77.6000",
    }, follow_redirects=True)
    with app.app_context():
        # notifications belong to the submitter; the body is the template
        # message (not the raw description), so filter by user instead
        u = User.query.filter_by(email="smsc@t.in").first()
        rows = Notification.query.filter_by(user_id=u.id).all()
        statuses = {r.channel: r.delivery_status for r in rows}
        assert statuses["in_app"] == "delivered"
        assert statuses["email"] == "simulated"     # no SMTP configured in tests
        assert statuses["sms"] == "simulated"


# ---------------------------------------------------------------------------
# priority floors: garbage dumping & pollution are ALWAYS at least High
# ---------------------------------------------------------------------------

def _floor_case(app, ctype):
    with app.app_context():
        return prio.compute_priority(ctype, model_confidence=0.45,
                                     lat=12.60, lng=77.10,      # remote, nothing nearby
                                     matched_keywords=[], nearby_reports=1)

def test_waste_dumping_is_always_high(app):
    data = _floor_case(app, "Waste Dumping")
    assert data["priority_label"] == "High"
    assert data["policy_floor_applied"] is True
    assert "at least High" in data["policy_floor_note"]

def test_pollution_types_are_always_high(app):
    for ctype in ("Water Pollution", "Air Pollution", "Sewage Overflow"):
        assert _floor_case(app, ctype)["priority_label"] == "High", ctype

def test_noise_stays_formula_driven(app):
    data = _floor_case(app, "Noise Pollution")
    assert data["policy_floor_applied"] is False      # not in the floor list


# ---------------------------------------------------------------------------
# dedicated portals: role enforcement
# ---------------------------------------------------------------------------

def _mk(role, dept_id=None):
    u = User(name=f"{role} user", email=f"{role}@t.in", role=role,
             department_id=dept_id)
    u.set_password("Pass@123")
    db.session.add(u)
    db.session.commit()
    return u


def test_citizen_register_page_creates_citizen(app):
    client = app.test_client()
    r = client.post("/citizen/register", data={
        "name": "Portal Citizen", "email": "portalc@t.in", "phone": "9812345678",
        "password": "Pass@123", "confirm": "Pass@123", "agree": True,
    }, follow_redirects=True)
    assert r.status_code == 200
    with app.app_context():
        u = User.query.filter_by(email="portalc@t.in").first()
        assert u and u.role == "citizen"


def test_authority_portal_rejects_citizens(app):
    with app.app_context():
        _mk("citizen")
    client = app.test_client()
    r = client.post("/authority/login", data={"email": "citizen@t.in",
                                              "password": "Pass@123"})
    html = r.get_data(as_text=True)
    assert "department officers only" in html.lower()
    with app.app_context():
        from flask_login import current_user  # noqa: F401  (session-level check below)
    # citizen must not be logged in on this portal
    nxt = client.get("/my-complaints", follow_redirects=False)
    assert nxt.status_code == 302                      # redirected to login => not logged in


def test_citizen_portal_rejects_authority(app):
    with app.app_context():
        d = Department(name="Portal Dept")
        db.session.add(d)
        db.session.commit()
        _mk("authority", d.id)
    client = app.test_client()
    r = client.post("/citizen/login", data={"email": "authority@t.in",
                                            "password": "Pass@123"})
    assert "citizen entrance" in r.get_data(as_text=True)



def test_authority_portal_accepts_officer(app):
    with app.app_context():
        d = Department(name="Portal Dept 3")
        db.session.add(d)
        db.session.commit()
        _mk("authority", d.id)
    client = app.test_client()
    r = client.post("/authority/login", data={"email": "authority@t.in",
                                              "password": "Pass@123"},
                    follow_redirects=False)
    assert r.status_code == 302 and "/authority" in r.headers["Location"]
