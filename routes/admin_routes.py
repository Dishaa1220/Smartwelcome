"""Protected administration routes for SmartWelcome."""

from __future__ import annotations

import os
import re
from datetime import datetime, time as datetime_time
from functools import wraps

from bson import ObjectId
from flask import Blueprint, abort, current_app, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash
from pymongo.errors import DuplicateKeyError

from database.db import db
from extensions import limiter, socketio
from routes.guest_routes import get_photo_url, _is_safe_photo_filename, _valid_display_name
from utils.image_uploads import ImageUploadError, MAX_PHOTOS, save_uploaded_photos, delete_uploaded_photos
from utils.phone import PhoneNumberError, normalize_indian_phone

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
VALID_FLOORS = {"ground", "first", "second"}
DEFAULT_FLOORS = {
    "ground": {
        "title": "Welcome to Our Home!", "main_message": "Wishing you a wonderful day!",
        "guest_message": "We are happy to have you with us!",
        "items": [
            {"image": "/static/images/ground-1.jpg", "quote": "Grow through what you go through."},
            {"image": "/static/images/ground-2.jpg", "quote": "Small steps every day lead to beautiful journeys."},
        ],
    },
    "first": {
        "title": "Welcome to Our Home!", "main_message": "Wishing you a wonderful day!",
        "guest_message": "We are happy to have you with us!",
        "items": [
            {"image": "/static/images/first-1.jpg", "quote": "Every sunrise brings a new opportunity."},
            {"image": "/static/images/first-2.jpg", "quote": "Dream big, stay focused, keep moving forward."},
        ],
    },
    "second": {
        "title": "Welcome to Our Home!", "main_message": "Wishing you a wonderful day!",
        "guest_message": "We are happy to have you with us!",
        "items": [
            {"image": "/static/images/second-1.jpg", "quote": "Peace begins with a grateful heart."},
            {"image": "/static/images/second-2.jpg", "quote": "Find joy in the little things."},
        ],
    },
}


def default_floor_settings(floor: str) -> dict:
    base = DEFAULT_FLOORS[floor]
    return {"floor": floor, "title": base["title"], "main_message": base["main_message"],
            "guest_message": base["guest_message"], "items": [dict(x) for x in base["items"]]}


def normalize_floor_settings(document: dict) -> dict:
    floor = document.get("floor", "ground")
    base = default_floor_settings(floor if floor in VALID_FLOORS else "ground")
    items = document.get("items")
    safe_items = []
    if isinstance(items, list):
        for item in items[:10]:
            if not isinstance(item, dict):
                continue
            image = item.get("image", "")
            quote = item.get("quote", "")
            safe_image = isinstance(image, str) and (not image or (re.fullmatch(r"/static/[A-Za-z0-9_./-]+", image) and ".." not in image))
            if safe_image and isinstance(quote, str):
                safe_items.append({"image": image[:300], "quote": quote[:240]})
    base.update({
        "title": str(document.get("title", base["title"]))[:100],
        "main_message": str(document.get("main_message", base["main_message"]))[:240],
        "guest_message": str(document.get("guest_message", base["guest_message"]))[:240],
        "items": safe_items or base["items"],
    })
    return base


def _object_id(value):
    try:
        return ObjectId(value)
    except Exception:
        return None


def _admin_required_json():
    admin_id = _object_id(session.get("admin_id", ""))
    if not admin_id:
        return None
    admin = db.admins.find_one({"_id": admin_id, "is_active": True})
    if not admin:
        session.clear()
        return None
    return admin


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        admin = _admin_required_json()
        if not admin:
            if request.path.startswith("/admin/api/") or request.path.startswith("/admin/photos/"):
                return jsonify({"error": "Admin login required."}), 401
            return redirect(url_for("admin.login", next=request.path))
        request.admin_user = admin
        return view(*args, **kwargs)
    return wrapped


