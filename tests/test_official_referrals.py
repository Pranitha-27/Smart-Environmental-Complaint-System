"""
Official referrals: complaints are linked to real government channels
(GBA / KSPCB / Police) with reference numbers, a public tracking receipt
and QR proof.
"""
from app import db
from app.models import OfficialReferral, StatusHistory, User


def make_user(email, role="citizen", department_id=None):
    u = User(name=f"{role} {email}", email=email, role=role,
             department_id=department_id)
    u.set_password("Pass@123")
    db.session.add(u)
    db.session.commit()
    return u


def login(client, email):
    return client.post("/login", data={"email": email, "password": "Pass@123"})


def submit_complaint(client, description, lat="12.9800", lng="77.6100"):
    return client.post("/submit", data={
        "description": description, "latitude": lat, "longitude": lng,
    }, follow_redirects=True)


def _latest_complaint():
    from app.models import Complaint
    return Complaint.query.order_by(Complaint.id.desc()).first()


def test_waste_complaint_gets_gba_referral(app):
    with app.app_context():
        make_user("gbac@t.in")
    client = app.test_client()
    login(client, "gbac@t.in")
    submit_complaint(client, "Garbage is being dumped beside the park every night")
    with app.app_context():
        c = _latest_complaint()
        refs = OfficialReferral.query.filter_by(complaint_id=c.id).all()
        assert any(r.prefix == "GBA" for r in refs)
        assert any(r.reference == f"GBA-{c.code}" for r in refs)
        gba = [r for r in refs if r.prefix == "GBA"][0]
        assert "bbmp.gov.in" in gba.portal_url
        assert "1533" in gba.helpline
        assert gba.status == "prepared"


def test_water_complaint_gets_kspcb_referral(app):
    with app.app_context():
        make_user("ksp@t.in")
    client = app.test_client()
    login(client, "ksp@t.in")
    submit_complaint(client, "Dirty chemical water is flowing into the lake water body")
    with app.app_context():
        c = _latest_complaint()
        refs = OfficialReferral.query.filter_by(complaint_id=c.id).all()
        assert refs and all(r.prefix == "KSPCB" for r in refs)
        assert "kspcb.karnataka.gov.in" in refs[0].portal_url


def test_noise_complaint_gets_police_and_kspcb(app):
    with app.app_context():
        make_user("nz@t.in")
    client = app.test_client()
    login(client, "nz@t.in")
    submit_complaint(client, "Loudspeakers blaring all night from the wedding hall street")
    with app.app_context():
        c = _latest_complaint()
        prefixes = {r.prefix for r in
                    OfficialReferral.query.filter_by(complaint_id=c.id).all()}
        assert prefixes == {"POL", "KSPCB"}


def test_registration_notification_contains_reference(app):
    with app.app_context():
        make_user("refn@t.in")
    client = app.test_client()
    login(client, "refn@t.in")
    submit_complaint(client, "Garbage pile overflowing near the school gate daily")
    with app.app_context():
        c = _latest_complaint()
        from app.models import Notification
        bodies = [n.body for n in
                  Notification.query.filter_by(user_id=c.citizen_id).all()]
        assert any(f"GBA-{c.code}" in b for b in bodies)


def test_first_status_change_forwards_referrals_and_notifies(app):
    with app.app_context():
        make_user("fw@t.in")
        from app.models import Department
        dept = Department(name="Referral Dept")
        db.session.add(dept)
        db.session.commit()
        make_user("fwoff@t.in", role="authority", department_id=dept.id)

    client = app.test_client()
    login(client, "fw@t.in")
    submit_complaint(client, "Sewage overflowing on the main road for three days")

    client2 = app.test_client()
    login(client2, "fwoff@t.in")
    cid = None
    with app.app_context():
        cid = _latest_complaint().id
    r = client2.post(f"/authority/complaint/{cid}/status",
                     data={"status": "Verified", "remark": "Site inspected"})
    assert r.status_code in (200, 302)

    with app.app_context():
        c = _latest_complaint()
        refs = OfficialReferral.query.filter_by(complaint_id=c.id).all()
        assert refs and all(x.status == "forwarded" and x.forwarded_at
                            for x in refs)
        from app.models import Notification
        bodies = [n.body for n in
                  Notification.query.filter_by(user_id=c.citizen_id).all()]
        assert any("forwarded" in b and "GBA-" in b for b in bodies)   # sewage -> GBA


def test_public_track_page_is_proof_for_anyone(app):
    with app.app_context():
        make_user("pub@t.in")
    client = app.test_client()
    login(client, "pub@t.in")
    submit_complaint(client, "Garbage dumping behind the market with bad smell")

    with app.app_context():
        code = _latest_complaint().code

    anon = app.test_client()                      # NOT logged in
    r = anon.get(f"/track/{code}")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert code in html and "GBA-" in html        # referral proof visible publicly
    assert "Official agency referrals" in html

    r2 = anon.get("/track", data={"code": code.lower()})   # search box (case-insensitive)
    assert code in r2.get_data(as_text=True)

    assert anon.get("/track/ENV-99999").status_code == 404


def test_qr_endpoints_serve_png(app):
    with app.app_context():
        make_user("qrc@t.in")
    client = app.test_client()
    login(client, "qrc@t.in")
    submit_complaint(client, "Construction waste dumped near the lake bed area")
    with app.app_context():
        cid = _latest_complaint().id
        code = _latest_complaint().code

    r = client.get(f"/complaint/{cid}/qr.png")
    assert r.status_code == 200 and r.mimetype == "image/png"

    # the receipt QR is public
    anon = app.test_client()
    r2 = anon.get(f"/track/{code}/qr.png")
    assert r2.status_code == 200 and r2.mimetype == "image/png"

    # stranger cannot get the owner-scoped complaint QR
    with app.app_context():
        make_user("qrother@t.in")
    s = app.test_client()
    login(s, "qrother@t.in")
    assert s.get(f"/complaint/{cid}/qr.png").status_code == 403
