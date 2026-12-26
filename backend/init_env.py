from pathlib import Path
from secrets import token_urlsafe

folder = Path(__file__).resolve().parent
with (folder / ".env").open("x", encoding="utf8") as output:
    output.write(
        (folder / ".env.example")
        .read_text()
        .replace("JWT_SECRET=", "JWT_SECRET=" + token_urlsafe(48))
    )
