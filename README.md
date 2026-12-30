# Coffee Shop API

An asynchronous user management service built with FastAPI, PostgreSQL 16, SQLAlchemy 2, Redis and Celery. The API uses bearer JWTs, single-use refresh sessions, email verification and role-based access control.

## Start locally

Install Docker with Compose v2 and OpenSSL. The commands below create a fresh development environment. Keep the generated secrets stable across restarts.

```sh
git clone --branch feature/users-clean-architecture https://github.com/norbek2101/coffee-shop-api.git
cd coffee-shop-api
umask 077
if [ ! -f .env ]; then
  printf 'JWT_SECRET=%s\nPOSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 24)" > .env
fi
docker compose up -d --build
docker compose ps
docker compose logs -f worker
```

Open [Swagger UI](http://127.0.0.1:8001/docs) or [OpenAPI JSON](http://127.0.0.1:8001/openapi.json). The API binds to loopback on port 8001. Set API_PORT to change the host port. PostgreSQL and Redis are internal services. The migration container runs Alembic before the API, worker and scheduler start. Stop the stack with `docker compose down`. PostgreSQL data persists in a named volume.

**Upgrade scope.** This branch uses its own Compose project and a fresh UUID-based schema. The first migration targets an empty database. Existing integer IDs, bcrypt hashes and old JWTs from the original project are incompatible. Keep the old database separate. A live upgrade requires a dedicated data migration and a credential transition plan.

## Walk through the API

1. Send the following body to `POST /auth/signup`. Passwords accept 8–128 characters. Names are optional and email addresses are normalized to lowercase.

   ```json
   {"email":"alex@example.org","password":"demo-only-password-23","first_name":"Alex"}
   ```

2. Copy the returned access token into **Authorize** in Swagger. HTTP clients send `Authorization: Bearer <access_token>`. Open `GET /me` and note the UUID and pending status.
3. Find the six-digit code in the **worker** logs. Submit `{"code":"012345"}` to `POST /auth/verify` using the actual code, including any leading zeros. A successful request returns 204. Read `GET /me` again.
4. Send `{"last_name":"Lee"}` to `PATCH /users/{id}`. Omitted fields retain their values. Explicit null clears a name. Email, role, credentials and verification state are excluded from this endpoint.
5. To grant admin access to this verified account, run `docker compose exec api python -m app.manage alex@example.org` from a trusted terminal. Use the same token to request `GET /users`. The service reads the current role on every authenticated request.
6. Use `POST /auth/login` with only email and password to sign in again. Send `{"refresh_token":"<refresh_token>"}` to `POST /auth/refresh`. Store both replacement tokens. The previous refresh token is consumed.

| Route | Access and behavior |
| --- | --- |
| POST /auth/signup | Public. Returns 201 and a token pair for a pending account |
| POST /auth/login | Correct credentials, including pending accounts within 48 hours |
| POST /auth/refresh | Valid unused refresh token |
| POST /auth/verify | Pending account, five attempts per code |
| POST /auth/resend-verification | Pending account, one request per minute |
| GET /me | Current account, including pending users |
| GET /users | Verified admin, offset 0 and limit 25 by default, maximum 100 |
| GET /users/{id} | Verified admin |
| PATCH /users/{id} | Verified owner or verified admin, names only |
| DELETE /users/{id} | Verified admin, permanent deletion and cascading session and mail removal |

Status codes include 400 for invalid verification, 401 for credentials or token errors, 403 for access denial, 404 for missing users, 409 for duplicate email, 422 for malformed input and 429 for early resend.

## Architecture

```mermaid
flowchart TD
    HTTP[FastAPI routes and dependencies] --> UC[Application use cases]
    Tasks[Celery tasks and admin CLI] --> UC
    UC --> Domain[User entity and policies]
    UC --> Ports[Application protocols]
    DB[SQLAlchemy repositories and Unit of Work] -. implements .-> Ports
    Mail[SMTP and console adapters] -. implements .-> Ports
    Security[Argon2, JWT and code adapters] -. implements .-> Ports
    DB --> PG[(PostgreSQL)]
```

| Responsibility | Implementation | Evidence |
| --- | --- | --- |
| Persistence | [Repository contracts](app/application/ports.py) and [PostgreSQL adapters](app/infrastructure/repositories.py) map ORM rows to immutable domain users. Queries stay in repositories. | [Import and database boundary tests](tests/unit/test_boundaries.py) |
| Transaction ownership | [Unit of Work](app/infrastructure/uow.py) uses one SQLAlchemy session per transaction. Normal exit commits and exceptions roll back. | [Registration and rotation rollback tests](tests/integration/test_postgres.py) |
| Notifications | [Application jobs](app/application/jobs.py) depend on a notifier protocol. [Adapters](app/infrastructure/notifications.py) implement SMTP and local console delivery. | [SMTP tests](tests/unit/test_notifications.py) and [retry tests](tests/unit/test_rules.py) |
| Authentication and authorization | [HTTP dependencies](app/api/dependencies.py) extract credentials. [Auth](app/application/auth.py) resolves identities through a token provider and repository. [Profiles](app/application/profiles.py) enforce [domain policies](app/domain/users.py) even outside HTTP. | [Database-free policy tests](tests/unit/test_rules.py) and [HTTP tests](tests/integration/test_postgres.py) |

[Bootstrap](app/bootstrap.py) wires concrete adapters into use cases. [The HTTP entry point](app/main.py) maps application errors to status codes and filters validation responses. Domain and application modules use only the Python standard library and inward imports. To add an integration, implement the matching protocol and wire it in bootstrap.

### Transaction boundaries

- Registration stores the user, an encrypted delivery request and the initial refresh session together. PostgreSQL enforces email uniqueness under concurrent registration. Password hashing runs off the event loop, outside the write transaction.
- Login reads the password hash, releases the connection during Argon2 verification, then locks and rechecks the account before writing a session.
- Rotation checks token type, issuer, audience and expiry. The transaction consumes the old session and stores its replacement. A failed replacement rolls back consumption. Access tokens last 15 minutes and refresh tokens last seven days.
- Verification locks the user row. A wrong attempt commits its counter before the service reports an error. A correct code clears the challenge and any pending delivery. Codes expire after 24 hours or at the 48-hour registration deadline, whichever comes first. Resending never extends the account deadline.
- Celery Beat schedules delivery every five seconds through Redis. Workers lock one due outbox row at a time with PostgreSQL SKIP LOCKED. Failed attempts use exponential backoff up to one hour. Delivery is at least once. A crash after SMTP acceptance can cause a duplicate email. The worker holds the row lock during SMTP delivery. At higher throughput use short claim leases and provider idempotency keys.
- Every five minutes the worker deletes expired refresh sessions and removes pending users aged at least 48 hours with a conditional DELETE. Authentication rejects expired registrations even between sweeps.

## Development and tests

Use Python 3.13 and uv. Run the following from the project root after generating .env. The test database uses a separate Compose project and a temporary filesystem. The integration suite expects a dedicated database named coffee_test. It creates users and exercises bulk cleanup.

```sh
uv sync --frozen
uv run ruff check
uv run ruff format --check
uv run pytest tests/unit -q
docker compose -p coffee-check -f docker-compose.test.yml up -d --wait
export TEST_DATABASE_URL=postgresql+asyncpg://postgres:testing@127.0.0.1:55439/coffee_test
DATABASE_URL="$TEST_DATABASE_URL" uv run alembic upgrade head
DATABASE_URL="$TEST_DATABASE_URL" uv run alembic check
uv run pytest -q
docker compose -p coffee-check -f docker-compose.test.yml down
```

Without TEST_DATABASE_URL the integration suite skips. CI runs both suites on PostgreSQL. No live email account is required. To change the schema, update [ORM models](app/infrastructure/models.py), generate and review an Alembic revision against a migrated development database, and deploy migrations before application workers.

## Deployment settings

See [.env.example](.env.example). Set ENVIRONMENT=production and NOTIFIER=smtp for live delivery. Supply SMTP_HOST, SMTP_PORT (465 by default), SMTP_USERNAME, SMTP_PASSWORD and SMTP_SENDER. The adapter uses implicit TLS. Production configuration rejects console delivery. Local console logs contain usable codes and must remain private.

Use a secret manager for the random signing secret and a URL-safe PostgreSQL password. JWT_SECRET also derives independent keys for code verification and outbox encryption. Drain pending mail before replacing it. Rotation invalidates tokens and pending codes. Terminate HTTPS and limit authentication traffic at the gateway. Run one Beat scheduler and monitor worker failures, delivery delays and database backups.
