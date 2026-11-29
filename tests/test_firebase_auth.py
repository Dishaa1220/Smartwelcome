import sys
import types
import unittest
from unittest.mock import patch

import utils.firebase_auth as firebase_auth


class FirebaseTokenVerificationTests(unittest.TestCase):
    def _verify_with_claims(self, claims):
        fake_auth = types.SimpleNamespace(
            verify_id_token=lambda token, app=None, check_revoked=False: claims
        )
        fake_admin = types.ModuleType("firebase_admin")
        fake_admin.auth = fake_auth
        with patch.dict(sys.modules, {"firebase_admin": fake_admin}):
            with patch.object(firebase_auth, "_app", object()):
                return firebase_auth.verify_phone_auth_token("mock-token")

    def test_accepts_verified_indian_phone_provider(self):
        result = self._verify_with_claims({
            "uid": "firebase-user-1",
            "phone_number": "+919876543210",
            "firebase": {"sign_in_provider": "phone"},
        })
        self.assertEqual(result, ("+919876543210", "firebase-user-1"))

    def test_rejects_non_phone_provider(self):
        with self.assertRaises(firebase_auth.InvalidFirebaseTokenError):
            self._verify_with_claims({
                "uid": "firebase-user-2",
                "phone_number": "+919876543210",
                "firebase": {"sign_in_provider": "password"},
            })

    def test_rejects_non_indian_phone(self):
        with self.assertRaises(firebase_auth.InvalidFirebaseTokenError):
            self._verify_with_claims({
                "uid": "firebase-user-3",
                "phone_number": "+14155552671",
                "firebase": {"sign_in_provider": "phone"},
            })


if __name__ == "__main__":
    unittest.main()
