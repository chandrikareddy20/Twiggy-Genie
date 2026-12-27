from datetime import timedelta
import os
from bson import ObjectId
from fastapi import APIRouter, Depends
from pymongo import ReturnDocument
from core import db, now, ensure, fail, checkout, current, exclusive, profile, STAGES
from catalog import dish, cards
from models import (
    Cart,
    Item,
    Add,
    Edit,
    Replace,
    Reorder,
    Review,
    Preview,
    Consent,
    Challenge,
    Order,
    History,
    Favourite,
    Dish,
    DishId,
    Version,
)

router = APIRouter()
INTERVAL = max(1, int(os.getenv("STATUS_SECONDS", "60")))
CANCEL = STAGES[:2]


def advance():
    # Each conditional transition has a persisted deadline relative to placement.
    t = now()
    for i, state in enumerate(STAGES[:-1]):
        db.orders.update_many(
            {
                "status": state,
                "created_at": {"$lte": t - timedelta(seconds=(i + 1) * INTERVAL)},
            },
            {"$set": {"status": STAGES[i + 1], "updated_at": t}},
        )


def lookup(uid, oid):
    ensure(ObjectId.is_valid(oid), "Order not found", 404)
    result = db.orders.find_one({"_id": ObjectId(oid), "user_id": uid})
    ensure(result, "Order not found", 404)
    return result


def get_cart(uid, p):
    c = db.carts.find_one({"user_id": uid})
    if not c:
        t = now()
        c = dict(
            user_id=uid,
            items=[],
            cart_version=0,
            total_paise=0,
            delivery_paise=0,
            fees_paise=0,
            delivery_address=p["address"] or p["city"],
            created_at=t,
            updated_at=t,
        )
        db.carts.insert_one(c)
    # Recover if a worker exited after durable order insertion but before cart reset.
    if c["items"] and db.orders.find_one(
        {"user_id": uid, "cart_version": c["cart_version"]}
    ):
        db.groups.delete_one({"owner": uid})
        return store(c, p, [], None)
    return c


def limit(c):
    row = db.cart_limits.find_one(
        {"_id": str(c["user_id"]) + ":" + str(c["cart_version"])}
    )
    return row["amount"] if row else None


def tighter(old, new):
    return min(old, new) if old and new else old or new


DELIVERY_PAISE = int(os.getenv("DELIVERY_PAISE", "0"))
FEES_PAISE = int(os.getenv("FEES_PAISE", "0"))
if min(DELIVERY_PAISE, FEES_PAISE) < 0:
    raise ValueError("Charges cannot be negative")


def quote_amounts(items):
    subtotal = sum(i["unit_price_paise"] * i["quantity"] for i in items)
    delivery = DELIVERY_PAISE if items else 0
    fees = FEES_PAISE if items else 0
    return dict(
        total_paise=subtotal + delivery + fees, delivery_paise=delivery, fees_paise=fees
    )


def store(c, p, items, cap):
    uid = c["user_id"]
    version = c["cart_version"] + 1
    key = str(uid) + ":" + str(version)
    db.cart_limits.update_one(
        {"_id": key},
        {"$set": dict(user_id=uid, version=version, amount=cap)},
        upsert=True,
    )
    replacement = dict(
        user_id=uid,
        items=items,
        **quote_amounts(items),
        delivery_address=p["address"] or p["city"],
        cart_version=version,
        created_at=c["created_at"],
        updated_at=now(),
    )
    res = db.carts.replace_one(
        {"_id": c["_id"], "cart_version": c["cart_version"]}, replacement
    )
    ensure(res.matched_count, "Cart changed", 409)
    db.cart_limits.delete_many({"user_id": uid, "version": {"$lt": version}})
    replacement["_id"] = c["_id"]
    return replacement


def check_version(c, v):
    ensure(
        v is None or str(c["cart_version"]) == v,
        "Cart changed. Refresh and review.",
        409,
    )


