"""Trusted backend primitives. Never accept a client-supplied owner or price."""
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from secrets import token_urlsafe

from bson import ObjectId
from pymongo import ReturnDocument


def owned(owner):
    if not isinstance(owner, ObjectId):
        raise ValueError("Authenticated user ObjectId required")
    return {"user_id": owner}


def digest(token):
    if type(token) is not str or len(token) != 43:
        raise ValueError("Invalid confirmation")
    return sha256(token.encode()).hexdigest()


def issue(db, owner, validated_cart, *, session=None):
    """Call after availability, diet, allergen, budget and price checks."""
    identity = owned(owner)
    if validated_cart["user_id"] != owner or not validated_cart["items"]:
        raise ValueError("Invalid cart")
    total = validated_cart["total_paise"]
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=5)
    token = token_urlsafe(32)
    db.confirmations.insert_one(dict(**identity, token_hash=digest(token),
        cart_version=validated_cart["cart_version"], total_paise=total,
        created_at=now, expires_at=expires, consumed=False,
        high_value_state="pending" if total > 200000 else "standard"), session=session)
    return token, expires


def confirm(db, owner, token, *, second_step=False, session=None):
    """One explicit user action per call. None means a second action is required."""
    identity = owned(owner)
    cart = db.carts.find_one(identity, session=session)
    if not cart or not cart["items"]:
        raise ValueError("No active cart")
    high = cart["total_paise"] > 200000
    if second_step and not high:
        raise ValueError("Unexpected confirmation step")
    state = ("acknowledged" if second_step else "pending") if high else "standard"
    match = dict(**identity, token_hash=digest(token), consumed=False,
                 cart_version=cart["cart_version"], total_paise=cart["total_paise"],
                 high_value_state=state, expires_at={"$gt": datetime.now(timezone.utc)})
    match["$expr"] = {"$gt":["$expires_at","$$NOW"]}
    final = not high or second_step
    change = {"consumed":True} if final else {"high_value_state":"acknowledged"}
    result = db.confirmations.find_one_and_update(match, {"$set":change},
        return_document=ReturnDocument.AFTER, session=session)
    if not result:
        raise ValueError("Invalid, stale, expired or consumed confirmation")
    return result if final else None
