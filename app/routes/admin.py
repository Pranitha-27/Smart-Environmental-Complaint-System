"""
Admin module (Phase 6) - the central administration dashboard.

Only users with role == "admin" may open these pages.

  /admin                     - overview: per-department workload, users, charts
  /admin/department/<id>     - drill into ONE authority's complaint queue
  /admin/users               - create users, change roles/departments,
                               reset passwords, activate/deactivate
  /admin/departments         - create / edit departments
  /admin/routing             - edit the type -> department routing rules
  /admin/locations           - manage sensitive locations (priority input)
  /admin/overrides           - audit log of every AI override

Citizens are "addressed" by staff through status updates with remarks; the
admin can do the same from the drill-down view (it links to the staff
complaint page), and can monitor every department from here.
"""
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Blueprint, abort, flash, redirect, render_template, request, url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import or_
from sqlalchemy.orm import joinedload

from app import db
from app.models import (
    Complaint, Department, Notification, OverrideLog, RoutingRule,
    SensitiveLocation, StatusHistory, User, utcnow,
)
from config import Config

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def admin_required(view):
    """Allow only administrators (stricter than staff_required)."""
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.role != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def generate_join_code():
    """Random per-department invite code, e.g. 'K7Q2-M9XP'."""
    import secrets
    import string
    alphabet = string.ascii_uppercase + string.digits
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4))
                    for _ in range(2))


def department_stats():
    """Per-department workload numbers for the overview page."""
    stats = []
    for dept in Department.query.order_by(Department.name).all():
        items = Complaint.query.filter(Complaint.department_id == dept.id,
                                       Complaint.is_duplicate.is_(False)).all()
        open_items = [c for c in items if c.status in Config.OPEN_STATUSES]
        resolved = [c for c in items if c.status == "Resolved" and c.resolved_at]
        avg_days = None
        if resolved:
            total = sum((c.resolved_at - c.created_at).total_seconds()
                        for c in resolved)
            avg_days = round(total / len(resolved) / 86400.0, 1)
        staff = User.query.filter_by(department_id=dept.id,
                                     role="authority").count()
        stats.append({
            "dept": dept,
            "total": len(items),
            "open": len(open_items),
            "high_open": sum(1 for c in open_items if c.priority_label == "High"),
            "resolved": len(resolved),
            "avg_days": avg_days,
            "staff": staff,
        })
    # complaints with no department at all (routing missing)
    unassigned = Complaint.query.filter(Complaint.department_id.is_(None),
                                        Complaint.is_duplicate.is_(False)).count()
    return stats, unassigned


def current_rule_map():
    """complaint_type -> RoutingRule row (may be missing for some types)."""
    rules = {r.complaint_type: r for r in RoutingRule.query.all()}
    return rules


# ---------------------------------------------------------------------------
# routes
# ---------------------------------------------------------------------------

@admin_bp.route("/")
@admin_required
def overview():
    # lazy crons
    from app.services.events import sweep_events
    from app.services.escalation import run_escalation_sweep
    sweep_events()
    esc = run_escalation_sweep()

    escalated = (Complaint.query
                 .filter(Complaint.escalation_level >= 1,
                         Complaint.is_duplicate.is_(False))
                 .order_by(Complaint.escalation_level.desc(),
                           Complaint.priority_score.desc())
                 .limit(10).all())

    stats, unassigned = department_stats()
    users = User.query.order_by(User.role, User.name).all()
    recent = (Complaint.query
              .options(joinedload(Complaint.department),
                       joinedload(Complaint.citizen))
              .filter_by(is_duplicate=False)
              .order_by(Complaint.created_at.desc()).limit(8).all())
    overrides = (OverrideLog.query.order_by(OverrideLog.created_at.desc())
                 .limit(6).all())
    if esc and (esc["reminded"] or esc["bumped"] or esc["moved"]):
        flash(f"Escalation sweep: {esc['reminded']} reminder(s) sent, "
              f"{esc['bumped']} priority bump(s), {esc['moved']} case(s) moved "
              f"to the Escalation Desk.", "warning")

    return render_template("admin/overview.html", stats=stats,
                           unassigned=unassigned, users=users,
                           recent=recent, overrides=overrides,
                           escalated=escalated,
                           dept_names=[s["dept"].name for s in stats],
                           open_counts=[s["open"] for s in stats],
                           resolved_counts=[s["resolved"] for s in stats])