def materialize(items, p, history=False):
    lines = []
    issues = []
    for item in items:
        d = db.dishes.find_one({"id": item["dish_id"]})
        ensure(d, "Dish no longer available", 409)
        r = db.restaurants.find_one({"id": d["restaurant_id"]})
        ensure(r, "Restaurant unavailable", 409)
        view = dish(d, r, p)
        if not history:
            issues.extend(view["warnings"])
            if item["unit_price_paise"] != d["price_paise"]:
                issues.append("Price changed. Refresh the cart items.")
            if not 1 <= item["quantity"] <= 99:
                issues.append("Invalid quantity")
        view["price"] = item["unit_price_paise"] / 100
        lines.append(dict(dish=view, quantity=item["quantity"]))
    return lines, issues


def summary(c, p, cap, strict=False):
    lines, issues = materialize(c["items"], p)
    budget = tighter(p["budget"], cap)
    subtotal = sum(i["quantity"] * i["unit_price_paise"] for i in c["items"])
    amounts = quote_amounts(c["items"])
    if any(c[k] != v for k, v in amounts.items()):
        issues.append("Quote changed")
    if amounts["total_paise"] > budget * 100:
        issues.append(f"Exceeds spending limit of ₹{budget}")
    if c["delivery_address"] != (p["address"] or p["city"]):
        issues.append("Address changed")
    if strict:
        ensure(lines, "Cart is empty", 409)
        ensure(not issues, "; ".join(dict.fromkeys(issues)), 409)
    return dict(
        items=lines,
        total=c["total_paise"] / 100,
        subtotal=subtotal / 100,
        fees=c["fees_paise"] / 100,
        delivery=c["delivery_paise"] / 100,
        budget=budget,
        errors=list(dict.fromkeys(issues)),
        version=str(c["cart_version"]),
        dietStatus="Conflict" if "Diet conflict" in issues else "Checked",
        allergenStatus="Review required"
        if any("allergen" in s.lower() for s in issues)
        else "No declared conflict",
    )


def quantities(row):
    return {i["dish_id"]: i["quantity"] for i in row["items"]}


def priced(q):
    result = []
    for key, n in q.items():
        ensure(1 <= n <= 99, "Quantity must be between 1 and 99")
        d = db.dishes.find_one({"id": key})
        ensure(d, "Dish not found", 404)
        result.append(dict(dish_id=key, quantity=n, unit_price_paise=d["price_paise"]))
    return result


def edit(uid, b, action):
    with exclusive(uid):
        p = profile(uid)
        c = get_cart(uid, p)
        check_version(c, b.version)
        cap = tighter(limit(c), b.maxTotal)
        q = quantities(c)
        if db.groups.find_one({"owner": uid}):
            ensure(
                action == "clear",
                "Edit contributions on the group page or clear the cart to exit.",
                409,
            )
            db.groups.delete_one({"owner": uid})
        removing = False
        if action == "clear":
            q = {}
        elif action == "reorder":
            ensure(not q, "Clear the existing cart before reordering.", 409)
            q = quantities(lookup(uid, b.orderId))
        elif action == "replace":
            ensure(b.oldDishId in q, "Item not found", 404)
            del q[b.oldDishId]
            q[b.dishId] = q.get(b.dishId, 0) + b.quantity
        elif b.quantity == 0:
            ensure(b.dishId in q, "Item not found", 404)
            del q[b.dishId]
            removing = True
        else:
            q[b.dishId] = b.quantity + (q.get(b.dishId, 0) if action == "add" else 0)
        items = priced(q)
        draft = {
            **c,
            "items": items,
            **quote_amounts(items),
        }
        summary(draft, p, cap, bool(items) and not removing)
        return summary(
            store(c, p, items, cap if items else None), p, cap if items else None
        )


@router.get("/cart")
def cart(uid=Depends(current)) -> Cart:
    with exclusive(uid):
        p = profile(uid)
        c = get_cart(uid, p)
        return summary(c, p, limit(c))


@router.post("/cart/items")
def set_quantity(b: Item, uid=Depends(current)) -> Cart:
    return edit(uid, b, "set")


