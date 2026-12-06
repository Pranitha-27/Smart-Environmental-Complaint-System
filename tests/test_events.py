"""
Tests for time-sensitive noise handling:

  * night-time severity boost (quiet hours)
  * planned-event matching (radius + time window)
  * linking noise complaints to an active event at submission time
  * the end-of-event sweep: auto-resolve + retro-link + citizen notifications
"""
from datetime import datetime, timedelta

from app import db
from app.models import Complaint, Notification, PlannedEvent, StatusHistory, User
from app.services import events as evs
from config import Config

EVENT_LAT, EVENT_LNG = 12.9812, 77.6216      # near Ulsoor Lake (demo event spot)


def make_event(name="Diwali celebrations", start_offset_h=-1, end_offset_h=3,
               lat=EVENT_LAT, lng=EVENT_LNG, radius=500):
    now = datetime.now()
    e = PlannedEvent(
        name=name, category="festival", notes="test", latitude=lat,
        longitude=lng, radius_m=radius, start_time=now + timedelta(hours=start_offset_h),
        end_time=now + timedelta(hours=end_offset_h), created_by="tester")
    db.session.add(e)
    db.session.commit()
    return e


def make_user(email="n@t.in"):
    """Create a citizen user (must run inside an app context)."""
    u = User(name="Noise Citizen", email=email, role="citizen")
    u.set_password("Pass@123")
    db.session.add(u)
    db.session.commit()
    return u


def login(client, email):
    return client.post("/login", data={"email": email, "password": "Pass@123"})


# ---------------------------------------------------------------------------
# night boost + matching
# ---------------------------------------------------------------------------

def test_night_boost_only_for_noise_at_night(app):
    assert evs.noise_time_boost("Noise Pollution",
                                datetime(2026, 10, 12, 23, 0)) == Config.NOISE_NIGHT_BOOST
    assert evs.noise_time_boost("Noise Pollution",
                                datetime(2026, 10, 12, 5, 0)) == Config.NOISE_NIGHT_BOOST
    assert evs.noise_time_boost("Noise Pollution",
                                datetime(2026, 10, 12, 14, 0)) == 0.0
    assert evs.noise_time_boost("Waste Dumping",
                                datetime(2026, 10, 12, 23, 0)) == 0.0


def test_severity_respects_time_boost(app):
    from app.services.priority import severity_score
    base = severity_score(0.5, 0.8)                      # no boost
    boosted = severity_score(0.5, 0.8, Config.NOISE_NIGHT_BOOST)
    assert boosted > base and boosted <= 1.0


def test_find_active_event_matches_radius_and_window(app):
    with app.app_context():
        ev = make_event()
        # inside radius + window
        assert evs.find_active_event(12.9815, 77.6220) is not None
        # outside radius (about 2 km north)
        assert evs.find_active_event(13.0000, 77.6220) is None
        # outside the time window (event started 1h ago, ends in 3h)
        future = datetime.now() + timedelta(hours=10)
        assert evs.find_active_event(12.9815, 77.6220, now=future) is None


# ---------------------------------------------------------------------------
# submission links complaint to the active event
# ---------------------------------------------------------------------------

def test_noise_submission_links_active_event(app):
    with app.app_context():
        ev = make_event()
        cit = make_user()
        eid, cit_id = ev.id, cit.id

    client = app.test_client()
    login(client, "n@t.in")
    r = client.post("/submit", data={
        "description": "Very loud loudspeakers from the temple function all "
                       "evening, huge noise in the whole area",
        "latitude": "12.9814", "longitude": "77.6218",     # inside event radius
    }, follow_redirects=True)
    assert r.status_code == 200

    with app.app_context():
        c = Complaint.query.order_by(Complaint.id.desc()).first()
        assert c.final_type == "Noise Pollution"
        assert c.event_id == eid                            # linked!
        notes = Notification.query.filter_by(complaint_id=c.id).all()
        assert any("planned event" in n.subject for n in notes)


def test_noise_submission_outside_event_radius_not_linked(app):
    with app.app_context():
        make_event()
        make_user(email="far@t.in")

    client = app.test_client()
    login(client, "far@t.in")
    client.post("/submit", data={
        "description": "Very loud music and loudspeaker noise from the "
                       "wedding hall all night, nobody can sleep here",
        "latitude": "12.9500", "longitude": "77.6000",     # ~4 km away
    })
    with app.app_context():
        c = Complaint.query.order_by(Complaint.id.desc()).first()
        assert c.final_type == "Noise Pollution"
        assert c.event_id is None


# ---------------------------------------------------------------------------
# the end-of-event sweep
# ---------------------------------------------------------------------------

def test_sweep_resolves_linked_complaints_and_notifies(app):
    with app.app_context():
        ev = make_event(start_offset_h=-3, end_offset_h=-1)   # already ended
        cit = make_user(email="sweep@t.in")
        c = Complaint(
            citizen_id=cit.id, description="loud music noise",
            latitude=EVENT_LAT + 0.0001, longitude=EVENT_LNG,
            final_type="Noise Pollution", final_confidence=0.9,
            prediction_source="text_model", status="Submitted",
            department_id=None, report_count=1, event_id=ev.id)
        db.session.add(c)
        db.session.flush()
        c.code = f"ENV-{c.id:05d}"
        cid = c.id
        db.session.commit()

    with app.app_context():
        summary = evs.sweep_events()
        assert summary["resolved"] >= 1
        c2 = db.session.get(Complaint, cid)
        assert c2.status == "Resolved" and c2.resolved_at is not None
        assert any("ended" in h.remark for h in c2.history if h.remark)
        notes = Notification.query.filter_by(complaint_id=cid).all()
        assert any("auto-closed" in n.subject for n in notes)


def test_sweep_retro_links_unexpected_noise(app):
    """Complaint arrived with NO event registered; event added afterwards ->
    sweep links it and the citizen gets the explanation."""
    with app.app_context():
        cit = make_user(email="retro@t.in")
        c = Complaint(
            citizen_id=cit.id, description="sudden loud noise",
            latitude=EVENT_LAT, longitude=EVENT_LNG,
            final_type="Noise Pollution", final_confidence=0.9,
            prediction_source="text_model", status="Submitted",
            report_count=1, created_at=datetime.now() - timedelta(hours=2))
        db.session.add(c)
        db.session.flush()
        c.code = f"ENV-{c.id:05d}"
        cid = c.id
        db.session.commit()
        # event registered AFTER the complaint (covers the same window)
        ev = make_event(name="Politician roadshow", start_offset_h=-3,
                        end_offset_h=-1)
        db.session.commit()

    with app.app_context():
        summary = evs.sweep_events()
        assert summary["linked"] >= 1
        c2 = db.session.get(Complaint, cid)
        assert c2.event_id is not None                    # cause explained
        notes = Notification.query.filter_by(complaint_id=cid).all()
        assert any("identified" in n.subject for n in notes)


def test_sweep_is_idempotent(app):
    with app.app_context():
        make_event(start_offset_h=-3, end_offset_h=-1)
        first = evs.sweep_events()
        second = evs.sweep_events()
        assert first["events"] >= 1 and second["events"] == 0   # not swept twice