def _record_activity(action, target_type="system", target_id=None, summary=""):
    try:
        db.admin_activity.insert_one({
            "admin_id": request.admin_user.get("_id") if getattr(request, "admin_user", None) else None,
            "username": request.admin_user.get("username", "") if getattr(request, "admin_user", None) else "system",
            "action": action,
            "target_type": target_type,
            "target_id": str(target_id) if target_id is not None else "",
            "summary": str(summary)[:240],
            "created_at": datetime.utcnow(),
        })
    except Exception:
        current_app.logger.exception("Could not write admin activity record")


def _json_error(message, status=400):
    return jsonify({"success": False, "error": message}), status


def _serialize_date(value):
    return value.isoformat(timespec="seconds") if isinstance(value, datetime) else ""


def _profile_photos(guest):
    photos = guest.get("photos") or ([guest.get("photo")] if guest.get("photo") else [])
    result = []
    for filename in photos:
        if _is_safe_photo_filename(filename) and filename not in result:
            result.append(filename)
    return result[:MAX_PHOTOS]


def _admin_profile(guest):
    photos = _profile_photos(guest)
    visit_count = db.visits.count_documents({"guest_id": guest["_id"]})
    return {
        "id": str(guest["_id"]), "name": guest.get("name", ""),
        "phone": guest.get("phone", ""), "person_type": guest.get("person_type", "guest"),
        "photo_consent": guest.get("photo_consent") is True,
        "photos": [{"filename": name, "url": url_for("admin.admin_photo", filename=name)} for name in photos],
        "photo_count": len(photos), "visit_count": visit_count,
        "created_at": _serialize_date(guest.get("created_at")),
        "last_visit": _serialize_date(guest.get("last_visit")),
    }


def _read_page_args():
    try:
        page = max(1, min(int(request.args.get("page", 1)), 100000))
        per_page = max(5, min(int(request.args.get("per_page", 10)), 100))
    except ValueError:
        page, per_page = 1, 10
    return page, per_page


def _date_bound(value, end=False):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
        if len(value) <= 10:
            parsed = datetime.combine(parsed.date(), datetime_time.max if end else datetime_time.min)
        return parsed
    except ValueError:
        return None


@admin_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def login():
    if session.get("admin_id") and _admin_required_json():
        return redirect(url_for("admin.dashboard"))
    if request.method == "GET":
        return render_template("admin_login.html")
    username = (request.form.get("username") or "").strip().lower()
    password = request.form.get("password") or ""
    admin = db.admins.find_one({"username": username, "is_active": True}) if username else None
    if not admin or not check_password_hash(admin.get("password_hash", ""), password):
        return render_template("admin_login.html", error="Invalid username or password."), 401
    session.clear()
    session.permanent = True
    session["admin_id"] = str(admin["_id"])
    session["admin_username"] = admin["username"]
    request.admin_user = admin
    _record_activity("login", summary="Admin signed in")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/logout", methods=["POST"])
@admin_required
def logout():
    _record_activity("logout", summary="Admin signed out")
    session.clear()
    return redirect(url_for("admin.login"))


@admin_bp.route("/")
@admin_required
def dashboard():
    return render_template("admin_dashboard.html", admin_username=session.get("admin_username", "Admin"))