@router.post("/cart/add")
def add(b: Add, uid=Depends(current)) -> Cart:
    return edit(uid, b, "add")


@router.post("/cart/replace")
def replace(b: Replace, uid=Depends(current)) -> Cart:
    return edit(uid, b, "replace")


@router.delete("/cart/items/{dish_id}")
def remove(dish_id: DishId, version: Version, uid=Depends(current)) -> Cart:
    return edit(uid, Item(dishId=dish_id, quantity=0, version=version), "set")


@router.delete("/cart")
def clear(version: Version, uid=Depends(current)) -> Cart:
    return edit(uid, Edit(version=version), "clear")


@router.post("/cart/reorder")
def reorder(b: Reorder, uid=Depends(current)) -> Cart:
    return edit(uid, b, "reorder")


def vendors(lines):
    return {line["dish"]["restaurant"]["id"]: line["dish"]["restaurant"]["name"] for line in lines}


def arrival(lines):
    values = [l["dish"]["restaurant"]["eta"] for l in lines]
    return max(values) if values and None not in values else None


@router.post("/orders/preview")
def preview(b: Review, uid=Depends(current)) -> Preview:
    with exclusive(uid):
        p = profile(uid)
        c = get_cart(uid, p)
        check_version(c, b.version)
        cap = tighter(limit(c), b.maxTotal)
        import groups

        groups.check(db.groups.find_one({"owner": uid}), c)
        data = summary(c, p, cap, True)
        if b.maxTotal:
            db.cart_limits.update_one(
                {"_id": str(uid) + ":" + b.version},
                {"$set": dict(user_id=uid, version=c["cart_version"], amount=cap)},
                upsert=True,
            )
        lines = data["items"]
        name = " + ".join(vendors(lines).values())
        minutes = arrival(lines)
        desc = [name, c["delivery_address"]] + [
            f"{i['quantity']} × {i['dish']['name']} ({i['dish']['restaurant']['name']}) @ ₹{i['dish']['price']:.2f}"
            for i in lines
        ]
        desc.extend(
            [
                f"Delivery ₹{data['delivery']:.2f} · Fees ₹{data['fees']:.2f}",
                f"Total ₹{data['total']:.2f}",
                f"ETA {minutes} min"
                if minutes is not None
                else "ETA unavailable without coordinates",
            ]
        )
        key, expires = checkout.issue(db, uid, c)
        db.quote_details.insert_one(
            {
                "_id": checkout.digest(key),
                "expires_at": expires,
                "lines": lines,
                "address": c["delivery_address"],
            }
        )
        return dict(
            version=b.version,
            confirmationId=key,
            expiresAt=expires,
            total=data["total"],
            eta=minutes,
            address=c["delivery_address"],
            restaurant=name,
            items=lines,
            text="\n".join(desc),
        )


def order_view(o, p):
    lines, _ = materialize(o["items"], p, True)
    status = o["status"]
    estimate = db.order_estimates.find_one({"_id": o["confirmation_ref"]})
    remaining = None
    if estimate and estimate["minutes"] is not None:
        remaining = max(
            0, estimate["minutes"] - int((now() - o["created_at"]).total_seconds() / 60)
        )
    return dict(
        id=str(o["_id"]),
        status=status,
        cancellable=status in CANCEL,
        createdAt=o["created_at"],
        restaurant=" + ".join(vendors(lines).values()),
        items=lines,
        total=o["total_paise"] / 100,
        address=o["delivery_address"],
        eta=remaining if status not in ("DELIVERED", "CANCELLED") else None,
    )


