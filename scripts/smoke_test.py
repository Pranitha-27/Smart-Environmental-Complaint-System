"""
End-to-end smoke test using Flask's test client (no browser needed).

Simulates the full citizen flow against a THROWAWAY database:

  1. home page renders
  2. register + login works
  3. submit a complaint with a photo and GPS -> AI type + priority stored
  4. submit a second nearby complaint of the same issue -> grouped as duplicate
  5. notifications were generated (in-app/email/sms rows)
  6. abusive language is rejected
  7. a citizen cannot view someone else's complaint

Run:  python scripts/smoke_test.py     (exit code 0 = all checks passed)
"""
import io
import os
import re
import sys
import tempfile
from pathlib import Path

# Use a separate temporary DB so the demo database is untouched.
_TMP = tempfile.mkdtemp(prefix="smoke-db-")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_TMP, "smoke.db")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image

from app import create_app, db
from app.models import Complaint, Department, RoutingRule, User
from config import Config

PASS, FAIL = 0, 0


def check(name, condition, extra=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name} {extra}")


def get_csrf(client, url):
    html = client.get(url).get_data(as_text=True)
    m = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    if not m:
        m = re.search(r'value="([^"]+)"[^>]*name="csrf_token"', html)
    return m.group(1) if m else ""


def submit_photo_bytes():
    """
    A valid PNG that actually LOOKS like the complaint text: the app ships a
    TRAINED image model, so an arbitrary dummy image gets classified (e.g. a
    flat grey square -> Irrelevant) and can out-vote the text model in the
    fusion step. We therefore draw a small waste-dumping scene using the same
    generator the training data came from, so image and text agree.
    """
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent))
    from generate_image_data import finish, scene_waste

    from PIL import ImageDraw
    img = Image.new("RGB", (224, 224))
    d = ImageDraw.Draw(img)
    scene_waste(d)
    img = finish(img)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return buf


def main():
    app = create_app()
    with app.app_context():
        # minimal reference data (departments + routing rules + one citizen).
        # get-or-create: the smoke test may run on a fresh DB OR on the
        # auto-seeded demo city - both must work.
        mcc = (Department.query.filter_by(name="Municipal Corporation").first()
               or Department(name="Municipal Corporation", email="mcc@demo.gov.in"))
        pcb = (Department.query.filter_by(name="Pollution Control Board").first()
               or Department(name="Pollution Control Board", email="pcb@demo.gov.in"))
        db.session.add_all([mcc, pcb])
        db.session.commit()
        for ctype, dept_name in Config.DEFAULT_ROUTES.items():
            exists = RoutingRule.query.filter_by(complaint_type=ctype).first()
            if exists:
                continue
            db.session.add(RoutingRule(
                complaint_type=ctype,
                department_id=(mcc if dept_name == mcc.name else pcb).id))
        u = User.query.filter_by(email="citizen@test.in").first()
        if u is None:
            u = User(name="Test Citizen", email="citizen@test.in",
                     phone="+91 90000 12345", role="citizen")
            u.set_password("Pass@123")
            db.session.add(u)
        db.session.commit()

    client = app.test_client()

    print("\n1) Public pages")
    check("home page 200", client.get("/").status_code == 200)
    check("login page 200", client.get("/login").status_code == 200)

    print("\n2) Registration + login")
    token = get_csrf(client, "/register")
    r = client.post("/register", data={
        "name": "Anita Rao", "email": "anita@test.in", "phone": "+91 90000 55555",
        "password": "Pass@123", "confirm": "Pass@123", "agree": "y",
        "csrf_token": token,
    }, follow_redirects=True)
    check("register works", r.status_code == 200 and b"Anita" in r.get_data())
    client.get("/logout")
    token = get_csrf(client, "/login")
    r = client.post("/login", data={"email": "anita@test.in",
                                    "password": "Pass@123", "csrf_token": token},
                    follow_redirects=True)
    check("login works", r.status_code == 200 and b"Anita" in r.get_data())

    print("\n3) Submit complaint with photo + GPS")
    r = client.get("/submit")
    check("submit page 200", r.status_code == 200)
    token = get_csrf(client, "/submit")
    r = client.post("/submit", data={
        "description": "Garbage is being dumped on the road corner near the park "
                       "and it smells very bad for one week",
        "latitude": "12.978400", "longitude": "77.640500",
        "photo": (submit_photo_bytes(), "dump.png"),
        "csrf_token": token,
    }, content_type="multipart/form-data", follow_redirects=True)
    check("submit accepted", r.status_code == 200, f"status={r.status_code}")

    with app.app_context():
        c1 = Complaint.query.order_by(Complaint.id.desc()).first()
        check("complaint stored", c1 is not None and c1.code)
        check("AI type is a real type", c1.final_type in Config.COMPLAINT_TYPES,
              f"got {c1.final_type}")
        check("priority computed", c1.priority_score is not None
              and c1.priority_label in ("High", "Medium", "Low"))
        check("routing set", c1.department is not None)
        check("photo saved", bool(c1.photo_filename))
        first_code, first_id = c1.code, c1.id

    print("\n4) Duplicate grouping (2nd nearby report, same issue)")
    token = get_csrf(client, "/submit")
    r = client.post("/submit", data={
        "description": "More garbage dumping at the same road corner near the park, "
                       "nobody is collecting the waste",
        "latitude": "12.978700", "longitude": "77.640700",   # ~40 m away
        "csrf_token": token,
    }, content_type="multipart/form-data", follow_redirects=True)
    with app.app_context():
        c2 = Complaint.query.order_by(Complaint.id.desc()).first()
        check("second report marked duplicate", c2 is not None and c2.is_duplicate)
        check("grouped under parent", c2.parent_id == c1.id)
        check("parent report_count increased",
              db.session.get(Complaint, c1.id).report_count == 2)

    print("\n5) Notifications generated")
    r = client.get("/notifications")
    body = r.get_data(as_text=True)
    check("notifications page 200", r.status_code == 200)
    check("mentions the complaint", first_code in body)

    print("\n6) Spam / abuse filter")
    token = get_csrf(client, "/submit")
    with app.app_context():
        n_before = Complaint.query.count()
    r = client.post("/submit", data={
        "description": "You idiots never fix anything, this system is stupid",
        "latitude": "12.97", "longitude": "77.64", "csrf_token": token,
    }, content_type="multipart/form-data")
    check("abusive text rejected", b"abusive" in r.get_data())
    with app.app_context():
        check("no complaint created for abuse", Complaint.query.count() == n_before)

    print("\n7) Access control")
    with app.app_context():
        other = User(name="Other", email="other@test.in", role="citizen")
        other.set_password("Pass@123")
        db.session.add(other)
        db.session.commit()
        other_id = other.id
    client.get("/logout")
    token = get_csrf(client, "/login")
    client.post("/login", data={"email": "other@test.in",
                                "password": "Pass@123", "csrf_token": token})
    r = client.get(f"/complaint/{first_id}")
    check("citizen blocked from foreign complaint", r.status_code == 403)

    print(f"\nResult: {PASS} passed, {FAIL} failed")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
