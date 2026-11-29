"""Route tests using an in-memory MongoDB stand-in (no Firebase/Mongo account needed)."""

import io
import os
import sys
import tempfile
import time
import types
import unittest
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import urlparse
from unittest.mock import patch

from flask import Flask
from PIL import Image


class FakeCollection:
    def __init__(self):
        self.docs = []
        self.next_id = 1

    def create_index(self, *args, **kwargs):
        return None

    def find_one(self, query, sort=None):
        docs = self.docs
        if sort:
            key, direction = sort[0]
            docs = sorted(docs, key=lambda item: item.get(key, 0), reverse=direction < 0)
        for document in docs:
            matched = True
            for key, expected in query.items():
                actual = document.get(key)
                if isinstance(expected, dict):
                    if "$lte" in expected and not (actual is not None and actual <= expected["$lte"]):
                        matched = False
                    if "$lt" in expected and not (actual is not None and actual < expected["$lt"]):
                        matched = False
                    if "$gt" in expected and not (actual is not None and actual > expected["$gt"]):
                        matched = False
                    if "$gte" in expected and not (actual is not None and actual >= expected["$gte"]):
                        matched = False
                elif actual != expected:
                    matched = False
            if matched:
                return dict(document)
        return None

    def count_documents(self, query):
        count = 0
        for document in self.docs:
            matched = True
            for key, expected in query.items():
                actual = document.get(key)
                if isinstance(expected, dict):
                    if "$gt" in expected and not (actual is not None and actual > expected["$gt"]):
                        matched = False
                    if "$lte" in expected and not (actual is not None and actual <= expected["$lte"]):
                        matched = False
                elif actual != expected:
                    matched = False
            count += int(matched)
        return count

    def insert_one(self, document):
        stored = dict(document)
        stored["_id"] = self.next_id
        self.next_id += 1
        self.docs.append(stored)
        return SimpleNamespace(inserted_id=stored["_id"])

    def update_one(self, query, update):
        for document in self.docs:
            if all(document.get(key) == value for key, value in query.items()):
                for key, value in update.get("$set", {}).items():
                    document[key] = value
                for key in update.get("$unset", {}):
                    document.pop(key, None)
                return SimpleNamespace(matched_count=1)
        return SimpleNamespace(matched_count=0)

    def delete_one(self, query):
        self.docs[:] = [
            document for document in self.docs
            if not all(document.get(key) == value for key, value in query.items())
        ]


class FakeSocketIO:
    def __init__(self):
        self.events = []

    def emit(self, *args, **kwargs):
        self.events.append((args, kwargs))

    def init_app(self, app):
        return None


class GuestRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake_db = SimpleNamespace(guests=FakeCollection(), visits=FakeCollection())
        cls.socket = FakeSocketIO()

        db_module = types.ModuleType("database.db")
        db_module.db = cls.fake_db

        class FakeAdmin:
            @staticmethod
            def command(name):
                return {"ok": 1}

        class FakeMongoClient:
            admin = FakeAdmin()

        db_module.client = FakeMongoClient()
        socket_module = types.ModuleType("extensions")
        socket_module.socketio = cls.socket

        class FakeCSRF:
            def init_app(self, app):
                return None
            def exempt(self, view):
                return view

        class FakeLimiter:
            def init_app(self, app):
                return None
            def limit(self, *args, **kwargs):
                return lambda view: view

        socket_module.csrf = FakeCSRF()
        socket_module.limiter = FakeLimiter()

        cls.module_patches = patch.dict(sys.modules, {
            "database.db": db_module,
            "extensions": socket_module,
        })
        cls.module_patches.start()

        os.environ["SECRET_KEY"] = "test-secret-key-" + ("x" * 48)
        from routes import guest_routes
        cls.guest_routes = guest_routes
        cls.temp_root = tempfile.TemporaryDirectory()
        cls.app = Flask(__name__)
        cls.app.config.update(
            SECRET_KEY=os.environ["SECRET_KEY"],
            UPLOAD_FOLDER=cls.temp_root.name,
            MAX_PHOTO_BYTES=5 * 1024 * 1024,
            MAX_CONTENT_LENGTH=27 * 1024 * 1024,
        )
        cls.app.register_blueprint(cls.guest_routes.guest_bp)
        cls.client = cls.app.test_client()

        import app as application_module
        cls.application_module = application_module
        cls.tv_client = application_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.temp_root.cleanup()
        cls.module_patches.stop()

    def setUp(self):
        self.fake_db.guests.docs.clear()
        self.fake_db.visits.docs.clear()
        self.fake_db.guests.next_id = 1
        self.fake_db.visits.next_id = 1
        self.socket.events.clear()

    @staticmethod
    def make_image():
        output = io.BytesIO()
        Image.new("RGB", (32, 24), (20, 90, 40)).save(output, format="PNG")
        return output.getvalue()

    def register_new_visitor(self, consent="true", image=None, phone_field=None):
        form = {
            "name": "Test Visitor",
            "phone": phone_field or "+919876543210",
            "person_type": "guest",
            "photo_consent": consent,
            "photos": (io.BytesIO(image if image is not None else self.make_image()), "visitor.png"),
        }
        if phone_field:
            form["phone"] = phone_field
        return self.client.post("/api/guests/register", data=form, content_type="multipart/form-data")

    def test_registration_uses_entered_phone_and_creates_visit(self):
        response = self.register_new_visitor(phone_field="+919876543211")
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        profile = self.fake_db.guests.docs[0]
        self.assertEqual(profile["phone"], "+919876543211")
        self.assertTrue(profile["photo_consent"])
        self.assertEqual(len(profile["photos"]), 1)
        self.assertEqual(len(self.fake_db.visits.docs), 1)
        self.assertEqual(len(self.socket.events), 1)
        self.assertNotIn("phone", self.socket.events[0][0][1])

    def test_consent_is_required_on_new_and_returning_visits(self):
        response = self.register_new_visitor(consent="false")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.fake_db.guests.docs, [])

        self.fake_db.guests.insert_one({
            "name": "Returning", "phone": "+919876543210", "person_type": "guest",
            "photos": [], "photo_consent": False,
        })
        returning = self.client.post(
            "/api/guests/register",
            data={"photo_consent": "false"},
            content_type="multipart/form-data",
        )
        self.assertEqual(returning.status_code, 400)
        self.assertEqual(self.fake_db.visits.docs, [])

    def test_lookup_returns_only_profile_data_and_signed_photo_url(self):
        response = self.register_new_visitor()
        self.assertEqual(response.status_code, 201)
        lookup = self.client.get("/api/guests/lookup?phone=9876543210")
        self.assertEqual(lookup.status_code, 200)
        self.assertTrue(lookup.get_json()["found"])
        self.assertNotIn("phone", lookup.get_json()["guest"])
        self.assertEqual(len(lookup.get_json()["guest"]["photos"]), 1)

    def test_invalid_image_bytes_are_rejected(self):
        response = self.register_new_visitor(image=b"not an image")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.fake_db.guests.docs, [])
        self.assertEqual(self.fake_db.visits.docs, [])
        self.assertEqual(os.listdir(self.temp_root.name), [])

    def test_tv_endpoint_keeps_five_minute_active_and_expiry_behavior(self):
        response = self.register_new_visitor()
        self.assertEqual(response.status_code, 201)
        first = self.tv_client.get("/api/tv/current")
        second = self.tv_client.get("/api/tv/current")
        self.assertTrue(first.get_json()["active"])
        self.assertNotIn("phone", first.get_json())
        self.assertEqual(first.get_json()["photos"], second.get_json()["photos"])

        self.fake_db.visits.docs[-1]["expires_at_ts"] = 1
        expired = self.tv_client.get("/api/tv/current")
        self.assertEqual(expired.get_json(), {"active": False, "waiting_count": 0})

    def test_second_visitor_is_queued_and_tv_reports_waiting_count(self):
        first = self.register_new_visitor(phone_field="+919876543210")
        self.assertEqual(first.status_code, 201)

        second = self.client.post(
            "/api/guests/register",
            data={
                "name": "Guest B",
                "phone": "9876543211",
                "person_type": "guest",
                "photo_consent": "true",
                "photos": (io.BytesIO(self.make_image()), "guest-b.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(second.status_code, 201, second.get_data(as_text=True))

        visit_a, visit_b = self.fake_db.visits.docs
        self.assertEqual(
            visit_b["slideshow_started_at_ts"],
            visit_a["expires_at_ts"],
        )
        self.assertEqual(
            visit_b["expires_at_ts"] - visit_b["slideshow_started_at_ts"],
            300,
        )

        current = self.tv_client.get("/api/tv/current").get_json()
        self.assertTrue(current["active"])
        self.assertEqual(current["name"], "Test Visitor")
        self.assertEqual(current["waiting_count"], 1)

        # Once A's slot ends, B becomes the active TV visitor.
        visit_b["slideshow_started_at_ts"] = time.time() - 2
        visit_b["expires_at_ts"] = time.time() + 298
        visit_a["expires_at_ts"] = time.time() - 1
        next_guest = self.tv_client.get("/api/tv/current").get_json()
        self.assertTrue(next_guest["active"])
        self.assertEqual(next_guest["name"], "Guest B")
        self.assertEqual(next_guest["waiting_count"], 0)

    def test_photo_url_requires_signature_and_expires(self):
        response = self.register_new_visitor()
        filename = self.fake_db.guests.docs[0]["photos"][0]
        self.assertEqual(self.client.get(f"/uploads/{filename}").status_code, 403)

        photo_url = response.get_json()["photo_url"]
        parsed = urlparse(photo_url)
        signed_path = parsed.path + "?" + parsed.query
        signed_response = self.client.get(signed_path)
        self.assertEqual(signed_response.status_code, 200)
        signed_response.close()

        with self.app.app_context():
            expired = self.guest_routes._photo_serializer().dumps({
                "filename": filename,
                "expires_at": 1,
            })
        self.assertEqual(self.client.get(f"/uploads/{filename}?token={expired}").status_code, 403)


if __name__ == "__main__":
    unittest.main()
