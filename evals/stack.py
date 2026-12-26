"""Launch fresh local instances with real MongoDB. No cloud writes."""

import os, sys, time, subprocess, tempfile, secrets, socket
from contextlib import contextmanager
from threading import Thread
from pathlib import Path
from uuid import uuid4
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
API = "http://127.0.0.1:18180/api"
CHAT = "http://127.0.0.1:18190/api/chat"


@contextmanager
def stack(gemini=False, interval=300):
    if gemini and not os.getenv("GEMINI_API_KEY"):
        raise SystemExit("Set GEMINI_API_KEY in your environment.")
    for port in [18180, 18101, 18190]:
        with socket.socket() as s:
            s.bind(("127.0.0.1", port))
    scratch = "twiggy_eval_" + uuid4().hex
    os.environ.update(
        MONGODB_DB=scratch,
        MONGODB_URI="mongodb://127.0.0.1:27017",
        JWT_SECRET=secrets.token_urlsafe(48),
        STATUS_SECONDS=str(interval),
        DELIVERY_PAISE="0",
        FEES_PAISE="0",
        API_PER_MINUTE="20000",
    )
    sys.path.insert(0, str(ROOT / "backend"))
    from main import app
    from core import db
    from schema import setup
    from seed import seed, read_catalog

    assert db.name == scratch
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="127.0.0.1", port=18180, access_log=False, log_level="warning"
        )
    )
    thread = Thread(target=server.run, daemon=True)
    children = []
    with tempfile.TemporaryDirectory() as tmp:
        try:
            setup(db)
            seed(db, read_catalog())
            thread.start()
            for i in range(100):
                if server.started:
                    break
                time.sleep(0.1)
            assert server.started
            for folder, module, port in [
                ("mcp_server", "server", 18101),
                ("agent", "app", 18190),
            ]:
                env = {
                    k: v
                    for k, v in os.environ.items()
                    if k not in ["JWT_SECRET", "MONGODB_URI", "GEMINI_API_KEY"]
                }
                env.update(
                    COMMERCE_URL=API,
                    MCP_URL="http://127.0.0.1:18101/mcp",
                    MCP_CA_FILE="",
                    GENIE_STATE_DIR=tmp,
                    MCP_HOSTS="127.0.0.1:*",
                    GENIE_LOCAL_MODE="0" if gemini else "1",
                    GEMINI_API_KEY=os.environ["GEMINI_API_KEY"]
                    if gemini and folder == "agent"
                    else "",
                )
                py = (
                    ROOT
                    / folder
                    / ".venv"
                    / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
                )
                child = subprocess.Popen(
                    [
                        py,
                        "-m",
                        "uvicorn",
                        module + ":app",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(port),
                        "--no-access-log",
                        "--log-level",
                        "warning",
                    ],
                    cwd=ROOT / folder,
                    env=env,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                children.append(child)
                for _ in range(300):
                    if child.poll() is not None:
                        raise RuntimeError("Service startup failed")
                    try:
                        with socket.create_connection(
                            ("127.0.0.1", port), timeout=0.25
                        ):
                            break
                    except OSError:
                        time.sleep(0.1)
                else:
                    raise TimeoutError(folder)
            yield db
        finally:
            for child in children[::-1]:
                child.terminate()
                child.wait(timeout=15)
            server.should_exit = True
            if thread.is_alive():
                thread.join(6)
            db.client.drop_database(scratch)
