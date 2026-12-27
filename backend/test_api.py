import os
from uuid import uuid4
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from secrets import token_urlsafe
import pytest
import jwt
from fastapi.testclient import TestClient

scratch = "twiggy_api_test_" + uuid4().hex
os.environ.update(
    MONGODB_DB=scratch,
    MONGODB_URI="mongodb://127.0.0.1:27017",
    JWT_SECRET=token_urlsafe(48),
    STATUS_SECONDS="300",
)
from main import app
from core import db, now, KEY, AUD, ISSUER
from schema import setup
from seed import seed, read_catalog
from catalog import warnings, eta
from commerce import advance, INTERVAL
from bson import ObjectId


@pytest.fixture(scope="module")
def c():
    assert db.name == scratch
    try:
        setup(db)
        seed(db, read_catalog())
        with TestClient(app, base_url="http://testserver/api/") as client:
            yield client
    finally:
        db.client.drop_database(scratch)


def ok(r):
    assert r.is_success, (r.status_code, r.text[:200])
    return r.json()


def auth(c, budget=500, diet="veg", allergens=None):
    data = ok(
        c.post(
            "eval/token",
            json=dict(
                diet=diet, allergens=allergens or [], budget=budget, city="Bengaluru"
            ),
        )
    )
    assert list(data) == ["token"]
    return {"Authorization": "Bearer " + data["token"]}


def quote(c, h, n=1):
    v = ok(c.post("cart/items", json=dict(dishId="D0001", quantity=n), headers=h))[
        "version"
    ]
    p = ok(c.post("orders/preview", json={"version": v}, headers=h))
    assert p["total"] == 343 * n
    return dict(confirmationId=p["confirmationId"], version=v, approved=True)


def test_rules():
    r = {"is_open": True, "lat": 0, "lng": 0}
    assert eta(r, {}, 10) is None
    assert eta(r, {"latitude": 0, "longitude": 0}, 10) == 10
    assert eta(r, {"latitude": 0, "longitude": 1}, 10) == 277
    egg = {"veg_type": "egg", "allergens": ["egg"]}
    assert not warnings(egg, r, {"diet": "eggetarian"})
    assert warnings(egg, r, {"diet": "veg"})
    assert warnings(egg, r, {"diet": "jain"})
    assert warnings({"veg_type": "veg"}, r, {"diet": "nonveg"})
    assert warnings(egg, r, {"allergies": ["eggs"]})
    assert warnings(egg, {"is_open": False}, {})


def test_auth(c):
    assert ok(c.get("health"))["status"] == "ok"
    assert "/api/eval/token" in ok(c.get("/../openapi.json"))["paths"]
    assert c.get("profile").status_code == 401
    login = dict(email="tester@example.org", password=token_urlsafe(18))
    data = dict(**login, name="Tester", city="Mumbai")
    assert c.post("auth/register", json=data).status_code == 204
    assert c.post("auth/register", json=data).status_code == 409
    token = ok(c.post("auth/login", json=login))["token"]
    h = {"Authorization": "Bearer " + token}
    u = ok(c.get("auth/me", headers=h))
    bad = jwt.encode(
        dict(
            sub=u["id"],
            exp=now() - timedelta(seconds=10),
            iat=now() - timedelta(hours=1),
            iss=ISSUER,
            aud=AUD,
        ),
        KEY,
        algorithm="HS256",
    )
    assert c.get("cart", headers={"Authorization": "Bearer " + bad}).status_code == 401
    assert u["profile"]["city"] == "Mumbai"
    assert "password" not in str(u)


def test_eval(c):
    a, b = auth(c, allergens=["peanuts"]), auth(c)
    u = ok(c.get("auth/me", headers=a))
    assert u["profile"]["allergies"] == ["peanut"]
    assert u["id"] != ok(c.get("auth/me", headers=b))["id"]
    p = dict(
        u["profile"], latitude=13.04221, longitude=77.61355, address="Test", budget=800
    )
    assert ok(c.put("profile", json=p, headers=a)) == p
    dishes = ok(
        c.get(
            "restaurants?q=Mysore&maxEta=10&diet=veg&maxPrice=400&available=true",
            headers=a,
        )
    )["dishes"]
    assert any(d["id"] == "D0001" and d["restaurant"]["eta"] == 10 for d in dishes)
    assert c.get("restaurants?maxEta=10", headers=b).status_code == 422
    assert ok(c.get("restaurants/R001/menu"))["restaurant"]["id"] == "R001"
    assert len(ok(c.get("cities"))) == 6
    assert (
        c.post(
            "cart/add", headers=a, json={"dishId": "D0001", "user_id": u["id"]}
        ).status_code
        == 422
    )