@admin_bp.route("/department/<int:dept_id>")
@admin_required
def department_detail(dept_id):
    """Drill-down: the complaint queue of ONE authority/department."""
    dept = db.get_or_404(Department, dept_id)
    # joinedload: load citizen + department in the SAME query (avoids the
    # classic N+1 problem where the template fires one query per row).
    items = (Complaint.query
             .options(joinedload(Complaint.citizen),
                      joinedload(Complaint.department))
             .filter_by(department_id=dept.id, is_duplicate=False)
             .order_by(Complaint.priority_score.desc().nullslast(),
                       Complaint.created_at.desc()).all())
    open_items = [c for c in items if c.status in Config.OPEN_STATUSES]
    staff = User.query.filter(User.department_id == dept.id,
                              User.role == "authority").all()
    return render_template("admin/department_detail.html", dept=dept,
                           items=items, open_count=len(open_items),
                           high_open=sum(1 for c in open_items
                                         if c.priority_label == "High"),
                           staff=staff, statuses=Config.STATUSES)


@admin_bp.route("/users", methods=["GET", "POST"])
@admin_required
def users():
    """Create accounts and manage existing ones."""
    depts = Department.query.order_by(Department.name).all()

    if request.method == "POST":
        action = request.form.get("action")

        if action == "create":
            name = (request.form.get("name") or "").strip()
            email = (request.form.get("email") or "").strip().lower()
            phone = (request.form.get("phone") or "").strip()
            role = request.form.get("role", "citizen")
            dept_id = request.form.get("department_id", "")
            password = request.form.get("password") or ""
            if role not in ("citizen", "authority", "admin"):
                flash("Invalid role.", "error")
            elif len(password) < 6:
                flash("Password must be at least 6 characters.", "error")
            elif User.query.filter_by(email=email).first():
                flash("That email is already registered.", "error")
            else:
                u = User(name=name, email=email, phone=phone, role=role,
                         department_id=int(dept_id) if dept_id else None)
                u.set_password(password)
                db.session.add(u)
                db.session.commit()
                flash(f"Account created for {name} ({role}).", "success")
            return redirect(url_for("admin.users"))

        return redirect(url_for("admin.users"))

    return render_template("admin/users.html",
                           users=User.query.order_by(User.role, User.name).all(),
                           depts=depts)


