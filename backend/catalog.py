from math import asin, sqrt, sin, cos, radians, ceil
from fastapi import APIRouter, Depends, Query
from typing import Annotated
from core import db, optional, profile, spice, diet, ensure, normalize, ALLERGENS
from models import Catalog, Menu, Search

router = APIRouter()


def distance(r, p):
    if (
        not p
        or p.get("latitude") is None
        or p.get("longitude") is None
        or r.get("lat") is None
        or r.get("lng") is None
    ):
        return None
    a, b, c, d = map(radians, [r["lat"], r["lng"], p["latitude"], p["longitude"]])
    h = sin((a - c) / 2) ** 2 + cos(a) * cos(c) * sin((b - d) / 2) ** 2
    return 12742 * asin(sqrt(min(1, h)))


def eta(r, p, minutes):
    km = distance(r, p)
    return None if km is None else minutes + ceil(km * 60 / 25)


def warnings(d, r, p):
    issues = []
    if r.get("is_open") is not True:
        issues.append("Restaurant closed")
    if p and p.get("city") and p["city"] != r["city"]:
        issues.append("Outside delivery city")
    if p and p.get("diet"):
        kind = diet(p["diet"])
        if d.get("veg_type") not in {
            "veg": ["veg"],
            "jain": ["veg"],
            "eggetarian": ["veg", "egg"],
            "nonveg": ["veg", "egg", "nonveg"],
        }[kind] or (kind == "jain" and d.get("jain_friendly") is not True):
            issues.append("Diet conflict")
    allergens = d.get("allergens")
    if isinstance(allergens, list) and all(isinstance(x, str) for x in allergens):
        allergens = normalize(allergens)
        if d.get("veg_type") == "egg" and "egg" not in allergens:
            allergens.append("egg")
        if (
            p
            and p.get("diet")
            and kind in ("veg", "jain")
            and "egg" in allergens
            and "Diet conflict" not in issues
        ):
            issues.append("Diet conflict")
        if (
            p
            and p.get("diet")
            and kind in ("veg", "jain", "eggetarian")
            and "shellfish" in allergens
        ):
            issues.append("Diet conflict")
    else:
        allergens = None
    avoid = set(normalize(p.get("allergies", []))) if p else set()
    if (
        not isinstance(allergens, list)
        or any(x not in ALLERGENS for x in allergens)
        or avoid - set(ALLERGENS)
    ):
        issues.append("Allergen information uncertain. Clarify before ordering.")
    elif avoid.intersection(allergens):
        issues.append(
            "Declared allergen: " + ", ".join(sorted(avoid.intersection(allergens)))
        )
    return issues


def restaurant(r, p, minutes):
    km = distance(r, p)
    return dict(
        id=r["id"],
        name=r["name"],
        location=r["city"],
        cuisine=r["cuisine"],
        image="/0.jpg",
        rating=r["rating"],
        eta=eta(r, p, minutes),
        distanceKm=None if km is None else round(km, 3),
        open=r["is_open"],
        openHours=r["open_hours"],
        priceRange="₹" * r["price_band"],
    )


def dish_image(d: dict) -> str:
    """Choose the closest available bundled photo for a catalogue dish."""
    name = d.get("name", "").casefold()
    # Specific names come first: e.g. Paneer Tikka Salad should use the salad
    # photo, and Prawn Curry should use the seafood photo.
    categories = (
        ("/6.jpg", ("dessert", "sweet", "cake", "brownie", "custard", "ice cream", "rasmalai", "gulab jamun", "kheer", "chikki")),
        ("/0.jpg", ("salad", "sprout", "quinoa", "healthy bowl", "grain bowl")),
        ("/5.jpg", ("sushi", "prawn", "shrimp", "crab", "seafood", "fish", "salmon")),
        ("/4.jpg", ("noodle", "ramen", "hakka", "chow mein", "fried rice", "manchurian", "kung pao", "schezwan", "momo")),
        ("/1.jpg", ("pizza",)),
        ("/3.jpg", ("burger", "pav", "kathi roll", "wrap", "sandwich", "fries", "dabeli", "bhature", "puri", "paratha")),
        ("/0.jpg", ("biryani", "rice", "khichdi", "curry", "paneer", "dosa", "idli", "vada", "upma", "thali", "chicken", "mutton", "dal", "rogan josh")),
    )
    for image, words in categories:
        if any(word in name for word in words):
            return image
    return "/0.jpg"


