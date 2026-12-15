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

For a **fresh local database only**, set `LOCAL_SHOP_DB_PASSWORD` in your shell and start the container below. Use PostgreSQL 16 with `pg_trgm` available (included in this image).

```sh
docker run --rm -d --name shop-postgres -p 127.0.0.1:55432:5432 \
  -e POSTGRES_DB=shop -e POSTGRES_PASSWORD="$LOCAL_SHOP_DB_PASSWORD" postgres:16-bookworm
docker exec shop-postgres pg_isready -h 127.0.0.1 -U postgres -d shop
```

Once it accepts connections, initialize the database and start the app.

```sh
(
  set -e
  for migration in db/migrations/*.sql supabase/migrations/*.sql; do
    if [[ "$migration" == supabase/* && "${migration##*/}" < 20261211000100 ]]; then
      continue
    fi
    docker exec -i shop-postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d shop < "$migration"
  done
) && uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [Swagger UI](http://127.0.0.1:8000/docs). Keep `schema.sql` as a reference export only. It includes Supabase extensions, grants and unrelated objects.

- **Empty local PostgreSQL 16** — Run `db/migrations/000_shop.sql` (shop objects and the `Admin` and `Customer` rows in `shop_roles`), then `001_local_order_contract.sql` (checkout and cancellation functions), then the shop upgrades in `supabase/migrations/` starting at version `20261211000100`, in filename order. The nine earlier files preserve the hosted migration history, including changes for the shared project. Use the installing owner locally because the shop tables have RLS enabled. If setup fails, fix the cause and start with another empty database.
- **Existing Supabase shop** — Check migration history and apply only pending files from `supabase/migrations/` in version order. Skip both local files and the export. See the [Supabase release procedure](docs/supabase-release.md).

### Demo flow

On the local instance, register and verify a customer with your configured email provider. Create a local administrator by assigning the `Admin` role to a verified synthetic account in your disposable database. Sign in as that administrator to create a product, set stock and credit the customer wallet. As the customer, add a shipping address and cart item, check out, open the invoice, and cancel the unshipped order to see its wallet and inventory restored. The integration suite exercises this core lifecycle without relying on email or AI service availability.

### Catalog, checkout retries and returns

- Search with `GET /products?q=caliper&limit=25&offset=0`. Supply `category_id` to combine search with filtering. Searches use literal, case-insensitive name matching. The result is an array in product ID order. Existing unpaginated catalog requests still work.
- Generate an `Idempotency-Key` for each checkout attempt and keep it when retrying the same purchase after a timeout. A successful retry returns HTTP 201 with the original order ID and current order representation. Reusing the key with a different address returns 409. Older clients may omit the header.
- Use an order line's `id` from order detail to request a full-line return with `POST /orders/{order_id}/returns`. Admins can list pending requests at `GET /orders/admin/returns` and approve or reject a request with `PATCH /orders/{order_id}/returns/{return_id}`. Approval credits the original wallet using the purchase price. Set `restock` only when the goods are back in saleable inventory.

## Tests and tooling

```sh
uv lock --check
uv sync --locked --group dev
uv run --no-sync ruff check .
uv run --no-sync pytest -q
```

The suite starts a disposable loopback PostgreSQL 16 container. It tests the fresh setup above without hosted roles, then upgrades a separate synthetic shop with simulated web roles and duplicate address defaults through the checkout, returns and address migrations. It ignores any application database URL you have configured. CI checks the lockfile, lint and tests, scans new changes for secrets, and reports dependency advisories. A manual advisory scan of the default runtime pins can use:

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

- Checkout retries require a client-supplied idempotency key. Return approvals are full-line wallet credits linked to the original order item and wallet transaction. Partial returns, exchanges, and external payment refunds are outside this workflow.
- The existing recovery schema supports transactional single-use but still stores challenges without digests. Shared throttling and durable session revocation require a separate rollout.
- Historical credential rotation, schema changes and checkpoint permissions require owner action. This branch does not write to legacy checkpoint tables. Existing grants and persisted chat records need independent review.
- Live Render and Supabase behavior, including deployed role names and retrieval schema, require separate verification.
