# SmartWelcome – Testing and Verification

## 1. Automated test suite

The uploaded source backup contains four test modules and **19 test methods**.

| Test module | Coverage | Test methods |
|---|---|---:|
| `tests/test_phone.py` | Indian phone normalization and invalid numbers | 4 |
| `tests/test_image_uploads.py` | Valid image storage, real content detection, invalid payload, size limit and photo count | 5 |
| `tests/test_firebase_auth.py` | Firebase phone-provider token, non-phone provider and non-Indian number handling | 3 |
| `tests/test_guest_routes.py` | Registration, consent, lookup, invalid image, TV session/expiry, queue and signed photo URL | 7 |
| **Total** | | **19** |

The test files are present in the backup. Their presence does not by itself prove they have passed on the final computer. Run them locally and record the actual result below.

## 2. Run automated tests on Windows

Open Command Prompt in the project root:

```bat
venv\Scripts\activate
python -m unittest discover -s tests -v
```

To run individual modules:

```bat
python -m unittest tests.test_phone -v
python -m unittest tests.test_image_uploads -v
python -m unittest tests.test_firebase_auth -v
python -m unittest tests.test_guest_routes -v
```

If dependencies are missing, install the project's declared requirements:

```bat
python -m pip install -r requirements.txt
```

Do not commit the virtual environment folder.

## 3. Manual test checklist

Use disposable visitor profiles and non-production data for destructive tests.

### Visitor registration

- [ ] Open `/register` from the parking QR code on a phone connected to the same network.
- [ ] Enter a valid 10-digit Indian mobile number.
- [ ] Confirm an invalid phone number is rejected.
- [ ] Register a new visitor with a name and at least one supported image.
- [ ] Confirm registration is rejected when photo consent is not selected.
- [ ] Confirm the visitor appears in the admin visitor list.
- [ ] Confirm the visit appears in visit history.
- [ ] Register the same number again as a returning visitor.
- [ ] Confirm consent is requested again for the returning visit.
- [ ] Confirm existing photos and newly uploaded photos behave as expected.
- [ ] Try a non-image file renamed to `.jpg`; the server should reject it.
- [ ] Try an image larger than the configured per-photo limit; the server should reject it.
- [ ] Try more than five photos; the server should reject the request.

### Visitor lookup and privacy

- [ ] Look up a profile using a disposable test number.
- [ ] Confirm the lookup response does not expose private fields such as the complete MongoDB document.
- [ ] Confirm a profile with photo consent disabled is not displayed on the TVs.
- [ ] Confirm signed photo URLs work before expiry.
- [ ] Confirm an unsigned or invalidly signed photo URL is rejected.
- [ ] Confirm an expired signed photo URL is rejected.

**Security note:** the current backup's lookup endpoint uses a directly entered phone number. Do not use real visitor data on a public network until verified phone ownership and profile authorization are implemented.

### TV display and queue

- [ ] Open `/tv/ground` on the ground-floor TV.
- [ ] Open `/tv/first` on the first-floor TV.
- [ ] Open `/tv/second` on the second-floor TV.
- [ ] Confirm each TV loads its own floor settings.
- [ ] Register a visitor and confirm the visitor appears on all three TVs.
- [ ] Confirm the slideshow changes photos every five seconds.
- [ ] Register a second visitor while the first is active.
- [ ] Confirm the second visitor is queued and does not interrupt the first.
- [ ] Confirm the queue waiting count is shown consistently.
- [ ] Confirm the active visitor returns to the floor main screen after the five-minute expiry.
- [ ] Test TV behaviour after a temporary Wi-Fi interruption.
- [ ] Repeat timing and recovery checks on the actual LG webOS browser.

### Admin dashboard

- [ ] Create an admin using `python create_admin.py`.
- [ ] Sign in at `/admin/login`.
- [ ] Confirm an incorrect password is rejected.
- [ ] Confirm the dashboard overview counts load.
- [ ] Search and filter visitor profiles.
- [ ] Edit a disposable visitor profile.
- [ ] Add and remove a visitor photo.
- [ ] Change photo consent and confirm TV display respects it.
- [ ] Create a family profile.
- [ ] Edit and delete a disposable family profile.
- [ ] Filter visit history by date and visitor.
- [ ] Delete one visit record and confirm the profile remains.
- [ ] Change floor title, messages and quotes.
- [ ] Upload a floor background image.
- [ ] Confirm the corresponding TV refreshes its floor settings.
- [ ] Confirm admin activity entries are created.
- [ ] Sign out and confirm protected admin pages require login.

### Configuration and backup

- [ ] Confirm `.env` is not tracked by Git.
- [ ] Confirm Firebase service-account JSON is not tracked by Git.
- [ ] Confirm `venv/`, `__pycache__/` and visitor uploads are not tracked.
- [ ] Confirm `SECRET_KEY` is not the placeholder value.
- [ ] Confirm MongoDB backup and visitor photo backup can be located.
- [ ] Confirm the QR code points to the correct reachable URL.

## 4. Test execution record

Fill this table only after running the checks on the final development computer.

| Date | Command / scenario | Result | Notes |
|---|---|---|---|
| YYYY-MM-DD | `python -m unittest discover -s tests -v` | Not yet recorded | Enter actual passed/failed count |
| YYYY-MM-DD | Visitor registration manual test | Not yet recorded | |
| YYYY-MM-DD | Three-TV slideshow and expiry test | Not yet recorded | |
| YYYY-MM-DD | Admin dashboard manual test | Not yet recorded | |
| YYYY-MM-DD | LG webOS reconnect test | Not yet recorded | |

## 5. Known testing gaps

- The Firebase helper tests do not prove that browser OTP is integrated into the current registration flow.
- The current route tests use a lightweight fake database. Admin management should also be manually tested against the actual MongoDB database.
- Automated tests do not replace testing on physical LG webOS TVs.
- Production HTTPS, cloud photo storage and multi-worker queue behaviour are not covered by the current test suite.