@admin_bp.route("/users/<int:user_id>/edit", methods=["POST"])
@admin_required
def user_edit(user_id):
    """Change role / department / active flag / reset password."""
    u = db.get_or_404(User, user_id)
    u.role = request.form.get("role", u.role)
    if u.role not in ("citizen", "authority", "admin"):
        u.role = "citizen"
    dept_id = request.form.get("department_id", "")
    u.department_id = int(dept_id) if dept_id else None
    new_password = request.form.get("password") or ""
    if new_password:
        if len(new_password) < 6:
            flash("Password not changed - it must be at least 6 characters.",
                  "error")
        else:
            u.set_password(new_password)
            flash(f"Password reset for {u.name}.", "success")
    db.session.commit()
    flash(f"Account {u.email} updated.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@admin_required
def user_toggle(user_id):
    """Activate / deactivate an account (deactivated users cannot log in)."""
    u = db.get_or_404(User, user_id)
    if u.id == current_user.id:
        flash("You cannot deactivate your own admin account.", "error")
        return redirect(url_for("admin.users"))
    u.is_active = not u.is_active
    db.session.commit()
    state = "activated" if u.is_active else "deactivated"
    flash(f"Account {u.email} {state}.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.route("/departments", methods=["GET", "POST"])
@admin_required
def departments():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "create":
            name = (request.form.get("name") or "").strip()
            if name and not Department.query.filter_by(name=name).first():
                dept = Department(
                    name=name,
                    email=(request.form.get("email") or "").strip(),
                    phone=(request.form.get("phone") or "").strip())
                # issue the first invite code immediately - officers can
                # register as soon as the admin shares this code with them
                dept.join_code = generate_join_code()
                db.session.add(dept)
                db.session.commit()
                flash(f"Department '{name}' created. Invite code for officer "
                      f"registration: {dept.join_code}", "success")
            else:
                flash("Department name missing or already exists.", "error")
            return redirect(url_for("admin.departments"))
        if action == "edit":
            d = db.session.get(Department,
                               int(request.form.get("dept_id", 0)))
            if d:
                d.email = (request.form.get("email") or "").strip()
                d.phone = (request.form.get("phone") or "").strip()
                db.session.commit()
                flash(f"Department '{d.name}' updated.", "success")
            return redirect(url_for("admin.departments"))

    depts = Department.query.order_by(Department.name).all()
    counts = {d.id: Complaint.query.filter(
        Complaint.department_id == d.id,
        Complaint.is_duplicate.is_(False),
        Complaint.status.in_(Config.OPEN_STATUSES)).count() for d in depts}
    return render_template("admin/departments.html", depts=depts, counts=counts)


@admin_bp.route("/departments/<int:dept_id>/invite-code", methods=["POST"])
def regenerate_invite_code(dept_id):
    """Issue or rotate the official invite code of a department.

    Officers of that department need this code (plus their own email and a
    password) to create their accounts on the Authority registration page."""
    code = generate_join_code()
    dept = db.session.get(Department, dept_id) or abort(404)
    dept.join_code = code
    db.session.commit()
    # audit trail (invite codes are not complaint-scoped, so app log not OverrideLog)
    from flask import current_app
    current_app.logger.info("ADMIN %s issued a new invite code for department %s",
                            current_user.email, dept.name)
    flash(f"New invite code for {dept.name}: {code} — share it only with that "
          f"department's officers.", "success")
    return redirect(url_for("admin.departments"))


@admin_bp.route("/routing", methods=["GET", "POST"])
@admin_required
def routing():
    """Edit which department handles each complaint type."""
    if request.method == "POST":
        depts = {d.id: d for d in Department.query.all()}
        for ctype in Config.COMPLAINT_TYPES:
            dept_id = request.form.get(f"dept_{ctype}", "")
            note = (request.form.get(f"note_{ctype}") or "").strip()[:255]
            rule = RoutingRule.query.filter_by(complaint_type=ctype).first()
            if dept_id and int(dept_id) in depts:
                if rule:
                    rule.department_id = int(dept_id)
                    rule.note = note
                else:
                    db.session.add(RoutingRule(
                        complaint_type=ctype, department_id=int(dept_id),
                        note=note))
            # empty selection -> keep the existing rule (no delete here)
        db.session.commit()
        flash("Routing rules saved. New complaints will use them immediately.",
              "success")
        return redirect(url_for("admin.routing"))

    rules = current_rule_map()
    depts = Department.query.order_by(Department.name).all()
    rows = []
    for ctype in Config.COMPLAINT_TYPES:
        rule = rules.get(ctype)
        fallback = Config.DEFAULT_ROUTES.get(ctype, "-")
        rows.append({
            "type": ctype,
            "rule": rule,
            "fallback": fallback,
        })
    return render_template("admin/routing.html", rows=rows, depts=depts,
                           noise_note=Config.NOISE_NOTE)


@admin_bp.route("/locations", methods=["GET", "POST"])
@admin_required
def locations():
    """Sensitive locations used by the priority formula."""
    if request.method == "POST":
        action = request.form.get("action")
        if action == "create":
            name = (request.form.get("name") or "").strip()
            kind = request.form.get("kind", "school")
            try:
                lat = float(request.form.get("latitude"))
                lng = float(request.form.get("longitude"))
            except (TypeError, ValueError):
                flash("Latitude/longitude must be numbers.", "error")
                return redirect(url_for("admin.locations"))
            if not name or kind not in ("school", "hospital", "water_body"):
                flash("Name and a valid kind are required.", "error")
            else:
                db.session.add(SensitiveLocation(name=name, kind=kind,
                                                 latitude=lat, longitude=lng))
                db.session.commit()
                flash(f"'{name}' added - nearby complaints now score higher.",
                      "success")
            return redirect(url_for("admin.locations"))
        if action == "delete":
            loc = db.session.get(SensitiveLocation,
                                 int(request.form.get("loc_id", 0)))
            if loc:
                db.session.delete(loc)
                db.session.commit()
                flash(f"'{loc.name}' removed.", "success")
            return redirect(url_for("admin.locations"))

    locs = SensitiveLocation.query.order_by(SensitiveLocation.kind,
                                            SensitiveLocation.name).all()
    return render_template("admin/locations.html", locs=locs)


@admin_bp.route("/overrides")
@admin_required
def overrides():
    """Audit log: every time staff overruled the AI."""
    items = (OverrideLog.query.order_by(OverrideLog.created_at.desc())
             .limit(200).all())
    return render_template("admin/overrides.html", items=items)
