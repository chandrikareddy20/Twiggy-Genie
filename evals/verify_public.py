"""Read-only deployment check using one new isolated evaluator. Run with the MCP venv."""

import sys, asyncio
from urllib.parse import urlsplit
from pathlib import Path
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp_server"))
from probe import probe


async def verify(commerce, mcp, genie):
    for url in (commerce, mcp, genie):
        u = urlsplit(url)
        if u.scheme != "https" or not u.hostname or u.username or u.fragment or u.query:
            raise SystemExit("Expected trusted HTTPS origins.")
    async with httpx.AsyncClient(timeout=90, follow_redirects=False) as client:
        for url in [
            commerce + "/api/health",
            mcp + "/health",
            genie + "/api/chat/health",
        ]:
            result = (await client.get(url)).raise_for_status().json()
            if (
                result.get("status") != "ok"
                or result.get("planner", "gemini") != "gemini"
            ):
                raise RuntimeError("Service not ready")
        response = await client.post(
            commerce + "/api/eval/token",
            json=dict(city="Bengaluru", diet="veg", allergens=["peanuts"], budget=500),
        )
        key = response.raise_for_status().json()["token"]
        await probe(mcp + "/mcp", key)
        (
            await client.get(
                genie + "/api/chat", headers={"Authorization": "Bearer " + key}
            )
        ).raise_for_status()


if __name__ == "__main__":
    asyncio.run(verify(*(s.rstrip("/") for s in sys.argv[1:])))
