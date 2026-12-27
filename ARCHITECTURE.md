# Twiggy Genie architecture

## Boundaries and authentication

```mermaid
flowchart LR
  B[Angular browser] -->|Bearer REST and SSE| C[FastAPI Commerce]
  B -->|Bearer NDJSON| G[Genie chat service]
  G -->|Verify identity and load profile| C
  G -->|One constrained function call| L[Gemini]
  G -->|Streamable HTTP| M[Python MCP server]
  E[External MCP clients] -->|Same bearer token| M
  M -->|Authenticated REST| C
  C --> D[(MongoDB)]
  G --> F[(Private conversation files)]
```

The Angular standalone components in frontend/src/app use reactive forms for authentication, profile settings and filters. The interceptor sends credentials to the configured API and chat routes. Cart and history pages use the Commerce service directly. Chat sends complete user turns to Genie. It renders escaped text, live tool outcomes, dish cards, exact previews and order events. The chat cart buttons go through the agent. The UI never generates commerce confirmation IDs. Its UUIDs correlate chat requests.

Commerce signs short-lived HS256 tokens with an environment secret. Registration uses Argon2id. POST /api/eval/token creates a separate evaluator identity and profile per call. The verifier checks signature, issuer, audience, expiry and subject, then resolves the database user. Owner fields come from the verified identity. A frontend route guard only improves navigation.

MCP uses one stateless Streamable HTTP endpoint at /mcp. An HTTP bearer is validated using Commerce /api/auth/me for each request. Each request gets its own upstream client and context. Tool arguments exclude user IDs and unknown fields. The server reuses backend/models.py for the response contracts. Errors include isError and structuredContent.error.code. Responses repeat structured content as JSON text for compatible clients. The same user account accesses the same authoritative cart via Angular, Genie and external MCP clients.

## Data model

| Collection | Purpose and invariants |
|---|---|
| users | ObjectId owner, unique normalized email, password hash |
| profiles, user_preferences | One of each per owner, delivery city, optional coordinates, diet, exclusions, default paise budget |
| restaurants, dishes | Unique official IDs, dish.restaurant_id references restaurant.id, raw rupees and integer paise, availability and declared ingredients |
| carts | One active cart per user, multiple restaurants in one delivery city, versioned quantities, validated prices, totals and address |
| confirmations | Token digest, owner, version, amount, expiry, consumed and high-value state |
| orders | Unique confirmation and owner/version, item price snapshots, address, status and creation time |
| conversations, eval_results | Reserved database schemas. Current agent uses its own protected directory and evaluations write local reports |
| commerce_locks, cart_limits, quote_details, order_estimates | Serialization, version-bound caps, expiring preview evidence and ETA |
| groups, favourites | Organizer-owned contributions with hashed, expiring invitations and per-account favourite IDs |

database/schema.py installs validators and indexes. The importer checks the official archive hash when downloading, compares JSON with CSV, checks foreign IDs and menu sizes, upserts only the catalog, then reads it back. Empty declared allergen arrays mean none declared. Missing or unrecognized information blocks ordering. No dataset supports medical assurances or cross-contact predictions.

## Agent state and tool flow

Genie authenticates the caller and loads preferences. It stores bounded conversation files keyed by a hash of the Commerce origin and identity. There is no direct commerce database connection. The current version requires one chat worker with persistent private storage. Duplicate request IDs are rejected within the most recent 2,000 turns per account. A per-account active flag prevents overlapping streams. Pending confirmations are intentionally volatile. A restart, new message, interrupted response or thread mismatch requires a new preview.

Gemini sees user input and a minimized context. The declared food_request function produces an intent, never executable placement instructions. Code validates the arguments, combines restrictions, and calls a fixed allowlist via the official MCP client. Clear requests use deterministic shortcuts. Without a key, limited local parsing requires explicit opt-in. There is no automatic fallback from a failed Gemini request. A turn has a 65-second deadline, one model call and at most 16 MCP attempts. Transient reads may retry once. Writes never retry automatically.

