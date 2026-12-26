from db import connect

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
ALLERGENS = ["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]
STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
TEXT = dict(bsonType="string", minLength=1, pattern=r"\S")
DATE = dict(bsonType="date")
BOOL = dict(bsonType="bool")
OID = dict(bsonType="objectId")
RID = dict(bsonType="string", pattern="^R[0-9]{3}$")
DID = dict(bsonType="string", pattern="^D[0-9]{4}$")
LAT = dict(bsonType="number", minimum=-90, maximum=90)
LNG = dict(bsonType="number", minimum=-180, maximum=180)
RATING = dict(bsonType="number", minimum=0, maximum=5)
STAMP = dict(created_at=DATE, updated_at=DATE)
OWNED = dict(user_id=OID, **STAMP)


def integer(low=0, high=9007199254740991):
    return dict(bsonType=["int", "long"], minimum=low, maximum=high)


def array(item, minimum=0):
    return dict(bsonType="array", items=item, minItems=minimum, uniqueItems=True)


def obj(**fields):
    return dict(bsonType="object", required=list(fields), properties=fields,
                additionalProperties=False)


def document(optional=None, **fields):
    schema = obj(_id=OID, **fields)
    schema["properties"].update(optional or {})
    return schema


LINE = obj(dish_id=DID, quantity=integer(1,99), unit_price_paise=integer(1))
MONEY = dict(total_paise=integer(), delivery_paise=integer(), fees_paise=integer())
CHECKOUT = dict(**OWNED, **MONEY, delivery_address=TEXT, cart_version=integer())
SCHEMAS = {
    "users": document(full_name=TEXT, email=dict(bsonType="string",
        pattern=r"^[^A-Z\s@]+@[^A-Z\s@]+\.[^A-Z\s@]+$"),
        password_hash=dict(bsonType="string", pattern=r"^\$argon2id\$", minLength=80), **STAMP),
    "profiles": document({"coordinates": obj(lat=LAT, lng=LNG)}, **OWNED,
                         city=dict(enum=CITIES), delivery_address=TEXT),
    "user_preferences": document(**OWNED, diet=dict(enum=["veg","nonveg","jain","eggetarian"]),
        allergens=array(TEXT), default_budget_paise=integer(1), preferred_cuisines=array(TEXT),
        spice_preference=integer(0,5), language=TEXT, notifications=BOOL),
    "restaurants": document(id=RID, name=TEXT, city=dict(enum=CITIES), cuisine=TEXT,
        description=TEXT, lat=LAT, lng=LNG, rating=RATING,
        open_hours=dict(bsonType="string", pattern=r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$"),
        is_open=BOOL, price_band=integer(1,4)),
    "dishes": document(id=DID, restaurant_id=RID, name=TEXT,
        veg_type=dict(enum=["veg","egg","nonveg"]), jain_friendly=BOOL,
        spice_level=integer(0,5), allergens=array(dict(enum=ALLERGENS)), price=integer(1),
        price_paise=integer(1), prep_minutes=integer(1), rating=RATING),
    "carts": document(**CHECKOUT, items=array(LINE)),
    "orders": document({"cancelled_at": DATE}, **CHECKOUT, items=array(LINE,1),
        restaurant_id=RID, status=dict(enum=STAGES+["CANCELLED"]), confirmation_ref=OID),
    "confirmations": document(user_id=OID, cart_version=integer(), total_paise=integer(1),
        token_hash=dict(bsonType="string", pattern="^[a-f0-9]{64}$"),
        created_at=DATE, expires_at=DATE, consumed=BOOL,
        high_value_state=dict(enum=["standard","pending","acknowledged"])),
    "conversations": document(**OWNED, title=TEXT, messages=dict(bsonType="array",
        items=obj(role=dict(enum=["user","assistant","tool"]), text=TEXT, created_at=DATE))),
    "eval_results": document(run_id=TEXT, intent_id=integer(1,40), passed=BOOL,
        expected=dict(bsonType="object"), observed=dict(bsonType="object"), created_at=DATE)
}

INDEXES = {
    "users": ["!email"], "profiles": ["!user_id","city"], "user_preferences": ["!user_id","diet"],
    "restaurants": ["!id","city is_open cuisine"], "dishes": ["!id","restaurant_id veg_type price_paise",
        "veg_type price_paise","price_paise","jain_friendly"],
    "carts": ["!user_id"], "orders": ["user_id created_at","!confirmation_ref","!user_id cart_version"],
    "confirmations": ["!token_hash","user_id cart_version"], "conversations": ["user_id updated_at"],
    "eval_results": ["!run_id intent_id"]
}


def validator(name):
    result = {"$jsonSchema": SCHEMAS[name]}
    if name in ("orders","carts"):
        costs = {"$map": {"input":"$items","as":"i","in":
                 {"$multiply":["$$i.quantity","$$i.unit_price_paise"]}}}
        result["$expr"] = {"$eq":["$total_paise", {"$add":[{"$sum":costs},
                                                "$delivery_paise","$fees_paise"]}]}
    if name == "dishes":
        result["$expr"] = {"$eq":["$price_paise",{"$multiply":["$price",100]}]}
    if name == "confirmations":
        result["$expr"] = {"$and":[{"$gt":["$expires_at","$created_at"]},
            {"$eq":[{"$gt":["$total_paise",200000]},
                    {"$ne":["$high_value_state","standard"]}]}]}
    return result


def setup(db):
    existing = db.list_collection_names()
    for name, specs in INDEXES.items():
        options = dict(validator=validator(name), validationLevel="strict", validationAction="error")
        if name in existing:
            db.command("collMod", name, **options)
        else:
            db.create_collection(name, **options)
        for spec in specs:
            keys = [(k,1) for k in spec.lstrip("!").split()]
            db[name].create_index(keys, unique=spec.startswith("!"))
    db.confirmations.create_index("expires_at", expireAfterSeconds=0)


if __name__ == "__main__":
    setup(connect())
