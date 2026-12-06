# Case Management API

An independent backend capstone for managing user-owned case records. Use synthetic records only on public demonstrations.

## Start locally

```bash
printf 'POSTGRES_PASSWORD=%s\nJWT_SECRET=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" > .env
docker compose up --build -d
docker compose ps
curl --fail http://localhost:8000/health
```

Open http://localhost:8000/docs for interactive API documentation. Register an account, log in, and enter the returned access token using Authorize. Create a case, then retrieve, update or delete it. Register a second account to verify isolation.

## API contract

| Method | Path | Success | Expected client errors | Access |
|---|---|---|---|---|
| POST | /auth/register | 201 | 400 | Public |
| POST | /auth/login | 200 | 400, 401 | Public |
| GET | /auth/profile | 200 | 401 | Authenticated |
| POST | /cases | 201 | 400, 401 | Authenticated |
| GET | /cases | 200 | 400, 401 | Authenticated |
| GET | /cases/{id} | 200 | 400, 401, 404 | Owner |
| PATCH | /cases/{id} | 200 | 400, 401, 404 | Owner |
| DELETE | /cases/{id} | 204 | 400, 401, 404 | Owner |
| GET | /health | 200 | — | Public |

Validation errors return 400; malformed JSON can be rejected before authentication by framework parsing. Non-owner lookups return 404. Passwords are hashed with Argon2; tokens expire after 30 minutes. Ownership is assigned server-side and enforced in database queries. List results support limit and offset. Case statuses: open, in_progress, closed.

## Test

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
```

The default test suite uses an isolated local SQLite test database. Never point it at a real database: tests create and drop tables. PostgreSQL and container deployment require separate integration verification.

## Deployment

Deploy the Dockerfile to a container host with a dedicated PostgreSQL database, set DATABASE_URL (postgresql+psycopg://...) and a strong JWT_SECRET as private environment variables, configure HTTPS ingress to port 8000, and verify /health and /docs. The container applies the initial Alembic migration before starting. For public deployment add ingress rate limiting, resource limits, monitoring, backups, and a production migration strategy. Do not commit secrets or real records.

## Scope

One user-owned resource; no external services, queues, caching, or AI integration. This is a capstone baseline, not a claim of production security certification.
