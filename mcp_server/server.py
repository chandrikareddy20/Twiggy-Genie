"""Stateless MCP transport. Only the Commerce service owns application state."""

import json
import os
import re
from pathlib import Path
from contextvars import ContextVar
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from contracts import TOOLS, Result

load_dotenv(Path(__file__).with_name(".env"))
BASE = os.getenv("COMMERCE_URL", "http://127.0.0.1:8080/api").rstrip("/")
endpoint = urlsplit(BASE)
local = endpoint.hostname in ("localhost", "127.0.0.1", "::1")
if (
    not endpoint.hostname
    or endpoint.username
    or endpoint.password
    or endpoint.query
    or endpoint.fragment
    or not (endpoint.scheme == "https" or (local and endpoint.scheme == "http"))
):
    raise RuntimeError("Use a trusted HTTPS Commerce URL or loopback HTTP")


def setting(name, default):
    return [v.strip() for v in os.getenv(name, default).split(",") if v.strip()]


server = Server("twiggy-genie", version="1.0.0")
manager = StreamableHTTPSessionManager(
    app=server,
    stateless=True,
    json_response=True,
    max_request_body_size=65536,
    security_settings=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=setting("MCP_HOSTS", "127.0.0.1:*,localhost:*,[::1]:*"),
        allowed_origins=setting(
            "MCP_ORIGINS", "http://localhost:6274,http://127.0.0.1:6274"
        ),
    ),
)
request_api: ContextVar[httpx.AsyncClient] = ContextVar("request_api")


