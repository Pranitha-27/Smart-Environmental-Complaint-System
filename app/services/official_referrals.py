"""
Official referrals: link every complaint to the REAL government channels
(GBA / KSPCB / Police) and maintain the proof trail shown to the citizen.

Honesty note (also shown in the UI): the reference numbers generated here
(e.g. GBA-ENV-00010) are OUR referral references for the citizen to quote
when filing/following up on the official portal or helpline — we cannot file
into government systems programmatically without an official API. The proof
of registration is our public tracking receipt + QR; the proof that the
authorities are acting is the acknowledgement stamp + status timeline.
"""
from app import db
from app.models import OfficialReferral
from config import Config


def channels_for(complaint_type):
    return Config.OFFICIAL_CHANNELS.get(complaint_type, [])


def create_referrals(complaint):
    """Prepare one referral per relevant agency for a new complaint."""
    made = []
    for ch in channels_for(complaint.final_type):
        reference = f"{ch['prefix']}-{complaint.code}"
        if OfficialReferral.query.filter_by(reference=reference).first():
            continue
        ref = OfficialReferral(
            complaint_id=complaint.id,
            agency=ch["agency"],
            prefix=ch["prefix"],
            reference=reference,
            portal_url=ch["portal"],
            helpline=ch["helpline"],
            note=ch["note"],
            status="prepared",
        )
        db.session.add(ref)
        made.append(ref)
    if made:
        db.session.commit()
    return made


def forward_referrals(complaint):
    """
    Called on the FIRST staff action (acknowledgement / status change):
    marks every referral as 'forwarded' — the proof that the department has
    picked the case up and the official referral is active.
    """
    refs = OfficialReferral.query.filter_by(complaint_id=complaint.id,
                                            status="prepared").all()
    from app.models import utcnow
    for ref in refs:
        ref.status = "forwarded"
        ref.forwarded_at = utcnow()
    if refs:
        db.session.commit()
    return refs


def referral_summary(complaint):
    """Short text for notification bodies: agency + reference pairs."""
    refs = OfficialReferral.query.filter_by(complaint_id=complaint.id).all()
    return " · ".join(f"{r.prefix} ref {r.reference}" for r in refs)
