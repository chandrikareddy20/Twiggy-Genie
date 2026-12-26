"""Verify the published route with the official MCP client. Never print secrets."""

from argparse import ArgumentParser
import asyncio
from getpass import getpass
import ssl
from urllib.parse import urlsplit
import httpx
from jsonschema import Draft202012Validator
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from contracts import TOOLS


async def probe(url, token, ca=None):
    target = urlsplit(url)
    local = target.hostname in ("127.0.0.1", "localhost", "::1")
    if (
        not target.hostname
        or target.path != "/mcp"
        or target.query
        or target.fragment
        or target.username is not None
        or target.password is not None
        or not (target.scheme == "https" or local and target.scheme == "http")
    ):
        raise SystemExit("Use an exact trusted HTTPS /mcp URL or loopback HTTP")
    if ca and not local:
        raise SystemExit("Custom development CA is restricted to loopback.")
    ctx = ssl.create_default_context(cafile=ca)
    async with httpx.AsyncClient(
        verify=ctx, trust_env=False, follow_redirects=False
    ) as http:
        for suffix, expected in [("", 401), ("/mcp", 404), ("/", 404)]:
            r = await http.post(url + suffix, json={})
            if r.status_code != expected:
                raise SystemExit(
                    f"Unexpected status {r.status_code} for /mcp{suffix}, expected {expected}"
                )
        http.headers["Authorization"] = "Bearer " + token
        async with streamable_http_client(url, http_client=http) as (reader, writer, _):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                if set(tools) != set(TOOLS):
                    raise SystemExit("Unexpected MCP tool list")
                for tool in tools.values():
                    for schema in (tool.inputSchema, tool.outputSchema):
                        Draft202012Validator.check_schema(schema)
                result = await client.call_tool("view_cart", {})
                if (
                    result.isError
                    or not result.structuredContent
                    or not result.structuredContent.get("ok")
                ):
                    raise SystemExit("Authenticated cart probe failed")
                if not Draft202012Validator(tools["view_cart"].outputSchema).is_valid(
                    result.structuredContent
                ):
                    raise SystemExit("Unexpected cart schema")
                print(
                    "Verified route, auth challenge, 13 tools, schemas and authenticated view_cart"
                )


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--ca", help="Local development CA file")
    args = parser.parse_args()
    asyncio.run(
        probe(args.url, getpass("Commerce bearer token (hidden): ").strip(), args.ca)
    )
