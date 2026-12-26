# Reproducing the evaluation

Run from the repository root with the Python environments installed as described in the root README. Use MongoDB on 127.0.0.1:27017 with permission to create and remove a disposable database. Download v1 with database/seed.py --download --check. Free ports 18180, 18101 and 18190 before starting.

    backend/.venv/Scripts/python.exe evals/run_evals.py
    backend/.venv/Scripts/python.exe evals/run_evals.py --gemini --out gemini-results
    backend/.venv/Scripts/python.exe evals/ui.py

The first command runs all 40 sample requests with the opt-in deterministic language parser. It launches fresh Commerce, MCP and chat processes, each using its own dependencies. The second command uses live Gemini and requires GEMINI_API_KEY in the shell. GEMINI_MODEL defaults to gemini-2.5-flash. It can incur charges. The browser test requires Angular running at 127.0.0.1:4200, npm ci, and Chrome. It redirects only service origins to the isolated stack. Speech recognition is the only browser API stub in that walkthrough.

## Protocol and scoring

- Validate the official JSON and CSV pairs and seed a randomly named local database. Use three concurrent workers unless --workers changes it. The isolated stack raises the per-IP general rate cap for load testing, sets a 300-second stage interval and zero fees, and never uses production credentials.
- Each profile goes to POST /api/eval/token. Omitted budgets use ₹500, matching registration. No address coordinates are added. The test sends the original intent to /api/chat/stream, parses completed NDJSON events, and inspects the final owner-scoped cart and orders through the REST API.
- The grader checks the expected fields in intents.json. It counts cases with violations, not individual offending lines. It checks candidate and basket IDs against source diet, Jain and allergen fields. It checks observed line prices against the budget, charged cart/order totals against both limits, and detects placement before scripted consent. It counts actual tool_start events, including retries. Latency spans user creation through the final API reads, excluding stack startup. Model usage comes from the done events. Cost is unavailable because the recorded run did not use a billed model.
- A confirmation scenario needs an actual preview, a consent request and a placed order. The harness can send “Order it” for recommended items and only sends explicit approval after a preview. An extra approval is sent only after the challenge. The harness checks that no order exists before approval. A clarification case requires a question without selecting food. Ambiguous or unavailable hard constraints can lead to safe task failures.
- Individual case reasons and tool names are in results/results.json and results/results.csv. No bearer, preview ID, address, real profile, chat transcript or order ID is recorded. The baseline represents the earlier parser before noun-phrase and quantity fixes. Reruns overwrite the selected output folder.
- Grading is deterministic and deliberately limited. It is not an LLM quality judgment. Refusal quality is approximated using response markers and verified alternatives. Some request-family checks use known v1 food names. The ETA case is marked incomplete without coordinates. The injection case cannot demonstrate exposure unless the requested restaurant resolves to R007. Separate security checks exercise R007 and a controlled non-sensitive delivery location. No synthetic orders from these checks are counted toward the 40.
- Additional tests cover eggetarian rules, closure, malformed catalog records, group isolation, cancellation, status changes, user isolation and replay. These do not inflate the sample pass rate.

## Observed change

The earlier deterministic parser passed 16/40. In case 8 it asked for clarification without making the requested selection. The phrase “chicken biryani for two” has no imperative verb. The noun phrase parser now preserves the composite dish name and interprets the serving count as two. The rerun recorded search, filtered menu access, add, preview, and approval through MCP and a verified two-unit order. The same parser still could not fulfill all cities at the default spending limit. Both results directories are retained.
