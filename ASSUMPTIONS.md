This document records assumptions visible in the current uploaded source backup. It distinguishes implemented behaviour from items that still require verification.

## Implemented assumptions

1. **Three fixed floors:** the house has `ground`, `first` and `second` floor displays. The application rejects other TV floor names.
2. **One shared visitor database:** visitor/family profiles are stored in the MongoDB `guests` collection; visits are stored separately in `visits`.
3. **Phone format:** the application accepts Indian mobile numbers and normalizes them to `+91XXXXXXXXXX`.
4. **Phone ownership is not verified in this backup:** registration and lookup accept the entered phone number directly. Format validation must not be treated as OTP or identity verification.
5. **Photo consent is required per visit:** the registration route requires the consent field to be `true` for both new and returning visitors.
6. **Photo display is consent-controlled:** TV photo retrieval checks that `photo_consent` is exactly `True`.
7. **Photo limits:** a profile can hold up to five photos; each upload is limited to 5 MB and combined upload data is limited to 25 MB.
8. **Supported image formats:** JPG/JPEG, PNG and WEBP. The server validates image content rather than trusting the filename extension.
9. **Server-generated filenames:** uploaded filenames are replaced with random names to avoid using user-controlled paths.
10. **Welcome duration:** each visitor receives a 300-second (five-minute) display slot.
11. **Slideshow interval:** the TV page changes photos every five seconds.
12. **Queue order:** later visits are scheduled after the latest visit expiry. Queue allocation is protected by a lock within one Python process.
13. **Local storage:** visitor photos are stored in the project's local `uploads` folder. Cloud photo storage is not implemented in this backup.
14. **Admin access:** administration is separate from visitor registration and uses a username/password account stored in MongoDB with a password hash.
15. **Admin creation:** the first admin is created manually using `python create_admin.py`; there is no hard-coded default credential.
16. **Floor-specific content:** each TV can show its own title, messages, quote/image items and background settings.
17. **Single-process deployment assumption:** the in-process queue lock and default in-memory rate-limiter behaviour are suitable only for the current local/single-process deployment.

## Configuration assumptions

- `.env` exists locally and is not committed to Git.
- `SECRET_KEY` is a long random value and is not the placeholder from `.env.example`.
- MongoDB is running and `MONGO_URI` points to the intended database.
- The Firebase service-account JSON, if used by the Firebase helper, is stored outside source control.
- `PUBLIC_BASE_URL` is reachable by phones scanning the QR code.
- `SESSION_COOKIE_SECURE` remains false for local HTTP development and is true only when the app is served entirely over HTTPS.
- Production Socket.IO origins are explicitly configured rather than left open.

## Items that must be confirmed by the project owner

1. Whether Firebase OTP is required in the submitted final build. The current guest routes do not verify Firebase ID tokens.
2. Whether family members should be able to register themselves or only be created by an administrator.
3. Whether the five-minute welcome slot should continue to run if a TV temporarily loses network connectivity.
4. Whether the visitor's profile should remain after all photos are removed.
5. Whether deleting a visitor should permanently delete all visit history or retain an anonymized audit record.
6. Whether public deployment is in scope for the college submission. The current source uses local photo storage and is not a complete cloud deployment.
7. Whether the default floor images and quote text are final content approved by the household.

## Security and deployment assumptions that must not be mistaken for completed features

- A valid Indian phone number format does not prove the visitor owns that number.
- A Firebase token helper file does not prove that OTP is integrated into the registration flow.
- A signed photo URL is a temporary bearer link, not a user-bound authorization session.
- Local file storage is not a substitute for private cloud storage, off-site backup or disaster recovery.
- A process-level Python lock does not coordinate multiple Flask worker processes.
- A local development server is not a production deployment server.
