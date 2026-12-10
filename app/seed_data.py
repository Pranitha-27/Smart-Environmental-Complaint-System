"""
First-run seeding for a ready-to-show city.

Runs automatically ONCE (inside create_app) when the database is completely
empty and the app is not in TESTING mode. It gives every new installation:

  * the three enforcement departments, each with a FIXED test invite code
    (MCC-DEMO1 / PCB-DEMO1 / POL-DEMO1) so department officers can register
    immediately;
  * routing rules, sensitive locations and a live planned event;
  * a handful of already-registered citizen complaints (varied types,
    ages, statuses - including one resolved case the citizen confirmed),
    so the authority portal has a working queue from the very first login.

Sample citizens get RANDOM passwords on purpose: there are no published
demo citizen credentials - a real user registers their own account.
"""
import secrets
from datetime import datetime, timedelta, timezone

from app import db
from app.models import (Complaint, Department, PlannedEvent, RoutingRule,
                        SensitiveLocation, StatusHistory, User, utcnow)
from app.services import notifications as notif_service
from app.services import official_referrals
from app.services import priority as prio_service
from app.services import routing as route_service
from app.services.abuse import clean_text
from app.services.ml_service import combine, matched_urgency_keywords, predict_text
from config import Config

DEPARTMENTS = [
    # (name, email, phone, fixed test invite code)
    ("Municipal Corporation", "mcc@demo.gov.in", "1800-111-222", "MCC-DEMO1"),
    ("Pollution Control Board", "pcb@demo.gov.in", "1800-333-444", "PCB-DEMO1"),
    ("Police Department", "police@demo.gov.in", "100", "POL-DEMO1"),
]

SENSITIVE = [
    # (name, kind, lat, lng)
    ("Ulsoor Lake", "water_body", 12.9812, 77.6216),
    ("Bellandur Lake", "water_body", 12.9257, 77.6662),
    ("Sankey Tank", "water_body", 12.9940, 77.5900),
    ("Hebbal Lake", "water_body", 13.0359, 77.5970),
    ("Madiwala Lake", "water_body", 12.9226, 77.6187),
    ("Victoria Hospital", "hospital", 12.9634, 77.5744),
    ("KC General Hospital", "hospital", 12.9784, 77.5730),
    ("Govt. Ulsoor School", "school", 12.9820, 77.6205),
    ("Govt. School Jayanagar", "school", 12.9250, 77.5938),
    ("Govt. School Whitefield", "school", 12.9698, 77.7500),
]

# Sample citizens - names shown in the leaderboard / on complaints.
# Passwords are random and NOT published anywhere.
CITIZENS = [
    ("Anita Deshpande", "anita.d@example.com", "+91 90000 00001"),
    ("Rohan Kulkarni", "rohan.k@example.com", "+91 90000 00002"),
    ("Meera Nair", "meera.n@example.com", "+91 90000 00003"),
    ("Farhan Ahmed", "farhan.a@example.com", "+91 90000 00004"),
]

