"""Group editing uses the organizer's normal cart and checkout, never a second order path."""

from collections import Counter
from contextlib import ExitStack, contextmanager
from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe
from fastapi import APIRouter, Depends
from pydantic import Field, BaseModel
from bson import ObjectId
from core import db, now, current, exclusive, ensure, profile
from models import Input, DishId, Version
import commerce as shop

router = APIRouter(prefix="/groups")


class Invite(Input):
    code: str = Field(pattern="^[a-zA-Z0-9_-]{43}$")


class Contribution(Input):
    version: Version
    dishId: DishId
    quantity: int = Field(strict=True, ge=0, le=99)


class Entry(BaseModel):
    label: str
    mine: bool
    dishId: str
    restaurant: str
    name: str
    quantity: int
    subtotal: float


class Group(BaseModel):
    id: str
    organizer: bool
    version: str
    entries: list[Entry]
    total: float
    invite: str | None = None


def find(gid, uid):
    ensure(ObjectId.is_valid(gid), "Group not found", 404)
    g = db.groups.find_one({"_id": ObjectId(gid), "members": uid})
    ensure(g, "Group not found", 404)
    return g


def check(g, cart):
    if not g:
        return
    counts = Counter()
    for entry in g["entries"]:
        counts[entry["dish"]] += entry["quantity"]
    ensure(
        dict(counts) == shop.quantities(cart),
        "Group cart changed. Clear it and restart.",
        409,
    )
    for member in set(i["member"] for i in g["entries"]):
        own = shop.priced(
            {i["dish"]: i["quantity"] for i in g["entries"] if i["member"] == member}
        )
        costs = shop.quote_amounts(own)
        # Participants pay only their lines. Organizer covers all fees.
        _, unsafe = shop.materialize(own, profile(member))
        ensure(
            not unsafe
            and costs["total_paise"] - costs["delivery_paise"] - costs["fees_paise"]
            <= profile(member)["budget"] * 100,
            "A group contribution needs review",
            409,
        )


@contextmanager
def checkout_lock(uid):
    with exclusive(uid), ExitStack() as locks:
        group = db.groups.find_one({"owner": uid})
        if group:
            for member in set(i["member"] for i in group["entries"]) - {uid}:
                locks.enter_context(exclusive(member))
        yield group


def view(g, uid, cart, invite=None):
    costs = {i["dish_id"]: i["unit_price_paise"] for i in cart["items"]}
    entries = []
    lines, _ = shop.materialize(cart["items"], profile(uid), history=True)
    dishes = {line["dish"]["id"]: line["dish"] for line in lines}
    for e in g["entries"]:
        ensure(e["dish"] in costs, "Group changed. Refresh.", 409)
        entries.append(
            Entry(
                label="Organizer"
                if e["member"] == g["owner"]
                else f"Guest {g['members'].index(e['member'])}",
                mine=e["member"] == uid,
                dishId=e["dish"],
                name=dishes[e["dish"]]["name"],
                restaurant=dishes[e["dish"]]["restaurant"]["name"],
                quantity=e["quantity"],
                subtotal=costs[e["dish"]] * e["quantity"] / 100,
            )
        )
    return Group(
        id=str(g["_id"]),
        organizer=g["owner"] == uid,
        entries=entries,
        version=str(cart["cart_version"]),
        total=cart["total_paise"] / 100,
        invite=invite,
    )


@router.post("")
def create(uid=Depends(current)) -> Group:
    with exclusive(uid):
        cart = shop.get_cart(uid, profile(uid))
        ensure(not cart["items"], "Start with an empty cart.", 409)
        code = token_urlsafe(32)
        group = dict(
            owner=uid,
            invite=sha256(code.encode()).hexdigest(),
            expires=now() + timedelta(hours=2),
            members=[uid],
            entries=[],
        )
        db.groups.replace_one({"owner": uid}, group, upsert=True)
        return view(db.groups.find_one({"owner": uid}), uid, cart, code)


@router.post("/join")
def join(b: Invite, uid=Depends(current)) -> Group:
    key = sha256(b.code.encode()).hexdigest()
    g = db.groups.find_one({"invite": key})
    ensure(g, "Invalid invitation", 404)
    with exclusive(g["owner"]):
        g = db.groups.find_one({"invite": key, "expires": {"$gt": now()}})
        ensure(
            g and (len(g["members"]) < 20 or uid in g["members"]),
            "Expired or full group",
            409,
        )
        db.groups.update_one({"_id": g["_id"]}, {"$addToSet": {"members": uid}})
        return show(str(g["_id"]), uid)


@router.get("/{gid}")
def show(gid: str, uid=Depends(current)) -> Group:
    g = find(gid, uid)
    return view(g, uid, db.carts.find_one({"user_id": g["owner"]}))


@router.post("/{gid}/items")
def update(gid: str, b: Contribution, uid=Depends(current)) -> Group:
    owner = find(gid, uid)["owner"]
    with exclusive(owner):
        g = find(gid, uid)
        ensure(g["expires"] > now(), "Group edits have expired", 409)
        p = profile(owner)
        cart = shop.get_cart(owner, p)
        ensure(db.groups.find_one({"_id": g["_id"]}), "Group closed", 409)
        shop.check_version(cart, b.version)
        g["entries"] = [
            i for i in g["entries"] if (i["member"], i["dish"]) != (uid, b.dishId)
        ]
        if b.quantity:
            g["entries"].append(dict(member=uid, dish=b.dishId, quantity=b.quantity))
        q = Counter()
        for i in g["entries"]:
            q[i["dish"]] += i["quantity"]
        items = shop.priced(q)
        draft = {**cart, "items": items, **shop.quote_amounts(items)}
        cap = shop.limit(cart)
        if items:
            check(g, draft)
            shop.summary(draft, p, cap, True)
        saved = shop.store(cart, p, items, cap)
        db.groups.replace_one({"_id": g["_id"]}, g)
        return view(g, uid, saved)