class Failure(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message


def problem(status, message, tool):
    if tool == "place_order" and message == "Cart is empty":
        return Failure("CONFIRMATION_INVALID", "No active cart for this confirmation.")
    if status == 401:
        return Failure("UNAUTHORIZED", "Invalid or expired bearer token.")
    if status == 429:
        return Failure("RATE_LIMITED", "Commerce rate limit reached.")
    if status >= 500:
        return Failure(
            "SERVICE_UNAVAILABLE", "Check order history before retrying a write."
        )
    if status == 404 and tool in ("track_order", "cancel_order"):
        return Failure("ORDER_NOT_FOUND", "Order not found.")
    for word, code in [
        ("allergen", "ALLERGEN_CONFLICT"),
        ("diet conflict", "DIET_CONFLICT"),
        ("spending limit", "BUDGET_EXCEEDED"),
        ("restaurant closed", "RESTAURANT_CLOSED"),
        ("outside delivery", "CITY_CONFLICT"),
        ("one restaurant", "CART_REPLACEMENT_REQUIRED"),
        ("expired", "CONFIRMATION_EXPIRED"),
        ("approval", "CONFIRMATION_REQUIRED"),
        ("confirmation", "CONFIRMATION_INVALID"),
        ("cart changed", "CART_CHANGED"),
        ("cart is empty", "EMPTY_CART"),
        ("price changed", "PRICE_CHANGED"),
        ("quote changed", "QUOTE_CHANGED"),
        ("cancellation", "CANCELLATION_NOT_ALLOWED"),
        ("unknown restaurant", "RESTAURANT_NOT_FOUND"),
        ("dish not found", "DISH_NOT_FOUND"),
    ]:
        if word in message.lower():
            return Failure(code, message)
    return Failure("CONFLICT" if status == 409 else "INVALID_REQUEST", message)


async def commerce(tool, path, method="GET", payload=None, params=None):
    response = await request_api.get().request(
        method, path, json=payload, params=params
    )
    if not response.is_success:
        try:
            message = response.json().get("message", "Commerce rejected this request.")
        except (ValueError, AttributeError):
            message = "Commerce rejected this request."
        raise problem(response.status_code, message, tool)
    return response.json()


def filters(a):
    fields = {
        "diet": a.diet,
        "maxPrice": a.max_price,
        "spice": a.spice_level,
        "allergens": a.allergens,
        "maxEta": a.max_eta,
        "available": a.available,
    }
    return {k: v for k, v in fields.items() if v is not None and v != []}


async def execute(name, a):
    async def get(path, params=None):
        return await commerce(name, path, params=params)

    async def post(path, **payload):
        return await commerce(
            name, path, "POST", {k: v for k, v in payload.items() if v is not None}
        )

    if name == "search_restaurants":
        args = filters(a)
        args.update(
            {
                k: v
                for k, v in {
                    "q": a.query,
                    "cuisine": a.cuisine,
                    "city": a.city,
                    "minRating": a.min_rating,
                }.items()
                if v is not None
            }
        )
        return await get("restaurants", args)
    if name == "get_menu":
        menu = await get("restaurants/" + a.restaurant_id + "/menu")
        args = filters(a)
        if args:
            # Commerce applies dietary, allergen, price and distance rules.
            catalog = await get(
                "restaurants", {**args, "q": menu["restaurant"]["name"], "limit": 3000}
            )
            ids = {
                d["id"]
                for d in catalog["dishes"]
                if d["restaurant"]["id"] == a.restaurant_id
            }
            menu["dishes"] = [d for d in menu["dishes"] if d["id"] in ids]
        menu["dishes"] = [d for d in menu["dishes"] if d["rating"] >= a.min_rating]
        return menu
    if name == "get_order_history":
        return await get("orders")
    if name == "view_cart":
        return await get("cart")
    if name == "add_to_cart":
        return await post(
            "cart/add",
            dishId=a.dish_id,
            quantity=a.quantity,
            version=a.version,
            maxTotal=a.max_total,
        )
    if name == "update_cart":
        return await post(
            "cart/items",
            dishId=a.dish_id,
            quantity=a.quantity,
            version=a.version,
            maxTotal=a.max_total,
        )
    if name == "remove_from_cart":
        return await post("cart/items", dishId=a.dish_id, quantity=0, version=a.version)
    if name == "replace_cart_item":
        return await post(
            "cart/replace",
            dishId=a.dish_id,
            oldDishId=a.old_dish_id,
            quantity=a.quantity,
            version=a.version,
            maxTotal=a.max_total,
        )
    if name == "clear_cart":
        if not a.approved:
            raise Failure("CONFIRMATION_REQUIRED", "Ask before clearing the cart.")
        return await commerce(name, "cart", "DELETE", params={"version": a.version})
    if name == "preview_order":
        version = a.version or (await get("cart"))["version"]
        return await post("orders/preview", version=version, maxTotal=a.max_total)
    if name == "place_order":
        if not a.approved:
            raise Failure(
                "CONFIRMATION_REQUIRED",
                "Obtain explicit approval for this exact preview.",
            )
        version = a.version or (await get("cart"))["version"]
        result = await post(
            "orders/confirm",
            version=version,
            confirmationId=a.confirmation_id,
            approved=a.approved,
            extraConfirmed=a.extra_confirmed,
        )
        if result.get("requiresExtraConfirmation"):
            raise Failure(
                "HIGH_VALUE_CONFIRMATION_REQUIRED",
                "Order not placed. Ask for a second explicit approval for this total before calling again.",
            )
        return result
    if name == "track_order":
        return await get("orders/" + a.order_id + "/track")
    if name == "cancel_order":
        return await post("orders/" + a.order_id + "/cancel")
    raise Failure("UNKNOWN_TOOL", "Unknown tool.")


@server.list_tools()
async def discover():
    return [
        types.Tool(
            name=name,
            description=desc,
            inputSchema=args.model_json_schema(),
            outputSchema=Result[out].model_json_schema(),
        )
        for name, (args, out, desc) in TOOLS.items()
    ]


def result(output, data=None, error=None):
    obj = Result[output](ok=error is None, data=data, error=error).model_dump(
        mode="json"
    )
    return types.CallToolResult(
        isError=error is not None,
        structuredContent=obj,
        content=[
            types.TextContent(type="text", text=json.dumps(obj, ensure_ascii=False))
        ],
    )


def sanitize(value):
    if isinstance(value, list):
        return [sanitize(i) for i in value]
    if isinstance(value, dict):
        return {
            k: ("" if k == "description" else sanitize(v)) for k, v in value.items()
        }
    return value


@server.call_tool(validate_input=False)
async def call(name, arguments):
    if name not in TOOLS:
        return result(dict, error=dict(code="UNKNOWN_TOOL", message="Unknown tool."))
    args, output, _ = TOOLS[name]
    try:
        try:
            a = args.model_validate(arguments)
        except ValidationError as invalid:
            code = "INVALID_ARGUMENT"
            if name == "place_order":
                if not arguments.get("confirmation_id") or "approved" not in arguments:
                    code = "CONFIRMATION_REQUIRED"
                elif any(e["loc"] == ("confirmation_id",) for e in invalid.errors()):
                    code = "CONFIRMATION_INVALID"
            raise Failure(
                code, "Check required fields and types against the tool schema."
            ) from None
        data = await execute(name, a)
        return result(output, data=sanitize(data))
    except Failure as exc:
        return result(output, error=dict(code=exc.code, message=exc.message))
    except Exception:
        # Never expose response bodies, credentials or transport exceptions.
        return result(
            output,
            error=dict(
                code="SERVICE_UNAVAILABLE",
                message="Could not verify the Commerce response. Check order history before retrying.",
            ),
        )


def denied(status, code):
    return JSONResponse(
        {"error": {"code": code}},
        status,
        headers={"WWW-Authenticate": "Bearer"} if status == 401 else {},
    )


class Endpoint:
    async def __call__(self, scope, receive, send):
        headers = Request(scope).headers.getlist("authorization")
        if len(headers) != 1 or not re.fullmatch(
            r"Bearer [A-Za-z0-9._-]{1,4096}", headers[0], re.I
        ):
            return await denied(401, "UNAUTHORIZED")(scope, receive, send)
        async with httpx.AsyncClient(
            base_url=BASE + "/",
            headers={"Authorization": headers[0]},
            trust_env=False,
            follow_redirects=False,
            timeout=httpx.Timeout(15, connect=4),
        ) as client:
            try:
                identity = await client.get("auth/me")
                if identity.status_code in (401, 403):
                    return await denied(401, "UNAUTHORIZED")(scope, receive, send)
                if identity.status_code == 429:
                    return await denied(429, "RATE_LIMITED")(scope, receive, send)
                if not identity.is_success or not identity.json().get("id"):
                    return await denied(503, "SERVICE_UNAVAILABLE")(
                        scope, receive, send
                    )
            except (httpx.HTTPError, ValueError, AttributeError):
                return await denied(503, "SERVICE_UNAVAILABLE")(scope, receive, send)
            context = request_api.set(client)
            try:
                await manager.handle_request(scope, receive, send)
            finally:
                request_api.reset(context)


@asynccontextmanager
async def lifespan(app):
    async with manager.run():
        yield


app = Starlette(
    routes=[
        Route("/health", lambda request: JSONResponse({"status": "ok"})),
        Route("/mcp", Endpoint()),
    ],
    lifespan=lifespan,
)
app.router.redirect_slashes = False
