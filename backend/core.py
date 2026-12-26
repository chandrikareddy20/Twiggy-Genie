import os, sys, re, unicodedata
from pathlib import Path
from datetime import datetime, timezone, timedelta
from contextlib import contextmanager
from secrets import token_urlsafe
from threading import Lock
from collections import defaultdict, deque
from time import monotonic
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
sys.path.insert(0, str(ROOT.parent / "database"))
from db import connect, passwords
from schema import STAGES as STAGES, ALLERGENS as ALLERGENS
import checkout as checkout

KEY = os.getenv("JWT_SECRET")
if not KEY or len(KEY) < 32:
    raise RuntimeError("Set JWT_SECRET to at least 32 random bytes")
ISSUER = "twiggy-commerce"
AUD = "twiggy-commerce-api"
db = connect()
bearer = HTTPBearer(auto_error=False)


def now():
    return datetime.now(timezone.utc)


def fail(message, status=422):
    raise HTTPException(status, message)


def ensure(ok, message, status=422):
    if not ok:
        fail(message, status)


def token(uid):
    start = now()
    return {
        "token": jwt.encode(
            dict(
                sub=str(uid),
                iat=start,
                exp=start + timedelta(minutes=int(os.getenv("TOKEN_MINUTES", "60"))),
                iss=ISSUER,
                aud=AUD,
                jti=token_urlsafe(16),
            ),
            KEY,
            algorithm="HS256",
        )
    }


def optional(auth: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if auth is None:
        return None
    try:
        body = jwt.decode(
            auth.credentials,
            KEY,
            algorithms=["HS256"],
            audience=AUD,
            issuer=ISSUER,
            options={"require": ["exp", "sub", "iat"]},
        )
        if not ObjectId.is_valid(body["sub"]):
            fail("Invalid session", 401)
        uid = ObjectId(body["sub"])
    except jwt.InvalidTokenError:
        fail("Invalid or expired session", 401)
    ensure(db.users.find_one({"_id": uid}, {"_id": 1}), "Invalid session", 401)
    return uid


def current(uid=Depends(optional)):
    ensure(uid, "Authentication required", 401)
    return uid


hits = defaultdict(deque)
mutex = Lock()


def rate(request: Request):
    path = request.url.path
    bucket, cap = {
        "/api/auth/login": ("login", 20),
        "/api/auth/register": ("register", 12),
        "/api/eval/token": ("eval", int(os.getenv("EVAL_PER_MINUTE", "120"))),
    }.get(path, ("api", int(os.getenv("API_PER_MINUTE", "600"))))
    key = (request.client.host if request.client else "local", bucket)
    with mutex:
        t = monotonic()
        if len(hits) > 5000:
            for k in list(hits):
                if not hits[k] or hits[k][-1] <= t - 60:
                    del hits[k]
        h = hits[key]
        while h and h[0] <= t - 60:
            h.popleft()
        ensure(len(h) < cap, "Too many requests. Retry in one minute.", 429)
        h.append(t)


@contextmanager
def exclusive(uid):
    # Cross-worker, fail-closed mutex. No lease can expire during checkout.
    key = {"_id": uid, "nonce": token_urlsafe(16)}
    try:
        db.commerce_locks.insert_one({**key, "created_at": now()})
    except DuplicateKeyError:
        fail("Account update in progress. Retry.", 409)
    try:
        yield
    finally:
        db.commerce_locks.delete_one(key)


DIETS = {
    "veg": "Vegetarian",
    "nonveg": "Non-vegetarian",
    "jain": "Jain",
    "eggetarian": "Eggetarian",
}


def diet(value):
    for code, label in DIETS.items():
        if value.lower() in (code, label.lower()):
            return code
    fail("Unknown diet")


def normalize(values):
    aliases = {
        "peanuts": "peanut",
        "groundnut": "peanut",
        "groundnuts": "peanut",
        "treenut": "tree_nut",
        "treenuts": "tree_nut",
        "milk_products": "dairy",
        "soybean": "soy",
        "soybeans": "soy",
        "tree_nuts": "tree_nut",
        "eggs": "egg",
        "milk": "dairy",
        "soya": "soy",
        "shell_fish": "shellfish",
    }
    labels = [
        re.sub(r"[\s_-]+", "_", unicodedata.normalize("NFKC", s).strip().casefold())
        for s in values
    ]
    return sorted({aliases.get(s, s) for s in labels})


def profile(uid):
    user = db.users.find_one({"_id": uid}, {"full_name": 1})
    address = db.profiles.find_one({"user_id": uid})
    pref = db.user_preferences.find_one({"user_id": uid})
    ensure(user and address and pref, "Incomplete account", 409)
    loc = address.get("coordinates", {})
    return dict(
        name=user["full_name"],
        address=""
        if address["delivery_address"] == "[unset]"
        else address["delivery_address"],
        city=address["city"],
        latitude=loc.get("lat"),
        longitude=loc.get("lng"),
        diet=DIETS[pref["diet"]],
        allergies=pref["allergens"],
        budget=pref["default_budget_paise"] // 100,
        spice=spice(pref["spice_preference"]),
        cuisines=pref["preferred_cuisines"],
        language=pref["language"],
        notifications=pref["notifications"],
    )


def spice(n):
    return "Mild" if n <= 1 else "Medium" if n <= 3 else "Hot"


def save(uid, p):
    t = now()
    addr = dict(city=p.city, delivery_address=p.address.strip() or "[unset]")
    if p.latitude is not None:
        addr["coordinates"] = dict(lat=p.latitude, lng=p.longitude)
    pref = dict(
        diet=diet(p.diet),
        allergens=normalize(p.allergies),
        default_budget_paise=p.budget * 100,
        preferred_cuisines=list(dict.fromkeys(p.cuisines)),
        spice_preference={"Mild": 1, "Medium": 3, "Hot": 5}[p.spice],
        language=p.language,
        notifications=p.notifications,
    )
    db.users.update_one({"_id": uid}, {"$set": dict(full_name=p.name, updated_at=t)})
    for table, data in [(db.profiles, addr), (db.user_preferences, pref)]:
        changes = {
            "$set": dict(**data, updated_at=t),
            "$setOnInsert": dict(created_at=t),
        }
        if table.name == "profiles" and "coordinates" not in data:
            changes["$unset"] = {"coordinates": ""}
        table.update_one({"user_id": uid}, changes, upsert=True)


def create(email, password, p):
    t = now()
    try:
        uid = db.users.insert_one(
            dict(
                email=email.lower(),
                password_hash=passwords.hash(password),
                full_name=p.name,
                created_at=t,
                updated_at=t,
            )
        ).inserted_id
    except DuplicateKeyError:
        fail("Email already registered", 409)
    save(uid, p)
    return uid
