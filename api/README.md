# API

FastAPI back end on PostgreSQL (with the pgvector extension), SQLAlchemy async models and one Alembic baseline migration.

## Run it locally

1. Create a disposable PostgreSQL database and enable `pgvector`.
2. Copy `.env.example` to `.env` and fill in at least `DATABASE_URL` (an `asyncpg` URL) and `SUPABASE_JWT_SECRET` (32 or more random characters). Every provider setting is optional; a feature whose settings are empty stays off.
3. Install and migrate:

```bash
python -m pip install -e ".[local]"
alembic upgrade head
```

4. Set `APP_ENV=development` in your local .env. Start the server with `uvicorn src.app:app --env-file .env --no-proxy-headers --reload` and run the tests with `pytest`.

Provider integrations (payments, calendars, mail, accounting, transcription, LLMs) read their credentials from the environment and are untested against live accounts in this copy.

## Security notes

Tenant policies honor the transaction bypass flag only for a database login with membership in the PostgreSQL role `crm_system_access`. A missing role disables this bypass. Provision the role as NOLOGIN. Use a non-owner, non-superuser login without BYPASSRLS for application traffic. Never grant the system role to clients or to a login that accepts user SQL.

Some server-owned lookups need cross-tenant access, including public links, membership resolution and worker jobs. This export uses one connection pool. Granting its login the system role makes that pool trusted, including during those request lookups. The flag alone cannot isolate untrusted SQL on that connection. A deployment requiring separate trust levels needs dedicated privileged connections or narrowly scoped database functions before enabling those features.

Workspace administrators can generate or replace a webhook signing key under Settings > Integrations. Configure the credential encryption key before generating it. Store the signing key when shown. Verify the X-CRM-Signature hex digest using HMAC SHA-256 over the unchanged request bytes before acting on an event. Webhooks require a workspace key.
