"""
Authentication routes.

Two completely separate entrances (per requirement):

  /citizen/login  + /citizen/register   - citizens only
  /authority/login + /register/authority - department staff only,
                                           requires the department's
                                           official invite code

Passwords are hashed with Werkzeug (salted PBKDF2). Roles:
  citizen   - submits and tracks complaints
  authority - department staff (own department's dashboard)
"""
from flask import Blueprint, flash, redirect, render_template, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app import db
from app.forms import AuthorityRegisterForm, LoginForm, RegisterForm
from app.models import Department, User

auth_bp = Blueprint("auth", __name__)


def _redirect_after_login():
    """Send each role straight to its own workspace."""
    if current_user.role == "citizen":
        return redirect(url_for("complaints.my_complaints"))
    if current_user.role == "authority":
        return redirect(url_for("authority.dashboard"))
    return redirect(url_for("main.index"))


# ---------------------------------------------------------------------------
# registration
# ---------------------------------------------------------------------------

@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return _redirect_after_login()
    form = RegisterForm()
    if form.validate_on_submit():
        user = User(
            name=form.name.data.strip(),
            email=form.email.data.strip().lower(),
            phone=(form.phone.data or "").strip(),
            role="citizen",                    # public registration is citizens only
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()
        login_user(user)
        flash(f"Welcome, {user.name}! Your citizen account is ready.", "success")
        return _redirect_after_login()
    return render_template("auth/register.html", form=form)


@auth_bp.route("/register/authority", methods=["GET", "POST"])
def register_authority():
    """Official staff onboarding: works only with the department invite code."""
    if current_user.is_authenticated:
        return _redirect_after_login()
    form = AuthorityRegisterForm()
    from config import Config
    form.department.choices = [
        (d.id, d.name) for d in Department.query.order_by(Department.name).all()
        if d.name != Config.ESCALATION_DESK_NAME   # internal desk is not joinable
    ]
    if form.validate_on_submit():
        dept = db.session.get(Department, form.department.data)
        # normalize what the officer typed/pasted: smart dashes from PDFs or
        # chats, spaces and casing all collapse to the canonical form
        code = (form.invite_code.data.strip()
                .replace("\u2013", "-").replace("\u2014", "-")
                .replace("\u2212", "-").replace(" ", "")
                .upper())
        if dept is None:
            flash("Please select your department.", "error")
        elif not dept.join_code:
            flash(f"'{dept.name}' has no invite code issued yet. "
                  f"Ask your department coordinator for the current code.",
                  "error")
        elif dept.join_code != code:
            flash(f"That invite code does not match {dept.name}. "
                  f"Codes are per department - make sure the department "
                  f"selected is the one your code belongs to.", "error")
        else:
            user = User(
                name=form.name.data.strip(),
                email=form.email.data.strip().lower(),
                phone=(form.phone.data or "").strip(),
                role="authority",
                department_id=dept.id,
            )
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.commit()
            login_user(user)
            flash(f"Official account created for {dept.name}. Welcome, {user.name}!",
                  "success")
            return _redirect_after_login()
    return render_template("auth/register_authority.html", form=form)


# ---------------------------------------------------------------------------
# Dedicated role entrances (completely separate interfaces per user type)
# ---------------------------------------------------------------------------

def _portal_login(template, portal_role, title):
    """
    Shared logic for the role-specific login pages. Each entrance ONLY lets
    its own role through - anyone else gets bounced with a hint to the
    correct door, so e.g. an authority can never sign in at the citizen page.
    """
    if current_user.is_authenticated:
        return _redirect_after_login()
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.strip().lower()).first()
        if user is None or not user.check_password(form.password.data):
            flash("Invalid email or password.", "error")
        elif not user.is_active:
            flash("This account has been deactivated.", "error")
        elif user.role != portal_role:
            doors = {
                "citizen":   ("citizen entrance", "auth.portal_citizen_login"),
                "authority": ("Authority portal", "auth.portal_authority_login"),
            }
            other_name, _other_ep = doors.get(
                user.role, ("citizen entrance", "auth.portal_citizen_login"))
            role_name = user.role.replace('_', ' ')
            art = "an" if role_name[0].lower() in "aeiou" else "a"
            flash(f"This is the {title} entrance - your account is {art} "
                  f"{role_name} account. Use the {other_name} instead.",
                  "error")
            return render_template(template, form=form, target_role=portal_role)
        else:
            login_user(user)
            flash(f"Welcome back, {user.name}!", "success")
            return _redirect_after_login()
    return render_template(template, form=form, target_role=portal_role)


@auth_bp.route("/citizen/login", methods=["GET", "POST"])
def portal_citizen_login():
    return _portal_login("auth/login_citizen.html", "citizen", "citizen")


@auth_bp.route("/citizen/register", methods=["GET", "POST"])
def portal_citizen_register():
    """Citizen-only registration page (no invite code needed)."""
    if current_user.is_authenticated:
        return _redirect_after_login()
    form = RegisterForm()
    if form.validate_on_submit():
        user = User(
            name=form.name.data.strip(),
            email=form.email.data.strip().lower(),
            phone=(form.phone.data or "").strip(),
            role="citizen",
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()
        login_user(user)
        flash(f"Welcome, {user.name}! Your citizen account is ready.", "success")
        return _redirect_after_login()
    return render_template("auth/register_citizen.html", form=form)


@auth_bp.route("/authority/login", methods=["GET", "POST"])
def portal_authority_login():
    """Department-officer entrance - citizens are rejected here."""
    return _portal_login("auth/login_authority.html", "authority", "Authority portal")


# ---------------------------------------------------------------------------
# login / logout
# ---------------------------------------------------------------------------

@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """
    Combined fallback login (used when a protected page redirects a signed-out
    visitor). The separate citizen / authority entrances remain the primary
    doors; this page simply signs the account in and routes it to its portal.
    """
    if current_user.is_authenticated:
        return _redirect_after_login()
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.strip().lower()).first()
        if user is None or not user.check_password(form.password.data):
            flash("Invalid email or password.", "error")
        elif not user.is_active:
            flash("This account has been deactivated.", "error")
        else:
            login_user(user)
            flash(f"Welcome back, {user.name}!", "success")
            return _redirect_after_login()
    return render_template("auth/login.html", form=form)


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("main.index"))