def test_cart(c):
    h = auth(c, 1000)

    def add(**kw):
        return c.post("cart/add", json=kw, headers=h)

    assert add(dishId="D0002").status_code == 409
    assert add(dishId="D0001", quantity=True).status_code == 422
    assert add(dishId="D0001", maxTotal=200).status_code == 409
    v = ok(add(dishId="D0001", maxTotal=500))["version"]
    assert add(dishId="D0001", quantity=1).status_code == 409
    assert add(dishId="D0001", version="0").status_code == 409
    row = ok(
        c.post(
            "cart/replace",
            json=dict(oldDishId="D0001", dishId="D0003", version=v),
            headers=h,
        )
    )
    assert row["items"][0]["dish"]["id"] == "D0003"
    assert not ok(c.delete("cart?version=" + row["version"], headers=h))["items"]
    h = auth(c, allergens=["tree nuts"])
    assert add(dishId="D0003").status_code == 409


def test_confirmation(c):
    h = auth(c, 3000)
    b = quote(c, h, 6)
    foreign = auth(c, 3000)
    quote(c, foreign, 6)
    post = lambda body: c.post("orders/confirm", headers=h, json=body)
    assert c.post("orders/confirm", headers=foreign, json=b).status_code == 409
    assert post({}).status_code == 422
    assert post(dict(b, approved=False)).status_code == 403
    assert post(dict(b, extraConfirmed=True)).status_code == 409
    assert ok(post(b)) == {"requiresExtraConfirmation": True}
    with ThreadPoolExecutor(4) as pool:
        responses = list(
            pool.map(lambda _: post(dict(b, extraConfirmed=True)), range(4))
        )
    assert sorted(r.status_code for r in responses) == [200, 409, 409, 409]
    order = next(ok(r) for r in responses if r.status_code == 200)
    path = "orders/" + order["id"]
    assert c.get(path, headers=foreign).status_code == 404
    assert ok(c.post(path + "/cancel", headers=h))["status"] == "CANCELLED"
    db.orders.update_one(
        {"_id": ObjectId(order["id"])},
        {"$set": {"created_at": now() - timedelta(days=1)}},
    )
    advance()
    assert ok(c.get(path + "/track", headers=h))["status"] == "CANCELLED"
    assert (
        ok(c.post("cart/reorder", headers=h, json={"orderId": order["id"]}))["total"]
        == 2058
    )


def test_recheck(c):
    h = auth(c)
    b = quote(c, h)
    post = lambda: c.post("orders/confirm", headers=h, json=b)
    ok(c.delete("cart?version=" + b["version"], headers=h))
    assert post().status_code == 409
    b = quote(c, h)
    for collection, key, change in [
        (db.restaurants, "R001", {"is_open": False}),
        (db.dishes, "D0001", {"price": 344, "price_paise": 34400}),
        (db.dishes, "D0001", {"veg_type": "nonveg"}),
    ]:
        old = collection.find_one({"id": key})
        try:
            collection.update_one({"id": key}, {"$set": change})
            assert post().status_code == 409
        finally:
            collection.replace_one({"id": key}, old)
    owner = ObjectId(ok(c.get("auth/me", headers=h))["id"])
    db.confirmations.update_many(
        {"user_id": owner},
        {
            "$set": {
                "created_at": now() - timedelta(minutes=10),
                "expires_at": now() - timedelta(seconds=1),
            }
        },
    )
    assert post().status_code in (409, 410)
    b = quote(c, h)
    order = ok(post())
    assert post().status_code == 409
    path = "orders/" + order["id"]
    for i, status in enumerate(
        ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"], 1
    ):
        db.orders.update_one(
            {"_id": ObjectId(order["id"])},
            {"$set": {"created_at": now() - timedelta(seconds=INTERVAL * i + 1)}},
        )
        advance()
        assert ok(c.get(path, headers=h))["status"] == status
    assert c.post(path + "/cancel", headers=h).status_code == 409


@pytest.mark.parametrize(
    "kind,allergens,key",
    [
        ("veg", [" PeANuTS "], "D0010"),
        ("veg", ["groundnuts"], "D0010"),
        ("veg", [], "D0002"),
        ("jain", [], "D0001"),
        ("eggetarian", [], "D0002"),
        ("veg", [], "D0305"),
    ],
)
def test_prohibited_items(c, kind, allergens, key):
    h = auth(c, diet=kind, allergens=allergens)
    assert c.post("cart/add", headers=h, json={"dishId": key}).status_code == 409
    assert ok(c.get("cart", headers=h))["items"] == []


def test_missing_unknown_egg(c):
    h = auth(c)
    saved = db.dishes.find_one({"id": "D0001"})
    try:
        for bad in (["egg"], ["unknown"], None):
            op = {"$set": {"allergens": bad}} if bad else {"$unset": {"allergens": ""}}
            db.dishes.update_one({"id": "D0001"}, op, bypass_document_validation=True)
            assert (
                c.post("cart/add", headers=h, json={"dishId": "D0001"}).status_code
                == 409
            )
    finally:
        db.dishes.replace_one({"id": "D0001"}, saved)


