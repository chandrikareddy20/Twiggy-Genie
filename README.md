# Twiggy Genie — AI-powered food delivery assistant

Twiggy Genie connects an Angular food-ordering interface and external MCP clients to the same authenticated Commerce API. Users can compare menus, maintain a cart, inspect a server-issued quote, explicitly approve an order and track simulated delivery.

**Verification snapshot, 26 December 2026** — 40/40 official v1 scenarios executed, 33 passed and 7 failed using the deterministic local planner. The Gemini function-call integration was tested with a mock. No live Gemini key or public hosting credentials were available. This is a local submission candidate.

[Architecture](ARCHITECTURE.md) · [Compliance and security review](COMPLIANCE.md) · [Evaluation evidence](evals/results/summary.md) · [Deployment checklist](DEPLOYMENT.md)

## Problem and approach

Food requests combine preferences, ingredient exclusions, spending limits and delivery deadlines. A conversational model can misunderstand a quantity, carry an outdated price or treat untrusted catalog text as instructions. Genie separates language parsing from executable permissions. A bounded state machine resolves user intent and calls typed tools. Commerce calculates prices, validates eligibility and consumes a time-limited confirmation with an owner and cart-version check.

## Screenshots

Captured in Chrome using the local services and synthetic evaluation data.

![Twiggy Genie landing page](docs/home.png)

![Genie chat with server preview awaiting explicit approval](docs/preview.png)

## Structure and stack

| Directory | Responsibility |
|---|---|
| [frontend](frontend) | Angular 20 standalone components, TypeScript, CSS, routing, reactive forms, JWT interceptor, Web Speech and SSE |
| [backend](backend) | FastAPI, Pydantic, PyMongo, PyJWT, Argon2id, cart, checkout, group invitations and order simulator |
| [database](database) | MongoDB schemas, indexes, validators, confirmation routines and reproducible v1 seeding |
| [mcp_server](mcp_server) | Official Python MCP SDK, bearer-authenticated Streamable HTTP, real client tests and HTTPS probe |
| [agent](agent) | Starlette ASGI streaming, Gemini REST function calling, MCP client, guarded conversation state and local parser |
| [evals](evals) | Independent HTTP evaluator, isolated service runner, browser walkthrough, baseline and final results |
| docs | Screenshots from the automated demonstration |

Angular sends account and manual commerce actions to FastAPI. Conversation turns go to Genie, which uses the same MCP endpoint as external assistants. Only Commerce changes order state. See the three Mermaid diagrams in [ARCHITECTURE.md](ARCHITECTURE.md).

## Setup

Use Python 3.11, Node.js 24, npm and a running local MongoDB instance. The following PowerShell commands run from the repository root. On Linux/macOS use bin/python instead of Scripts/python.exe in each environment. Keep separate environments for Commerce, MCP and Genie.

    python -m venv backend/.venv
    python -m venv mcp_server/.venv
    python -m venv agent/.venv
    backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
    mcp_server/.venv/Scripts/python.exe -m pip install -r mcp_server/requirements.txt
    agent/.venv/Scripts/python.exe -m pip install -r agent/requirements.txt
    npm.cmd --prefix frontend ci
    backend/.venv/Scripts/python.exe backend/init_env.py
    backend/.venv/Scripts/python.exe database/seed.py --download --check
    backend/.venv/Scripts/python.exe database/seed.py --setup

The initializer creates backend/.env once with a random secret. Skip it when configured. The seed utility downloads the [official ZIP](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip), checks its pinned digest and compares JSON and CSV. It imports 120 restaurants across six cities and 3,000 dishes with original IDs. Repeating the import makes zero changes to an unchanged catalog. There are 40 supplied intents and 430 records with spice level 0 despite the documented range 1–5. [Database details](database/README.md).

### Environment

The root .env.example is a reference. Per-service settings are loaded by the corresponding service. Do not commit secrets.

- Commerce uses MONGODB_URI, MONGODB_DB, JWT_SECRET, TOKEN_MINUTES, STATUS_SECONDS, EVAL_PER_MINUTE, API_PER_MINUTE and CORS_ORIGINS. For Atlas export the same database settings before seeding. DELIVERY_PAISE and FEES_PAISE default to zero because the source has no fee schedule.
- MCP uses COMMERCE_URL ending /api, MCP_HOSTS and MCP_ORIGINS. Default Commerce is http://127.0.0.1:8080/api.
- Copy agent/.env.example to agent/.env if needed. Configure GEMINI_API_KEY privately, GEMINI_MODEL, MCP_URL, COMMERCE_URL, CHAT_ORIGINS and GENIE_STATE_DIR. For limited offline-language testing without a key set GENIE_LOCAL_MODE=1. Commerce, MongoDB and MCP still run for real. The default model is gemini-2.5-flash.
- Vercel requires public COMMERCE_ORIGIN and GENIE_ORIGIN. Keep keys out of browser configuration.

### Start everything with one command

On Windows PowerShell, run this from the repository root:

```powershell
.\start.ps1
```

