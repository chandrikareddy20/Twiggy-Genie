# Genie chat service

Use the repository root setup first, including Commerce and the latest 13-tool MCP service. Python 3.11 is required. Run from agent with its own virtual environment.

    python -m venv .venv
    .venv/Scripts/python.exe -m pip install -r requirements.txt
    Copy-Item .env.example .env
    .venv/Scripts/python.exe -m uvicorn app:app --host 127.0.0.1 --port 8090 --workers 1 --no-access-log

Skip the copy if .env exists. Set GEMINI_API_KEY privately and choose GEMINI_MODEL, default gemini-2.5-flash. The client calls generateContent with a constrained function declaration. Confirm model availability in your account. Set GENIE_LOCAL_MODE=1 only for local English/Hindi/Hinglish subset testing without a key. If a key exists the Gemini path takes precedence. No model timeout silently switches planners. Configure MCP_URL to the exact /mcp endpoint. Local development with local_https.py uses https://127.0.0.1:8443/mcp and MCP_CA_FILE=../mcp_server/local-ca.pem. Leave the CA field unset with public HTTPS. The remote deployment must point at the same Commerce account store.

## Wire contract

- GET /api/chat/health reports service and planner selection. It does not spend model credits.
- GET /api/chat returns only the authenticated user's history.
- POST /api/chat/stream accepts message, unique requestId (UUID), optional threadId and optional replyTo (prior request UUID). Use the same bearer as Commerce. Streamed records are newline-delimited JSON. Buffer incomplete lines and parse only complete objects.
- Events are thread, tool_start, tool_complete, dishes, cart, delta, preview, confirmation_required, order_status, error and done. The last event includes requestId, tokens, tools and latencyMs. Delta text is emitted in message segments. Raw reasoning and credentials are excluded.
- Show the exact preview. Only send a new turn containing an explicit approval after the user approves. Use replyTo equal to the just-completed requestId, the same threadId and a new requestId. For the additional challenge display the amount and require a separate “Confirm again”. Cancellation uses “Confirm cancellation”. Never automatically answer a challenge.

Run .venv/Scripts/python.exe -m pytest -q from agent. These tests include mock model and tool transports. The separate browser_check.mjs is for local simulated environments only. It creates an evaluator, places and cancels a simulated order through Angular and MCP. The full isolated browser test runs from evals/ui.py.

Chat history contains user text and previews. Protect GENIE_STATE_DIR, encrypt the underlying volume and define retention before deployment. Do not run multiple replicas without shared atomic session storage. Clear the development directory only when no chat worker is running and the data is no longer needed. No weather service is called.
