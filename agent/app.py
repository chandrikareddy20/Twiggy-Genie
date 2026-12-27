"""Authenticated single-worker chat gateway. Commerce writes go through the MCP client only."""

import asyncio
from contextlib import asynccontextmanager
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
from collections import defaultdict, deque
import ssl
from time import monotonic
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route
from engine import Genie, Stop

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("GENIE_STATE_DIR", ROOT / ".state"))
MCP = os.getenv("MCP_URL", "http://127.0.0.1:8001/mcp")
API = os.getenv("COMMERCE_URL", "http://127.0.0.1:8080/api").rstrip("/")
for url in (MCP, API):
    u = urlsplit(url)
    if (
        not u.hostname
        or u.username is not None
        or u.query
        or u.fragment
        or not (
            u.scheme == "https"
            or u.scheme == "http"
            and u.hostname in ("localhost", "127.0.0.1", "::1")
        )
    ):
        raise ValueError("Use trusted HTTPS or loopback URLs")
if urlsplit(MCP).path != "/mcp":
    raise ValueError("MCP_URL must end with /mcp")
log = logging.getLogger("uvicorn.error")
active = set()
requests_by_user = defaultdict(deque)
pending = {}
MESSAGE_LIMIT = max(1, int(os.getenv("GENIE_MESSAGE_CHARS", "6000")))
CHAT_RATE = max(1, int(os.getenv("GENIE_MESSAGES_PER_MINUTE", "120")))


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=MESSAGE_LIMIT)
    requestId: UUID
    threadId: UUID | None = None
    replyTo: UUID | None = None


def error(msg, code):
    return JSONResponse({"message": msg}, code)


def read(uid):
    f = DATA / (uid + ".json")
    return (
        json.loads(f.read_text(encoding="utf8"))
        if f.exists()
        else {"threads": {}, "saved": {}, "requests": []}
    )


def save(uid, doc):
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    f = DATA / (uid + ".json")
    tmp = f.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf8") as fp:
        json.dump(doc, fp, ensure_ascii=False)
    tmp.replace(f)


async def identity(req):
    headers = req.headers.getlist("authorization")
    if len(headers) != 1 or not re.fullmatch(
        r"Bearer [A-Za-z0-9._-]{1,4096}", headers[0], re.I
    ):
        return None
    async with httpx.AsyncClient(trust_env=False, timeout=5) as client:
        r = await client.get(API + "/auth/me", headers={"Authorization": headers[0]})
        if r.status_code in (401, 403):
            return None
        u = r.raise_for_status().json()
        return (
            sha256((API + "|" + u["id"]).encode()).hexdigest(),
            u["profile"],
            headers[0],
        )


@asynccontextmanager
async def tools(auth):
    ctx = ssl.create_default_context(cafile=os.getenv("MCP_CA_FILE") or None)
    async with httpx.AsyncClient(
        verify=ctx,
        headers={"Authorization": auth},
        trust_env=False,
        follow_redirects=False,
        timeout=15,
    ) as http:
        async with streamable_http_client(MCP, http_client=http) as (reader, writer, _):
            async with ClientSession(reader, writer) as client:
                await client.initialize()

                async def invoke(name, args):
                    res = await client.call_tool(name, args)
                    return res.structuredContent

                yield invoke


def public(thread):
    return {k: thread[k] for k in ("id", "messages", "title")}