def dish(d, r, p):
    return dict(
        id=d["id"],
        name=d["name"],
        image=dish_image(d),
        description="",
        price=d["price_paise"] / 100,
        rating=d["rating"],
        veg=d["veg_type"] == "veg",
        vegType=d["veg_type"],
        jain=d["jain_friendly"],
        spice=spice(d["spice_level"]),
        spiceLevel=d["spice_level"],
        allergens=normalize(d["allergens"])
        if isinstance(d.get("allergens"), list)
        and all(isinstance(x, str) for x in d["allergens"])
        else [],
        minutes=d["prep_minutes"],
        available=r["is_open"],
        warnings=warnings(d, r, p),
        restaurant=restaurant(r, p, d["prep_minutes"]),
    )


def cards(ids, p):
    result = []
    for d in db.dishes.find({"id": {"$in": ids}}):
        r = db.restaurants.find_one({"id": d["restaurant_id"]})
        if r:
            result.append(dish(d, r, p))
    return result


@router.get("/cities")
def cities() -> list[str]:
    return sorted(db.restaurants.distinct("city"))


@router.get("/restaurants/{rid}/menu")
def menu(rid: str, uid=Depends(optional)) -> Menu:
    r = db.restaurants.find_one({"id": rid})
    ensure(r, "Unknown restaurant", 404)
    p = profile(uid) if uid else {}
    items = [dish(d, r, p) for d in db.dishes.find({"restaurant_id": rid})]
    return dict(
        restaurant=restaurant(r, p, min((d["minutes"] for d in items), default=0)),
        dishes=items,
    )


@router.get("/restaurants")
def search(f: Annotated[Search, Query()], uid=Depends(optional)) -> Catalog:
    p = profile(uid) if uid else {}
    ensure((f.latitude is None) == (f.longitude is None), "Provide both coordinates")
    if f.city and f.city != p.get("city"):
        p.update(city=f.city, latitude=None, longitude=None)
    if f.latitude is not None:
        p.update(latitude=f.latitude, longitude=f.longitude)
    if f.radiusKm or f.maxEta:
        ensure(
            p.get("latitude") is not None,
            "Delivery coordinates required for distance or ETA filters",
        )
    if f.diet:
        diet(f.diet)
    selected = {"diet": f.diet, "allergies": normalize(f.allergens)}
    if f.allergens:
        ensure(
            not set(selected["allergies"]) - set(ALLERGENS),
            "Unknown allergen, please clarify",
        )
    query = {"rating": {"$gte": f.minRating}}
    if p.get("city"):
        query["city"] = p["city"]
    if f.available is not None:
        query["is_open"] = f.available
    matches = []
    q = f.q.strip().lower()
    for r in db.restaurants.find(query, {"description": 0}):
        if f.cuisine and f.cuisine.lower() != r["cuisine"].lower():
            continue
        if f.radiusKm and distance(r, p) > f.radiusKm:
            continue
        found = []
        for d in db.dishes.find({"restaurant_id": r["id"]}):
            if (
                q
                and q
                not in " ".join([r["name"], r["city"], r["cuisine"], d["name"]]).lower()
            ):
                continue
            if f.maxPrice and d["price_paise"] > f.maxPrice * 100:
                continue
            if f.spice and f.spice.lower() not in (
                str(d["spice_level"]),
                spice(d["spice_level"]).lower(),
            ):
                continue
            if f.maxEta and eta(r, p, d["prep_minutes"]) > f.maxEta:
                continue
            if any(
                i != "Restaurant closed"
                for prefs in (selected, p)
                for i in warnings(d, r, prefs)
            ):
                continue
            if p.get("budget") and d["price_paise"] > p["budget"] * 100:
                continue
            found.append(d)
        if not found:
            continue
        if f.sort == "Lowest price":
            found.sort(key=lambda x: x["price_paise"])
        if f.sort == "Fastest":
            found.sort(key=lambda x: x["prep_minutes"])
        info = restaurant(r, p, min(d["prep_minutes"] for d in found))
        matches.append((info, found, r))
    if f.sort == "Lowest price":
        matches.sort(key=lambda x: x[1][0]["price_paise"])
    elif f.sort == "Fastest":
        matches.sort(key=lambda x: x[0]["eta"] or float("inf"))
    else:
        matches.sort(key=lambda x: (not x[0]["open"], -x[0]["rating"]))
    previous = []
    if uid and f.view == "home":
        old = db.orders.find_one(
            {"user_id": uid, "status": {"$ne": "CANCELLED"}}, sort=[("created_at", -1)]
        )
        if old:
            previous = [i["dish_id"] for i in old["items"]]
    results = [dish(d, r, p) for _, ds, r in matches for d in ds]
    return dict(
        restaurants=[m[0] for m in matches[: 8 if f.view == "featured" else 120]],
        dishes=results[: 8 if f.view in ("home", "featured") else f.limit],
        previous=[d for d in results if d["id"] in previous and not d["warnings"]],
    )
