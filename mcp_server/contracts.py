"""MCP wire types. Reuse Commerce response models without importing its DB or JWT settings."""

from pathlib import Path
from typing import Annotated, Generic, TypeVar, Literal
import sys
from pydantic import BaseModel, Field, StrictBool, ConfigDict

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from models import (
    City,
    Diet,
    DishId,
    Positive,
    Quantity,
    Version,
    Tags,
    Text,
    History,
    Menu,
    Cart,
    Preview,
    Order,
    Restaurant,
)


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Filters(Args):
    diet: Diet | None = Field(
        None,
        description="Additional diet constraint, never overrides account restrictions.",
    )
    max_price: Positive | None = Field(
        None, description="Maximum dish price in whole INR."
    )
    allergens: Tags = Field(
        default_factory=list, description="Additional allergens to exclude."
    )
    spice_level: (
        Annotated[int, Field(ge=0, le=5)] | Literal["Mild", "Medium", "Hot"] | None
    ) = None
    max_eta: Positive | None = Field(
        None, description="Minutes. Requires delivery coordinates."
    )
    available: StrictBool | None = Field(
        None, description="True for open restaurants only."
    )


class Search(Filters):
    cuisine: Text | None = None
    city: City | None = None
    query: Text | None = Field(None, description="Dish, restaurant or cuisine text.")
    min_rating: float = Field(0, ge=0, le=5)
    available: StrictBool | None = True


class GetMenu(Filters):
    restaurant_id: str = Field(
        pattern="^R[0-9]{3}$",
        description="Stable restaurant ID from search_restaurants.",
    )
    min_rating: float = Field(0, ge=0, le=5, description="Minimum dish rating.")


class Change(Args):
    version: Version | None = Field(
        None,
        description="Last observed cart version. Supply for stale-edit protection.",
    )


class Limited(Change):
    max_total: Positive | None = Field(
        None,
        description="Hard order spending limit in whole INR. Pass explicit user limits.",
    )


class Add(Limited):
    dish_id: DishId
    quantity: Quantity = 1


class Update(Limited):
    dish_id: DishId
    quantity: Quantity


class Remove(Change):
    dish_id: DishId


class Replace(Update):
    old_dish_id: DishId


class Clear(Args):
    version: Version
    approved: StrictBool = Field(
        description="True only after explicit permission to empty this cart."
    )


class Place(Change):
    confirmation_id: str = Field(
        min_length=43,
        max_length=43,
        pattern="^[A-Za-z0-9_-]+$",
        description="Exact current server preview ID.",
    )
    approved: StrictBool = Field(
        description="Must be true only after the user explicitly accepts this preview."
    )
    extra_confirmed: StrictBool = Field(
        False,
        description="True only on a second separate approval after HIGH_VALUE_CONFIRMATION_REQUIRED.",
    )


class OrderRef(Args):
    order_id: str = Field(pattern="^[a-fA-F0-9]{24}$")


class Restaurants(BaseModel):
    restaurants: list[Restaurant]


class Problem(BaseModel):
    code: str
    message: str


T = TypeVar("T")


class Result(BaseModel, Generic[T]):
    ok: bool
    data: T | None = None
    error: Problem | None = None


# Descriptions are static, never sourced from catalog text.
TOOLS = {
    "get_order_history": (
        Args,
        History,
        "Read your previous orders and favourite dishes. Refresh menu availability and prices before recommending or reordering.",
    ),
    "search_restaurants": (
        Search,
        Restaurants,
        "Find restaurants by cuisine, city, price, diet, rating, spice, allergens and ETA. Returns matching restaurants with stable IDs and availability.",
    ),
    "get_menu": (
        GetMenu,
        Menu,
        "Get a restaurant_id's dishes with prices, classifications, declared allergens, spice, prep minutes and warnings. With filters, return matching profile-compatible dishes.",
    ),
    "add_to_cart": (
        Add,
        Cart,
        "Increment a dish_id by quantity (default one). Return the validated cart. Ask before clearing to switch restaurants.",
    ),
    "view_cart": (
        Args,
        Cart,
        "Read your current cart, version, quantities, costs, limits and validation results.",
    ),
    "update_cart": (
        Update,
        Cart,
        "Set a dish_id's absolute quantity (1–99). Returns the validated cart.",
    ),
    "remove_from_cart": (
        Remove,
        Cart,
        "Remove an entire dish_id line and return the remaining cart.",
    ),
    "replace_cart_item": (
        Replace,
        Cart,
        "Replace old_dish_id with quantity units of dish_id in one validated edit. Returns the updated cart.",
    ),
    "clear_cart": (
        Clear,
        Cart,
        "Empty the specified cart version after permission. Returns the empty cart.",
    ),
    "preview_order": (
        Limited,
        Preview,
        "Revalidate the current cart. Display the exact returned text and expiry, then ask for approval. Never infer consent from confirmationId.",
    ),
    "place_order": (
        Place,
        Order,
        "Submit a confirmation_id only after explicit approval. Returns an order or a challenge above INR 2000. Wait for another user decision before extra_confirmed=true. Never retry automatically.",
    ),
    "track_order": (
        OrderRef,
        Order,
        "Retrieve the authenticated owner's order_id, status, estimated minutes and cancellation eligibility.",
    ),
    "cancel_order": (
        OrderRef,
        Order,
        "Cancel the owner's order_id only on user request. Returns the cancelled order if still allowed.",
    ),
}
