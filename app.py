"""SmartWelcome Flask application."""

import os
import time
from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template

load_dotenv()

from database.db import db, client  # noqa: E402
from extensions import csrf, limiter, socketio  # noqa: E402
from routes.guest_routes import get_guest_photos, get_photo_url, guest_bp  # noqa: E402
from routes.admin_routes import admin_bp  # noqa: E402


def _env_bool(name, default=False):
    value = os.getenv(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY", "").strip(),
    UPLOAD_FOLDER=os.path.join(app.root_path, "uploads"),
    MAX_CONTENT_LENGTH=27 * 1024 * 1024,
    MAX_PHOTO_BYTES=5 * 1024 * 1024,
    JSON_SORT_KEYS=False,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=_env_bool("SESSION_COOKIE_SECURE", False),
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=int(os.getenv("ADMIN_SESSION_HOURS", "8"))),
    SESSION_REFRESH_EACH_REQUEST=True,
    WTF_CSRF_TIME_LIMIT=3600,
)
if len(app.config["SECRET_KEY"]) < 32 or app.config["SECRET_KEY"].startswith("replace-this"):
    raise RuntimeError("SECRET_KEY is missing or too short. Generate a random key and set it in .env before starting SmartWelcome.")

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
os.makedirs(os.path.join(app.static_folder, "floor_backgrounds"), exist_ok=True)
socketio.init_app(app)
csrf.init_app(app)
limiter.init_app(app)
# Visitor registration routes are CSRF-exempt because they accept multipart form uploads.
csrf.exempt(guest_bp)

# Existing collections and indexes are retained. New collections are indexed when
# available, without breaking the lightweight in-memory test database.
db.guests.create_index("phone", unique=True)
db.visits.create_index("visit_time")
db.visits.create_index("slideshow_started_at_ts")
db.visits.create_index("expires_at_ts")
for collection_name, index_args in (
    ("admins", ("username",)),
    ("floor_settings", ("floor",)),
    ("admin_activity", ("created_at",)),
):
    collection = getattr(db, collection_name, None)
    if collection is not None:
        collection.create_index(*index_args, unique=(collection_name != "admin_activity"))

app.register_blueprint(guest_bp)
app.register_blueprint(admin_bp)


@app.route("/")
def home():
    return "SmartWelcome Backend is Running!"


@app.route("/register")
def register_page():
    firebase_config = {
        "apiKey": os.getenv("FIREBASE_WEB_API_KEY", ""),
        "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN", ""),
        "projectId": os.getenv("FIREBASE_PROJECT_ID", ""),
        "appId": os.getenv("FIREBASE_APP_ID", ""),
        "messagingSenderId": os.getenv("FIREBASE_MESSAGING_SENDER_ID", ""),
        "storageBucket": os.getenv("FIREBASE_STORAGE_BUCKET", ""),
    }
    return render_template("register.html", firebase_config=firebase_config)


@app.route("/tv/<floor>")
def tv_display(floor):
    allowed_floors = {"ground", "first", "second"}
    if floor.lower() not in allowed_floors:
        return "Floor not found", 404
    return render_template("tv.html", floor=floor.lower())


@app.route("/api/tv/settings/<floor>")
def tv_floor_settings(floor):
    """Public, non-sensitive display settings for one TV."""
    from routes.admin_routes import default_floor_settings, normalize_floor_settings
    floor = floor.lower()
    if floor not in {"ground", "first", "second"}:
        return jsonify({"error": "Unknown floor."}), 404
    saved = db.floor_settings.find_one({"floor": floor})
    settings = normalize_floor_settings(saved) if saved else default_floor_settings(floor)
    response = jsonify(settings)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/tv/current")
def current_tv_guest():
    """Return the active visitor and the number of visitors waiting in the queue."""
    now = time.time()

    # Visits are scheduled in order. A future visit is waiting; a visit whose
    # start time has arrived and expiry is still in the future is on display.
    active_visit = db.visits.find_one(
        {
            "slideshow_started_at_ts": {"$lte": now},
            "expires_at_ts": {"$gt": now},
        },
        sort=[("slideshow_started_at_ts", 1)],
    )

    waiting_count = db.visits.count_documents({
        "slideshow_started_at_ts": {"$gt": now},
        "expires_at_ts": {"$gt": now},
    })

    payload = {"active": False, "waiting_count": waiting_count}

    if active_visit:
        expires_at_ts = float(active_visit.get("expires_at_ts", 0) or 0)
        guest = db.guests.find_one({"_id": active_visit.get("guest_id")})

        if guest and guest.get("photo_consent") is True:
            photos = get_guest_photos(guest)
            photo_urls = [
                get_photo_url(photo, expires_at=expires_at_ts + 120)
                for photo in photos
            ]
            photo_urls = [url for url in photo_urls if url]

            if photo_urls:
                payload.update({
                    "active": True,
                    "name": guest.get("name", ""),
                    "photos": photo_urls,
                    "photo_url": photo_urls[0],
                    "expires_at_ts": expires_at_ts,
                    "slideshow_started_at_ts": active_visit.get("slideshow_started_at_ts"),
                })

    response = jsonify(payload)
    response.headers["Cache-Control"] = "no-store"
    return response


if __name__ == "__main__":
    client.admin.command("ping")
    print("MongoDB Connected Successfully!")
    print(f"Database: {os.getenv('DB_NAME', 'SmartWelcomeDB')}")
    debug_mode = _env_bool("FLASK_DEBUG", False)
    socketio.run(
        app,
        host="0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
        debug=debug_mode,
        use_reloader=False,
    )
