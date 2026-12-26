# Twiggy Genie

Food ordering application with an Angular frontend, FastAPI commerce service, MongoDB catalog and a stateless Python MCP server.

## Local setup

1. Install Python 3.11, Node.js 24 and MongoDB. Follow [database setup](database/README.md) to download, validate and import the official dataset. The catalog contains 120 restaurants and 3,000 dishes.
2. Configure and run the [Commerce API](backend/README.md) on port 8080. Swagger is available at /docs.
3. Start the [Angular frontend](frontend/README.md) on port 4200.
4. Run the [remote MCP service](mcp_server/README.md) on port 8001. Its exact endpoint is /mcp. The guide includes HTTPS deployment, token generation, tool discovery and integration tests.

The MCP server uses the existing Commerce API. The conversational model orchestration and frontend chat stream are separate integrations. No credentials, database dumps, virtual environments or generated builds are included.