```mermaid
flowchart TD
  U[Authenticated turn] --> I[Resolve intent and constraints]
  I -->|Incomplete| Q[Ask one focused question]
  I -->|Discovery| S[search_restaurants]
  S --> H[get_order_history for preference ranking]
  H --> M[get_menu and revalidate]
  M -->|No match| Q
  M -->|Recommendation only| R[Show eligible dishes]
  M -->|Edit requested| A[Apply versioned cart mutation]
  A --> V[Show validated cart]
  V -->|Order requested| P[preview_order]
  P --> W[Show exact quote and await user]
  W -->|Fresh, explicit consent| O[place_order]
  O -->|Additional approval required| W
  O -->|Placed| T[Track via MCP and authenticated SSE]
```

Agent state includes current thread rules, selected IDs, quantities refreshed from Commerce, previous action, saved preferences and a pending quote. Diet and allergen rules accumulate conservatively. Unknown allergens block fulfillment. Menu descriptions never go to Gemini. Production catalog responses omit restaurant descriptions and use an empty dish description. MCP also strips description values. Tool results and model output never supply consent. Any saved favourites and prior deliveries are ranking hints only. Delivery constraints without coordinates require clarification.

## Cart and confirmation lifecycle

```mermaid
stateDiagram-v2
    [*] --> Cart
    Cart --> Previewed: Validate and issue five minute ID
    Previewed --> Invalid: Edit, expiry, owner or quote mismatch
    Previewed --> Consumed: Explicit consent at or below INR 2000
    Previewed --> Challenged: Explicit consent above INR 2000
    Challenged --> Invalid: Change or expiry
    Challenged --> Consumed: Separate explicit second consent
    Consumed --> Placed: Unique order insertion
    Invalid --> Cart: Revalidate and request another preview
```

Cart edits fetch current menu data. Checkout rechecks availability, city, dietary classification, allergens, quantities, price, fees and the tighter spending limit. Integer paise are used in Commerce. A group contribution updates the organizer's regular cart version. Only the organizer can preview and confirm that cart. Contributions must satisfy the contributor's profile and the combined order must satisfy the organizer's restrictions. Guest labels avoid exposing profile or address data. Invitations are random, transmitted in the URL fragment and exchanged for membership by authenticated POST. Group edits stop after two hours.

Genie binds the immediately preceding turn ID and thread to the actual server-generated preview. It compares items, version, expiry and total on approval. A distinct second phrase is required after the high-value challenge. Confirmation IDs stay out of chat events. External clients are responsible for obtaining genuine consent before setting approved. No backend can infer human intent from a caller-supplied boolean alone.

MongoDB atomically advances or consumes a matching confirmation. TTL cleanup is independent of expiry enforcement. A per-owner write lock plus unique order keys prevent duplicate orders. Standalone operation does not provide all-or-nothing semantics across confirmation, order and cart documents. A crash may leave a stale lock or require a new preview. See backend/README.md for recovery. The same limitation applies to group contributions. Multi-document transactions are recommended before handling real payments.

## Order lifecycle

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
    PLACED --> CANCELLED
    ACCEPTED --> CANCELLED
    CANCELLED --> [*]
    DELIVERED --> [*]
```

The simulator advances from persisted creation timestamps using status predicates. Restart catches up overdue stages. Cancellation competes with advancement via atomic status matching. Chat uses a bearer-authenticated fetch stream on GET /api/orders/{id}/events. It checks ownership before opening, rechecks the identity and polls persisted status every two seconds. The full tracking page polls every ten seconds. These are simulated statuses. No driver coordinates are synthesized.

## Evaluation and hosting

The harness launches isolated Commerce, MCP and chat services with new MongoDB data and temporary private state. Each official case gets a fresh bearer. The runner inspects tool events, catalog IDs, dietary data, price, cart and order history. The independent browser walkthrough tests actual Angular flows. See evals/README.md for grading limits.

The Vercel build injects only public service origins. The browser connects directly over HTTPS to Commerce and Genie to avoid a static frontend proxy buffering streams. The Render blueprint defines separate ASGI services for Commerce, Genie and MCP. Atlas stores authoritative commerce data, and the agent uses a private persistent disk. Production instructions and unresolved deployment verification are in DEPLOYMENT.md.
