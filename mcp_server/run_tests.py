"""Run with the backend Python interpreter. Only writes to a temporary local database."""

import os
import secrets
from pathlib import Path
import subprocess
import sys
from threading import Thread
import time
from uuid import uuid4
import uvicorn
import jwt

here = Path(__file__).resolve().parent
scratch = "twiggy_mcp_test_" + uuid4().hex
os.environ.update(
    MONGODB_DB=scratch,
    MONGODB_URI="mongodb://127.0.0.1:27017",
    JWT_SECRET=secrets.token_urlsafe(48),
    STATUS_SECONDS="600",
)
sys.path.insert(0, str(here.parent / "backend"))
from main import app
from core import db, KEY, AUD, ISSUER
from schema import setup
from seed import seed, read_catalog

assert db.name == scratch
api = uvicorn.Server(
    uvicorn.Config(app, host="127.0.0.1", port=18080, access_log=False)
)
thread = Thread(target=api.run, daemon=True)
try:
    setup(db)
    seed(db, read_catalog())
    thread.start()
    for _ in range(100):
        if api.started:
            break
        time.sleep(0.1)
    assert api.started
    env = {
        k: v for k, v in os.environ.items() if k not in ("JWT_SECRET", "MONGODB_URI")
    }
    env.update(
        COMMERCE_URL="http://127.0.0.1:18080/api",
        MCP_HOSTS="127.0.0.1:*",
        EXPIRED_TEST_TOKEN=jwt.encode(
            dict(iat=1, exp=2, iss=ISSUER, aud=AUD, sub="1" * 24),
            KEY,
            algorithm="HS256",
        ),
    )
    python = (
        here / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )
    subprocess.run(
        [python, "client_checks.py"], cwd=here, env=env, timeout=100, check=True
    )
    assert db.orders.count_documents({}) == 2
finally:
    api.should_exit = True
    if thread.is_alive():
        thread.join(5)
    db.client.drop_database(scratch)
