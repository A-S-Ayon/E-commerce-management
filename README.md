# E-commerce backend

FastAPI and PostgreSQL backend for a simulated shop. It includes a public catalog, customer accounts, carts and wishlists, wallet credit, checkout, PDF invoices, cancellations, and order fulfillment. Payments debit a simulated wallet. The app does not process card payments.

## Architecture

```mermaid
flowchart LR
    Browser --> API[FastAPI]
    API --> Auth[JWT identity and current database role]
    API --> SQL[asyncpg query modules]
    SQL --> PG[(PostgreSQL)]
    API --> PDF[ReportLab invoices]
    API --> Email[Brevo email]
    API -. stateless read-only support .-> Model[Cohere and LangGraph]
    Model -. optional policy lookup .-> Policy[Supabase retrieval]
```

PostgreSQL manages checkout and cancellation as transactions and preserves historical prices and delivery details. Query modules use bound parameters. Administration uses the existing database role named `Admin`. Signup uses `Customer`. Public catalog queries hide inactive products.

## Local setup

Install Docker and [uv](https://docs.astral.sh/uv/). The app requires Python 3.13 or newer. The repository and CI use Python 3.13. Run these commands from the repository root.

```sh
uv sync --locked --group dev
cp .env.example .env
```

Choose a local PostgreSQL password and random JWT secret. Put their values in your local `.env`. Substitute the database password in `DATABASE_URL`, URL-encoding it if needed. Set the email values for real email delivery. The tests mock email.

For a **fresh local database only**, set `LOCAL_SHOP_DB_PASSWORD` in your shell and start the container below. The checkout function and cancellation used by the app require the local migration after `schema.sql`.

```sh
docker run --rm -d --name shop-postgres -p 127.0.0.1:55432:5432 \
  -e POSTGRES_DB=shop -e POSTGRES_PASSWORD="$LOCAL_SHOP_DB_PASSWORD" postgres:16-bookworm
docker exec shop-postgres pg_isready -U postgres -d shop
docker exec -i shop-postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d shop < schema.sql
docker exec -i shop-postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d shop < db/migrations/001_local_order_contract.sql
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Wait until `pg_isready` reports that the database accepts connections before loading the schema. Open [Swagger UI](http://127.0.0.1:8000/docs). The original repository schema predates the supplied Supabase export. The SQL delta incorporates the demonstrated commerce contract and is intended for the local bootstrap. An existing hosted schema needs its own version comparison before migration planning.

### Demo flow

On the local instance, register and verify a customer with your configured email provider. Create a local administrator by assigning the `Admin` role to a verified synthetic account in your disposable database. Sign in as that administrator to create a product, set stock and credit the customer wallet. As the customer, add a shipping address and cart item, check out, open the invoice, and cancel the unshipped order to see its wallet and inventory restored. The integration suite exercises this core lifecycle without relying on email or AI service availability.

## Tests and tooling

```sh
uv lock --check
uv sync --locked --group dev
uv run --no-sync ruff check .
uv run --no-sync pytest -q
```

The suite starts its own loopback PostgreSQL container with synthetic data and disposes of it. It ignores any application database URL you have configured. CI checks the lockfile, lint and tests, scans new changes for secrets, and reports dependency advisories. A manual advisory scan of the default runtime pins can use:

```sh
uvx pip-audit --requirement requirements.txt --no-deps --disable-pip
```

After changing runtime dependencies, refresh the pip export with `uv export --locked --no-dev --no-hashes --no-emit-project --output-file requirements.txt`.

## Optional support

`SUPPORT_MODE=disabled` is the default. `SUPPORT_MODE=stateless` and `COHERE_API_KEY` enable a read-only, single-request chat with product availability. `GET /support/status` reports disabled, ready or degraded. The authenticated chat endpoint returns 503 when support is unavailable. Chat has no account-data tools or persistent conversation history. Use the authenticated commerce endpoints for cart updates and cancellation.

Policy search additionally needs `SUPPORT_RETRIEVAL_URL`, a scoped `SUPPORT_RETRIEVAL_KEY`, and a compatible document table and `match_documents` RPC. Its default configuration leaves policy lookup disabled. Keep ingestion credentials separate from runtime retrieval. The optional ingestion CLI dependencies can be installed with `uv sync --locked --extra ingest`. No production policy corpus or checkpoint migration is included.

## Render configuration

Use Python 3.13 and install the locked runtime dependencies with `uv sync --locked --no-dev` or the generated `requirements.txt`. Start with `uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port "$PORT"` when installing with uv. Configure the database URL, signing secret, email settings and frontend reset URL in the deployment environment. Keep optional support disabled until you have verified its provider settings. OpenAPI is served at `/docs`.

## Remaining limitations

- Local tests verify normal checkout, repeat cancellation and simultaneous checkout on one cart. Cart-edit and price races across checkout's SQL scans, durable idempotency and refund-to-payment linkage remain database design work.
- The existing recovery schema supports transactional single-use but still stores challenges without digests. Shared throttling and durable session revocation require a separate rollout.
- Historical credential rotation, schema changes and checkpoint permissions require owner action. This branch does not write to legacy checkpoint tables. Existing grants and persisted chat records need independent review.
- Live Render and Supabase behavior, including deployed role names and retrieval schema, require separate verification.
