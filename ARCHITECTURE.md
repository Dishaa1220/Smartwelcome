# SmartWelcome – System Architecture

## 1. Project overview

SmartWelcome is a Flask-based visitor welcome application for a three-floor home. Visitors use a QR code to open the registration page, enter an Indian mobile number, provide their name when creating a new profile, give photo-display consent, and upload photos. The application stores visitor profiles and visit records in MongoDB. Three LG webOS TV browser pages display the active visitor and floor-specific welcome content.

The project also includes a password-protected administration dashboard for visitor, family, visit-history, and floor-display management.

> **Authentication status in this source backup:** the current registration API accepts a directly entered phone number. The README describes this as a local testing flow and explicitly says phone ownership is not verified. A Firebase token-verification helper exists in `utils/firebase_auth.py`, but the current `routes/guest_routes.py` registration and lookup routes do not call it. Do not describe visitor OTP as integrated or verified for this version.

## 2. High-level architecture

```mermaid
flowchart TD
    V[Visitor scans parking QR] --> R[Flask registration page]
    R --> GR[Guest routes]
    GR --> PH[Indian phone validation]
    GR --> IV[Image validation and normalization]
    GR --> DB[(MongoDB)]
    GR --> FS[Local uploads folder]
    GR --> Q[Five-minute visit queue]
    Q --> S[Socket.IO new_guest event]
    TV1[Ground-floor LG TV] --> API[TV JSON endpoints]
    TV2[First-floor LG TV] --> API
    TV3[Second-floor LG TV] --> API
    API --> DB
    API --> SIGN[Signed photo URL]
    SIGN --> FS
    A[Administrator] --> LOGIN[Admin login]
    LOGIN --> AR[Admin routes]
    AR --> DB
    AR --> FS
    AR --> FCFG[Floor display settings]
    FCFG --> API
```

## 3. Main application components

| Component | File / folder | Responsibility |
|---|---|---|
| Flask application | `app.py` | App configuration, blueprint registration, registration page, TV pages, TV JSON APIs, Socket.IO and CSRF initialization |
| MongoDB connection | `database/db.py` | Loads MongoDB URI and database name, creates the MongoDB client |
| Shared extensions | `extensions.py` | Socket.IO, CSRF protection and request rate limiter |
| Visitor routes | `routes/guest_routes.py` | Phone lookup, visitor registration, visit scheduling, signed photo delivery |
| Admin routes | `routes/admin_routes.py` | Admin authentication, dashboard APIs, visitor/family/visit management, floor settings, activity log |
| Phone validation | `utils/phone.py` | Normalizes supported Indian mobile numbers to `+91XXXXXXXXXX` |
| Image processing | `utils/image_uploads.py` | Validates image content, enforces file limits, normalizes images and writes random filenames |
| Firebase helper | `utils/firebase_auth.py` | Verifies Firebase Phone Authentication ID tokens when explicitly called; not wired into the current guest registration routes |
| Visitor UI | `templates/register.html` | QR landing/registration form, returning-visitor lookup, image selection and upload |
| TV UI | `templates/tv.html` | Floor welcome screen, visitor photo slideshow and queue notice |
| Admin UI | `templates/admin_dashboard.html` | Admin overview and management interface |
| Admin login UI | `templates/admin_login.html` | Admin sign-in form |
| Static assets | `static/images/` | Default floor-specific quote images |
| Tests | `tests/` | Unit and Flask route tests |

## 4. Visitor registration flow

1. A visitor scans the parking QR code. The QR should point to the computer's reachable LAN address or the deployed HTTPS URL, not `127.0.0.1` when scanned from another device.
2. The browser opens `/register`.
3. The visitor enters an Indian mobile number. The client and server validate its format.
4. The browser calls `GET /api/guests/lookup?phone=...`.
5. If a profile is found, the page shows the returning-visitor flow and existing consented photos.
6. The visitor confirms photo-display consent for the current visit.
7. The browser sends a multipart request to `POST /api/guests/register`.
8. The server validates the phone, consent, file count, file size and actual image content. Images are normalized and saved under random server-generated filenames.
9. MongoDB stores or updates the visitor profile in `guests`.
10. A visit record is added to `visits`. The first available slot starts immediately; later visits are scheduled after the latest queued visit expires.
11. Socket.IO emits a `new_guest` event. The TVs also poll the current TV API, so their displayed state is based on the shared server/database state.

**Important security limitation:** phone format validation is not proof of phone ownership. In this backup, a person who knows another visitor's number may be able to look up or register against that profile. Firebase Phone Authentication must be integrated into the guest routes and tested before treating the phone number as an authenticated identity.

## 5. Visit queue and TV display

