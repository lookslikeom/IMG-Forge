# Forge core services and MCP

This guide starts a local Forge installation from a fresh checkout and demonstrates a mentor reading and changing a task. The full feature roadmap is in the [proposal](proposal.md). The [MCP setup page](../services/ai/setup.html) runs locally in a browser.

## What runs

| Service | Local address | Responsibility |
| --- | --- | --- |
| Identity | HTTP 8081 and gRPC 9091 | Owns members, signing keys, platform grants and personal tokens |
| Tracker | gRPC 9092 | Owns projects, membership, tasks, comments, handoffs and history |
| Gateway | HTTP 3000 | Routes task requests to Tracker and forwards Streamable HTTP at `/mcp` |
| AI/MCP | HTTP 3001 | Uses the official MCP SDK and records tool outcomes in its audit database |
| RabbitMQ | AMQP 5672 | Routes member and task events through `forge.events` |

The Gateway is the client entry point. The internal services bind to loopback for local use. Keep those ports private. A remote deployment needs HTTPS at the public edge and authenticated, encrypted service connections.

## Prepare a fresh local installation

Use JDK 21, Python 3.12 or newer, Node.js 22 or newer, PostgreSQL 15 or newer, RabbitMQ and OpenSSL. Start PostgreSQL and RabbitMQ first. The commands below assume local PostgreSQL access using your operating-system account and a local RabbitMQ broker. Use a clean development environment with three new databases.

```sh
createdb identity_db
createdb tracker_db
createdb agentlog_db
umask 077
mkdir -p "$HOME/.local/share/img-forge/identity"
export IDENTITY_SIGNING_PRIVATE_KEY="$HOME/.local/share/img-forge/identity/signing-private.pem"
test -f "$IDENTITY_SIGNING_PRIVATE_KEY" || openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$IDENTITY_SIGNING_PRIVATE_KEY"
```

Never commit the key or a PAT. Identity uses the path above by default. For a custom database, set `IDENTITY_DB_HOST`, `IDENTITY_DB_PORT`, `IDENTITY_DB_USER`, `IDENTITY_DB_PASSWORD` and `IDENTITY_DB_NAME`. Tracker uses the corresponding `TRACKER_DB_*` settings. The AI service accepts `AGENTLOG_DATABASE_URL` or standard PostgreSQL environment variables. For a custom broker, use `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_USER`, `RABBITMQ_PASSWORD` in Identity and `RABBITMQ_URL` in Tracker.

From the repository root, prepare each service.

```sh
cd services/identity
./gradlew bootJar
java -jar build/libs/identity-0.0.1-SNAPSHOT.jar --spring.profiles.active=seed-members --spring.main.web-application-type=none
cd ../tracker
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_tracker
cd ../ai
npm ci
npm run build
cd ../gateway
npm ci
npm run build
```

The applied Flyway migrations are immutable. `V1__create_members.sql` creates the member records and unique account identifiers. `V2__create_outbox.sql` creates the pending-event store and its index. `V3__personal_tokens.sql` adds platform grants and personal token digests. Identity applies these migrations at startup.

## Start the services

Run each line in a separate terminal from the repository root. Start Identity first and wait for its gRPC listener.

```sh
cd services/identity && java -jar build/libs/identity-0.0.1-SNAPSHOT.jar
cd services/tracker && .venv/bin/python manage.py run_grpc
cd services/tracker && .venv/bin/python manage.py consume_member_events
cd services/tracker && .venv/bin/python manage.py publish_task_events
cd services/ai && npm start
cd services/gateway && npm start
```

The optional direct Tracker HTTP interface runs with `manage.py runserver 127.0.0.1:8000`. The Gateway uses Tracker’s gRPC interface. Confirm the Gateway and Identity endpoints at `http://127.0.0.1:3000/health` and `http://127.0.0.1:8081/health`.

## Prepare the mentor demonstration

The sample accounts have stable IDs. Use the project and member IDs you want for other installations. The following commands require Identity to be running.

```sh
cd services/tracker
.venv/bin/python manage.py set_project_member CHK 550e8400-e29b-41d4-a716-446655440002 Mentor
.venv/bin/python manage.py set_project_member CHK 550e8400-e29b-41d4-a716-446655440001 Developer
.venv/bin/python manage.py list_project_members CHK
cd ../identity
export FORGE_MENTOR_PAT_FILE="$HOME/.local/share/img-forge/mentor.pat"
java -jar build/libs/identity-0.0.1-SNAPSHOT.jar --spring.profiles.active=manage-pat --action=create --member-id=550e8400-e29b-41d4-a716-446655440002 --scopes=tasks:read,tasks:write --days=1 --token-file="$FORGE_MENTOR_PAT_FILE"
```

The local operator command creates a new file with owner-only permissions and refuses to overwrite an existing one. Identity stores the digest, expiry and scopes. The MCP service exchanges the PAT on every HTTP request. Tracker verifies the signed grant, checks the scope and checks the project role. The operator command is the pre-frontend way to issue tokens.

Open [setup.html](../services/ai/setup.html) locally for the command and configuration. For a project configuration that references the environment variable, set `FORGE_MCP_PAT` from the private file in the shell that launches Claude Code. The following alternative registers the HTTP server through the CLI. Treat the client configuration as sensitive.

