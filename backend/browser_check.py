"""Run against an already running local Angular dev server and an isolated API."""

import os
import subprocess
import secrets
import time
from uuid import uuid4
from threading import Thread
import uvicorn

scratch = "twiggy_browser_" + uuid4().hex
os.environ.update(
    MONGODB_DB=scratch,
    MONGODB_URI="mongodb://127.0.0.1:27017",
    JWT_SECRET=secrets.token_urlsafe(48),
)
from main import app
from core import db
from schema import setup
from seed import seed, read_catalog

assert db.name == scratch
server = uvicorn.Server(
    uvicorn.Config(app, host="127.0.0.1", port=8080, access_log=False)
)
thread = Thread(target=server.run, daemon=True)
try:
    setup(db)
    seed(db, read_catalog())
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    assert server.started
    subprocess.run(["node", "browser_check.mjs"], check=True, timeout=60)
    assert db.orders.count_documents({}) == 1
finally:
    server.should_exit = True
    if thread.is_alive():
        thread.join(5)
    db.client.drop_database(scratch)