async def chat(request: Request):
    try:
        account = await identity(request)
    except Exception:
        return error("Account service unavailable", 503)
    if not account:
        return error("Please sign in", 401)
    uid, profile, auth = account
    if request.method == "GET":
        threads = read(uid)["threads"]
        return JSONResponse(
            [public(t) for t in reversed(list(threads.values()))],
            headers={"Cache-Control": "no-store"},
        )
    try:
        raw = bytearray()
        async for block in request.stream():
            raw.extend(block)
            if len(raw) > 12 * MESSAGE_LIMIT + 1024:
                return error("Message too large", 413)
        if len(raw) == 0:
            return error("Empty message", 422)
        turn = Turn.model_validate_json(raw)
        text = turn.message.strip()
        if not text or re.search(
            r"(?i)\bbearer\s+\S+|AIza[\w-]{25,}|eyJ[\w-]+\.[\w-]+\.[\w-]+", text
        ):
            return error("Enter a message without credentials.", 422)
    except (ValidationError, ValueError):
        return error("Invalid chat request", 422)
    times = requests_by_user[uid]
    while times and times[0] < monotonic() - 60:
        times.popleft()
    if len(times) >= CHAT_RATE:
        return error("Chat rate limit reached. Try again shortly.", 429)
    times.append(monotonic())
    if uid in active:
        return error("Wait for the current response to finish.", 409)
    doc = read(uid)
    threads = doc["threads"]
    rid = str(turn.requestId)
    if rid in doc["requests"]:
        return error("This request has already been processed.", 409)
    tid = str(turn.threadId or uuid4())
    if turn.threadId and tid not in threads:
        return error("Unknown conversation.", 404)
    thread = threads.pop(tid, None) or {
        "id": tid,
        "messages": [],
        "title": text[:60],
        "rules": dict(doc["saved"]),
    }
    threads[tid] = thread
    if len(threads) > 50:
        threads.pop(next(iter(threads)))
    doc["requests"] = (doc["requests"] + [rid])[-2000:]
    thread["messages"].append({"role": "user", "text": text})
    thread["saved"] = doc["saved"]
    save(uid, doc)
    active.add(uid)
    previous = pending.pop(uid, None)
    challenge = (
        previous[2] if previous and previous[:2] == (tid, str(turn.replyTo)) else None
    )
    q = asyncio.Queue()

    def emit(event, **kwargs):
        q.put_nowait({"type": event, **kwargs})

    async def produce():
        start = monotonic()
        emit("thread", id=tid)
        agent = Genie(thread, profile, None, emit)
        finished = False
        try:
            async with asyncio.timeout(65), tools(auth) as invoke:
                agent.mcp = invoke
                try:
                    await agent.run(text, challenge)
                except Stop:
                    pass
            finished = True
        except Exception:
            msg = "I couldn’t complete this request. Check your cart and orders before repeating an action."
            emit("error", code="UNAVAILABLE", message=msg)
            agent.say(msg)
        finally:
            try:
                thread.pop("saved", None)
                thread["messages"].append(
                    {
                        "role": "assistant",
                        "text": agent.answer or "Response interrupted.",
                        "tools": agent.trace,
                    }
                )
                thread["messages"] = thread["messages"][-80:]
                save(uid, doc)
                if finished and agent.pending:
                    pending[uid] = (tid, rid, agent.pending)
                agent.stats["latencyMs"] = round(1000 * (monotonic() - start))
                log.info("Genie turn %s", json.dumps(agent.stats))
                emit("done", requestId=rid, **agent.stats)
            finally:
                active.discard(uid)
                q.put_nowait(None)

    async def events():
        task = asyncio.create_task(produce())
        try:
            while (event := await q.get()) is not None:
                yield json.dumps(event, ensure_ascii=False) + "\n"
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            active.discard(uid)

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


app = Starlette(
    routes=[
        Route(
            "/api/chat/health",
            lambda request: JSONResponse(
                {
                    "status": "ok",
                    "planner": "gemini"
                    if os.getenv("GEMINI_API_KEY")
                    else "local"
                    if os.getenv("GENIE_LOCAL_MODE") == "1"
                    else "unconfigured",
                }
            ),
        ),
        Route("/api/chat", chat, methods=["GET"]),
        Route("/api/chat/stream", chat, methods=["POST"]),
    ]
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv(
        "CHAT_ORIGINS", "http://localhost:4200,http://127.0.0.1:4200"
    ).split(","),
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)
