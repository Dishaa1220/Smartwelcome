"""Firebase Admin ID-token verification for phone-authenticated visitors."""

from __future__ import annotations

import os
import threading

from utils.phone import normalize_indian_phone, PhoneNumberError


class FirebaseNotConfiguredError(RuntimeError):
    """Raised when Firebase Admin credentials have not been configured."""


class InvalidFirebaseTokenError(ValueError):
    """Raised when the request does not contain a valid phone-auth token."""


_app = None
_app_lock = threading.Lock()


def _get_firebase_app():
    global _app
    if _app is not None:
        return _app

    with _app_lock:
        if _app is not None:
            return _app

        try:
            import firebase_admin
            from firebase_admin import credentials
        except ImportError as exc:
            raise FirebaseNotConfiguredError(
                "Firebase Admin SDK is not installed. Install requirements.txt first."
            ) from exc

        service_account_path = os.getenv("FIREBASE_SERVICE_ACCOUNT_PATH", "").strip()
        if not service_account_path:
            raise FirebaseNotConfiguredError(
                "Firebase Admin is not configured. Set FIREBASE_SERVICE_ACCOUNT_PATH in .env."
            )
        if not os.path.isfile(service_account_path):
            raise FirebaseNotConfiguredError(
                "The Firebase service-account JSON file was not found at FIREBASE_SERVICE_ACCOUNT_PATH."
            )

        try:
            firebase_admin.get_app("smartwelcome")
            _app = firebase_admin.get_app("smartwelcome")
        except ValueError:
            try:
                credential = credentials.Certificate(service_account_path)
                options = {}
                project_id = os.getenv("FIREBASE_PROJECT_ID", "").strip()
                if project_id:
                    options["projectId"] = project_id
                _app = firebase_admin.initialize_app(
                    credential,
                    options=options or None,
                    name="smartwelcome",
                )
            except Exception as exc:
                raise FirebaseNotConfiguredError(
                    "Firebase Admin could not load the service-account JSON. Check FIREBASE_SERVICE_ACCOUNT_PATH and the project ID."
                ) from exc

    return _app


def verify_phone_auth_token(id_token: str) -> tuple[str, str]:
    """Return (verified E.164 phone, Firebase UID) from a Firebase ID token."""
    if not id_token or not isinstance(id_token, str):
        raise InvalidFirebaseTokenError("Please verify your mobile number with OTP first.")

    try:
        from firebase_admin import auth
        decoded = auth.verify_id_token(
            id_token,
            app=_get_firebase_app(),
            check_revoked=True,
        )
    except FirebaseNotConfiguredError:
        raise
    except Exception as exc:
        raise InvalidFirebaseTokenError(
            "Your OTP session is invalid or expired. Please verify your mobile number again."
        ) from exc

    firebase_claims = decoded.get("firebase") or {}
    if firebase_claims.get("sign_in_provider") != "phone":
        raise InvalidFirebaseTokenError("Please sign in using Firebase Phone Authentication.")

    try:
        phone = normalize_indian_phone(decoded.get("phone_number", ""))
    except PhoneNumberError as exc:
        raise InvalidFirebaseTokenError(
            "The verified Firebase account does not contain a valid Indian mobile number."
        ) from exc

    uid = decoded.get("uid")
    if not uid:
        raise InvalidFirebaseTokenError("The Firebase user identity is missing. Please verify OTP again.")

    return phone, uid


def get_verified_phone_from_request(request) -> tuple[str, str]:
    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise InvalidFirebaseTokenError("Please verify your mobile number with OTP first.")
    return verify_phone_auth_token(token.strip())
