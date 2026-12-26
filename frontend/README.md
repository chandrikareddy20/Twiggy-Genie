# Twiggy Genie

Angular 20 standalone SPA. From frontend with Node 24 and npm installed, run

    npm ci
    npm start -- --host 127.0.0.1

Open http://127.0.0.1:4200. Run npm run build for dist/frontend/browser. Serve over HTTPS with an index.html fallback for client routes. Development uses src/app/environment.development.ts (http://localhost:8080/api). Production uses src/app/environment.ts (/api). The development server requires a backend permitting the frontend origin, Authorization, Content-Type and GET/POST/PUT through CORS. Use Chrome with microphone permission for voice input. Speech recognition depends on browser support and may use a browser vendor service.

Run node smoke.mjs with the development server running and Google Chrome installed. This browser test intercepts HTTP requests in an isolated browser only. No fixtures or test authentication are bundled. Local food photographs are from Unsplash (images.unsplash.com). Restaurant and dish imagery comes from the catalog.

## Backend contract

See ../backend/README.md and the running /docs for the Commerce API. The chat routes below describe the separate Genie service contract. ETA is nullable when coordinates are unavailable. All routes are relative to the environment API URL. Shapes are defined in src/app/models.ts. Return JSON, INR numeric amounts, ETA in minutes, ISO 8601 timestamps and opaque string IDs. Errors should return a safe user-facing message field. Use 401 for expired authentication, 409 for stale versions or availability changes, 410 for expired confirmations and 422 for validation failures. The server must enforce authentication and resource ownership independently of client guards.

- POST /auth/register accepts name, email, password, city. Return 204.
- POST /auth/login accepts email, password. Return {token} containing a JWT. Remember me uses localStorage, otherwise sessionStorage. Logout clears browser credentials. Use short token lifetimes and a strict deployment CSP.
- GET /cities returns string[] from the authoritative dataset. Public.
- GET /profile returns Profile including defaults for a new account. PUT /profile accepts Profile and returns the saved Profile. Allow null coordinates. Revalidate cart and invalidate outstanding confirmations when preferences change.
- GET /restaurants returns Catalog. Public and personalized with bearer auth. Query keys q, view (featured, restaurants, home), cuisine, diet, spice, maxPrice, minRating, maxEta, sort (Rating, Fastest, Lowest price). Ignore empty filters. Return empty arrays for absent sections.
- GET /restaurants/{id}/menu returns {restaurant,dishes}. Public. Include personalized warnings for authenticated users, including egg and allergy conflicts.
- GET /cart returns Cart. POST /cart/items accepts {dishId,quantity,version} with absolute quantity, zero to remove. Return updated Cart. Check current stock, opening hours, diet, declared allergens, budget and fees. Reject stale writes. Cart.errors lists blocking failures.
- POST /cart/reorder accepts {orderId}. Rebuild a cart using current prices and fresh dietary, allergy, availability and budget checks. Return Cart with validation results. Never submit an order here.
- POST /orders/preview accepts {version}. Return Preview with exact display text, line items, address, total, ETA, server-issued confirmationId and expiresAt. Bind it to the authenticated account, current validated cart, profile and quote. Do not place an order.
- POST /orders/confirm accepts {confirmationId,version,approved:true,extraConfirmed}. Return Order or {requiresExtraConfirmation:true} above INR 2000 on the first action. Atomically recheck constraints, expiry, ownership and unchanged quote. Require extraConfirmed above INR 2000. Enforce single use and idempotency. Invalidate previews after changes. Cancel preview discards it locally. Server previews must expire.
- GET /orders returns {orders: Order[], favourites: Dish[]}. POST /favourites/toggle accepts {dishId}, returns Dish[].
- GET /orders/{id} returns Order. Polling interval is 10 seconds. Status is PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED or CANCELLED. POST /orders/{id}/cancel returns Order after validating cancellation eligibility.
- GET /chat returns Thread[] with messages, newest thread first.
- POST /chat/stream accepts {threadId: string|null, message: string}. Maintain conversation context on the server. Stream newline-delimited JSON as application/x-ndjson, flushing each line with proxy buffering disabled. Persist messages and stop generation on disconnect. Supported events follow.

    {"type":"thread","id":"..."}
    {"type":"tool","label":"Searching restaurants"}
    {"type":"delta","text":"Here are some options."}
    {"type":"dishes","items":[]}
    {"type":"preview_requested"}
    {"type":"error","message":"Restaurant closed"}

Send tool labels for real menu, diet, allergen, ETA, cart and preview operations only. Items are Dish[]. Resolve follow-ups such as quantity changes and replacements against the thread and validated server cart. Commit cart changes before stream completion. The client refetches the cart and requests a fresh server preview on preview_requested. Chat must never submit orders, issue synthetic confirmation IDs or ask for confirmation before the preview. Even explicit chat intent directs users to the preview controls. Only the separate confirmation endpoint may submit orders.

