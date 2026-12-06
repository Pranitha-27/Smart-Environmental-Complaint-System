"""
Location accessibility: a registered complaint's location must be easily
accessible - embedded map, one-tap Google Maps / OpenStreetMap links and a
maps link inside the registration notification.
"""
import re

from app import db
from app.models import Complaint, Department, Notification, StatusHistory, User


def make_user(email):
    u = User(name="Loc Citizen", email=email, role="citizen")
    u.set_password("Pass@123")
    db.session.add(u)
    db.session.commit()
    return u


def login(client, email):
    return client.post("/login", data={"email": email, "password": "Pass@123"})


def make_complaint(citizen, lat=12.981400, lng=77.621800):
    c = Complaint(citizen_id=citizen.id, description="garbage on the road corner",
                  latitude=lat, longitude=lng, final_type="Waste Dumping",
                  final_confidence=0.9, prediction_source="text_model",
                  status="Submitted", priority_label="Medium",
                  department_id=None, report_count=1)
    db.session.add(c)
    db.session.flush()
    c.code = f"ENV-{c.id:05d}"
    db.session.add(StatusHistory(complaint_id=c.id, status="Submitted",
                                 changed_by="system"))
    db.session.commit()
    return c


def test_owner_sees_map_and_one_tap_links(app):
    with app.app_context():
        cit = make_user("own@t.in")
        c = make_complaint(cit)
        cid, lat, lng = c.id, c.latitude, c.longitude

    client = app.test_client()
    login(client, "own@t.in")
    html = client.get(f"/complaint/{cid}").get_data(as_text=True)

    assert 'id="map"' in html                                  # embedded map
    assert f"google.com/maps?q={lat:.6f},{lng:.6f}" in html    # one-tap link
    assert "openstreetmap.org" in html                         # alt link
    assert 'id="copy-coords"' in html                          # copy button
    assert f"{lat:.6f}" in html                                # raw coordinates


def test_registration_notification_contains_maps_link(app):
    with app.app_context():
        make_user("notif@t.in")

    client = app.test_client()
    login(client, "notif@t.in")
    client.post("/submit", data={
        "description": "Garbage dumped near the park gate, bad smell for days",
        "latitude": "12.960000", "longitude": "77.610000",
    }, follow_redirects=True)

    with app.app_context():
        n = (Notification.query
             .filter(Notification.body.like("%google.com/maps%"))
             .order_by(Notification.id.desc()).first())
        assert n is not None
        assert "https://www.google.com/maps?q=12.960000,77.610000" in n.body


def test_staff_view_has_location_links(app):
    with app.app_context():
        cit = make_user("staffview@t.in")
        c = make_complaint(cit)
        cid = c.id
        dept = Department(name="Loc Dept")
        db.session.add(dept)
        db.session.commit()
        officer = User(name="Loc Officer", email="officerloc@t.in",
                       role="authority", department_id=dept.id)
        officer.set_password("Pass@123")
        db.session.add(officer)
        c.department_id = dept.id
        db.session.commit()

    client = app.test_client()
    login(client, "officerloc@t.in")
    html = client.get(f"/authority/complaint/{cid}").get_data(as_text=True)
    assert "google.com/maps" in html and "openstreetmap.org" in html
