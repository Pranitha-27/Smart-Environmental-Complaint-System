"""
Application factory for the Smart Environmental Complaint System.

This file creates the Flask app, initialises the extensions
(SQLAlchemy database, Flask-Login, CSRF protection) and registers the
blueprints (route groups). Everything else in app/ plugs in here.
"""
import logging
import os
from logging.handlers import RotatingFileHandler

from datetime import datetime

from flask import Flask, render_template, request
from flask_login import LoginManager, current_user
from flask_wtf import CSRFProtect
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate

# Shared extension objects (imported by models.py and routes).
db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()
migrate = Migrate()


def _setup_logging(app):
    """
    Structured logging: everything goes to logs/app.log (rotating, 1 MB x 5)
    AND to the console. Use app.logger.info(...) / logging.getLogger(...)
    everywhere instead of print() so events carry a timestamp and level.
    """
    os.makedirs(app.config["LOG_DIR"], exist_ok=True)
    handler = RotatingFileHandler(app.config["LOG_DIR"] / "app.log",
                                  maxBytes=1_000_000, backupCount=5,
                                  encoding="utf-8")
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)
    logging.getLogger("werkzeug").addHandler(handler)
    logging.getLogger("ml").addHandler(handler)


def _ensure_schema():
    """
    Tiny auto-migration for older database files.

    db.create_all() only creates MISSING tables - it never adds columns to
    tables that already exist. If you run a newer version of the app on an
    older app.db (e.g. created before the planned-events feature), we simply
    ALTER TABLE the missing columns in, keeping all existing data.
    """
    from sqlalchemy import inspect, text

    inspector = inspect(db.engine)
    if not inspector.has_table("complaints"):
        return                                    # fresh database, nothing to do
    cols = {c["name"] for c in inspector.get_columns("complaints")}
    with db.engine.begin() as conn:
        if "event_id" not in cols:                # planned-events feature
            conn.execute(text("ALTER TABLE complaints ADD COLUMN event_id INTEGER"))
            print("[schema] added complaints.event_id (auto-migration)")

    if inspector.has_table("users"):
        ucols = {c["name"] for c in inspector.get_columns("users")}
        with db.engine.begin() as conn:
            if "is_active" not in ucols:          # admin user-management feature
                conn.execute(text(
                    "ALTER TABLE users ADD COLUMN is_active BOOLEAN DEFAULT 1 "
                    "NOT NULL"))
                print("[schema] added users.is_active (auto-migration)")

    # official invite codes (authority self-registration)
    if inspector.has_table("departments"):
        dcols = {c["name"] for c in inspector.get_columns("departments")}
        if "join_code" not in dcols:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE departments ADD COLUMN join_code VARCHAR(20)"))
                print("[schema] added departments.join_code (auto-migration)")
        # ---- self-heal databases carried over from older versions --------
        # 1. old desk name ("Escalation Desk (Admin)") is renamed - the admin
        #    role no longer exists
        from config import Config as _Cfg
        from app.models import Department, generate_join_code
        old_desk = Department.query.filter_by(name="Escalation Desk (Admin)").first()
        if old_desk is not None:
            old_desk.name = _Cfg.ESCALATION_DESK_NAME
            old_desk.join_code = None            # never joinable by officers
            print("[schema] renamed department 'Escalation Desk (Admin)' -> "
                  f"'{_Cfg.ESCALATION_DESK_NAME}'")
        # 2. the three demo departments ALWAYS answer their published TEST
        #    codes - even when the database is old and had random codes before.
        #    Any other department without a code gets a fresh random one.
        test_codes = {"Municipal Corporation": "MCC-DEMO1",
                      "Pollution Control Board": "PCB-DEMO1",
                      "Police Department": "POL-DEMO1"}
        for d in Department.query.all():
            if d.name == _Cfg.ESCALATION_DESK_NAME:
                continue                          # desk is internal, not joinable
            wanted = test_codes.get(d.name)
            if wanted and d.join_code != wanted:
                d.join_code = wanted
                print(f"[schema] invite code for '{d.name}' set to {wanted}")
            elif d.join_code is None:
                d.join_code = generate_join_code()
                print(f"[schema] issued invite code for '{d.name}': {d.join_code}")
        db.session.commit()

    # engagement/retention columns
    if inspector.has_table("complaints"):
        ecols = {c["name"] for c in inspector.get_columns("complaints")}
        for name, sqltype in (("resolution_feedback", "VARCHAR(20)"),
                              ("resolution_feedback_at", "DATETIME"),
                              ("resolution_note", "TEXT"),
                              ("resolution_photo_filename", "VARCHAR(255)"),
                              ("nudge_count", "INTEGER"),
                              ("last_nudge_at", "DATETIME"),
                              ("address", "VARCHAR(255)")):
            if name not in ecols:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        f"ALTER TABLE complaints ADD COLUMN {name} {sqltype}"))
                print(f"[schema] added complaints.{name} (auto-migration)")
    if inspector.has_table("users"):
        useencols = {c["name"] for c in inspector.get_columns("users")}
        if "last_seen_at" not in useencols:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN last_seen_at DATETIME"))
            print("[schema] added users.last_seen_at (auto-migration)")

    # official referrals (GBA / KSPCB / Police proof trail)
    if inspector.has_table("complaints") and not inspector.has_table("official_referrals"):
        from app.models import OfficialReferral
        OfficialReferral.__table__.create(db.engine)
        print("[schema] created official_referrals table (auto-migration)")

    # real-gateway delivery tracking on notifications
    if inspector.has_table("notifications"):
        ncols = {c["name"] for c in inspector.get_columns("notifications")}
        if "delivery_status" not in ncols:
            with db.engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE notifications ADD COLUMN delivery_status "
                    "VARCHAR(20) DEFAULT 'simulated' NOT NULL"))
                print("[schema] added notifications.delivery_status (auto-migration)")

    # escalation feature columns (added one by one, keeps old databases alive)
    esc_cols = {"first_action_at": "DATETIME", "acked_by": "VARCHAR(120)",
                "escalation_level": "INTEGER DEFAULT 0",
                "reminder_count": "INTEGER DEFAULT 0",
                "last_reminder_at": "DATETIME"}
    for name, sqltype in esc_cols.items():
        if name not in cols:
            with db.engine.begin() as conn:
                conn.execute(text(
                    f"ALTER TABLE complaints ADD COLUMN {name} {sqltype}"))
                print(f"[schema] added complaints.{name} (auto-migration)")