# (description, lat, lng, days_ago, [status timeline], author_index)
SAMPLES = [
    ("Garbage bags dumped on the footpath near the park entrance for a week, "
     "bad smell in the whole street of Indiranagar", 12.9738, 77.6205, 12,
     ["Submitted", "Verified", "Resolved"], 0),
    ("Sewage is overflowing from the open drain near the school and the water "
     "has entered the road, children cannot walk to school", 12.9815, 77.6220, 5,
     ["Submitted", "Verified", "In Progress"], 1),
    ("Lake water near Bellandur turns black with foam, dead fish seen on the "
     "bank, terrible foul smell", 12.9257, 77.6662, 9,
     ["Submitted", "Verified"], 2),
    ("Loud music from the bar next door every night till 2 am, impossible to "
     "sleep in Koramangala", 12.9352, 77.6245, 1,
     ["Submitted"], 3),
    ("Thick black smoke from the factory chimney in the industrial area, "
     "chemical smell in the air since morning", 12.9960, 77.5480, 25,
     ["Submitted", "Verified", "In Progress", "Resolved"], 1),
    ("Construction waste and debris dumped on the empty plot in HSR Layout, "
     "mosquitoes are breeding there now", 12.9121, 77.6446, 7,
     ["Submitted", "Verified"], 0),
    ("Overflowing public garbage bin near the bus stop, waste spilling onto "
     "the road every evening", 12.9590, 77.6460, 3,
     ["Submitted"], 2),
    ("Chemical waste water is flowing from the workshop into the storm water "
     "drain towards the lake", 12.9400, 77.7000, 2,
     ["Submitted", "Verified"], 3),
    # deliberately IGNORED: High priority, days old, still "Submitted" ->
    # the escalation sweep will auto-escalate it on the first dashboard visit
    ("Sewage overflow near the school gate for many days, children at risk, "
     "unbearable smell in the classrooms", 12.9245, 77.5940, 5,
     ["Submitted"], 0),
    # resolved showcase cases for the Municipal Corporation + Pollution Board
    ("Construction rubble and household waste dumped along the storm drain "
     "behind the apartments, blocking water flow", 12.9670, 77.6100, 18,
     ["Submitted", "Verified", "In Progress", "Resolved"], 1),
    ("Open drain overflowing into the main road junction every morning, "
     "slippery and dangerous for two-wheelers", 12.9490, 77.6020, 15,
     ["Submitted", "Verified", "In Progress", "Resolved"], 2),
    ("Frothy chemical foam floating on the lake edge near the walking track, "
     "strong sewage smell reported by morning walkers", 12.9260, 77.6650, 20,
     ["Submitted", "Verified", "In Progress", "Resolved"], 0),
]

# Street addresses shown in the UI (real display names for the sample pins)
ADDRESSES = {
    0: "100 Feet Road, Indiranagar, Bengaluru 560038",
    1: "Near Govt. Ulsoor School, Ulsoor, Bengaluru 560042",
    2: "Bellandur Lake walking track, Bellandur, Bengaluru 560103",
    3: "80 Feet Road, Koramangala 4th Block, Bengaluru 560034",
    4: "Peenya Industrial Area, Bengaluru 560058",
    5: "27th Main, HSR Layout Sector 1, Bengaluru 560102",
    6: "New Thippasandra Main Road, Bengaluru 560075",
    7: "Varthur Lake outlet road, Varthur, Bengaluru 560087",
    8: "Jayanagar 4th Block, Bengaluru 560011",
    9: "12th Main, HAL 2nd Stage, Bengaluru 560038",
    10: "South End Circle, Basavanagudi, Bengaluru 560004",
    11: "Bellandur Lake east edge, Kasavanahalli, Bengaluru 560035",
}

# Resolution proof for the Resolved cases: (how it was fixed, citizen confirmed?)
RESOLUTION_NOTES = {
    0: ("Garbage cleared by the sanitation crew in two trips; the spot was "
        "disinfected and a 'no dumping' signboard installed. Re-inspected "
        "after three days - site clean.", True),
    4: ("Factory chimney scrubber repaired and re-calibrated; third-party air "
        "quality reading taken after repair shows normal values.", True),
    9: ("Rubble removed by the solid-waste team with a tipper truck; the "
        "storm drain was desilted so water flows freely again. Site photos "
        "verified by the ward inspector.", True),
    10: ("Drain line jetted and the collapsed chamber rebuilt by the UGD "
         "crew; road surface cleaned and resurfaced the next day.", False),
    11: ("Board's lake division diverted the inflow sewage line to the "
         "STP, froth subsided within a week; water samples collected for "
         "lab testing show improvement.", True),
}

# Deliberate near-duplicate of SAMPLES[0] (~60 m away, same type, 2 days later).
DUPLICATE_OF_FIRST = (
    "The garbage pile on the footpath near the park entrance is still there "
    "and growing, please clear it", 12.9743, 77.6209, 10, 3)


