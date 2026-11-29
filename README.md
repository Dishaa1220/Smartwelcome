# SmartWelcome — integrated visitor system and admin dashboard

This version builds on the existing Flask + MongoDB application. It preserves Firebase Phone Authentication for visitors, QR registration, returning-visitor lookup, consent checks, secure photo upload, signed TV photo delivery, the three-floor TV pages, synchronized five-second photo changes, and a sequential five-minute welcome queue.

## Included features

### Visitor-facing flow (preserved)
- Direct Indian mobile-number entry for the current local testing flow. Phone ownership is not verified in this mode.
- Visitor lookup and new/returning visitor registration.
- Consent is required for each visit; only consented photos are displayed on TVs.
- JPG/JPEG, PNG and WEBP image validation, server-generated filenames, EXIF normalization, 5 photos per profile, 5 MB per photo.
- Signed visitor-photo URLs; TVs poll `/api/tv/current` and display the active visitor for their scheduled five-minute slot.
- Sequential visitor queue: each new visit is scheduled after the latest queued visit, so a later guest does not interrupt the current slideshow.
- All three floor TVs show a live waiting-guest banner and count while one or more visitors are queued. The banner disappears when the queue is empty.
- Queue allocation is protected against simultaneous registrations handled by the same Flask process. Before deploying multiple Flask worker processes or instances, replace the in-process lock with a shared MongoDB/Redis queue allocator.

### Admin dashboard (new)
- Separate admin username/password login. This is not Firebase visitor authentication.
- Password hashes (Werkzeug); no plain-text admin password is stored.
- Admin account creation through a terminal command; no default admin credentials.
- Server-side sessions, HTTP-only cookies, SameSite=Lax, configurable Secure cookies, CSRF protection for admin actions, and login rate limiting.
- Overview counts for visitors, family members, visits and active admins.
- Visitor search, type filter, pagination, profile editing, photo review/add/remove, consent control, and confirmed profile deletion.
- Family-member creation, search, rename, photo management through the visitor editor, and deletion.
- Visit-history filters by name/phone, visitor type and date range; individual visit deletion.
- Separate ground, first and second floor display settings: title, main message, guest message, quotes and local background images.
- Floor background upload with the same image validation pipeline.
- Admin activity log.
- Admin photo preview is served only to an authenticated admin session.

## Important before installing

1. Stop the Flask server.
2. Back up the whole current project folder and your MongoDB database.
3. Keep your existing `.env` file private. Do not overwrite it blindly; merge the new settings from `.env.example`.
4. Keep your existing `uploads` folder. It contains visitor photos referenced by MongoDB. This ZIP does not include visitor uploads, `.env`, or Firebase private credentials.
5. Keep the Firebase Admin service-account JSON outside source control and outside project ZIPs. Set `FIREBASE_SERVICE_ACCOUNT_PATH` to its local path.
6. The QR code image is not bundled because its URL may be stale. Regenerate it after setting `PUBLIC_BASE_URL`.

**Security notice:** never share `secrets/firebase-service-account.json`. If a service-account key was included in a shared archive, revoke that key in Google Cloud IAM and generate a new one. A Firebase Web API key in the browser configuration is not the same as the Admin private key.

## 1. Install / update dependencies

Open Command Prompt in the project folder:

```bat
venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If you do not have a virtual environment yet:

```bat
py -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

## 2. Configure `.env`

If you already have a working `.env`, keep your current MongoDB values and Firebase Web App values. Add the new settings below if they are missing:

```env
SESSION_COOKIE_SECURE=false
ADMIN_SESSION_HOURS=8
SOCKETIO_ALLOWED_ORIGINS=
```

- Keep `SESSION_COOKIE_SECURE=false` for local HTTP development. Set it to `true` only when the entire site is served over HTTPS.
- Set `SOCKETIO_ALLOWED_ORIGINS` to a comma-separated list of trusted origins for production. An empty value retains the current permissive local-development behaviour.
- Make sure `SECRET_KEY` is a random value of at least 32 characters. Generate one with:

```bat
python -c "import secrets; print(secrets.token_hex(32))"
```