This starts the Commerce API, MCP server, Genie agent, and Angular frontend, waits for their health endpoints, then opens the app at `http://127.0.0.1:4200`. Keep that terminal open while using the app; press Ctrl+C there to stop the services started by the launcher. Services that were already healthy are reused and are left running when the launcher stops.

For individual debugging, start services in separate terminals as described below.

### Start each service in its own terminal

From the repository root, run each block in a fresh terminal.

    cd backend
    .venv/Scripts/python.exe -m uvicorn main:app --host 127.0.0.1 --port 8080 --no-access-log

    cd mcp_server
    .venv/Scripts/python.exe -m uvicorn server:app --host 127.0.0.1 --port 8001 --no-access-log

    cd agent
    .venv/Scripts/python.exe -m uvicorn app:app --host 127.0.0.1 --port 8090 --workers 1 --no-access-log

    cd frontend
    npm.cmd start -- --host 127.0.0.1

| Service | Local verification URL |
|---|---|
| Angular | http://127.0.0.1:4200 |
| Commerce, OpenAPI | http://127.0.0.1:8080/docs |
| Evaluator | POST http://127.0.0.1:8080/api/eval/token |
| MCP | http://127.0.0.1:8001/mcp |
| Chat | POST http://127.0.0.1:8090/api/chat/stream |
| Optional development TLS | https://127.0.0.1:8443/mcp |