def create_app(config_class=None):
    """Create and configure the Flask application (application factory)."""
    app = Flask(__name__)
    app.config.from_object(config_class or __import__("config").Config)

    # Make sure runtime folders exist.
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["LOG_DIR"], exist_ok=True)
    os.makedirs(app.config["MODELS_DIR"], exist_ok=True)

    # Structured logging (logs/app.log + console).
    _setup_logging(app)

    # Initialise extensions.
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    migrate.init_app(app, db)

    # Import models *inside* the factory to avoid circular imports.
    from app.models import User

    # Auto-create tables the first time the app runs (SQLite = zero setup),
    # then apply a tiny auto-migration for older database files.
    # SKIP_DB_BOOTSTRAP=1 skips both (used by alembic autogenerate).
    if os.environ.get("SKIP_DB_BOOTSTRAP") != "1":
        with app.app_context():
            db.create_all()
            _ensure_schema()
        # first-run seeding: departments + test invite codes + sample
        # complaints so the authority portal has a working queue immediately
        from app.seed_data import seed_if_empty, topup_resolved_samples
        seed_if_empty(app)
        topup_resolved_samples(app)

    # Flask-Login: how to load a user from the session, and where to redirect
    # anonymous users when they hit a @login_required page.
    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to continue."

    # Register blueprints (route groups).
    from app.routes.auth import auth_bp
    from app.routes.main import main_bp
    from app.routes.complaints import complaints_bp
    from app.routes.authority import authority_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(complaints_bp)
    app.register_blueprint(authority_bp)

    # ---- Template helpers available on every page -------------------------
    from app.services.ml_service import ai_status

    @app.context_processor
    def inject_globals():
        """Variables injected into every template render."""
        from flask_login import current_user
        from app.models import Notification

        unread = 0
        if current_user.is_authenticated:
            unread = Notification.query.filter_by(
                user_id=current_user.id, is_read=False
            ).count()
        return {
            "unread_count": unread,
            "ai_status": ai_status(),           # e.g. {"text": "trained", "image": "demo"}
            "APP_NAME": "Smart Environmental Complaint System",
        }

    # Friendly date formatting filter: {{ c.created_at|dtfmt }}
    @app.template_filter("dtfmt")
    def dtfmt(value):
        return value.strftime("%d %b %Y, %H:%M") if value else "-"

    # ---- Small friendly error pages -----------------------------------------
    @app.errorhandler(403)
    def forbidden(e):
        return render_template("error.html", code=403, message="You are not allowed to view this page."), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("error.html", code=404, message="Page not found."), 404

    @app.errorhandler(413)
    def too_large(e):
        from flask import flash, redirect, request
        flash("Upload too large: photos must be under 5 MB.", "error")
        return redirect(request.referrer or "/")

    @app.errorhandler(400)
    def bad_request(e):
        # Usually an expired CSRF token.
        from flask import flash, redirect, request
        flash("Your session expired or the form token was invalid. Please try again.", "error")
        return redirect(request.referrer or "/")

    @app.after_request
    def _touch_last_seen(response):
        """Remember when a logged-in user was last active (engagement banner)."""
        try:
            if current_user.is_authenticated and request.endpoint not in (
                    "static", "complaints.qr_code", "main.track_qr"):
                from app.models import utcnow
                current_user.last_seen_at = utcnow()
                db.session.commit()
        except Exception:
            db.session.rollback()
        return response

    @app.template_filter("leaderboard_name")
    def _leaderboard_name(full_name):
        """Privacy-friendly: 'Anita Desai' -> 'Anita D.'"""
        parts = (full_name or "").strip().split()
        if len(parts) >= 2:
            return f"{parts[0]} {parts[-1][0].upper()}."
        return full_name

    @app.template_global("leaderboard_name")
    def _leaderboard_name_global(full_name):
        return _leaderboard_name(full_name)

    app.logger.info("Application created: mode=%s db=%s",
                    "TESTING" if app.config.get("TESTING") else "production",
                    app.config["SQLALCHEMY_DATABASE_URI"].split("/")[-1])
    return app
