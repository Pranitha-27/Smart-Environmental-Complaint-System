"""
Spam / abuse filter for complaint text.

Keeps the platform civil: descriptions containing words from the abusive
list (config.ABUSIVE_WORDS) are rejected with a clear message.
"""
import re

from config import Config


def find_abusive_words(text):
    """Return the list of abusive words found in *text* (may be empty)."""
    lowered = text.lower()
    found = []
    for word in Config.ABUSIVE_WORDS:
        # \b = word boundary so "class" does not match "ass" etc.
        pattern = r"\b" + re.escape(word) + r"\b"
        if re.search(pattern, lowered):
            found.append(word)
    return found


def is_abusive(text):
    """True if the description contains at least one abusive word."""
    return len(find_abusive_words(text)) > 0


def clean_text(text):
    """Trim and collapse whitespace so the AI gets tidy input."""
    return re.sub(r"\s+", " ", (text or "")).strip()