@router.post("/orders/confirm", operation_id="place_order")
def place_order(b: Consent, uid=Depends(current)) -> Order | Challenge:
    ensure(b.approved, "Explicit approval required", 403)
    import groups

    with groups.checkout_lock(uid) as group:
        p = profile(uid)
        c = get_cart(uid, p)
        check_version(c, b.version)
        groups.check(group, c)
        data = summary(c, p, limit(c), True)
        record = db.confirmations.find_one(
            {"token_hash": checkout.digest(b.confirmationId), "user_id": uid}
        )
        ensure(record and not record["consumed"], "Invalid confirmation", 409)
        ensure(record["expires_at"] > now(), "Confirmation expired", 410)
        ensure(record["cart_version"] == c["cart_version"], "Cart changed", 409)
        snapshot = db.quote_details.find_one({"_id": record["token_hash"]})
        ensure(
            snapshot
            and snapshot["lines"] == data["items"]
            and snapshot["address"] == c["delivery_address"],
            "Quote changed. Request a new preview.",
            409,
        )
        try:
            consumed = checkout.confirm(
                db, uid, b.confirmationId, second_step=b.extraConfirmed
            )
        except ValueError:
            fail("Invalid, stale or consumed confirmation", 409)
        if not consumed:
            return Challenge()
        t = now()
        doc = {k: v for k, v in c.items() if k != "_id"}
        doc.update(
            # Legacy orders require a primary restaurant. Store the full list with the estimate.
            restaurant_id=next(iter(vendors(data["items"]))),
            status="PLACED",
            confirmation_ref=consumed["_id"],
            created_at=t,
            updated_at=t,
        )
        db.order_estimates.insert_one(
            {
                "_id": consumed["_id"],
                "minutes": arrival(data["items"]),
                "restaurant_ids": list(vendors(data["items"])),
            }
        )
        db.orders.insert_one(doc)
        db.groups.delete_one({"owner": uid})
        store(c, p, [], None)
        return order_view(doc, p)


@router.get("/orders")
def history(uid=Depends(current)) -> History:
    p = profile(uid)
    fav = db.favourites.find_one({"_id": uid}) or {}
    return dict(
        orders=[
            order_view(o, p)
            for o in db.orders.find({"user_id": uid}).sort("created_at", -1)
        ],
        favourites=cards(fav.get("ids", []), p),
    )


@router.post("/favourites/toggle")
def toggle(b: Favourite, uid=Depends(current)) -> list[Dish]:
    with exclusive(uid):
        ensure(db.dishes.find_one({"id": b.dishId}), "Unknown dish", 404)
        f = db.favourites.find_one({"_id": uid}) or {}
        op = "$pull" if b.dishId in f.get("ids", []) else "$addToSet"
        result = db.favourites.find_one_and_update(
            {"_id": uid},
            {op: {"ids": b.dishId}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return cards(result["ids"], profile(uid))


@router.get("/orders/{oid}")
@router.get("/orders/{oid}/track")
def details(oid: str, uid=Depends(current)) -> Order:
    return order_view(lookup(uid, oid), profile(uid))


@router.post("/orders/{oid}/cancel")
def cancel(oid: str, uid=Depends(current)) -> Order:
    o = lookup(uid, oid)
    t = now()
    saved = db.orders.find_one_and_update(
        {"_id": o["_id"], "user_id": uid, "status": {"$in": CANCEL}},
        {"$set": dict(status="CANCELLED", updated_at=t, cancelled_at=t)},
        return_document=ReturnDocument.AFTER,
    )
    ensure(saved, "Cancellation no longer available", 409)
    return order_view(saved, profile(uid))


from fastapi.responses import StreamingResponse
from core import bearer, optional
import json
import time


@router.get("/orders/{oid}/events")
def events(oid: str, uid=Depends(current), auth=Depends(bearer)):
    lookup(uid, oid)

    def generate():
        last = None
        for tick in range(900):
            try:
                if optional(auth) != uid:
                    return
            except Exception:
                yield "event: expired\ndata: {}\n\n"
                return
            row = lookup(uid, oid)
            if row["status"] != last:
                last = row["status"]
                yield "data: " + json.dumps({"orderId": oid, "status": last}) + "\n\n"
            elif tick % 5 == 0:
                yield ": keepalive\n\n"
            if last in ("CANCELLED", "DELIVERED"):
                return
            time.sleep(2)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