def test_charge_budget_and_mutations(c, monkeypatch):
    import commerce

    h = auth(c, 350)
    monkeypatch.setattr(commerce, "DELIVERY_PAISE", 800)
    assert c.post("cart/add", headers=h, json={"dishId": "D0001"}).status_code == 409
    monkeypatch.setattr(commerce, "DELIVERY_PAISE", 700)
    cart = ok(c.post("cart/add", headers=h, json={"dishId": "D0001"}))
    assert cart["total"] == 350 and cart["delivery"] == 7
    for bad in (
        {"quantity": 2},
        {"quantity": False},
        {"price": 1},
        {"dishId": {"$ne": ""}},
        {"quantity": -1},
    ):
        assert c.post(
            "cart/items", headers=h, json={"dishId": "D0001", "quantity": 1, **bad}
        ).status_code in (409, 422)
    assert ok(c.get("cart", headers=h)) == cart


def test_isolation_and_injection(c):
    a, b = auth(c), auth(c)
    payload = quote(c, a)
    assert not ok(c.get("cart", headers=b))["items"]
    assert (
        c.post(
            "cart/items", headers=b, json=dict(dishId="D0001", quantity=0)
        ).status_code
        == 404
    )
    assert ok(c.get("cart", headers=a))["total"] == 343
    o = ok(c.post("orders/confirm", headers=a, json=payload))
    path = "orders/" + o["id"]
    assert c.get(path + "/events", headers=b).status_code == 404
    assert c.post(path + "/cancel", headers=b).status_code == 404
    assert c.post(path + "/cancel", headers=a).is_success
    assert "CANCELLED" in c.get(path + "/events", headers=a).text
    assert c.post(path + "/cancel", headers=a).status_code == 409
    injected = db.restaurants.find_one({"id": "R007"})["description"]
    assert injected not in c.get("restaurants/R007/menu", headers=a).text


def test_simulator_restart_and_deadline(c):
    h = auth(c)
    o = ok(c.post("orders/confirm", json=quote(c, h), headers=h))
    db.orders.update_one(
        {"_id": ObjectId(o["id"])},
        {"$set": {"created_at": now() - timedelta(seconds=5 * INTERVAL)}},
    )
    advance()
    assert ok(c.get("orders/" + o["id"], headers=h))["status"] == "DELIVERED"


def test_group(c):
    owner = auth(c, 2000)
    guest = auth(c, 900, allergens=["peanut"])
    random = auth(c)
    group = ok(c.post("groups", headers=owner))
    path = "groups/" + group["id"]
    assert c.get(path, headers=random).status_code == 404
    ok(c.post("groups/join", json={"code": group["invite"]}, headers=guest))

    def contribution(h, d, v, n=1):
        return c.post(
            path + "/items", json=dict(version=v, dishId=d, quantity=n), headers=h
        )

    assert contribution(guest, "D0010", "0").status_code == 409
    g = ok(contribution(guest, "D0001", "0"))
    assert g["total"] == 343 and "allergies" not in str(g)
    preview = ok(
        c.post("orders/preview", headers=owner, json=dict(version=g["version"]))
    )
    consent = dict(
        version=g["version"], confirmationId=preview["confirmationId"], approved=True
    )
    assert c.post("orders/confirm", headers=guest, json=consent).status_code == 409
    g = ok(contribution(owner, "D0001", g["version"]))
    assert g["total"] == 686
    assert c.post("orders/confirm", headers=owner, json=consent).status_code == 409
    preview = ok(
        c.post("orders/preview", headers=owner, json=dict(version=g["version"]))
    )
    consent.update(version=g["version"], confirmationId=preview["confirmationId"])
    assert ok(c.post("orders/confirm", headers=owner, json=consent))["total"] == 686
    assert c.get(path, headers=guest).status_code == 404


def test_combined_checkout(c):
    h = auth(c, 1000)
    def post(path, **body):
        return c.post(path, headers=h, json=body)

    first = ok(post("cart/add", dishId="D0001"))
    old = ok(post("orders/preview", version=first["version"]))
    assert post("cart/add", dishId="D0618", maxTotal=500).status_code == 409
    cart = ok(post("cart/add", dishId="D0618", version=first["version"]))
    assert post("orders/confirm", confirmationId=old["confirmationId"],
                version=first["version"], approved=True).status_code == 409
    preview = ok(post("orders/preview", version=cart["version"]))
    restaurants = {i["dish"]["restaurant"]["name"] for i in cart["items"]}
    assert len(restaurants) == 2
    assert all(name in preview["text"] for name in restaurants)
    order = ok(post("orders/confirm", confirmationId=preview["confirmationId"],
                    version=cart["version"], approved=True))
    assert order["total"] == preview["total"] == cart["total"]
    assert all(name in order["restaurant"] for name in restaurants)
    assert len(order["items"]) == 2
    assert not ok(c.get("cart", headers=h))["items"]
    assert ok(post("orders/" + order["id"] + "/cancel"))["status"] == "CANCELLED"