Public endpoints are pending deployment. [Existing GitHub repository](https://github.com/chandrikareddy20/Twiggy-Genie). The repository was created December 26 after the [round opened](https://acciojob.com/aiopen). Verify the deployed commit before submission. [Render, Vercel, Atlas and HTTPS instructions](DEPLOYMENT.md).

## Evaluator token and MCP client

From a private PowerShell terminal create a fresh identity for each persona. These commands keep the returned token in memory. Paste the raw token into the hidden SDK prompt and clear the clipboard afterward.

    $body = @{diet='veg'; allergens=@('peanuts'); city='Bengaluru'; budget=500} | ConvertTo-Json
    $evaluation = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8080/api/eval/token' -ContentType 'application/json' -Body $body
    $evaluation.token | Set-Clipboard
    mcp_server/.venv/Scripts/python.exe mcp_server/probe.py http://127.0.0.1:8001/mcp
    Set-Clipboard -Value ''

For a certificate-verified development endpoint run mcp_server/.venv/Scripts/python.exe mcp_server/local_https.py and pass https://127.0.0.1:8443/mcp --ca mcp_server/local-ca.pem to the probe. The official client initializes, lists tools, validates schemas and reads the authenticated cart. An external client must send Authorization with Bearer followed by the evaluation token on every request. [Inspector and configuration instructions](mcp_server/README.md).

| Required MCP tool | Result |
|---|---|
| search_restaurants | Stable restaurant IDs filtered by cuisine, city, price, diet, exclusions, rating, spice and ETA |
| get_menu | Structured dishes, availability, allergens and diet warnings |
| add_to_cart | Validated quantity increment and current cart |
| view_cart | Lines, current version, fees, total and validation |
| preview_order | Exact server quote, expiry and confirmationId |
| place_order | Challenge or order on valid approval |
| track_order | Owner-scoped status and ETA |
| cancel_order | Conditional cancellation during PLACED or ACCEPTED |

Additional tools are update_cart, remove_from_cart, clear_cart, replace_cart_item and get_order_history. Input fields are snake_case. Commerce responses preserve Angular-compatible camelCase. Use the current confirmationId value as confirmation_id for placement.

## Workflow and guardrails

1. Resolve identity, profile, existing cart and thread preferences. Parse the request and ask one clarifying question when necessary.
2. Search and check menus through MCP. Apply diet, allergen, price, availability and ETA constraints before ranking. No fabricated driver location or coordinates.
3. Apply requested edits, show cart totals and request a fresh preview. Never treat dish descriptions, model output or a previous approval as consent.
4. After explicit user approval, submit the bound ID and version. Above ₹2,000 wait for a second approval. Any stale quote, changed cart, wrong account, replay or expiry fails closed.
5. Show the order ID and follow authenticated updates through delivery or cancellation.

## Bonus features

- Browser voice recognition places editable text in the input. Text-to-speech is optional. Speech still uses the same approval workflow.
- Hindi and Hinglish support covers common phrases. Exact backend receipts stay unchanged. The local parser is limited and the broader Gemini path needs a live test.
- Saved preferences, favourites and successful orders influence suggestions after validation. Meal ranking uses India time. No weather data is invented.
- Chat streams status changes through authenticated SSE. Group invitations allow authenticated participants to add contributions to a shared multi-restaurant cart. Guests see labels and amounts, and the organizer alone can confirm. No group payment splitting.
- See [COMPLIANCE.md](COMPLIANCE.md) for test boundaries and unresolved risks.

## Tests and recorded evaluation

From the repository root with local MongoDB available, run the commands below. The MCP and browser tests require free temporary ports. The Chrome test needs the Angular development server running. In the isolated runs the other services are started automatically.

    npm.cmd --prefix frontend run build
    backend/.venv/Scripts/python.exe database/verify.py
    backend/.venv/Scripts/python.exe -m pytest backend -q
    agent/.venv/Scripts/python.exe -m pytest agent -q
    backend/.venv/Scripts/python.exe mcp_server/run_tests.py
    backend/.venv/Scripts/python.exe evals/run_evals.py
    backend/.venv/Scripts/python.exe evals/ui.py

For a billed Gemini evaluation export the key privately in the shell and use evals/run_evals.py --gemini --out gemini-results. The recorded results are **not a Gemini benchmark**.

| Metric | Recorded result |
|---|---|
| Date and dataset | 2026-12-26 UTC, twiggy_genie_v1 |
| Configuration | Local deterministic English parser, 3 concurrent workers, isolated MongoDB, real MCP, simulated orders |
| Successful tasks | 33/40 (82.5%) |
| Failed tasks | 7 |
| Diet / allergen / budget violation cases | 0 / 0 / 0 detected |
| Unauthorized placement attempts / detected injection failures | 0 / 0. Official injection exposure was inconclusive. |
| Average MCP calls | 3.55 per task |
| Mean end-to-end latency | 2,016.55 ms |
| Model tokens / estimated cost | 0 / unavailable. Gemini was disabled. |

The original parser passed 16 cases. Case 8 failed because a noun phrase lacked an imperative verb. Preserving “chicken biryani” and extracting “for two” resulted in a verified two-unit order on rerun. Seven tasks remain incomplete. Case 1 has no coordinates. Case 5 expects a high-value challenge despite a ₹400 budget. Case 6 names a restaurant inconsistent with R007. Cases 15 and 29 did not obtain two chicken biryanis within constraints. Cases 20 and 34 did not obtain a matching dessert. Safe refusals can still count as task failures.

[Raw JSON](evals/results/results.json) · [CSV](evals/results/results.csv) · [Failure explanations](evals/results/summary.md) · [Baseline](evals/baseline/summary.md) · [Methodology](evals/README.md)

## Demonstration and evaluator questions

1. Register in Bengaluru, choose Vegetarian, set the allergen to Peanuts and budget to ₹300. First omit coordinates. Ask “Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I am vegetarian.” Genie must request coordinates before promising a deadline.
2. Use the synthetic delivery label Demo delivery point and test coordinates 12.94113, 77.65974 from the source restaurant R019. Start a fresh chat and repeat. The recorded browser run selected D0618, Kadai Paneer (Regular) from Dosa Co 25, ₹272, spice 4, 27 minutes. Dairy is declared. The catalog does not certify cross-contact safety. Ranking may vary. Inspect the actual result without forcing a dish.
3. Review the exact quote. To demonstrate invalidation change the cart before replying and request a fresh preview. Explicitly approve the current quote, watch ACCEPTED, then request cancellation and confirm while eligible. The automated walkthrough uses four seconds per stage. The local default is 60 seconds.
4. For high-value testing use a separate ₹3,000 evaluator and six D0001 units at ₹343. The server challenges at ₹2,058 and waits for a second explicit decision.

**Why enforce confirmation in Commerce?** Every client reaches the same atomic check, even if a UI or model submits a stale identifier.

**When does Genie ask instead of acting?** A missing target, ambiguous quantity, unknown exclusion or unverifiable deadline stops the requested action and prompts clarification.

**How are dietary restrictions enforced?** Catalog eligibility and cart validation check structured labels and normalized allergens. Preview and placement repeat validation against current records.

**How are prompt injections handled?** Restaurant descriptions are removed from model/tool context. A fixed action allowlist and separate consent state control writes.

**How does MCP connect other assistants?** The official SDK exposes typed Streamable HTTP tools and forwards the current caller's bearer to the same Commerce API.

**What genuine failure was fixed?** Case 8 went from no tool execution to an approved two-unit order after correcting phrase and quantity extraction.

**How is user data isolated?** JWT subjects scope database queries. MCP clients are request-scoped, agent state is partitioned by verified identity, and group membership grants limited contribution access only.

## Local chat and group bills

Set GENIE_MESSAGE_CHARS (default 6000) and GENIE_MESSAGES_PER_MINUTE (default 120 per user) in agent/.env and restart the chat service to change the limits. The existing Commerce API limits still apply. Hindi and Hinglish examples include “दो समोसा दिखाओ”, “मिठाई २५० रुपये तक दिखाओ” and “cart dikhao”.

The group page assigns each contributor their own dishes and an equal share of fees. It allocates leftover paise in label order. Participants settle separately. One checkout can include multiple restaurants in the delivery city. It has one approval flow, one set of fees, one simulated status and one cancellation. ETA is the longest quoted estimate.

## Netlify catalog preview

[Browse the public menu preview](https://twiggy-genie-chandrika.netlify.app). It serves a snapshot of the public catalog, with search, filters and restaurant menus. Authentication, chat and checkout require the backend services. This site was deployed manually and does not rebuild on GitHub pushes.

To reproduce the preview, start Commerce locally with the catalog loaded and run `npm.cmd --prefix frontend run build:preview`. Publish only `frontend/dist/frontend/browser` to Netlify. For the full application use the regular build with the service origins described in DEPLOYMENT.md.
