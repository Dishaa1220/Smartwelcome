"""MongoDB connection setup."""

import os

from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "").strip()
DB_NAME = os.getenv("DB_NAME", "SmartWelcomeDB").strip()

if not MONGO_URI:
    raise RuntimeError("MONGO_URI is missing. Copy .env.example to .env and configure it.")
if not DB_NAME:
    raise RuntimeError("DB_NAME is missing in .env.")

client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
db = client[DB_NAME]


def test_connection():
    client.admin.command("ping")
    print("MongoDB Connected Successfully!")
    print("Database Name:", DB_NAME)
