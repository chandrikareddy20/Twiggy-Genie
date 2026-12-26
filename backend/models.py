from datetime import datetime
from typing import Annotated, Literal
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    EmailStr,
    StrictBool,
    StringConstraints,
    model_validator,
)

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
]
City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
Positive = Annotated[int, Field(strict=True, ge=1, le=1000000)]
Quantity = Annotated[int, Field(strict=True, ge=1, le=99)]
DishId = Annotated[str, Field(pattern=r"^D[0-9]{4}$")]
Version = Annotated[str, Field(pattern=r"^[0-9]{1,18}$")]
Tags = Annotated[list[Text], Field(max_length=32)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    email: EmailStr
    password: str = Field(min_length=8, max_length=256)


class Register(Login):
    name: Text
    city: City


class Eval(Input):
    diet: Diet
    allergens: Tags
    city: City
    budget: Positive


class Token(BaseModel):
    token: str


class Profile(Input):
    name: Text
    address: str = Field(max_length=500)
    city: City
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    diet: Literal[
        "Vegetarian",
        "Non-vegetarian",
        "Jain",
        "Eggetarian",
        "veg",
        "nonveg",
        "jain",
        "eggetarian",
    ]
    allergies: Tags
    budget: Positive
    spice: Literal["Mild", "Medium", "Hot"]
    cuisines: Tags
    language: Text = "English"
    notifications: StrictBool = False

    @model_validator(mode="after")
    def pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Supply both coordinates")
        return self


class User(BaseModel):
    id: str
    email: str
    profile: Profile


class Restaurant(BaseModel):
    id: str
    name: str
    cuisine: str
    image: str
    rating: float
    eta: int | None
    priceRange: str
    open: bool
    location: str
    openHours: str
    distanceKm: float | None


class Dish(BaseModel):
    id: str
    name: str
    restaurant: Restaurant
    image: str
    description: str
    price: float
    rating: float
    veg: bool
    vegType: str
    jain: bool
    spice: str
    spiceLevel: int
    allergens: list[str]
    minutes: int
    available: bool
    warnings: list[str]


class Menu(BaseModel):
    restaurant: Restaurant
    dishes: list[Dish]


class Catalog(BaseModel):
    restaurants: list[Restaurant]
    dishes: list[Dish]
    previous: list[Dish]


class Edit(Input):
    version: Version | None = None
    maxTotal: Positive | None = None


class Item(Edit):
    dishId: DishId
    quantity: Annotated[int, Field(strict=True, ge=0, le=99)]


class Add(Edit):
    dishId: DishId
    quantity: Quantity = 1


class Replace(Add):
    oldDishId: DishId


class Reorder(Edit):
    orderId: Text


class Favourite(Input):
    dishId: DishId


class Line(BaseModel):
    dish: Dish
    quantity: int


class Cart(BaseModel):
    version: str
    items: list[Line]
    subtotal: float
    delivery: float
    fees: float
    total: float
    budget: float
    errors: list[str]
    dietStatus: str
    allergenStatus: str


class Review(Edit):
    version: Version


class Preview(BaseModel):
    version: str
    confirmationId: str
    expiresAt: datetime
    total: float
    eta: int | None
    address: str
    restaurant: str
    items: list[Line]
    text: str


class Consent(Input):
    version: Version
    confirmationId: str = Field(
        min_length=43, max_length=43, pattern="^[a-zA-Z0-9_-]+$"
    )
    approved: StrictBool
    extraConfirmed: StrictBool = False


class Challenge(BaseModel):
    requiresExtraConfirmation: Literal[True] = True


class Order(BaseModel):
    id: str
    restaurant: str
    address: str
    items: list[Line]
    total: float
    eta: int | None
    status: str
    cancellable: bool
    createdAt: datetime


class History(BaseModel):
    orders: list[Order]
    favourites: list[Dish]


class Search(Input):
    q: str = Field("", max_length=150)
    city: City | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    radiusKm: float | None = Field(None, gt=0, le=500)
    cuisine: str = ""
    diet: str = ""
    spice: str = ""
    maxPrice: int | None = Field(None, gt=0)
    minRating: float = Field(0, ge=0, le=5)
    maxEta: int | None = Field(None, gt=0)
    allergens: list[Text] = []
    available: bool | None = None
    sort: str = ""
    view: str = ""
    limit: int = Field(50, ge=1, le=3000)
