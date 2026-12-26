"""Integration tests using an isolated, randomly named database."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from uuid import uuid4

from bson import ObjectId
from pymongo.errors import WriteError, DuplicateKeyError

from checkout import issue, confirm
from db import connect, passwords
from schema import setup, SCHEMAS
from seed import seed, read_catalog


def rejected(fn, error=ValueError):
    try:
        fn()
    except error:
        return
    raise AssertionError("Unexpected success")


def test(db):
    setup(db)
    assert set(db.list_collection_names()) == set(SCHEMAS)
    assert db.confirmations.index_information()["expires_at_1"]["expireAfterSeconds"] == 0
    data = read_catalog()
    seed(db,data)
    now = datetime.now(timezone.utc)
    stamp = dict(created_at=now, updated_at=now)
    user = dict(full_name="Test", email="test@example.invalid",
                password_hash=passwords.hash(uuid4().hex), **stamp)
    owner = db.users.insert_one(user).inserted_id
    user.pop("_id")
    rejected(lambda: db.users.insert_one(user), DuplicateKeyError)
    rejected(lambda: db.dishes.insert_one(data["dishes"]["D0001"].copy()), DuplicateKeyError)
    price = data["dishes"]["D0001"]["price_paise"]
    cart = dict(user_id=owner, delivery_address="Test", cart_version=1,
                delivery_paise=0, fees_paise=0, total_paise=price*6,
                items=[dict(dish_id="D0001", quantity=6, unit_price_paise=price)], **stamp)
    rejected(lambda: db.carts.insert_one(dict(cart,total_paise=1)), WriteError)
    db.carts.insert_one(cart.copy())
    token, _ = issue(db,owner,cart)
    rejected(lambda: confirm(db,ObjectId(),token))
    rejected(lambda: confirm(db,owner,token,second_step=True))
    assert confirm(db,owner,token) is None

    def consume(_):
        try:
            return confirm(db,owner,token,second_step=True)
        except ValueError:
            return None

    with ThreadPoolExecutor(4) as pool:
        winners = list(filter(None,pool.map(consume,range(4))))
    assert len(winners) == 1
    rejected(lambda: confirm(db,owner,token,second_step=True))
    order = dict(cart,restaurant_id="R001",status="PLACED",confirmation_ref=winners[0]["_id"])
    db.orders.insert_one(order)
    before = db.orders.find_one()
    seed(db,data)
    assert db.orders.find_one() == before
    stale, _ = issue(db,owner,cart)
    cart.update(cart_version=2,total_paise=price)
    cart["items"][0]["quantity"] = 1
    db.carts.replace_one({"user_id":owner},cart.copy())
    rejected(lambda: confirm(db,owner,stale))
    expired, _ = issue(db,owner,cart)
    db.confirmations.update_one({"cart_version":2},{"$set":{
        "created_at":now-timedelta(minutes=10),"expires_at":now-timedelta(minutes=1)}})
    rejected(lambda: confirm(db,owner,expired))
    valid, _ = issue(db,owner,cart)
    assert confirm(db,owner,valid)["consumed"]
    print("PASS: validation, uniqueness, order preservation, TTL configuration, stale, expired, high-value and concurrent confirmations")


if __name__ == "__main__":
    client = connect().client
    scratch = "twiggy_test_" + uuid4().hex
    try:
        test(client[scratch])
    finally:
        client.drop_database(scratch)
