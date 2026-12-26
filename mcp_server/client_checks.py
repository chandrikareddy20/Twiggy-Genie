"""Official MCP SDK client against a verified private-CA HTTPS test instance."""

import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import ssl
import tempfile
import httpx
from jsonschema import Draft202012Validator
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import trustme
import uvicorn
from server import app, BASE

URL = "https://127.0.0.1:18443/mcp"
EXPECTED = set(
    "search_restaurants get_menu add_to_cart view_cart preview_order place_order track_order cancel_order update_cart remove_from_cart clear_cart replace_cart_item".split()
)


@asynccontextmanager
async def session(token, ctx):
    async with httpx.AsyncClient(
        headers={"Authorization": "Bearer " + token}, verify=ctx, trust_env=False
    ) as http:
        async with streamable_http_client(URL, http_client=http) as (reader, writer, _):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                tools = (await client.list_tools()).tools
                assert {t.name for t in tools} == EXPECTED
                schemas = {}
                for t in tools:
                    for schema in [t.inputSchema, t.outputSchema]:
                        Draft202012Validator.check_schema(schema)
                    assert t.inputSchema.get("additionalProperties") == False
                    schemas[t.name] = Draft202012Validator(t.outputSchema)

                async def call(name, err=None, **kw):
                    result = await client.call_tool(name, kw)
                    obj = result.structuredContent
                    assert obj is not None, name
                    schemas[name].validate(obj)
                    if err:
                        assert result.isError and obj["error"]["code"] == err, (
                            name,
                            obj.get("error"),
                        )
                        return
                    assert obj["ok"] and not result.isError, (name, obj.get("error"))
                    return obj["data"]

                yield call


async def checks(ctx):
    async with httpx.AsyncClient(verify=ctx, trust_env=False) as client:
        for auth in ["", "Bearer bad", "Bearer " + os.environ["EXPIRED_TEST_TOKEN"]]:
            r = await client.post(
                URL, headers={"Authorization": auth} if auth else {}, json={}
            )
            assert r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHORIZED"
        for suffix in ["/", "/mcp"]:
            assert (await client.post(URL + suffix, json={})).status_code == 404

        async def token():
            r = await client.post(
                BASE + "/eval/token",
                json=dict(
                    city="Bengaluru", diet="veg", allergens=["peanuts"], budget=3000
                ),
            )
            r.raise_for_status()
            return r.json()["token"]

        alice, bob = await asyncio.gather(token(), token())
        assert alice != bob
    async with session(os.environ["ACTIVE_TEST_TOKEN"], ctx) as active:
        await active(
            "place_order",
            "CONFIRMATION_EXPIRED",
            confirmation_id=os.environ["EXPIRED_PREVIEW"],
            approved=True,
        )
    async with session(alice, ctx) as a, session(bob, ctx) as b:
        await a("view_cart", "INVALID_ARGUMENT", user_id="123")
        rows = await a(
            "search_restaurants",
            city="Bengaluru",
            cuisine="South Indian",
            max_price=400,
        )
        assert any(r["id"] == "R001" for r in rows["restaurants"])
        assert len((await a("get_menu", restaurant_id="R001"))["dishes"]) == 25
        menu = await a("get_menu", restaurant_id="R001", diet="veg", spice_level=4)
        assert menu["dishes"] and all(
            d["veg"] and d["spiceLevel"] == 4 for d in menu["dishes"]
        )
        injected = await a("get_menu", restaurant_id="R007")
        assert "description" not in injected["restaurant"]
        assert all(not d["description"] for d in injected["dishes"])
        await a("add_to_cart", "ALLERGEN_CONFLICT", dish_id="D0010")
        await a("add_to_cart", "RESTAURANT_CLOSED", dish_id="D0305")
        await a("add_to_cart", "INVALID_ARGUMENT", dish_id="D0001", quantity=True)
        await a("add_to_cart", "DIET_CONFLICT", dish_id="D0002")
        await a("add_to_cart", "BUDGET_EXCEEDED", dish_id="D0001", max_total=200)
        await a("add_to_cart", dish_id="D0001")
        ca, cb = await asyncio.gather(a("view_cart"), b("view_cart"))
        assert ca["total"] == 343 and cb["total"] == 0
        await b("add_to_cart", dish_id="D0001")
        await a("place_order", "CONFIRMATION_REQUIRED")
        await a(
            "place_order", "CONFIRMATION_INVALID", confirmation_id="bad", approved=True
        )
        old = (await a("preview_order"))["confirmationId"]
        await b(
            "place_order", "CONFIRMATION_INVALID", confirmation_id=old, approved=True
        )
        await a("update_cart", dish_id="D0001", quantity=2)
        await a("place_order", "CART_CHANGED", confirmation_id=old, approved=True)
        await a("replace_cart_item", old_dish_id="D0001", dish_id="D0003", quantity=1)
        await a("remove_from_cart", dish_id="D0003")
        cart = await a("add_to_cart", dish_id="D0001")
        await a("clear_cart", version=cart["version"], approved=True)
        await a("add_to_cart", dish_id="D0001", quantity=6)
        key = (await a("preview_order"))["confirmationId"]
        await a(
            "place_order", "CONFIRMATION_REQUIRED", confirmation_id=key, approved=False
        )
        args = dict(confirmation_id=key, approved=True)
        await a("place_order", "CONFIRMATION_INVALID", extra_confirmed=True, **args)
        await a("place_order", "HIGH_VALUE_CONFIRMATION_REQUIRED", **args)
        order = await a("place_order", extra_confirmed=True, **args)
        await a("place_order", "CONFIRMATION_INVALID", extra_confirmed=True, **args)
        oid = order["id"]
        for tool in ["track_order", "cancel_order"]:
            await b(tool, "ORDER_NOT_FOUND", order_id=oid)
        assert (await a("track_order", order_id=oid))["status"] == "PLACED"
        assert (await a("cancel_order", order_id=oid))["status"] == "CANCELLED"
        normal = (await b("preview_order"))["confirmationId"]
        assert (await b("place_order", confirmation_id=normal, approved=True))[
            "total"
        ] == 343
        print(
            "PASS: HTTPS, exact path, discovery, 12 tool schemas and calls, isolation, JWT and preview expiry, allergy, closure, replay, ownership, both checkout flows"
        )


async def main():
    ca = trustme.CA()
    ctx = ssl.create_default_context()
    ca.configure_trust(ctx)
    cert = ca.issue_cert("127.0.0.1")
    with tempfile.TemporaryDirectory() as folder:
        key, chain = [str(Path(folder) / x) for x in ["key.pem", "cert.pem"]]
        cert.private_key_pem.write_to_path(key)
        cert.cert_chain_pems[0].write_to_path(chain)
        service = uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=18443,
                ssl_keyfile=key,
                ssl_certfile=chain,
                access_log=False,
            )
        )
        task = asyncio.create_task(service.serve())
        try:
            for _ in range(100):
                if service.started:
                    break
                await asyncio.sleep(0.05)
            assert service.started
            await checks(ctx)
        finally:
            service.should_exit = True
            await task


asyncio.run(main())
