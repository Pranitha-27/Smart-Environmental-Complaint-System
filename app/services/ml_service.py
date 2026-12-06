"""
ML service: the single place where the app talks to the trained models.

  * Text model  : TF-IDF + LogisticRegression (models/text_model.pkl)
  * Image model : MobileNetV2 transfer learning (models/image_model.keras)

Demo mode: if a trained model file is missing, the text side falls back to a
transparent keyword-rule classifier and the image side returns None. The UI
shows a clearly labelled "demo mode" badge in both cases (ai_status()).
"""
import json
import logging

from config import Config

logger = logging.getLogger("ml")   # configured in app/_setup_logging

# --- module-level caches so models load only once ---------------------------
_TEXT_MODEL = None
_TEXT_LOAD_TRIED = False
_IMAGE_MODEL = None
_IMAGE_LABELS = None
_IMAGE_LOAD_TRIED = False


# ---------------------------------------------------------------------------
# TEXT side
# ---------------------------------------------------------------------------

def _get_text_model():
    """Load models/text_model.pkl once. Returns a dict or None (demo mode)."""
    global _TEXT_MODEL, _TEXT_LOAD_TRIED
    if not _TEXT_LOAD_TRIED:
        _TEXT_LOAD_TRIED = True
        if Config.TEXT_MODEL_PATH.exists():
            try:
                import joblib
                _TEXT_MODEL = joblib.load(Config.TEXT_MODEL_PATH)
            except Exception as e:                     # corrupted file etc.
                logger.warning("Could not load text model: %s", e)
                _TEXT_MODEL = None
    return _TEXT_MODEL


# Keyword rules used ONLY in demo mode (no trained text model available).
_RULE_KEYWORDS = {
    "Waste Dumping": ["garbage", "trash", "waste", "dump", "litter", "rubbish",
                      "debris", "bin", "construction waste"],
    "Water Pollution": ["lake", "water body", "foam", "contaminated", "dead fish",
                        "polluted water", "well water", "canal", "pond", "effluent"],
    "Air Pollution": ["smoke", "dust", "air", "fumes", "emission", "burning",
                      "smog", "chimney", "chemical smell"],
    "Noise Pollution": ["noise", "loud", "loudspeaker", "honking", "drilling",
                        "speaker", "dj ", "music", "jackhammer"],
    "Sewage Overflow": ["sewage", "drain", "overflow", "manhole", "gutter",
                        "stagnant", "sewer", "gutter"],
}


def _rule_based_text(description):
    """Tiny transparent fallback classifier (demo mode only)."""
    lowered = description.lower()
    best_type, best_hits = None, 0
    for ctype, words in _RULE_KEYWORDS.items():
        hits = sum(1 for w in words if w in lowered)
        if hits > best_hits:
            best_type, best_hits = ctype, hits
    if best_type is None:
        return {"type": "Irrelevant", "confidence": 0.35, "source": "text_rules"}
    conf = min(0.90, 0.45 + 0.12 * best_hits)   # more keyword hits -> more sure
    return {"type": best_type, "confidence": conf, "source": "text_rules"}


def predict_text(description):
    """Predict complaint type from the description text."""
    model = _get_text_model()
    if model is None:
        return _rule_based_text(description)
    vec = model["vectorizer"].transform([description])
    proba = model["classifier"].predict_proba(vec)[0]
    idx = proba.argmax()
    label = model["classifier"].classes_[idx]
    return {"type": label, "confidence": float(proba[idx]), "source": "text_model"}


# ---------------------------------------------------------------------------
# IMAGE side
# ---------------------------------------------------------------------------

def _get_image_model():
    """Load the Keras image model once. Returns (model, labels) or None."""
    global _IMAGE_MODEL, _IMAGE_LABELS, _IMAGE_LOAD_TRIED
    if not _IMAGE_LOAD_TRIED:
        _IMAGE_LOAD_TRIED = True
        if Config.IMAGE_MODEL_PATH.exists() and Config.IMAGE_LABELS_PATH.exists():
            try:
                import tensorflow as tf            # lazy import: heavy dependency
                _IMAGE_MODEL = tf.keras.models.load_model(Config.IMAGE_MODEL_PATH)
                _IMAGE_LABELS = json.loads(Config.IMAGE_LABELS_PATH.read_text())
            except Exception as e:
                logger.warning("Could not load image model: %s", e)
                _IMAGE_MODEL, _IMAGE_LABELS = None, None
    return (_IMAGE_MODEL, _IMAGE_LABELS) if _IMAGE_MODEL else (None, None)


def predict_image(photo_path):
    """
    Predict the complaint type from a photo.

    Returns {"type": ..., "confidence": ...} or None when the image model is
    not available (demo mode).
    """
    model, labels = _get_image_model()
    if model is None:
        return None
    try:
        import numpy as np
        import tensorflow as tf
        img = tf.keras.utils.load_img(photo_path, target_size=(224, 224))
        arr = tf.keras.utils.img_to_array(img)
        arr = tf.keras.applications.mobilenet_v2.preprocess_input(arr)
        pred = model.predict(arr[None, ...], verbose=0)[0]
        idx = int(pred.argmax())
        return {"type": labels[idx], "confidence": float(pred[idx])}
    except Exception as e:
        logger.warning("Image prediction failed: %s", e)
        return None


# ---------------------------------------------------------------------------
# FUSION (combine text + image predictions)
# ---------------------------------------------------------------------------

def combine(text_result, image_result):
    """
    Merge the two predictions into one final decision.

    Rules (from the project spec):
      * only text available          -> use text
      * both agree                   -> use that type (average confidence)
      * they disagree                -> use the one with the HIGHER confidence
      * both below 0.5 (or text-only below 0.5) -> flag "needs manual review"
    """
    t = text_result
    if image_result is None:
        return {
            "type": t["type"],
            "confidence": t["confidence"],
            "source": t["source"],
            "needs_review": t["confidence"] < Config.NEEDS_REVIEW_CONFIDENCE,
            "demo_mode": True,
        }

    i = image_result
    if t["type"] == i["type"]:
        ctype = t["type"]
        conf = (t["confidence"] + i["confidence"]) / 2.0
        source = "combined_agree"
    elif t["confidence"] >= i["confidence"]:
        ctype, conf, source = t["type"], t["confidence"], "combined_text_won"
    else:
        ctype, conf, source = i["type"], i["confidence"], "combined_image_won"

    both_weak = (t["confidence"] < Config.NEEDS_REVIEW_CONFIDENCE
                 and i["confidence"] < Config.NEEDS_REVIEW_CONFIDENCE)
    return {"type": ctype, "confidence": conf, "source": source,
            "needs_review": both_weak, "demo_mode": False}


# ---------------------------------------------------------------------------
# Helpers + status for the UI badges
# ---------------------------------------------------------------------------

def matched_urgency_keywords(description):
    """Which urgency keywords (config.URGENCY_KEYWORDS) appear in the text?"""
    lowered = description.lower()
    return [kw for kw in Config.URGENCY_KEYWORDS if kw in lowered]


def ai_status():
    """Report which models are real and which are in demo mode (for badges)."""
    return {
        "text": "trained" if _get_text_model() is not None else "demo rules",
        "image": "trained" if _get_image_model()[0] is not None else "demo",
    }
