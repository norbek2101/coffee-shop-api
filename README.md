# Coffee Shop API

An asynchronous FastAPI user service with SQLite, SQLAlchemy 2, Alembic, Argon2id passwords and rotating JWT refresh tokens. This branch is a standalone implementation with its own database.

## Start with Docker Compose

Use Docker Compose v2 and OpenSSL. Run the secret generation command once per environment. Replacing the key invalidates all tokens.

```sh
git clone --branch users-async-sqlite https://github.com/norbek2101/coffee-shop-api.git
cd coffee-shop-api
(umask 077 && echo "JWT_SECRET=$(openssl rand -hex 32)" > .env)
docker compose up -d --build
docker compose logs -f api
```

The migration container runs once. The API and cleanup worker share the named volume `coffee-data`. Open [Swagger UI](http://127.0.0.1:8000/docs) or [OpenAPI JSON](http://127.0.0.1:8000/openapi.json). Stop with `docker compose down`. The database persists.

## Try the API

1. Submit the following JSON to `POST /auth/signup`. The password must contain 12–128 characters. Names are optional.

   ```json
   {"email":"alex@example.org","password":"sample-only-9c038b","first_name":"Alex"}
   ```

2. Find the verification code next to the returned user ID in the API logs. Send `{"code":"PASTE_CODE"}` to `POST /auth/verify` within 48 hours. This demo simulates email delivery. Anyone who can read the logs can use a pending code.
3. Send only the email and password to `POST /auth/login`. In Swagger, click **Authorize** and paste the access token. For HTTP clients use `Authorization: Bearer <access_token>`.
4. Call `GET /me`. Update your name with `PATCH /users/{id}` and `{"last_name":"Lee"}`. Omitted fields keep their values. Use null to clear a name.
5. Send `{"refresh_token":"PASTE_REFRESH_TOKEN"}` to `POST /auth/refresh`. Replace both stored tokens after each successful refresh. Access tokens last 15 minutes and refresh tokens last seven days.
6. To grant administrator privileges to a verified account, run the following from a trusted terminal. The next request checks the current database role.

   ```sh
   docker compose exec api python -m app.manage promote alex@example.org
   ```

| Route | Access |
| --- | --- |
| POST /auth/signup, /auth/verify, /auth/login, /auth/refresh | Public, with the relevant credentials or code |
| GET /me | Verified user |
| GET /users?offset=0&limit=25 | Admin, maximum 100 rows |
| GET /users/{id} | Admin |
| PATCH /users/{id} | Owner or Admin, names only |
| DELETE /users/{id} | Admin, permanent deletion including refresh sessions |

Duplicate email returns 409. An expired or consumed code returns 400. Invalid credentials or tokens return 401. Insufficient permissions and unverified login return 403. Missing users return 404. Invalid input returns 422.

## Run locally

Use uv and Python 3.13. Generate the same .env file as above. JWT_SECRET must have at least 32 characters. DATABASE_URL defaults to sqlite+aiosqlite:///coffee.db. Local and Compose databases are separate.

```sh
uv sync --frozen --python 3.13
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

In another terminal run `uv run python -m app.manage cleanup --loop`. To promote an account locally run `uv run python -m app.manage promote alex@example.org`.

## Architecture and lifecycle

- `app/main.py` assembles routers, disposes the engine on shutdown and removes raw inputs from validation errors.
- `app/db.py` defines settings, ORM models, foreign key enforcement and a request-scoped async session. UUIDs identify accounts. A database constraint enforces uniqueness after email normalization.
- `app/schemas.py` separates accepted input from public responses. Role, verification state and credentials cannot be changed through profile updates.
- `app/auth.py` handles registration, verification, login, refresh and reusable identity and role dependencies. Password hashing runs in a thread pool. Verification uses a conditional update against a stored code digest.
- `app/security.py` signs and validates tokens. Refresh consumes the old session ID and inserts its replacement in a single transaction. Deleting an account prevents subsequent access with its tokens.
- `app/users.py` handles profiles and administrator operations. Add new domain routers in separate modules and register them in main.
- `app/manage.py` runs maintenance independently of HTTP workers. Every five minutes it deletes unverified accounts aged at least 48 hours and expired refresh sessions. Verification stops at the deadline even between runs. After downtime the next sweep catches up. For Celery deployments, schedule a Celery Beat task every 300 seconds to run `python -m app.manage cleanup` once instead of running the loop.
- `migrations/` tracks the database schema. After model changes generate a revision with `uv run alembic revision --autogenerate -m "Describe change"`, review the SQL operations and run migrations before deploying API workers.

## Checks

```sh
uv run ruff check
uv run ruff format --check
uv run pytest -q
uv run alembic check
```

Tests apply migrations to a temporary SQLite database. The Alembic check uses the configured, migrated database.

## Before public deployment

Replace console codes with an email provider and a transactional outbox. Restrict log access, configure TLS and request throttling at the gateway, inject a random signing key through a secret manager, monitor cleanup failures and test backup restoration. SQLite is intended for a single host. For multiple hosts move to PostgreSQL, replace the SQLite connection hook and driver, and validate migrations and concurrent writes against PostgreSQL.
