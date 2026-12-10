"""
Reverse geocoding: GPS coordinates -> a human-readable address.

Uses OpenStreetMap's free Nominatim service (no API key, no cost) with a
properly identifying User-Agent as required by their usage policy. Every
failure is soft: the UI falls back to formatted coordinates, so the app
keeps working fully offline.
"""
import requests
from flask import current_app


def format_coords(lat, lng):
    """Fallback display when no address can be resolved."""
    return f"{lat:.4f}, {lng:.4f}"


def reverse_geocode(lat, lng):
    """
    Return an address string for the pin position, or None when the lookup
    fails (offline, rate-limited, unknown place). Never raises.
    """
    try:
        resp = requests.get(
            current_app.config["NOMINATIM_URL"],
            params={"lat": lat, "lon": lng, "format": "jsonv2", "zoom": 18},
            headers={"User-Agent": current_app.config["NOMINATIM_UA"]},
            timeout=4,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        return (data.get("display_name") or "").strip() or None
    except Exception:
        return None
