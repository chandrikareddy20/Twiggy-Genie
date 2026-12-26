from contextlib import asynccontextmanager
import logging, os
from threading import Event, Thread
from secrets import token_urlsafe
from fastapi import FastAPI, APIRouter, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from pymongo.errors import PyMongoError, DuplicateKeyError
from argon2.exceptions import VerificationError
from core import (
    db,
    ensure,
    fail,
    rate,
    create,
    passwords,
    token,
    current,
    profile,
    exclusive,
    save,
)
from models import Eval, Token, Register, Login, User, Profile
import catalog, commerce


def simulator(stop):
    while not stop.wait(1):
        try:
            commerce.advance()
        except PyMongoError:
            logging.warning("Simulator database unavailable; retrying")


@asynccontextmanager
async def lifespan(app):
    db.orders.create_index([("status", 1), ("created_at", 1)])

    db.quote_details.create_index("expires_at", expireAfterSeconds=0)
    for collection, keys in [
        (db.orders, ["confirmation_ref"]),
        (db.orders, ["user_id", "cart_version"]),
        (db.confirmations, ["token_hash"]),
        (db.carts, ["user_id"]),
        (db.users, ["email"]),
    ]:
        if not any(
            index.get("unique") and [k for k, _ in index["key"]] == keys
            for index in collection.index_information().values()
        ):
            raise RuntimeError(
                "Missing unique indexes. Run database/seed.py --setup before starting."
            )
    commerce.advance()
    stop = Event()
    worker = Thread(target=simulator, args=(stop,), daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join(3)


app = FastAPI(title="Twiggy Commerce API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        s.strip()
        for s in os.getenv(
            "CORS_ORIGINS", "http://localhost:4200,http://127.0.0.1:4200"
        ).split(",")
    ],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    return JSONResponse(
        {"message": exc.detail, "status": exc.status_code},
        status_code=exc.status_code,
        headers={"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else {},
    )


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse(
        {
            "message": "Invalid request",
            "errors": [
                {"field": ".".join(map(str, e["loc"])), "code": e["type"]}
                for e in exc.errors()
            ],
        },
        422,
    )


@app.exception_handler(PyMongoError)
async def storage(request, exc):
    if isinstance(exc, DuplicateKeyError):
        return JSONResponse(
            {"message": "Conflicting update. Refresh before retrying."}, 409
        )
    return JSONResponse(
        {"message": "Storage unavailable. Check order history before retrying."}, 503
    )


api = APIRouter(prefix="/api", dependencies=[Depends(rate)])


@api.get("/health")
def health() -> dict[str, str]:
    db.command("ping")
    ensure(
        db.dishes.find_one({}) and db.restaurants.find_one({}),
        "Catalog not loaded",
        503,
    )
    return {"status": "ok"}


def defaults(name, city, diet="veg", allergens=None, budget=500):
    return Profile(
        name=name,
        city=city,
        diet=diet,
        allergies=allergens or [],
        budget=budget,
        spice="Medium",
        cuisines=[],
        address="",
    )


@api.post("/eval/token")
def evaluation(b: Eval) -> Token:
    p = defaults("Evaluation", b.city, b.diet, b.allergens, b.budget)
    return token(
        create(token_urlsafe(20).lower() + "@evaluation.invalid", token_urlsafe(48), p)
    )


@api.post("/auth/register", status_code=204)
def register(b: Register):
    create(b.email, b.password, defaults(b.name, b.city))


@api.post("/auth/login")
def login(b: Login) -> Token:
    user = db.users.find_one({"email": b.email.lower()})
    ensure(user, "Invalid email or password", 401)
    try:
        passwords.verify(user["password_hash"], b.password)
    except VerificationError:
        fail("Invalid email or password", 401)
    return token(user["_id"])


@api.get("/auth/me")
def me(uid=Depends(current)) -> User:
    return dict(
        id=str(uid),
        email=db.users.find_one({"_id": uid})["email"],
        profile=profile(uid),
    )


@api.get("/profile")
def read(uid=Depends(current)) -> Profile:
    return profile(uid)


@api.put("/profile")
def update(b: Profile, uid=Depends(current)) -> Profile:
    with exclusive(uid):
        # Invalidate prior previews before modifying separate profile documents.
        c = commerce.get_cart(uid, profile(uid))
        commerce.store(c, b.model_dump(), c["items"], commerce.limit(c))
        save(uid, b)
        return profile(uid)


api.include_router(catalog.router)
api.include_router(commerce.router)
app.include_router(api)
