"""
Central configuration for the Smart Environmental Complaint System.

Every number a student may want to experiment with (priority weights,
thresholds, keyword lists, routing map, duplicate rules) lives HERE so
that no other code file has to change when you tune the system.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


class Config:
    # --- Flask basics ------------------------------------------------------
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")
    # SQLite database file. Override with the DATABASE_URL env var if needed.
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "sqlite:///" + str(BASE_DIR / "app.db")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # --- Folders and uploads -------------------------------------------------
    UPLOAD_FOLDER = BASE_DIR / "app" / "static" / "uploads"
    LOG_DIR = BASE_DIR / "logs"
    DATA_DIR = BASE_DIR / "data"
    TEXT_DATA_PATH = DATA_DIR / "text" / "complaints.csv"
    MODELS_DIR = BASE_DIR / "models"
    TEXT_MODEL_PATH = MODELS_DIR / "text_model.pkl"
    IMAGE_MODEL_PATH = MODELS_DIR / "image_model.keras"
    IMAGE_LABELS_PATH = MODELS_DIR / "image_labels.json"

    # --- Upload limits -----------------------------------------------------
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024                # whole request: max 5 MB
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    # --- Domain constants ----------------------------------------------------
    # The 5 real complaint types a citizen can report. "Irrelevant" is used
    # internally by the AI for spam, it is never shown as a choice.
    COMPLAINT_TYPES = [
        "Waste Dumping", "Water Pollution", "Air Pollution",
        "Noise Pollution", "Sewage Overflow",
    ]
    STATUSES = ["Submitted", "Verified", "In Progress", "Resolved", "Rejected"]
    OPEN_STATUSES = ["Submitted", "Verified", "In Progress"]  # still unresolved

    CITY_CENTER = (12.9716, 77.5946)   # Bengaluru - default map centre

    # --- Real notification gateways (optional) ---------------------------------
    # Credentials are read from ENVIRONMENT VARIABLES first (never hard-coded).
    # Configure any ONE SMS provider and/or an SMTP account and notifications
    # are delivered for real; with nothing set the system records them as
    # "simulated" so it always works. See README -> "Real SMS & e-mail".
    SMS_PROVIDER = os.environ.get("SMS_PROVIDER")          # twilio|fast2sms|msg91 (auto-detected)
    TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID")
    TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN")
    TWILIO_FROM_NUMBER = os.environ.get("TWILIO_FROM_NUMBER")
    FAST2SMS_API_KEY = os.environ.get("FAST2SMS_API_KEY")
    FAST2SMS_ROUTE = os.environ.get("FAST2SMS_ROUTE", "q")
    MSG91_AUTH_KEY = os.environ.get("MSG91_AUTH_KEY")
    MSG91_SENDER_ID = os.environ.get("MSG91_SENDER_ID", "ENVCMP")
    MSG91_ROUTE = os.environ.get("MSG91_ROUTE", "4")
    SMTP_HOST = os.environ.get("SMTP_HOST")                # e.g. smtp.gmail.com
    SMTP_PORT = os.environ.get("SMTP_PORT", "587")
    SMTP_USER = os.environ.get("SMTP_USER")
    SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD")        # Gmail: App Password
    SMTP_FROM = os.environ.get("SMTP_FROM")
    SMTP_USE_TLS = os.environ.get("SMTP_USE_TLS", "1")

    # --- Official government channels (verified public portals/helplines) --------
    # Each complaint type is linked to the REAL government channel where the same
    # issue can be filed/followed up. GBA helpline 1533 + WhatsApp 9448197197 and
    # Sahaaya 2.0 are the official citizen grievance channels of the Greater
    # Bengaluru Authority; KSPCB handles water/air (and chronic) pollution;
    # 112 is India's national emergency/ERSS line for immediate noise issues.
    OFFICIAL_CHANNELS = {
        "Waste Dumping": [
            {"agency": "Greater Bengaluru Authority (GBA) — Solid Waste Management",
             "prefix": "GBA",
             "portal": "https://www.bbmp.gov.in",
             "helpline": "1533 (GBA helpline) · WhatsApp 94481 97197 (with photos)",
             "whatsapp": "https://wa.me/919448197197",
             "note": "Sahaaya 2.0 app · complaints monitored by the Integrated Command & Control Centre"},
        ],
        "Sewage Overflow": [
            {"agency": "Greater Bengaluru Authority (GBA) — Storm Water Drains / Sewerage",
             "prefix": "GBA",
             "portal": "https://www.bbmp.gov.in",
             "helpline": "1533 (GBA helpline) · WhatsApp 94481 97197 (with photos)",
             "whatsapp": "https://wa.me/919448197197",
             "note": "Sahaaya 2.0 app · health-hazard category, prioritised by GBA field units"},
        ],
        "Water Pollution": [
            {"agency": "Karnataka State Pollution Control Board (KSPCB)",
             "prefix": "KSPCB",
             "portal": "https://kspcb.karnataka.gov.in",
             "helpline": "Helpline / regional office contacts on the portal",
             "note": "Written complaint or e-mail to the regional office triggers an inspection"},
        ],
        "Air Pollution": [
            {"agency": "Karnataka State Pollution Control Board (KSPCB)",
             "prefix": "KSPCB",
             "portal": "https://kspcb.karnataka.gov.in",
             "helpline": "Helpline / regional office contacts on the portal",
             "note": "Construction dust, industrial emissions, open burning — KSPCB enforcement"},
        ],
        "Noise Pollution": [
            {"agency": "Karnataka Police (Bengaluru City)",
             "prefix": "POL",
             "portal": "https://kspolice.karnataka.gov.in",
             "helpline": "112 (emergency / ERSS) for immediate noise violations",
             "note": "Loudspeakers after 10 PM, late-night construction — immediate police action"},
            {"agency": "Karnataka State Pollution Control Board (KSPCB)",
             "prefix": "KSPCB",
             "portal": "https://kspcb.karnataka.gov.in",
             "helpline": "Helpline / regional office contacts on the portal",
             "note": "Chronic / industrial / construction noise — regulatory record & notices"},
        ],
    }

    # --- Priority policy ---------------------------------------------------------
    # Environmental-hazard complaint types can never be classed below the given
    # band (citizen requirement: garbage dumping & pollution are ALWAYS at least
    # High so authorities must act). Noise/Irrelevant stay formula-driven.
    PRIORITY_TYPE_FLOORS = {
        "Waste Dumping":   "High",
        "Water Pollution": "High",
        "Air Pollution":   "High",
        "Sewage Overflow": "High",
    }

    # --- AI behaviour ----------------------------------------------------------
    # If the AI says "Irrelevant" with confidence >= SPAM_REJECT_CONFIDENCE,
    # the complaint is refused as spam.
    SPAM_REJECT_CONFIDENCE = 0.60
    # If both image and text predictions are below this, flag for manual review.
    NEEDS_REVIEW_CONFIDENCE = 0.50

    # --- Prioritisation (all components normalised to 0-1) --------------------
    # priority_score = 0.40*severity + 0.30*location + 0.20*reports + 0.10*urgency
    PRIORITY_WEIGHTS = {"severity": 0.40, "location": 0.30, "reports": 0.20, "urgency": 0.10}
    PRIORITY_THRESHOLDS = {"high": 0.70, "medium": 0.40}   # >=0.70 High, >=0.40 Medium, else Low

    # severity = 0.60 * base_severity[type] + 0.40 * model_confidence
    SEVERITY_TYPE_WEIGHT = 0.60
    SEVERITY_CONF_WEIGHT = 0.40
    BASE_SEVERITY = {          # per-type danger level chosen by domain knowledge
        "Waste Dumping":   0.70,
        "Water Pollution": 0.85,
        "Air Pollution":   0.80,
        "Noise Pollution": 0.50,   # nuisance, less dangerous -> lowest of the real types
        "Sewage Overflow": 0.90,   # health hazard -> highest
        "Irrelevant":      0.10,
    }

    # location_sensitivity: distance to nearest school / hospital / water body
    SENSITIVE_RADIUS_M = 500        # only counted within this radius
    SENSITIVE_NEAR_M = 200          # closer than this -> full score
    SENSITIVE_SCORE_NEAR = 1.0
    SENSITIVE_SCORE_FAR = 0.6       # between 200 m and 500 m
    SENSITIVE_SCORE_NONE = 0.1      # no sensitive location nearby

    # report_count_factor: how many similar reports exist nearby (capped)
    REPORT_COUNT_CAP = 5            # 5+ nearby reports -> factor 1.0

    # text_urgency: urgent keywords found in the description
    URGENCY_KEYWORDS = [
        "overflow", "chemical", "dead fish", "smoke", "children", "toxic",
        "burst", "flooding", "fire", "hospital", "school", "contaminated",
        "disease", "mosquitoes", "foul smell", "urgent", "dangerous", "unbearable",
    ]
    URGENCY_KEYWORD_CAP = 3         # 3+ distinct keywords -> urgency 1.0

    # --- Service-level agreements & escalation (no-action protection) ----------
    # Hours allowed for the FIRST staff action (opening/acknowledging) before
    # the automatic escalation ladder starts. Higher priority = shorter SLA.
    # citizen nudge (manual reminder) cooldown - one nudge per complaint
    # every 48 hours, so pressure stays polite but persistent
    NUDGE_COOLDOWN_HOURS = 48

    # reverse geocoding (free OpenStreetMap Nominatim service, no API key)
    NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"
    NOMINATIM_UA = "smart-environmental-complaint-system/1.0 (student project)"
    SLA_HOURS = {"High": 24, "Medium": 72, "Low": 168}
    REMINDER_LIMIT = 3            # citizen reminders that force escalation
    REMINDER_COOLDOWN_HOURS = 48  # citizen can remind at most once per 48 h
    ESCALATION_DESK_NAME = "Escalation Desk"
    FALLBACK_DEPARTMENT_NAME = "Municipal Corporation"   # 100% delivery guarantee

    # --- Duplicate detection ---------------------------------------------------
    DUPLICATE_RADIUS_M = 100        # same type within 100 m ...
    DUPLICATE_WINDOW_DAYS = 7       # ... and within the last 7 days -> duplicate

    # --- Time-sensitive noise handling ------------------------------------------
    # Noise between NOISE_NIGHT_START and NOISE_NIGHT_END (local time) is more
    # serious (CPCB quiet hours) -> severity gets this boost before clamping.
    NOISE_NIGHT_START = 22          # 10 PM
    NOISE_NIGHT_END = 6             # 6 AM
    NOISE_NIGHT_BOOST = 0.15
    # Expected first-response time shown to citizens for non-event noise.
    NOISE_SLA_HOURS = 6
    # Default radius of a planned-event noise zone.
    EVENT_DEFAULT_RADIUS_M = 500
    EVENT_CATEGORIES = ["festival", "procession", "public_event",
                        "construction", "other"]

    # --- Routing fallback (used when no rule exists in the DB) ------------------
    DEFAULT_ROUTES = {
        "Waste Dumping":   "Municipal Corporation",
        "Sewage Overflow": "Municipal Corporation",
        "Water Pollution": "Pollution Control Board",
        "Air Pollution":   "Pollution Control Board",
        "Noise Pollution": "Pollution Control Board",
    }
    NOISE_NOTE = "Noise complaints are coordinated with the Traffic Police."

    # --- Simple abusive-word list for the spam filter (demo size) --------------
    ABUSIVE_WORDS = [
        "idiot", "stupid", "bloody", "damn", "crap", "fool", "loser",
        "shut up", "moron", "hate you", "rascal", "nonsense",
    ]
