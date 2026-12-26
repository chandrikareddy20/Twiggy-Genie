"""Read-only discovery and cart probe. Never print tokens or cart contents."""

import asyncio
from getpass import getpass
import sys
from urllib.parse import urlsplit
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main(url):
    target = urlsplit(url)
    if (
        target.path != "/mcp"
        or target.query
        or target.fragment
        or target.username
        or not (
            target.scheme == "https"
            or target.scheme == "http"
            and target.hostname in ("127.0.0.1", "localhost")
        )
    ):
        raise SystemExit("Use an exact trusted HTTPS /mcp URL or loopback HTTP")
    token = getpass("Commerce bearer token (hidden): ").strip()
    async with httpx.AsyncClient(
        headers={"Authorization": "Bearer " + token},
        trust_env=False,
        follow_redirects=False,
    ) as http:
        async with streamable_http_client(url, http_client=http) as (reader, writer, _):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                print([tool.name for tool in (await client.list_tools()).tools])
                result = await client.call_tool("view_cart", {})
                if result.isError:
                    raise SystemExit("Cart probe failed")
                print("Authenticated view_cart succeeded")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
