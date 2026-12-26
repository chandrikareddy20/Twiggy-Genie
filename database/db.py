import os
from pathlib import Path

from dotenv import load_dotenv
from pymongo import MongoClient
from argon2 import PasswordHasher

load_dotenv(Path(__file__).with_name(".env"))
passwords = PasswordHasher()


def connect():
    name = os.getenv("MONGODB_DB", "twiggy_genie")
    if name in ("admin", "config", "local"):
        raise ValueError("Choose a dedicated application database")
    client = MongoClient(os.getenv("MONGODB_URI", "mongodb://127.0.0.1:27017"),
                         tz_aware=True, serverSelectionTimeoutMS=5000)
    client.admin.command("ping")
    return client[name]
