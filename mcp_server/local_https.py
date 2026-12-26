"""Loopback HTTPS for local clients. No machine trust store changes."""

from pathlib import Path
from tempfile import TemporaryDirectory
import os
import socket
import trustme
import uvicorn

if __name__ == "__main__":
    # Reserve the port before replacing the CA used by existing clients.
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", int(os.getenv("MCP_TLS_PORT", "8443"))))
    ca = trustme.CA()
    cert = ca.issue_cert("localhost", "127.0.0.1")
    ca.cert_pem.write_to_path(
        str(Path(__file__).with_name(os.getenv("MCP_CA_NAME", "local-ca.pem")))
    )
    with TemporaryDirectory() as directory:
        key = str(Path(directory) / "server-key.pem")
        chain = str(Path(directory) / "server.pem")
        cert.private_key_pem.write_to_path(key)
        cert.cert_chain_pems[0].write_to_path(chain)
        config = uvicorn.Config(
            "server:app",
            host="127.0.0.1",
            port=int(os.getenv("MCP_TLS_PORT", "8443")),
            access_log=False,
            ssl_keyfile=key,
            ssl_certfile=chain,
        )
        with listener:
            uvicorn.Server(config).run(sockets=[listener])