The `.env.example` file uses clean `KEY=value` lines. Do not add commas at the ends of Firebase values.

## 3. Create the first admin account

From the project root, with the virtual environment activated and MongoDB running:

```bat
python create_admin.py
```

Enter a username and a password of at least 12 characters when prompted. Password input is hidden in the terminal. No admin password is embedded in the source code.

Open:

```text
http://127.0.0.1:5000/admin/login
```

## 4. Start SmartWelcome

```bat
python app.py
```

Pages:

- Visitor registration: `http://127.0.0.1:5000/register`
- Admin login: `http://127.0.0.1:5000/admin/login`
- Admin dashboard: `http://127.0.0.1:5000/admin/`
- Ground floor TV: `http://127.0.0.1:5000/tv/ground`
- First floor TV: `http://127.0.0.1:5000/tv/first`
- Second floor TV: `http://127.0.0.1:5000/tv/second`

If visitors scan the QR code from a phone, `127.0.0.1` is not the computer. Set `PUBLIC_BASE_URL` to the computer's reachable LAN address or HTTPS hostname and regenerate the QR:

```bat
python generate_qr.py
```

## 5. Admin workflow

1. Sign in at `/admin/login`.
2. Overview shows profile and visit counts.
3. Visitors lets you search/filter profiles, edit names and profile type, review photos, add/remove photos, update photo consent, or delete a profile. Deleting a profile also deletes its visit records and its stored profile photos.
4. Family lets you add family profiles with a unique Indian mobile number. Photos are optional; when uploading photos, confirm photo-display consent. Family profiles can also be edited from Visitors to manage their photos.
5. Visit History lets you filter by date range, name/phone and profile type. Deleting one visit record does not delete the profile.
6. Floor Displays lets you change each floor's welcome title/messages, quote list and background paths. Upload a new image, then save the floor settings. TVs fetch settings on load and refresh them about once a minute.
7. Activity Log records admin login/logout and profile, visit and floor-setting actions.

The existing `guests` and `visits` collections are retained. The dashboard adds `admins`, `floor_settings`, and `admin_activity` collections. Indexes are created automatically when the app starts; `create_admin.py` also ensures the unique admin username index.

## 6. Run tests

```bat
python -m unittest discover -s tests -v
```

The test suite covers Firebase token utility behaviour, visitor registration, consent, photo URL expiry, TV session expiry, queue scheduling, image validation and Indian phone normalization. Run them again after installing the updated requirements. The admin dashboard should also be manually tested against your local MongoDB because the existing unit-test fake database does not emulate all MongoDB query/update operations.

## Production hardening checklist

- Serve registration, admin and TV pages over HTTPS; set `SESSION_COOKIE_SECURE=true`.
- Replace the local MongoDB URI with a restricted MongoDB Atlas user and network allowlist if deploying remotely.
- Restrict Socket.IO origins using `SOCKETIO_ALLOWED_ORIGINS`.
- Keep `.env`, Firebase service-account JSON, uploads and database backups out of Git and ZIP archives.
- The built-in rate limiter uses in-process memory by default. For multiple production workers, configure a shared rate-limit storage backend (such as Redis) before deployment.
- Back up the database and uploads before destructive admin operations.
- The admin can delete profiles and their history. Confirm carefully; deletion cannot be undone without a backup.
- TV photos are still served by short-lived signed bearer URLs for compatibility with the current TV flow. Anyone who obtains a complete signed URL can access that image until the URL expires. For a public internet deployment, consider private object storage and authenticated short-lived media delivery.
- Test the pages and display timing in each actual LG webOS browser before production use.


## 7. Visitor queue behaviour

- The first visitor starts immediately and receives a 300-second welcome session.
- Each later visitor is assigned a start time equal to the previous scheduled visit's expiry and receives their own 300-second session.
- The three TVs read the same queue state from `/api/tv/current`, so they show the same current visitor and waiting count.
- The waiting banner is informational; it does not interrupt the current visitor's photos.
- Queue scheduling uses a process-level lock, suitable for the current single-process local setup. A multi-process or multi-instance deployment needs a distributed atomic queue allocator to prevent two registrations from receiving the same slot.
