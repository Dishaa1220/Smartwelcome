"""Create the first SmartWelcome administrator securely from the terminal."""

from getpass import getpass
from datetime import datetime

from dotenv import load_dotenv
from pymongo.errors import DuplicateKeyError
from werkzeug.security import generate_password_hash

load_dotenv()
from database.db import db, client  # noqa: E402


def main():
    client.admin.command("ping")
    db.admins.create_index("username", unique=True)
    print("Create a SmartWelcome admin account. Passwords are never stored as plain text.")
    username = input("Admin username: ").strip().lower()
    if not username or len(username) > 80 or any(ch.isspace() for ch in username):
        raise SystemExit("Use a username of 1-80 characters with no spaces.")
    if db.admins.find_one({"username": username}):
        raise SystemExit("That username already exists.")
    password = getpass("Password (minimum 12 characters): ")
    confirm = getpass("Confirm password: ")
    if len(password) < 12:
        raise SystemExit("Password must contain at least 12 characters.")
    if password != confirm:
        raise SystemExit("Passwords do not match.")
    try:
        db.admins.insert_one({
            "username": username,
            "password_hash": generate_password_hash(password),
            "role": "admin",
            "is_active": True,
            "created_at": datetime.utcnow(),
        })
    except DuplicateKeyError:
        raise SystemExit("That username already exists.")
    print("Admin account created. Start the server and sign in at /admin/login.")


if __name__ == "__main__":
    main()