@admin_bp.route("/photos/<filename>")
@admin_required
def admin_photo(filename):
    if not _is_safe_photo_filename(filename):
        abort(404)
    response = current_app.response_class()
    from flask import send_from_directory
    response = send_from_directory(current_app.config["UPLOAD_FOLDER"], filename, conditional=True, max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@admin_bp.route("/api/summary")
@admin_required
def summary():
    return jsonify({
        "visitors": db.guests.count_documents({"person_type": {"$ne": "family"}}),
        "family": db.guests.count_documents({"person_type": "family"}),
        "visits": db.visits.count_documents({}),
        "admins": db.admins.count_documents({"is_active": True}),
    })


@admin_bp.route("/api/queue-status")
@admin_required
def queue_status():
    """Return the current and waiting welcome sessions to the signed-in admin."""
    import time

    now = time.time()
    active_visit = db.visits.find_one(
        {
            "slideshow_started_at_ts": {"$lte": now},
            "expires_at_ts": {"$gt": now},
        },
        sort=[("slideshow_started_at_ts", 1)],
    )
    active_name = "Main welcome screen"
    if active_visit:
        active_guest = db.guests.find_one({"_id": active_visit.get("guest_id")})
        if active_guest:
            active_name = active_guest.get("name", "Guest")

    waiting_visits = list(db.visits.find({
        "slideshow_started_at_ts": {"$gt": now},
        "expires_at_ts": {"$gt": now},
    }).sort("slideshow_started_at_ts", 1))

    waiting = []
    for visit in waiting_visits:
        guest = db.guests.find_one({"_id": visit.get("guest_id")})
        if guest:
            waiting.append({
                "name": guest.get("name", "Guest"),
                "starts_in_seconds": max(
                    0, int(float(visit.get("slideshow_started_at_ts", now)) - now)
                ),
            })

    return jsonify({
        "current_guest": active_name,
        "waiting_count": len(waiting),
        "waiting": waiting,
    })


@admin_bp.route("/api/visitors", methods=["GET"])
@admin_required
def list_visitors():
    page, per_page = _read_page_args()
    q = (request.args.get("q") or "").strip()[:80]
    person_type = request.args.get("type", "all")
    query = {}
    if person_type in {"guest", "family"}:
        query["person_type"] = person_type
    if q:
        pattern = re.compile(re.escape(q), re.IGNORECASE)
        query["$or"] = [{"name": pattern}, {"phone": pattern}]
    total = db.guests.count_documents(query)
    docs = list(db.guests.find(query).sort("last_visit", -1).skip((page - 1) * per_page).limit(per_page))
    return jsonify({"items": [_admin_profile(doc) for doc in docs], "page": page,
                    "per_page": per_page, "total": total, "pages": (total + per_page - 1) // per_page})


@admin_bp.route("/api/visitors/<guest_id>", methods=["GET", "PUT", "DELETE"])
@admin_required
def visitor_detail(guest_id):
    oid = _object_id(guest_id)
    if not oid:
        return _json_error("Visitor not found.", 404)
    guest = db.guests.find_one({"_id": oid})
    if not guest:
        return _json_error("Visitor not found.", 404)
    if request.method == "GET":
        return jsonify(_admin_profile(guest))
    if request.method == "DELETE":
        filenames = _profile_photos({**guest, "photo_consent": True})
        # Delete history first. If this operation fails, the profile and files remain.
        db.visits.delete_many({"guest_id": oid})
        result = db.guests.delete_one({"_id": oid})
        if not getattr(result, "deleted_count", 0):
            return _json_error("The visitor could not be deleted. Please refresh and try again.", 409)
        delete_uploaded_photos(filenames, current_app.config["UPLOAD_FOLDER"])
        _record_activity("delete_visitor", "visitor", oid, "Deleted visitor profile and visit history")
        return jsonify({"success": True})

    if request.is_json:
        payload = request.get_json(silent=True) or {}
    else:
        payload = request.form
    name, error = _valid_display_name(payload.get("name", guest.get("name", "")))
    if error:
        return _json_error(error)
    person_type = payload.get("person_type", guest.get("person_type", "guest"))
    if person_type not in {"guest", "family"}:
        return _json_error("Invalid visitor type.")
    photos = _profile_photos({**guest, "photo_consent": True})
    remove = payload.get("remove_photos", [])
    if isinstance(remove, str):
        import json
        try:
            remove = json.loads(remove)
        except (TypeError, ValueError):
            return _json_error("Invalid photo removal list.")
    if not isinstance(remove, list):
        return _json_error("Invalid photo removal list.")
    remove = [item for item in remove if item in photos]
    remaining = [item for item in photos if item not in remove]
    added = []
    uploads = request.files.getlist("photos") if request.files else []
    if uploads:
        try:
            added = save_uploaded_photos(uploads, current_app.config["UPLOAD_FOLDER"],
                                         max_photos=max(0, MAX_PHOTOS - len(remaining)))
        except ImageUploadError as exc:
            return _json_error(str(exc))
    combined = remaining + added
    consent = payload.get("photo_consent", guest.get("photo_consent") is True)
    if not isinstance(consent, bool):
        consent = str(consent).lower() == "true"
    if added and not consent:
        delete_uploaded_photos(added, current_app.config["UPLOAD_FOLDER"])
        return _json_error("Confirm photo-display consent before adding photos.")
    update = {"name": name, "person_type": person_type, "photos": combined,
              "photo_consent": consent, "updated_at": datetime.utcnow()}
    update_doc = {"$set": update}
    if combined:
        update_doc["$set"]["photo"] = combined[0]
    else:
        update_doc["$unset"] = {"photo": ""}
    db.guests.update_one({"_id": oid}, update_doc)
    delete_uploaded_photos(remove, current_app.config["UPLOAD_FOLDER"])
    _record_activity("update_visitor", "visitor", oid, "Updated visitor profile")
    updated = db.guests.find_one({"_id": oid})
    return jsonify({"success": True, "visitor": _admin_profile(updated)})


@admin_bp.route("/api/family", methods=["GET", "POST"])
@admin_required
def family_collection():
    if request.method == "GET":
        page, per_page = _read_page_args()
        q = (request.args.get("q") or "").strip()[:80]
        query = {"person_type": "family"}
        if q:
            pattern = re.compile(re.escape(q), re.IGNORECASE)
            query["$or"] = [{"name": pattern}, {"phone": pattern}]
        total = db.guests.count_documents(query)
        docs = list(db.guests.find(query).sort("name", 1).skip((page - 1) * per_page).limit(per_page))
        return jsonify({"items": [_admin_profile(doc) for doc in docs], "page": page,
                        "per_page": per_page, "total": total, "pages": (total + per_page - 1) // per_page})

    payload = request.form if request.form else (request.get_json(silent=True) or {})
    name, error = _valid_display_name(payload.get("name", ""))
    if error:
        return _json_error(error)
    try:
        phone = normalize_indian_phone(payload.get("phone", ""))
    except PhoneNumberError as exc:
        return _json_error(str(exc))
    if db.guests.find_one({"phone": phone}):
        return _json_error("A profile with this phone number already exists.", 409)
    uploads = request.files.getlist("photos") if request.files else []
    consent = (payload.get("photo_consent") == "true" or payload.get("photo_consent") is True)
    if uploads and not consent:
        return _json_error("Confirm photo-display consent before adding family photos.")
    try:
        photos = save_uploaded_photos(uploads, current_app.config["UPLOAD_FOLDER"], max_photos=MAX_PHOTOS) if uploads else []
    except ImageUploadError as exc:
        return _json_error(str(exc))
    now = datetime.utcnow()
    doc = {"name": name, "phone": phone, "person_type": "family", "photos": photos,
           "photo": photos[0] if photos else None, "photo_consent": bool(consent),
           "created_at": now, "last_visit": None, "admin_created": True}
    try:
        result = db.guests.insert_one(doc)
    except DuplicateKeyError:
        delete_uploaded_photos(photos, current_app.config["UPLOAD_FOLDER"])
        return _json_error("A profile with this phone number already exists.", 409)
    except Exception:
        delete_uploaded_photos(photos, current_app.config["UPLOAD_FOLDER"])
        current_app.logger.exception("Could not create family profile")
        return _json_error("Family profile could not be created.", 500)
    _record_activity("create_family", "family", result.inserted_id, "Created family profile")
    return jsonify({"success": True, "id": str(result.inserted_id)}), 201


@admin_bp.route("/api/family/<guest_id>", methods=["PUT", "DELETE"])
@admin_required
def family_detail(guest_id):
    oid = _object_id(guest_id)
    guest = db.guests.find_one({"_id": oid, "person_type": "family"}) if oid else None
    if not guest:
        return _json_error("Family member not found.", 404)
    if request.method == "DELETE":
        filenames = _profile_photos({**guest, "photo_consent": True})
        db.visits.delete_many({"guest_id": oid})
        result = db.guests.delete_one({"_id": oid, "person_type": "family"})
        if not getattr(result, "deleted_count", 0):
            return _json_error("Family member could not be deleted.", 409)
        delete_uploaded_photos(filenames, current_app.config["UPLOAD_FOLDER"])
        _record_activity("delete_family", "family", oid, "Deleted family profile and visit history")
        return jsonify({"success": True})
    if request.is_json:
        payload = request.get_json(silent=True) or {}
    else:
        payload = request.form
    name, error = _valid_display_name(payload.get("name", guest.get("name", "")))
    if error:
        return _json_error(error)
    photos = _profile_photos({**guest, "photo_consent": True})
    remove = payload.get("remove_photos", [])
    if isinstance(remove, str):
        import json
        try:
            remove = json.loads(remove)
        except (TypeError, ValueError):
            return _json_error("Invalid photo removal list.")
    if not isinstance(remove, list):
        return _json_error("Invalid photo removal list.")
    remove = [item for item in remove if item in photos]
    remaining = [item for item in photos if item not in remove]
    uploads = request.files.getlist("photos") if request.files else []
    try:
        added = save_uploaded_photos(uploads, current_app.config["UPLOAD_FOLDER"],
                                     max_photos=max(0, MAX_PHOTOS - len(remaining))) if uploads else []
    except ImageUploadError as exc:
        return _json_error(str(exc))
    combined = remaining + added
    consent_value = payload.get("photo_consent", guest.get("photo_consent") is True)
    consent = consent_value is True or str(consent_value).lower() == "true"
    if added and not consent:
        delete_uploaded_photos(added, current_app.config["UPLOAD_FOLDER"])
        return _json_error("Confirm photo-display consent before adding family photos.")
    update_doc = {"$set": {"name": name, "photos": combined,
                           "photo_consent": consent if combined else False,
                           "updated_at": datetime.utcnow()}}
    if combined:
        update_doc["$set"]["photo"] = combined[0]
    else:
        update_doc["$unset"] = {"photo": ""}
    db.guests.update_one({"_id": oid}, update_doc)
    delete_uploaded_photos(remove, current_app.config["UPLOAD_FOLDER"])
    _record_activity("update_family", "family", oid, "Updated family profile")
    return jsonify({"success": True})


@admin_bp.route("/api/visits")
@admin_required
def visit_history():
    page, per_page = _read_page_args()
    query = {}
    start = _date_bound(request.args.get("from"), False)
    end = _date_bound(request.args.get("to"), True)
    if start or end:
        query["visit_time"] = {}
        if start: query["visit_time"]["$gte"] = start
        if end: query["visit_time"]["$lte"] = end
    person_type = request.args.get("type", "all")
    if person_type in {"guest", "family"}:
        query["person_type"] = person_type
    q = (request.args.get("q") or "").strip()[:80]
    if q:
        pattern = re.compile(re.escape(q), re.IGNORECASE)
        matching = list(db.guests.find({"$or": [{"name": pattern}, {"phone": pattern}]}, {"_id": 1}))
        query["guest_id"] = {"$in": [item["_id"] for item in matching]}
    total = db.visits.count_documents(query)
    docs = list(db.visits.find(query).sort("visit_time", -1).skip((page - 1) * per_page).limit(per_page))
    items = []
    for visit in docs:
        guest = db.guests.find_one({"_id": visit.get("guest_id")}) or {}
        items.append({"id": str(visit.get("_id", "")), "name": guest.get("name", "Deleted profile"),
                      "phone": guest.get("phone", visit.get("phone", "")),
                      "person_type": visit.get("person_type", guest.get("person_type", "guest")),
                      "visit_time": _serialize_date(visit.get("visit_time")),
                      "expires_at_ts": visit.get("expires_at_ts")})
    return jsonify({"items": items, "page": page, "per_page": per_page, "total": total,
                    "pages": (total + per_page - 1) // per_page})


@admin_bp.route("/api/visits/<visit_id>", methods=["DELETE"])
@admin_required
def delete_visit(visit_id):
    oid = _object_id(visit_id)
    if not oid:
        return _json_error("Visit not found.", 404)
    result = db.visits.delete_one({"_id": oid})
    if not getattr(result, "deleted_count", 0):
        return _json_error("Visit not found.", 404)
    _record_activity("delete_visit", "visit", oid, "Deleted one visit-history record")
    return jsonify({"success": True})


@admin_bp.route("/api/floors", methods=["GET"])
@admin_required
def list_floors():
    return jsonify({floor: normalize_floor_settings(db.floor_settings.find_one({"floor": floor}) or default_floor_settings(floor))
                    for floor in sorted(VALID_FLOORS)})


@admin_bp.route("/api/floors/<floor>", methods=["PUT"])
@admin_required
def update_floor(floor):
    floor = floor.lower()
    if floor not in VALID_FLOORS:
        return _json_error("Unknown floor.", 404)
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title", "Welcome to Our Home!")).strip()[:100]
    main_message = str(payload.get("main_message", "Wishing you a wonderful day!")).strip()[:240]
    guest_message = str(payload.get("guest_message", "We are happy to have you with us!")).strip()[:240]
    raw_items = payload.get("items", [])
    if not isinstance(raw_items, list) or not raw_items or len(raw_items) > 10:
        return _json_error("Add between 1 and 10 quote/background entries.")
    items = []
    for item in raw_items:
        if not isinstance(item, dict):
            return _json_error("Invalid floor content entry.")
        image = str(item.get("image", "")).strip()
        quote = str(item.get("quote", "")).strip()
        if image and (not re.fullmatch(r"/static/[A-Za-z0-9_./-]+", image) or ".." in image):
            return _json_error("Backgrounds must be selected from the local static folder.")
        if not quote or len(quote) > 240:
            return _json_error("Each quote is required and must be 240 characters or fewer.")
        items.append({"image": image, "quote": quote})
    doc = {"floor": floor, "title": title or "Welcome to Our Home!", "main_message": main_message,
           "guest_message": guest_message or "We are happy to have you with us!", "items": items,
           "updated_at": datetime.utcnow(), "updated_by": session.get("admin_username", "")}
    db.floor_settings.update_one({"floor": floor}, {"$set": doc}, upsert=True)
    _record_activity("update_floor", "floor", floor, f"Updated {floor} floor display settings")
    return jsonify({"success": True, "settings": normalize_floor_settings(doc)})


@admin_bp.route("/api/floors/<floor>/background", methods=["POST"])
@admin_required
def upload_floor_background(floor):
    floor = floor.lower()
    if floor not in VALID_FLOORS:
        return _json_error("Unknown floor.", 404)
    upload = request.files.get("background")
    if not upload or not upload.filename:
        return _json_error("Choose a background image first.")
    folder = os.path.join(current_app.static_folder, "floor_backgrounds")
    try:
        saved = save_uploaded_photos([upload], folder, max_photos=1)
    except ImageUploadError as exc:
        return _json_error(str(exc))
    image_url = f"/static/floor_backgrounds/{saved[0]}"
    _record_activity("upload_floor_background", "floor", floor, f"Uploaded a {floor} floor background")
    return jsonify({"success": True, "image": image_url})


@admin_bp.route("/api/activity")
@admin_required
def activity_log():
    page, per_page = _read_page_args()
    total = db.admin_activity.count_documents({})
    docs = list(db.admin_activity.find({}).sort("created_at", -1).skip((page - 1) * per_page).limit(per_page))
    return jsonify({"items": [{"username": item.get("username", ""), "action": item.get("action", ""),
                              "target_type": item.get("target_type", ""), "summary": item.get("summary", ""),
                              "created_at": _serialize_date(item.get("created_at"))} for item in docs],
                    "page": page, "per_page": per_page, "total": total,
                    "pages": (total + per_page - 1) // per_page})