def _utcnow_naive():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Resolved showcase complaints that are ALSO topped up into EXISTING
# databases (with sample citizens present) on the next start.
TOPUP_RESOLVED = [
    # (description, lat, lng, days_ago, final_status_path, address, note, confirmed)
    ("Construction rubble and household waste dumped along the storm drain "
     "behind the apartments, blocking water flow",
     12.9670, 77.6100, 18,
     "12th Main, HAL 2nd Stage, Bengaluru 560038",
     "Rubble removed by the solid-waste team with a tipper truck; the storm "
     "drain was desilted so water flows freely again. Site photos verified "
     "by the ward inspector.", True),
    ("Open drain overflowing into the main road junction every morning, "
     "slippery and dangerous for two-wheelers",
     12.9490, 77.6020, 15,
     "South End Circle, Basavanagudi, Bengaluru 560004",
     "Drain line jetted and the collapsed chamber rebuilt by the UGD crew; "
     "road surface cleaned and resurfaced the next day.", False),
    ("Frothy chemical foam floating on the lake edge near the walking track, "
     "strong sewage smell reported by morning walkers",
     12.9260, 77.6650, 20,
     "Bellandur Lake east edge, Kasavanahalli, Bengaluru 560035",
     "Board's lake division diverted the inflow sewage line to the STP, "
     "froth subsided within a week; water samples show improvement.", True),
]


def topup_resolved_samples(app):
    """
    Add the resolved showcase complaints (Municipal Corporation + Pollution
    Board) to an EXISTING database that lacks them - so older installs get
    the same resolved history as fresh ones. Runs once (skipped when the
    descriptions already exist); skipped in TESTING.
    """
    if app.config.get("TESTING"):
        return
    with app.app_context():
        if Department.query.first() is None:      # fresh db -> seeder handles it
            return
        citizen = User.query.filter_by(role="citizen").order_by(User.id).first()
        if citizen is None:
            return
        added = 0
        now = _utcnow_naive()
        for desc, lat, lng, days_ago, address, note, confirmed in TOPUP_RESOLVED:
            if Complaint.query.filter_by(description=clean_text(desc)).first():
                continue
            description = clean_text(desc)
            created = now - timedelta(days=days_ago)
            text_result = predict_text(description)
            keywords = matched_urgency_keywords(description)
            fused = combine(text_result, None)
            breakdown = prio_service.compute_priority(
                fused["type"], fused["confidence"], lat, lng, keywords, 0)
            department = route_service.resolve_department(db.session, fused["type"])
            if department is None:
                # 100% owner guarantee: same fallback the live form uses
                from app.services.escalation import fallback_department
                department = fallback_department(db.session)

            c = Complaint(
                citizen_id=citizen.id, description=description,
                latitude=lat, longitude=lng, address=address,
                predicted_type=text_result["type"],
                predicted_confidence=round(text_result["confidence"], 4),
                prediction_source=fused["source"],
                final_type=fused["type"],
                final_confidence=round(fused["confidence"], 4),
                needs_review=fused["needs_review"],
                severity_score=round(breakdown["severity"], 4),
                location_sensitivity=round(breakdown["location_sensitivity"], 4),
                report_count_factor=round(breakdown["report_count_factor"], 4),
                text_urgency=round(breakdown["text_urgency"], 4),
                priority_score=breakdown["priority_score"],
                priority_label=breakdown["priority_label"],
                matched_keywords=",".join(breakdown["matched_keywords"][:8]),
                department_id=department.id if department else None,
                report_count=1, status="Resolved",
                created_at=created, updated_at=created,
                resolved_at=created + timedelta(days=3))
            db.session.add(c)
            db.session.flush()
            c.code = f"ENV-{c.id:05d}"
            official_referrals.create_referrals(c)
            official_referrals.forward_referrals(c)

            t = created
            for i, status in enumerate(["Submitted", "Verified", "In Progress",
                                        "Resolved"]):
                if i > 0:
                    c.first_action_at = c.first_action_at or t
                    if not c.acked_by:
                        c.acked_by = "Meena Rao"
                db.session.add(StatusHistory(
                    complaint_id=c.id, status=status,
                    remark=["Complaint registered automatically by the system.",
                            "Photos and location verified by field staff.",
                            "Work assigned to the field team.",
                            "Issue fixed and site cleaned."][i],
                    changed_by="system" if i == 0 else "Meena Rao",
                    created_at=t))
                t = t + timedelta(hours=6 * (i + 1))
            c.resolution_note = note
            if confirmed:
                c.resolution_feedback = "confirmed"
                c.resolution_feedback_at = t
                db.session.add(StatusHistory(
                    complaint_id=c.id, status="Resolved",
                    remark="Citizen confirmed the issue is fixed. Thank you!",
                    changed_by=citizen.name, created_at=t))
            notif_service.notify_submitted(
                c, department.name if department else "Unassigned")
            added += 1
        if added:
            db.session.commit()
            print(f"[seed] topped up {added} resolved showcase complaint(s) "
                  f"(Municipal Corporation / Pollution Board).")


