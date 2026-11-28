
"""Visitor lookup, registration and photo delivery routes."""

import re
import time
import threading
import unicodedata
from datetime import datetime

from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    request,
    send_from_directory,
    url_for,
)
from itsdangerous import BadSignature, URLSafeSerializer
from pymongo.errors import DuplicateKeyError

from database.db import db
from extensions import socketio
from utils.phone import normalize_indian_phone, PhoneNumberError
from utils.image_uploads import (
    ImageUploadError,
    MAX_PHOTOS,
    delete_uploaded_photos as delete_photo_files,
    save_uploaded_photos,
)


guest_bp = Blueprint("guest", __name__)

PHOTO_CONSENT_VERSION = "2026-11-v1"
PHOTO_FILENAME_RE = re.compile(r"^[a-f0-9]{32}\.(?:jpg|jpeg|png|webp)$")

# Serializes queue-slot allocation within this Flask process. For a multi-worker
# deployment, replace this with a MongoDB-backed distributed queue lock.
_QUEUE_ALLOCATION_LOCK = threading.Lock()


def _photo_serializer():
    secret = current_app.config.get("SECRET_KEY")
    if not secret:
        raise RuntimeError("SECRET_KEY must be configured before serving photos.")
    return URLSafeSerializer(secret, salt="smartwelcome-photo-v1")


def _is_safe_photo_filename(filename):
    return isinstance(filename, str) and bool(PHOTO_FILENAME_RE.fullmatch(filename))


def get_photo_url(filename, expires_at=None):
    """Return a signed URL for a stored visitor photo."""
    if not _is_safe_photo_filename(filename):
        return ""

    if expires_at is None:
        expires_at = int(time.time()) + 600

    token = _photo_serializer().dumps({
        "filename": filename,
        "expires_at": int(expires_at),
    })

    return url_for(
        "guest.uploaded_file",
        filename=filename,
        token=token,
        _external=True,
    )


def get_guest_photos(guest):
    """Return stored photos only when the guest has granted display consent."""
    if guest.get("photo_consent") is not True:
        return []

    photos = guest.get("photos") or []

    if not photos:
        old_photo = guest.get("photo")
        photos = [old_photo] if old_photo else []

    safe_photos = []

    for filename in photos:
        if _is_safe_photo_filename(filename) and filename not in safe_photos:
            safe_photos.append(filename)

    return safe_photos[:MAX_PHOTOS]


def _phone_or_response(value):
    """Validate a phone number entered directly by the visitor."""
    try:
        return normalize_indian_phone(value), None
    except PhoneNumberError as exc:
        return None, (jsonify({"error": str(exc)}), 400)


def _upload_folder():
    return current_app.config["UPLOAD_FOLDER"]


def _delete_photo_files(filenames):
    delete_photo_files(filenames, _upload_folder())


def _collect_uploaded_files():
    files = request.files.getlist("photos")

    if not files:
        files = request.files.getlist("photo")

    return [item for item in files if item and item.filename]


def _valid_display_name(value):
    name = " ".join((value or "").split())

    if not name:
        return None, "Name is required."

    if len(name) > 80:
        return None, "Name must be 80 characters or fewer."

    if any(unicodedata.category(char) == "Cc" for char in name):
        return None, "Name contains unsupported characters."

    return name, None


def create_visit_and_notify(guest_id, phone, name, person_type, photos):
    """Add a visitor to the end of the five-minute TV welcome queue."""
    with _QUEUE_ALLOCATION_LOCK:
        registered_at_ts = time.time()

        # The visit with the latest expiry determines when the next visitor
        # can start, including visitors already waiting.
        latest_visit = db.visits.find_one({}, sort=[("expires_at_ts", -1)])
        latest_expiry = float(
            (latest_visit or {}).get("expires_at_ts", 0) or 0
        )

        started_at_ts = max(registered_at_ts, latest_expiry)
        expires_at_ts = started_at_ts + 300
        waiting = started_at_ts > registered_at_ts

        db.visits.insert_one({
            "guest_id": guest_id,
            "phone": phone,
            "visit_time": datetime.now(),
            "person_type": person_type,
            "registered_at_ts": registered_at_ts,
            "slideshow_started_at_ts": started_at_ts,
            "expires_at_ts": expires_at_ts,
            "queue_status": "waiting" if waiting else "scheduled",
        })

    photo_urls = [
        get_photo_url(photo, expires_at=expires_at_ts + 120)
        for photo in photos
    ]
    photo_urls = [url for url in photo_urls if url]

    # Never expose private phone numbers in TV events.
    socketio.emit("new_guest", {
        "name": name,
        "photos": photo_urls,
        "photo_url": photo_urls[0] if photo_urls else "",
        "expires_at_ts": expires_at_ts,
        "slideshow_started_at_ts": started_at_ts,
        "waiting": waiting,
    })

    return expires_at_ts