- Each visit is assigned a start timestamp and an expiry timestamp.
- A welcome slot lasts 300 seconds (five minutes).
- The next visit is scheduled at the latest recorded visit expiry, so later visitors wait rather than interrupting the active visitor.
- The TV API returns the active visitor, photo URLs, expiry timestamp and waiting count.
- The TV page uses a five-second photo interval and polls the current visitor endpoint approximately every two seconds.
- Each TV loads its own floor settings from `/api/tv/settings/<floor>`.
- Floor names supported by the application are `ground`, `first` and `second`.

The queue allocator uses a Python process-level lock. It is suitable for the current single-process setup. Multiple worker processes or application instances require a distributed/atomic queue allocator backed by MongoDB or another shared coordination service.

## 6. MongoDB collections

The existing visitor and visit collections are retained. The application also uses administration-related collections.

### `guests`

Fields used by the current code include:

| Field | Meaning |
|---|---|
| `_id` | MongoDB document identifier |
| `name` | Visitor or family member display name |
| `phone` | Normalized Indian mobile number |
| `person_type` | `guest` or `family` |
| `photos` | Array of stored photo filenames |
| `photo` | Legacy/first-photo compatibility field |
| `photo_consent` | Whether photos may be displayed |
| `photo_consent_at` | Time consent was recorded |
| `photo_consent_version` | Consent wording/version identifier |
| `created_at` | Profile creation time |
| `last_visit` | Most recent visit time |

## `visits`

Fields used by the current code include `guest_id`, `phone`, `visit_time`, `person_type`, `registered_at_ts`, `slideshow_started_at_ts`, `expires_at_ts` and `queue_status`.

## `admins`

Stores admin usernames, Werkzeug password hashes, role, active status and creation time. Admin accounts are created using `python create_admin.py`; the application does not ship with a default admin password.

## `floor_settings`

Stores per-floor title, main message, guest message and quote/image items. Default floor settings are defined in `routes/admin_routes.py`.

## `admin_activity`

Stores administrator activity such as login/logout and management actions.

## 7. Photo storage and delivery

- Visitor photos are stored locally in the configured `uploads` directory.
- The upload utility accepts JPG/JPEG, PNG and WEBP image content, checks the actual image format, applies dimension/pixel limits, corrects EXIF orientation and re-encodes the image.
- The current limits are five photos per profile, 5 MB per photo and 25 MB combined.
- Filenames are generated by the server; original upload filenames are not used as storage paths.
- TV photo URLs are signed using the Flask `SECRET_KEY` and expire.
- Admin photo previews are served through an admin-authenticated route.

The current version does not implement Cloudinary, S3 or another cloud photo-storage backend. Local photo storage must be protected and backed up. Signed URLs are bearer links: anyone who obtains a complete unexpired URL may access that image until expiry.

## 8. Admin functionality

The admin area is under `/admin` and uses a server-side Flask session.

- Login uses an admin username and password hash.
- Admin routes check that the session's admin account still exists and is active.
- The dashboard provides summary counts and queue status.
- Visitor management supports searching, filtering, pagination, profile editing, photo management and profile deletion.
- Family management supports creating, searching, editing and deleting family profiles.
- Visit history supports filtering and deleting an individual visit record.
- Floor settings support changing messages, quote/image entries and uploading a floor background.
- Admin activity is recorded in `admin_activity`.

## 9. Configuration and external services

Configuration is read from `.env` (not committed to Git). `.env.example` contains placeholders.

- MongoDB: `MONGO_URI`, `DB_NAME`
- Flask session signing: `SECRET_KEY`
- Public QR base URL: `PUBLIC_BASE_URL`
- Firebase Web configuration placeholders: `FIREBASE_PROJECT_ID`, `FIREBASE_WEB_API_KEY`, `FIREBASE_AUTH_DOMAIN`, `FIREBASE_APP_ID`, `FIREBASE_MESSAGING_SENDER_ID`, `FIREBASE_STORAGE_BUCKET`
- Firebase Admin credential path: `FIREBASE_SERVICE_ACCOUNT_PATH`
- Cookie and deployment options: `SESSION_COOKIE_SECURE`, `ADMIN_SESSION_HOURS`, `SOCKETIO_ALLOWED_ORIGINS`, `FLASK_DEBUG`, `PORT`

The Firebase helper requires the Firebase Admin SDK and a service-account JSON file. The helper's presence does not mean OTP is active in the current guest routes.

## 10. Known limitations / future work

1. Integrate Firebase Phone Authentication into lookup and registration, and bind visitor records to verified Firebase UIDs.
2. Add visitor self-service photo/profile deletion only after verified identity and explicit authorization are implemented and tested.
3. Replace local photo storage with private cloud object storage if the application is deployed publicly.
4. Use a shared queue allocator and shared rate-limit storage for multi-worker deployment.
5. Deploy behind HTTPS, configure trusted Socket.IO origins and secure cookies.
6. Test the actual LG webOS browser, reconnect behaviour, slideshow timing and expiry on all three TVs.
7. Review admin destructive operations and ensure photo cleanup failures cannot leave inconsistent records.
