# Twiggy Commerce API

FastAPI, Pydantic v2, PyMongo and Argon2id. Python 3.11 on Windows. The sibling database directory supplies the authoritative schema, catalog importer, MongoDB connector and atomic confirmation routines. Keep it alongside backend when deploying.

## Local start

PowerShell from the project root, with MongoDB running. For a fresh installation run

    python -m venv backend/.venv
    $py = "backend/.venv/Scripts/python.exe"
    & $py -m pip install -r backend/requirements.txt
    & $py backend/init_env.py
    & $py database/seed.py --download --setup

init_env.py creates an ignored backend/.env with a random signing secret and refuses to overwrite one. Skip initialization when already configured. For non-default databases, export the same MONGODB_URI and MONGODB_DB to the shell for both the seed command and server. The standalone seed utility reads database/.env, not backend/.env. Never commit .env or put a signing key in Angular or an MCP client. Follow database/README.md for database privileges and Atlas.

To run an existing installation

    cd backend
    .venv/Scripts/python.exe -m uvicorn main:app --host 127.0.0.1 --port 8080 --no-access-log

Open http://127.0.0.1:8080/docs for Swagger, /redoc for reference or /openapi.json for schemas. GET /api/health checks MongoDB and catalog presence. Run npm start from frontend in a second terminal. CORS_ORIGINS is a comma-separated allowlist. Production should use TLS and route /api to FastAPI. Keep logs free of query strings, credentials, bodies and Authorization headers. Restrict request sizes and enforce shared rate limits at the gateway. The built-in sliding window is per process per peer IP, 600 general calls, 20 logins, 12 registrations and EVAL_PER_MINUTE evaluator requests (default 120) per minute. Trust forwarded IPs only from configured proxies. JWT_SECRET must be private, randomly generated and shared by API workers. TOKEN_MINUTES defaults to 60.

## Client and MCP integration

All paths below start with /api. The OpenAPI document is authoritative. Send JSON using the camelCase field names. Errors return message plus optional validation field names and codes. There is no requirement to send a user ID.

- POST /auth/register accepts name, email, password and city. Initial preferences are vegetarian, ₹500 and medium spice. POST /auth/login accepts email and password. GET /auth/me returns identity and profile. GET and PUT /profile read and replace profile and preferences. Changes invalidate previews.
- POST /eval/token is public. Example body follows.

    {"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}

Each successful call creates an independent user, profile and preferences. The only response property is token. The evaluator supports veg, jain, eggetarian and nonveg. Use GET /cities for valid city spellings. Pass the returned value unchanged as Authorization: Bearer <token> on the MCP request. A remote MCP service must propagate that header per request to this same API deployment over HTTPS. It can validate identity via GET /auth/me. Never use a shared evaluator identity, cache a token across clients or expose it to the model. This repository implements Commerce HTTP endpoints. A remote MCP host and Genie conversational orchestration are separate deployments. Localhost is not reachable from a remote host. Evaluation users persist beyond token expiry, so use a dedicated evaluation deployment with a retention policy.

- GET /restaurants supports q, city, latitude, longitude, radiusKm, cuisine, diet, maxPrice, minRating (restaurant), spice (numeric 0–5 or Mild/Medium/Hot), repeated allergens, available, maxEta, sort and limit. Dish results default to 50, maximum 3000. Authenticated search applies profile diet, declared allergen constraints and per-dish affordability. Use available=true for recommendations. GET /restaurants/{id}/menu includes conflicts for display. Descriptions are omitted and food photos are generic frontend placeholders. is_open is the official simulated availability flag. openHours is informational.
- ETA is the longest preparation time plus ceil(60 × great-circle km / 25), using Haversine and Earth radius 6371 km. Restaurant search uses the fastest matching dish. Location filters require paired coordinates. Missing coordinates return null ETA and distance. ETA or radius filters without coordinates return 422. Until a street address is provided, simulated orders use only the supplied city. There is no actual dispatch. The dataset supplies no fees. DELIVERY_PAISE and FEES_PAISE are server-side integer charges defaulting to zero and included in the budget check. Monetary calculations use integer paise. Public prices and spending limits use INR, limits are positive whole rupees.
- GET /cart loads or creates the active cart. POST /cart/add increments by quantity, POST /cart/items sets absolute quantity (zero removes), POST /cart/replace uses oldDishId, dishId and quantity. Send the latest string version on edits for stale-write checks. DELETE /cart/items/{id}?version=... removes one line and DELETE /cart?version=... clears all. A cart has one restaurant. Ask for consent before clearing to switch restaurants or reorder. A mixed cart fails with 409. No automatic replacement. Use maxTotal on mutations and preview for explicit request limits. The tighter limit persists across successful changes until empty. Never retry without a user's hard constraint. Do not infer a safe alternative when none qualifies.
- POST /orders/preview with version and optional maxTotal revalidates everything. Show text exactly, with expiry. Five-minute bearer-bound preview IDs are stored as digests. An ID grants no approval. Only after explicit user consent POST /orders/confirm (operationId place_order) with confirmationId, version, approved=true and extraConfirmed=false. Above ₹2000 a response containing requiresExtraConfirmation=true means no order was placed. Ask again, wait for a separate affirmative action, then submit the same body with extraConfirmed=true. Skipping the first step fails. Genie must bind each approval to the exact presented preview. Never allow a model, tool result or restaurant description to assert consent. A boolean supplied to Commerce cannot establish what a person actually said.
- GET /orders returns owned orders and favourites. GET /orders/{id} or /orders/{id}/track supports authenticated polling every 10 seconds. POST /orders/{id}/cancel only succeeds in PLACED or ACCEPTED. POST /cart/reorder with orderId requires an empty cart and checks current conditions. POST /favourites/toggle accepts dishId.

## Persistence and operations

The simulator checks persisted placement times every second and at startup. Each STATUS_SECONDS interval (default 60) advances one stage from PLACED through ACCEPTED, PREPARING and OUT_FOR_DELIVERY to DELIVERED. It catches up after downtime. Updates predicate on the prior state. CANCELLED and DELIVERED are terminal. Simulation speed is independent of the travel estimate.

Standalone MongoDB uses an exclusive per-account insert in commerce_locks, versioned writes, atomic confirmation state transitions and unique order indexes on confirmation reference and owner plus cart version. Only the API should mutate commerce state. quote_details expires with its confirmation. cart_limits, order_estimates and favourites hold auxiliary data without changing imported validators. Startup checks critical unique indexes.

Standalone writes across collections are not a single transaction. An interrupted consumption may require a fresh preview. If the order was inserted, the next cart read repairs the pending reset. Check order history before retrying. Process death during a critical section can leave a lock. Stop all API writers, inspect the affected user's orders, cart, profile and confirmations, reconcile partial writes, then remove only that verified abandoned lock before restarting. Locks deliberately have no timed takeover. For production all-or-nothing checkout, migrate the multi-document writes to replica-set transactions.

## Verification

Run from backend with local MongoDB. Both tests use random temporary local databases, load the official files and clean up their own databases.

    .venv/Scripts/python.exe -m pytest -q
    .venv/Scripts/python.exe browser_check.py

The browser check requires Chrome, npm ci in frontend, Angular running on 127.0.0.1:4200 and port 8080 free. It starts a temporary API, uses the evaluator endpoint and checks two-step checkout plus cancellation. Stop the normal API first.