def seed_if_empty(app):
    """Seed the city data only when the database is completely empty."""
    if app.config.get("TESTING"):
        return
    with app.app_context():
        if Department.query.first() is not None:
            return

        print("[seed] empty database - creating departments, invite codes "
              "and sample complaints ...")
        now = _utcnow_naive()

        # --- departments + FIXED test invite codes --------------------------
        depts = {}
        for name, email, phone, code in DEPARTMENTS:
            d = Department(name=name, email=email, phone=phone, join_code=code)
            db.session.add(d)
            depts[name] = d
        db.session.flush()

        # --- routing rules (from config so they always match) ---------------
        for ctype, dept_name in Config.DEFAULT_ROUTES.items():
            note = Config.NOISE_NOTE if ctype == "Noise Pollution" else ""
            db.session.add(RoutingRule(complaint_type=ctype,
                                       department_id=depts[dept_name].id,
                                       note=note))

        # --- sensitive locations --------------------------------------------
        for name, kind, lat, lng in SENSITIVE:
            db.session.add(SensitiveLocation(name=name, kind=kind,
                                             latitude=lat, longitude=lng))

        # --- one live planned event (time-sensitive noise demo) --------------
        now_local = datetime.now()
        db.session.add(PlannedEvent(
            name="Cultural festival at the temple ground",
            category="festival",
            notes="Permitted celebrations near the temple ground. Noise is "
                  "expected until the end time; linked complaints are "
                  "auto-closed afterwards unless the noise continues.",
            latitude=12.9812, longitude=77.6216, radius_m=800,
            start_time=now_local - timedelta(hours=2),
            end_time=now_local + timedelta(hours=3),
            created_by="seed"))

        # --- sample citizens (random unpublished passwords) ------------------
        users = {}
        for name, email, phone in CITIZENS:
            u = User(name=name, email=email, phone=phone, role="citizen")
            u.set_password(secrets.token_urlsafe(16))
            db.session.add(u)
            users[email] = u
        db.session.flush()

        # --- sample complaints through the REAL AI + priority pipeline -------
        for s_idx, (desc, lat, lng, days_ago, path, author) in enumerate(SAMPLES):
            created = now - timedelta(days=days_ago)
            description = clean_text(desc)
            text_result = predict_text(description)
            keywords = matched_urgency_keywords(description)
            fused = combine(text_result, None)
            breakdown = prio_service.compute_priority(
                fused["type"], fused["confidence"], lat, lng, keywords, 0)
            department = route_service.resolve_department(db.session, fused["type"])

            c = Complaint(
                citizen_id=list(users.values())[author].id,
                description=description,
                latitude=lat, longitude=lng,
                address=ADDRESSES.get(s_idx, ""),
                predicted_type=text_result["type"],
                predicted_confidence=round(text_result["confidence"], 4),
                prediction_source=fused["source"],
                final_type=fused["type"],
                final_confidence=round(fused["confidence"], 4),
                needs_review=fused["needs_review"],
                severity_score=round(breakdown["severity"], 4),
                location_sensitivity=round(breakdown["location_sensitivity"], 4),
                report_count_factor=round(breakdown["report_count_factor"], 4),
                text_urgency=round(breakdown["text_urgency"], 4),
                priority_score=breakdown["priority_score"],
                priority_label=breakdown["priority_label"],
                matched_keywords=",".join(breakdown["matched_keywords"][:8]),
                department_id=department.id if department else None,
                report_count=1, status=path[-1],
                created_at=created, updated_at=created,
                resolved_at=created + timedelta(days=3)
                            if path[-1] == "Resolved" else None,
            )
            db.session.add(c)
            db.session.flush()
            c.code = f"ENV-{c.id:05d}"

            # official GBA/KSPCB/Police referral trail
            official_referrals.create_referrals(c)

            # status timeline
            t = created
            remarks = ["Complaint registered automatically by the system.",
                       "Photos and location verified by field staff.",
                       "Work assigned to the field team.",
                       "Issue fixed and site cleaned."]
            for i, status in enumerate(path):
                if i > 0:
                    c.first_action_at = c.first_action_at or t
                    if not c.acked_by:
                        c.acked_by = "Meena Rao"
                db.session.add(StatusHistory(
                    complaint_id=c.id, status=status,
                    remark=remarks[min(i, 3)],
                    changed_by="system" if i == 0 else "Meena Rao",
                    created_at=t))
                t = t + timedelta(hours=6 * (i + 1))

            # resolved cases carry the HOW-note + citizen verdict
            if path[-1] == "Resolved":
                note, confirmed = RESOLUTION_NOTES.get(
                    s_idx, ("Issue fixed by the field team and verified on site.", True))
                c.resolution_note = note
                if confirmed:
                    c.resolution_feedback = "confirmed"
                    c.resolution_feedback_at = t
                    db.session.add(StatusHistory(
                        complaint_id=c.id, status="Resolved",
                        remark="Citizen confirmed the issue is fixed. Thank you!",
                        changed_by=list(users.values())[author].name, created_at=t))
                official_referrals.forward_referrals(c)

        db.session.flush()

        # --- the deliberate duplicate ----------------------------------------
        desc, lat, lng, days_ago, author = DUPLICATE_OF_FIRST
        parent = (Complaint.query
                  .filter_by(is_duplicate=False)
                  .order_by(Complaint.id.asc()).first())
        text_result = predict_text(clean_text(desc))
        fused = combine(text_result, None)
        dup = Complaint(
            citizen_id=list(users.values())[author].id,
            description=clean_text(desc),
            latitude=lat, longitude=lng,
            predicted_type=text_result["type"],
            predicted_confidence=round(text_result["confidence"], 4),
            prediction_source=fused["source"],
            final_type=fused["type"], final_confidence=round(fused["confidence"], 4),
            is_duplicate=True, parent_id=parent.id,
            department_id=parent.department_id, status="Duplicate",
            created_at=now - timedelta(days=days_ago),
            updated_at=now - timedelta(days=days_ago))
        db.session.add(dup)
        db.session.flush()
        dup.code = f"ENV-{dup.id:05d}"
        db.session.add(StatusHistory(
            complaint_id=dup.id, status="Duplicate",
            remark=f"Matched existing case {parent.code}.",
            created_at=now - timedelta(days=days_ago)))
        parent.report_count += 1
        prio_service.recompute_priority_for(parent)
        db.session.commit()

        # --- in-app notifications so inboxes are not empty --------------------
        for c in Complaint.query.all():
            if c.is_duplicate:
                notif_service.notify_duplicate_merged(c, c.parent)
            else:
                notif_service.notify_submitted(
                    c, c.department.name if c.department else "Unassigned")
        db.session.commit()

        # --- console summary ---------------------------------------------------
        print("[seed] done.")
        print("[seed] ── TEST INVITE CODES for the authority portal ──────────")
        for _n, _e, _p, code in DEPARTMENTS:
            print(f"[seed]     {depts[_n].name:26s} -> {code}")
        print("[seed] ────────────────────────────────────────────────────────")
        print(f"[seed] complaints pre-registered: {Complaint.query.count()} "
              f"(from {len(users)} sample citizens)")
        print("[seed] register YOUR OWN citizen account from the landing page.")
