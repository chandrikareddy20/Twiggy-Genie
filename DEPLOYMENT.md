# Deployment and submission runbook

## Eligibility gate

GitHub reported the existing [public repository](https://github.com/chandrikareddy20/Twiggy-Genie) was created **2026-12-26 06:39:45 UTC**. The organizer announced that the brief was available on December 21, before repository creation. The [published round schedule](https://acciojob.com/aiopen) lists December 21–27. The creation date satisfies the announced timing. Confirm that the submission form has no additional eligibility conditions.

## MongoDB Atlas

1. Provision a dedicated Atlas deployment for the application. Restrict network access to the setup workstation and hosting egress addresses. Use TLS. Store credentials only in secret managers or ignored environment files. Separate the setup identity from the runtime database user.
2. On the setup computer set MONGODB_URI and MONGODB_DB in the shell. Run the following with backend dependencies installed.

       backend/.venv/Scripts/python.exe database/seed.py --download --check
       backend/.venv/Scripts/python.exe database/seed.py --setup
       backend/.venv/Scripts/python.exe database/seed.py

3. Verify counts and the zero-change second seed. Startup checks unique indexes and creates service-specific indexes. Grant the app the required index creation privilege or arrange migrations before restricting permissions. The application does not automatically use multi-document transactions when switched to Atlas.

## Render services

Review the [Render web services guide](https://render.com/docs/web-services) and [Blueprint specification](https://render.com/docs/blueprint-spec). The included render.yaml is a proposed deployment configuration. Provisioning may cost money, particularly the single agent instance and persistent disk. It has not been applied to a cloud account.

- Deploy from the repository root. All three services use separate Python environments with ASGI workers bound to the provider port. Keep shared imports from database and backend accessible. Configure Atlas before bringing Commerce online. Do not expose MongoDB through the application proxy.
- Commerce requires MONGODB_URI, MONGODB_DB, a persistent strong JWT_SECRET and CORS_ORIGINS containing the exact HTTPS frontend origin. Do not rotate the signing key on restart. Optional settings include STATUS_SECONDS, EVAL_PER_MINUTE, API_PER_MINUTE, DELIVERY_PAISE and FEES_PAISE. Set upstream limits for multiple worker IPs. GET /api/health checks storage and catalog presence.
- MCP requires COMMERCE_URL ending /api, MCP_HOSTS equal to its public host without scheme, and an allowlist of trusted MCP_ORIGINS. Only GET /health is unauthenticated for liveness. Preserve the path /mcp at the edge. Disable proxy caching and do not strip Authorization or MCP request headers.
- Genie requires COMMERCE_URL, MCP_URL ending /mcp, GEMINI_API_KEY, GEMINI_MODEL, CHAT_ORIGINS and persistent GENIE_STATE_DIR. Keep one worker, restrict directory permissions and leave GENIE_LOCAL_MODE disabled. GET /api/chat/health indicates planner configuration, not successful billing or inference. Check model access separately.
- Run the services on HTTPS, disable body/header logging, and configure proxy timeouts for long requests. Monitor SSE, NDJSON and Streamable HTTP on the actual host. The app sends no-store and streaming headers. To test network buffering, observe several distinct chunks while a request is still active. Use an always-on instance if the order simulator must update while idle. It catches up from persisted timestamps on restart.

## Vercel

Use frontend as project root and Node 24. Set COMMERCE_ORIGIN and GENIE_ORIGIN to the two public HTTPS origins without path prefixes. Only these public values enter the client. frontend/vercel.json runs configure.mjs in the deployment checkout, builds the Angular SPA, and publishes dist/frontend/browser with a fallback for client routing. [Vercel rewrite documentation](https://vercel.com/docs/rewrites). Browser streams connect directly to the ASGI origins. Update both CORS allowlists after assigning the final frontend domain. Verify sign-in, deep linking to /genie, microphone permissions, and the authenticated order event stream.

## Post-deployment acceptance

Set the three public service origins in your shell. The following command provisions one isolated test user and checks the exact token path, HTTPS route, unauthenticated rejection, nested paths, tool discovery, typed schemas, current cart and user chat history.

    mcp_server/.venv/Scripts/python.exe evals/verify_public.py $env:COMMERCE_ORIGIN $env:MCP_ORIGIN $env:GENIE_ORIGIN

Verify the provider certificate using normal client trust. Never disable TLS verification. Run the README demo, verify live Gemini token usage and a status stream, then perform the same negative checks with a second user's token. Record actual public URLs and provider logs with all sensitive data removed. The public probe is intentionally read-only after creating the evaluator. Run destructive or race tests only in the isolated stack.

## Submission checklist

- Check repository eligibility and public access from an unsigned browser. Push only reviewed tracked files to an eligible remote.
- Confirm no real .env files, keys, chat state, database dumps, invitation URLs or service tokens are in Git history.
- Submit the exact commit, website, Commerce base, /api/eval/token and /mcp URLs. Supply a token generation procedure, never a live secret.
- Include README.md, ARCHITECTURE.md, COMPLIANCE.md, actual screenshots, setup instructions, baseline and rerun reports. Disclose the planner mode and all unverified features.
- Do not mark public acceptance complete until a remote client has authenticated through the public gateway.
