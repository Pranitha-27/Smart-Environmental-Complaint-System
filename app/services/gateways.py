"""
Real notification gateways (pluggable) with graceful fallback.

HOW IT WORKS
------------
The app reads provider credentials from ENVIRONMENT VARIABLES (never
hard-coded, never committed). Configure any ONE SMS provider and/or an
SMTP account and notifications are delivered for real:

  SMS providers (any one):
    TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN / TWILIO_FROM_NUMBER
    FAST2SMS_API_KEY                      (India, route="dlt" or "transactional")
    MSG91_AUTH_KEY / MSG91_SENDER_ID / MSG91_ROUTE

  E-mail (any SMTP account, e.g. Gmail with an App Password):
    SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASSWORD / SMTP_FROM / SMTP_USE_TLS

If nothing is configured the message is recorded as "simulated" (the old
behaviour) so the app ALWAYS works - during evaluation or before keys exist.

Every attempt is logged and its outcome (sent / failed / simulated /
no_phone / no_email) is stored on the Notification row, so citizens and
auditors see exactly what was delivered.
"""
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import requests
from flask import current_app


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def normalize_phone(phone):
    """Indian mobile numbers -> '+91XXXXXXXXXX' (Twilio/Fast2SMS friendly)."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) == 10:
        return "+91" + digits
    if len(digits) == 12 and digits.startswith("91"):
        return "+" + digits
    if phone and phone.strip().startswith("+"):
        return phone.strip()
    return None


def _cfg(key):
    import os
    return os.environ.get(key) or current_app.config.get(key)


def sms_provider_name():
    if _cfg("TWILIO_ACCOUNT_SID") and _cfg("TWILIO_AUTH_TOKEN"):
        return "twilio"
    if _cfg("FAST2SMS_API_KEY"):
        return "fast2sms"
    if _cfg("MSG91_AUTH_KEY"):
        return "msg91"
    return None


def email_provider_name():
    return "smtp" if (_cfg("SMTP_HOST") and _cfg("SMTP_USER")) else None


# ---------------------------------------------------------------------------
# SMS
# ---------------------------------------------------------------------------

def _send_sms_twilio(phone, message):
    sid = _cfg("TWILIO_ACCOUNT_SID")
    token = _cfg("TWILIO_AUTH_TOKEN")
    r = requests.post(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
        data={"From": _cfg("TWILIO_FROM_NUMBER"), "To": phone, "Body": message},
        auth=(sid, token), timeout=15)
    ok = r.status_code in (200, 201)
    return ok, f"twilio http {r.status_code}"


def _send_sms_fast2sms(phone, message):
    r = requests.post(
        "https://www.fast2sms.com/dev/bulkV2",
        headers={"authorization": _cfg("FAST2SMS_API_KEY")},
        data={"route": _cfg("FAST2SMS_ROUTE") or "q",   # 'q'=quick transactional, 'dlt'
              "numbers": phone.lstrip("+").removeprefix("91"),
              "message": message, "language": "english"},
        timeout=15)
    ok = r.status_code == 200
    return ok, f"fast2sms http {r.status_code}"


def _send_sms_msg91(phone, message):
    r = requests.post(
        "https://api.msg91.com/api/v2/sendsms",
        headers={"authkey": _cfg("MSG91_AUTH_KEY"),
                 "content-type": "application/json"},
        json={"sender": _cfg("MSG91_SENDER_ID") or "ENVCMP",
              "route": _cfg("MSG91_ROUTE") or "4",
              "country": "91",
              "sms": [{"message": message, "to": [phone.lstrip("+").removeprefix("91")]}]},
        timeout=15)
    ok = r.status_code == 200
    return ok, f"msg91 http {r.status_code}"


SMS_SENDERS = {"twilio": _send_sms_twilio,
               "fast2sms": _send_sms_fast2sms,
               "msg91": _send_sms_msg91}


def send_sms(phone, message):
    """
    Returns (status, detail). status in:
      sent | failed | simulated | no_phone
    """
    provider = sms_provider_name()
    if not provider:
        return "simulated", "no SMS provider configured"
    to = normalize_phone(phone)
    if not to:
        return "no_phone", "user has no valid mobile number"
    try:
        ok, detail = SMS_SENDERS[provider](to, message)
        return ("sent" if ok else "failed"), detail
    except Exception as exc:                       # network error etc.
        return "failed", f"{provider}: {exc}"


# ---------------------------------------------------------------------------
# E-mail
# ---------------------------------------------------------------------------

def send_email(to, subject, body):
    """Returns (status, detail) - status in sent | failed | simulated | no_email."""
    if not to:
        return "no_email", "user has no e-mail address"
    host, user = _cfg("SMTP_HOST"), _cfg("SMTP_USER")
    if not (host and user):
        return "simulated", "no SMTP account configured"
    try:
        msg = MIMEMultipart()
        msg["From"] = _cfg("SMTP_FROM") or user
        msg["To"] = to
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain", "utf-8"))
        port = int(_cfg("SMTP_PORT") or 587)
        if str(_cfg("SMTP_USE_TLS")) == "1":
            server = smtplib.SMTP(host, port, timeout=20)
            server.starttls()
        else:                                       # 465-style implicit SSL
            server = smtplib.SMTP_SSL(host, port, timeout=20)
        server.login(user, _cfg("SMTP_PASSWORD") or "")
        server.send_message(msg)
        server.quit()
        return "sent", f"smtp {host}"
    except Exception as exc:
        return "failed", f"smtp: {exc}"