@guest_bp.route("/api/guests/lookup", methods=["GET"])
def lookup_guest():
    """Look up an existing visitor using a directly entered phone number."""

    phone, error_response = _phone_or_response(
        request.args.get("phone", "")
    )

    if error_response:
        return error_response

    guest = db.guests.find_one({"phone": phone})

    if not guest:
        return jsonify({"found": False})

    photos = get_guest_photos(guest)

    photo_urls = [get_photo_url(photo) for photo in photos]
    photo_urls = [url for url in photo_urls if url]

    return jsonify({
        "found": True,
        "guest": {
            "name": guest.get("name", ""),
            "person_type": guest.get("person_type", "guest"),
            "photos": photo_urls,
            "photo_url": photo_urls[0] if photo_urls else "",
        },
    })


@guest_bp.route("/api/guests/register", methods=["POST"])
def register_guest():
    """Register a visitor using a directly entered Indian mobile number."""

    phone, error_response = _phone_or_response(
        request.form.get("phone", "")
    )

    if error_response:
        return error_response

    uploaded_files = _collect_uploaded_files()

    if len(uploaded_files) > MAX_PHOTOS:
        return jsonify({
            "error": f"You can upload a maximum of {MAX_PHOTOS} photos."
        }), 400

    # Consent is required on every visit.
    consent = (
        request.form.get("photo_consent", "").strip().lower() == "true"
    )

    if not consent:
        return jsonify({
            "error": (
                "Photo display consent is required for this visit. "
                "Please tick the consent box."
            )
        }), 400

    guest = db.guests.find_one({"phone": phone})
    now = datetime.now()

    # -----------------------------
    # RETURNING VISITOR
    # -----------------------------
    if guest:
        old_photos = get_guest_photos(guest)
        remaining_slots = MAX_PHOTOS - len(old_photos)

        if len(uploaded_files) > remaining_slots:
            return jsonify({
                "error": (
                    f"This profile can store a maximum of {MAX_PHOTOS} "
                    f"photos in total. You can add {remaining_slots} "
                    "more photo(s)."
                )
            }), 400

        try:
            new_photos = save_uploaded_photos(
                uploaded_files,
                _upload_folder(),
                max_photos=MAX_PHOTOS,
                max_photo_bytes=current_app.config["MAX_PHOTO_BYTES"],
            )
        except ImageUploadError as exc:
            return jsonify({"error": str(exc)}), 400

        combined_photos = old_photos + new_photos

        if not combined_photos:
            return jsonify({
                "error": (
                    "No photos are available for display. "
                    "Please upload at least one photo."
                )
            }), 400

        profile_updated = False

        try:
            db.guests.update_one(
                {"_id": guest["_id"]},
                {"$set": {
                    "photos": combined_photos,
                    "photo": combined_photos[0],
                    "phone": phone,
                    "photo_consent": True,
                    "photo_consent_at": now,
                    "photo_consent_version": PHOTO_CONSENT_VERSION,
                    "last_visit": now,
                }},
            )

            profile_updated = True

            expires_at_ts = create_visit_and_notify(
                guest_id=guest["_id"],
                phone=phone,
                name=guest.get("name", "Visitor"),
                person_type=guest.get("person_type", "guest"),
                photos=combined_photos,
            )

        except Exception:
            if profile_updated:
                restore_set = {}
                restore_unset = {}

                for field in (
                    "photos",
                    "photo",
                    "photo_consent",
                    "photo_consent_at",
                    "photo_consent_version",
                    "last_visit",
                ):
                    if field in guest:
                        restore_set[field] = guest[field]
                    else:
                        restore_unset[field] = ""

                rollback_update = {}

                if restore_set:
                    rollback_update["$set"] = restore_set

                if restore_unset:
                    rollback_update["$unset"] = restore_unset

                if rollback_update:
                    db.guests.update_one(
                        {"_id": guest["_id"]},
                        rollback_update,
                    )

            _delete_photo_files(new_photos)

            current_app.logger.exception(
                "Could not complete returning visitor registration"
            )

            return jsonify({
                "error": "The visit could not be saved. Please try again."
            }), 500

        photo_urls = [
            get_photo_url(photo) for photo in combined_photos
        ]
        photo_urls = [url for url in photo_urls if url]

        return jsonify({
            "success": True,
            "message": "Welcome back!",
            "guest_name": guest.get("name", "Visitor"),
            "person_type": guest.get("person_type", "guest"),
            "photos": photo_urls,
            "photo_url": photo_urls[0] if photo_urls else "",
            "expires_at_ts": expires_at_ts,
        })

    # -----------------------------
    # NEW VISITOR
    # -----------------------------
    name, name_error = _valid_display_name(
        request.form.get("name", "")
    )

    if name_error:
        return jsonify({"error": name_error}), 400

    person_type = request.form.get(
        "person_type", "guest"
    ).strip().lower()

    if person_type not in {"guest", "family"}:
        return jsonify({
            "error": "Please select a valid person type."
        }), 400

    if not uploaded_files:
        return jsonify({
            "error": "Please upload at least one photo."
        }), 400

    try:
        photo_filenames = save_uploaded_photos(
            uploaded_files,
            _upload_folder(),
            max_photos=MAX_PHOTOS,
            max_photo_bytes=current_app.config["MAX_PHOTO_BYTES"],
        )
    except ImageUploadError as exc:
        return jsonify({"error": str(exc)}), 400

    if not photo_filenames:
        return jsonify({
            "error": "Please upload at least one photo."
        }), 400

    guest_data = {
        "name": name,
        "phone": phone,
        "person_type": person_type,
        "photos": photo_filenames,
        "photo": photo_filenames[0],
        "photo_consent": True,
        "photo_consent_at": now,
        "photo_consent_version": PHOTO_CONSENT_VERSION,
        "created_at": now,
        "last_visit": now,
    }

    try:
        result = db.guests.insert_one(guest_data)

    except DuplicateKeyError:
        _delete_photo_files(photo_filenames)

        return jsonify({
            "error": (
                "This mobile number was registered at the same time. "
                "Please try again."
            )
        }), 409

    except Exception:
        _delete_photo_files(photo_filenames)

        current_app.logger.exception(
            "Could not save new visitor profile"
        )

        return jsonify({
            "error": "Registration could not be saved. Please try again."
        }), 500

    try:
        expires_at_ts = create_visit_and_notify(
            guest_id=result.inserted_id,
            phone=phone,
            name=name,
            person_type=person_type,
            photos=photo_filenames,
        )

    except Exception:
        db.guests.delete_one({"_id": result.inserted_id})
        _delete_photo_files(photo_filenames)

        current_app.logger.exception(
            "Could not create visit for new visitor"
        )

        return jsonify({
            "error": "The visit could not be started. Please try again."
        }), 500

    photo_urls = [
        get_photo_url(photo) for photo in photo_filenames
    ]
    photo_urls = [url for url in photo_urls if url]

    return jsonify({
        "success": True,
        "message": "Registration successful!",
        "guest_name": name,
        "person_type": person_type,
        "photos": photo_urls,
        "photo_url": photo_urls[0] if photo_urls else "",
        "expires_at_ts": expires_at_ts,
    }), 201


@guest_bp.route("/uploads/<filename>", methods=["GET"])
def uploaded_file(filename):
    """Serve a photo only through its signed, unguessable URL."""

    if not _is_safe_photo_filename(filename):
        abort(404)

    token = request.args.get("token", "")

    try:
        signed_payload = _photo_serializer().loads(token)
    except (BadSignature, TypeError):
        abort(403)

    if (
        not isinstance(signed_payload, dict)
        or signed_payload.get("filename") != filename
        or int(signed_payload.get("expires_at", 0)) <= time.time()
    ):
        abort(403)

    response = send_from_directory(
        _upload_folder(),
        filename,
        conditional=True,
        max_age=60,
    )

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, max-age=60"

    return response
