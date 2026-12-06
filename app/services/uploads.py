"""
Secure photo upload handling.

Safety checks:
  1. extension allow-list (config.ALLOWED_IMAGE_EXTENSIONS)
  2. size limit (Flask MAX_CONTENT_LENGTH + explicit check here)
  3. content check with Pillow: the bytes must really decode as an image
  4. re-encode to clean JPEG (strips any embedded payloads / EXIF tricks)
"""
import io
import uuid

from PIL import Image
from werkzeug.utils import secure_filename


class UploadError(Exception):
    """Raised when an uploaded file fails validation."""


def save_uploaded_photo(file_storage):
    """
    Validate and save an uploaded photo.

    Returns the new random filename inside static/uploads, or None when the
    user did not attach a file. Raises UploadError with a friendly message
    when the file is not acceptable.
    """
    if file_storage is None or not file_storage.filename:
        return None  # photo is optional

    original = secure_filename(file_storage.filename)
    ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""

    from flask import current_app
    allowed = current_app.config["ALLOWED_IMAGE_EXTENSIONS"]
    if ext not in allowed:
        raise UploadError(f"Allowed image types: {', '.join(sorted(allowed))}.")

    data = file_storage.read()
    max_bytes = current_app.config["MAX_CONTENT_LENGTH"]
    if len(data) > max_bytes:
        raise UploadError("Photo is larger than 5 MB. Please upload a smaller image.")
    if not data:
        raise UploadError("The uploaded photo is empty.")

    try:
        img = Image.open(io.BytesIO(data))
        img.verify()                      # quick integrity check
        img = Image.open(io.BytesIO(data))
        img = img.convert("RGB")          # normalise palette/alpha images
        img.thumbnail((1600, 1600))       # cap resolution to save disk space
    except Exception:
        raise UploadError("That file does not look like a valid image.")

    filename = uuid.uuid4().hex + ".jpg"
    path = current_app.config["UPLOAD_FOLDER"] / filename
    img.save(path, "JPEG", quality=85)
    return filename
