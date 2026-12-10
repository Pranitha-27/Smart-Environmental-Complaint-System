"""
Location address features:

  * the submit form's `address` box is stored with the complaint and shown
    on the citizen detail page and the public track receipt
  * /api/reverse-geocode returns an address (or a graceful null + coords
    fallback when the free Nominatim service is unreachable)
  * resolved showcase complaints (Municipal Corporation / Pollution Board)
    are topped up into existing databases that lack them
"""
from app import create_app, db
from app.seed_data import topup_resolved_samples
from app.models import Complaint, Department, StatusHistory, User
from config import Config


def make_user(email, role="citizen"):
    u = User(name=f"T {email.split('@')[0]}", email=email, role=role)
    u.set_password("Pass@123")
    db.session.add(u)
    db.session.commit()
    return u


def login(client, email):
    return client.post("/login", data={"email": email, "password": "Pass@123"})


def test_submit_stores_and_shows_address(app):
    with app.app_context():
        make_user("addr1@t.in")
    client = app.test_client()
    login(client, "addr1@t.in")
    r = client.post("/submit", data={
        "description": "Garbage heap near the park gate attracting dogs",
        "latitude": "12.9720", "longitude": "77.6210",
        "address": "100 Feet Road, Indiranagar, Bengaluru 560038",
    })
    with app.app_context():
        c = Complaint.query.order_by(Complaint.id.desc()).first()
        assert c.address == "100 Feet Road, Indiranagar, Bengaluru 560038"
        cid, code = c.id, c.code

    html = client.get(f"/complaint/{cid}").get_data(as_text=True)
    assert "100 Feet Road, Indiranagar" in html

    pub = app.test_client()
    html = pub.get(f"/track/{code}").get_data(as_text=True)
    assert "100 Feet Road, Indiranagar" in html


def test_reverse_geocode_endpoint_fallback(app):
    """Service unreachable -> graceful JSON with coords fallback, no crash."""
    client = app.test_client()
    r = client.get("/api/reverse-geocode?lat=12.9720&lng=77.6210")
    assert r.status_code == 200
    data = r.get_json()
    assert "address" in data and "coords" in data
    assert data["coords"]                       # "12.9720, 77.6210"
    r2 = client.get("/api/reverse-geocode?lat=abc&lng=77.6")
    assert r2.status_code == 400


def test_topup_adds_resolved_showcase_to_existing_db(tmp_path):
    """An OLD database (departments exist, no resolved samples) gets the
    resolved MCC/PCB showcase complaints on the next start."""
    uri = "sqlite:///" + str(tmp_path / "old.db")
    cfg = type("Cfg", (Config,), {"TESTING": True, "WTF_CSRF_ENABLED": False,
                                  "SQLALCHEMY_DATABASE_URI": uri})
    app = create_app(cfg)
    with app.app_context():
        d = Department(name="Municipal Corporation X", join_code="MCC-DEMOX")
        db.session.add(d)
        make_user("oldcit@t.in")
        db.session.commit()

    # simulate the production path (topup skips TESTING, so flip it here)
    app.config["TESTING"] = False
    topup_resolved_samples(app)
    app.config["TESTING"] = True

    with app.app_context():
        resolved = Complaint.query.filter_by(status="Resolved").all()
        assert len(resolved) == 3
        for c in resolved:
            assert c.resolution_note and len(c.resolution_note) > 20
            assert c.address                      # readable location stored
            assert c.code and c.code.startswith("ENV-")
            from app.models import StatusHistory
            assert StatusHistory.query.filter_by(
                complaint_id=c.id).count() >= 4
        # every resolved case has an owning department (100% owner guarantee)
        assert all(c.department is not None for c in resolved)

        # idempotent: a second run adds nothing
        app.config["TESTING"] = False
        topup_resolved_samples(app)
        app.config["TESTING"] = True
        assert Complaint.query.filter_by(status="Resolved").count() == 3

