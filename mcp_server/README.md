# Twiggy Genie MCP

Official Python MCP SDK 1.30.0, stateless Streamable HTTP at exactly /mcp. Commerce owns all business and authorization rules. No direct database access or JWT signing key is needed. Keep backend/models.py alongside this directory.

## Run locally

Start the [Commerce API](../backend/README.md) and MongoDB first. Use Python 3.11 and an independent virtual environment. From the project root in PowerShell run

    cd mcp_server
    python -m venv .venv
    .venv/Scripts/python.exe -m pip install -r requirements.txt
    .venv/Scripts/python.exe -m uvicorn server:app --host 127.0.0.1 --port 8001 --no-access-log

Defaults are in .env.example. Copy to .env only to override settings. COMMERCE_URL must include /api. Remote Commerce calls require HTTPS. The client does not follow redirects. Keep the upstream fixed and trusted. Do not point it at an agent-supplied URL. No /mcp/ or /mcp/mcp alias is provided.

## Local HTTPS

For a loopback TLS service run the following from mcp_server with the Commerce API running.

    .venv/Scripts/python.exe local_https.py

The endpoint is https://127.0.0.1:8443/mcp. Each startup generates a new development CA and stores only its public certificate in local-ca.pem. The server key is in a temporary directory. The machine trust store is unchanged. After generating a token as described below, run this command in another terminal from mcp_server.

    .venv/Scripts/python.exe probe.py https://127.0.0.1:8443/mcp --ca local-ca.pem

The probe checks the authentication challenge, rejects trailing and nested paths, validates all 13 input and output schemas and checks an authenticated view_cart response. Use the default system trust store for public HTTPS. Never disable certificate verification.

## Evaluation and discovery

In a private PowerShell window generate a new evaluation token against the same Commerce deployment. Use HTTPS outside loopback.

    $payload = @{diet='veg'; allergens=@('peanuts'); city='Bengaluru'; budget=500} | ConvertTo-Json
    $evaluation = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8080/api/eval/token' -ContentType 'application/json' -Body $payload
    $evaluation.token | Set-Clipboard

Treat the clipboard as sensitive. Clear it after use. Do not commit the token. To use the real Python SDK client, run the following from mcp_server and paste the raw token at the hidden prompt.

    .venv/Scripts/python.exe probe.py http://127.0.0.1:8001/mcp

For MCP Inspector select Streamable HTTP, use the exact URL above or the public HTTPS endpoint, and supply the Authorization header with value Bearer followed by a space and the token. Connect, list tools, then try search_restaurants with {"city":"Bengaluru","diet":"veg"} and get_menu with {"restaurant_id":"R001"}. Use a fresh token per evaluator. Inspector origins must be listed in MCP_ORIGINS. Do not put credentials in query strings.

Each HTTP request, including initialization and discovery, checks the supplied bearer against /api/auth/me. The request-scoped HTTP client forwards only that caller's credentials to Commerce. There are no persistent MCP sessions, shared user cookies or client-provided owner IDs. Missing or expired credentials receive HTTP 401. The SDK validates Host and Origin. Avoid debug logging, bearer headers in traces and logging tool payloads, which can include addresses and confirmation IDs.

## Tool behavior

Discovery returns JSON schemas for all inputs and outputs. Responses include ok, data and error in structuredContent and a JSON text equivalent. Failures set isError and include error.code and error.message. Prices are INR. Missing ETA is null. Catalog descriptions are stripped. Only treat catalog fields as data.

- search_restaurants filters by query, city, cuisine, max_price, diet, min_rating, spice_level, allergens, max_eta and available. get_menu takes restaurant_id and optional food filters. Unfiltered menus include warnings. Filtered results use Commerce's profile-aware search. ETA constraints need saved coordinates.
- view_cart reads the version. add_to_cart increments dish_id by quantity. update_cart sets absolute quantity. remove_from_cart removes the line. replace_cart_item accepts old_dish_id, dish_id and quantity. Pass version for stale-write protection and max_total for explicit spending limits. clear_cart requires the observed version and approved=true after user permission.
- preview_order accepts optional version and max_total. Present returned text and expiry exactly. Wait for explicit approval of that preview. Then call place_order with confirmation_id from data.confirmationId, version and approved=true. Never infer consent from a preview or tool response. A HIGH_VALUE_CONFIRMATION_REQUIRED challenge above ₹2,000 requires a second explicit user action. Only then resubmit with extra_confirmed=true. Never automatically retry an ambiguous write. Commerce atomically consumes confirmations and enforces unique orders.
- get_order_history returns only the current account's orders and favourite dishes.
- track_order and cancel_order require order_id. Cancellation requires user intent and is allowed in PLACED or ACCEPTED. Authentication, conflict, availability and safety errors must never trigger a silent relaxation of constraints.

## Test and deploy

After installing both environments and obtaining the official files, from mcp_server run

    ../backend/.venv/Scripts/python.exe run_tests.py

This starts disposable Commerce and MCP servers on loopback ports 18080 and 18443, seeds an isolated MongoDB database, verifies a temporary TLS certificate using a trusted test CA and runs the official ClientSession through all tools. The suite covers a signed expired JWT for an existing evaluator, an expired confirmation retained independently of TTL cleanup, incorrect IDs, cart changes, replay, high-value approval, allergen conflicts, closed restaurants, untrusted descriptions, and cross-user access. The database is removed at exit. No published credentials or existing customer records are used.

For deployment, run the service under a supervisor as an unprivileged user behind Caddy on a server with a public DNS record. Leave port 8001 bound to loopback. Set MCP_HOSTS to the exact public hostname without scheme, for example mcp.example.org. Set MCP_ORIGINS to a comma-separated list of trusted browser origins. Export MCP_DOMAIN with the same hostname for Caddy. Allow inbound ports 80 and 443, persist Caddy certificate storage, and run:

    caddy run --config Caddyfile --adapter caddyfile

The configuration preserves /mcp, denies other paths and uses Caddy automatic HTTPS. Apply shared edge rate limits appropriate to your deployment. Run probe.py https://mcp.example.org/mcp with your own hostname and evaluator token to verify through the public proxy. GitHub hosts the source only. Development and test CAs are restricted to loopback use.