```sh
export FORGE_MCP_PAT="$(cat "$FORGE_MENTOR_PAT_FILE")"
claude mcp add --transport http forge http://127.0.0.1:3000/mcp --header "Authorization: Bearer $FORGE_MCP_PAT"
claude mcp list
```

Try these instructions in the assistant.

1. List the projects I manage. Read CHK-142 and show its acceptance criteria and current version.
2. Create a Chore in CHK named “Check the task workflow”. Read it back and show its key.
3. Hand the new task to member `550e8400-e29b-41d4-a716-446655440001` with the note “Check the task workflow”. Use the version from the read.
4. Move the task to Todo and set High priority. Use its latest version. Add a public comment and read the timeline.

The `get_task` tool returns the stored task, comments, timeline and any linked PR. The `review_task` prompt accepts the task UUID and gathers review context. The project may have no linked PR yet. See [GitHub review](github-review.md) for CI and Gemini integration.

To revoke the demonstration PAT, use the same member and private file.

```sh
java -jar build/libs/identity-0.0.1-SNAPSHOT.jar --spring.profiles.active=manage-pat --action=revoke --member-id=550e8400-e29b-41d4-a716-446655440002 --token-file="$FORGE_MENTOR_PAT_FILE"
```

## Verification

### Claude Desktop

Claude Desktop connected to Forge through a local MCP adapter. Desktop sends tool calls to the adapter over standard input and output. The adapter reads the mentor PAT from a private file and forwards the calls over Streamable HTTP to the Gateway at `http://127.0.0.1:3000/mcp`.

The desktop test listed Forge’s tools and ran three successful `get_task` calls as the Chakra mentor. The Claude Desktop server log showed the calls, and the corresponding rows in the `mcp_call` table in `agentlog_db` recorded `ok` for the mentor’s UUID. The audit table stores the tool and outcome without the task key or credential.

To check a read from a connected desktop client, ask Claude to use Forge’s `get_task` tool to show the handoff note for an assigned task. Then check the most recent calls in the audit database. The example uses the seeded mentor’s UUID.

```sql
SELECT tool, result, correlation_id
FROM mcp_call
WHERE caller_id = '550e8400-e29b-41d4-a716-446655440002'
ORDER BY recorded_at DESC
LIMIT 3;
```

The SDK integration test below covers task creation, handoff, updates and comments separately.

### Service tests

Run `manage.py check` and `manage.py makemigrations --check --dry-run` in the Tracker environment. For the crash-recovery integration test, use `FORGE_EVENT_TEST=1 .venv/bin/python manage.py test` with a running local broker and permission to create a test database. The test uses an isolated queue and database.

The [MCP integration test](../services/ai/tests/mentor.test.mjs) uses the official SDK client on the Gateway. It creates a new task in the selected project. Run it against a development project with a mentor, a read-only mentor credential and a developer credential. Generate separate PAT files with the command above, varying the scope and member. Supply their file paths through `FORGE_MENTOR_PAT_FILE`, `FORGE_READ_PAT_FILE` and `FORGE_DEVELOPER_PAT_FILE`. Set `FORGE_TEST_PROJECT` to the project key and `FORGE_TEST_DEVELOPER` to the developer UUID. Run `FORGE_MCP_TEST=1 npm test` in `services/ai`. The live tests are opt-in.

The Tracker outbox publisher routes task events to durable queues for their future consumers. Identity’s profile publisher and Tracker’s member consumer already exchange `member.updated`. A cold profile lookup uses Identity over gRPC and stores the result in Tracker’s cache. Audit records contain the caller, tool, outcome and correlation ID.

## Current boundaries

This checkpoint supports the local mentor workflow, including all nine tools. The settings UI, Channel i login, email verification, Chat, automated agents, CI and AI review are separate work. The setup page is local. Project listings currently report active projects. The implemented member event is `member.updated`; deactivation and graduation cascades remain open. The current internal connections are for local development.


## GitHub review worker (G07)

Configure the installed GitHub App in the shell that runs the review worker. Keep the downloaded PEM outside the Git repository; never commit or paste its contents.

```sh
export GITHUB_APP_ID="YOUR_APP_ID"
export GITHUB_APP_PRIVATE_KEY_PATH="$HOME/path/to/your-app.private-key.pem"
cd services/tracker
.venv/bin/python manage.py migrate
# Run each worker in its own terminal with the appropriate environment:
.venv/bin/python manage.py consume_github_events
.venv/bin/python manage.py publish_task_events
.venv/bin/python manage.py consume_review_events
```

The Gateway also needs a reachable webhook URL and matching `GITHUB_WEBHOOK_SECRET`; the project must have its GitHub repository configured and the App installed there with pull requests read/write permission. Start with a disposable task and draft PR. The review worker uses the latest Tracker task and PR link, then requests a fresh installation token on demand. It never stores the token or PEM in the database. A successful operation is acknowledged only after its processed-event marker has been stored. The local PR state is still updated by GitHub webhooks, not by an optimistic write.

If an API or database operation fails, the review worker stops without acknowledging the delivery. Resolve the configuration/API issue and restart it, allowing RabbitMQ to redeliver. Run one review worker for this checkpoint. CI and Gemini review setup is documented in [GitHub review](github-review.md). GitHub PR approval and merging remain human decisions.
