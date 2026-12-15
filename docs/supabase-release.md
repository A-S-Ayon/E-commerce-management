# Supabase migration release

The connected Supabase project uses repository root `.` and treats `feature_1` as its production GitHub branch. With **Deploy to production** enabled, merging files under `supabase/migrations` into `feature_1` can apply them to the live database. GitHub Actions previews the changes using disposable PostgreSQL. It does not require project credentials. Hosted Supabase preview branches are optional.

## Restored migration history

The nine versions from `20260704051628` through `20261108172810` match the applied ledger in the supplied project metadata. The files preserve the original SQL from the migration export, including catalog updates and the `student_life` schema. A linked deployment with the same ledger should skip these versions. They depend on earlier hosted state and are excluded from the fresh shop setup. Use the [README](../README.md#local-setup) for a clean shop database.

The supplied ledger showed all three shop upgrades below as pending. Recheck the live ledger before merging this history reconciliation. If automatic production delivery is enabled, the merge can release all three pending upgrades in version order.

## Migration order for an existing shop

Use only pending versions in `supabase/migrations/`. Never replay applied versions, the reference export `schema.sql`, or the local baseline in `db/migrations/` on a hosted project.

1. `20261211000100_checkout_consistency.sql` requires the five order columns and the checkout and cancellation signatures checked in its preamble.
2. `20261211000200_order_returns.sql` adds full-line returns.
3. `20261211000300_one_default_address.sql` keeps the highest address ID among each user's existing defaults, clears the other default flags and adds the partial unique index. All rows remain. Users without a default keep that state.

## If Supabase reports missing remote versions

Stop the release if the GitHub check says `Remote migration versions not found in local migrations directory`. Compare the linked project's migration history with the filenames in `supabase/migrations/`. Confirm which project and branch produced the check. Recover missing applied migrations from authoritative history with their original versions and contents, review the diff and rerun both database tests and Supabase checks. Avoid placeholder files and migration history repairs based on the schema export alone.

## Before the production merge

1. Verify migration history, pending version availability and schema metadata. Confirm the order contract, `shop_users.id` primary key, and `shop_addresses` integer primary key `id`, non-null UUID `user_id` referencing the customer and boolean `is_default`. Check for conflicting indexes, including `shop_addresses_one_default_per_user`.
2. Confirm the migration owner can see and update all addresses under RLS and create the index. Verify the app role can lock its customer row with `FOR NO KEY UPDATE` and read/write addresses. Check app permissions for checkout and returns including sequences and RLS. Keep Data API roles separate.
3. Review CI and verify a restorable backup. Schedule a quiet window and pause address writes across migration and app rollout. The migration blocks writers during cleanup and index creation. Its five-second lock timeout limits waiting for locks, not the index build time.
4. Coordinate automatic deployments. Confirm pending versions applied and the index is valid before enabling writes with the updated app. Smoke-test concurrent default creation and admin order filters with approved synthetic accounts. For checkout and returns upgrades also check a retried checkout and a single refund.

The GitHub integration handles production migration delivery. A second GitHub Actions production database job would give the same migrations two deployment paths.

## Rollback

The address cleanup and index creation commit together. On failure verify rollback and migration history, resolve contention or schema drift, and retry the unapplied migration. After commit, keep the index if reverting the app and pause default changes until the locking fix is back in place. Older writers can hit unique violations. Recover prior preferences from an isolated backup with a reviewed correction that retains at most one default per customer. Dropping the index cannot recover prior flags.

Keep schema changes additive wherever possible. If app behavior regresses, return Render to the last working release and inspect the migration status. Preserve checkout keys, return records, and wallet credits. If the SQL function needs correction, use a reviewed forward migration rather than removing migration history or dropping feature data.

## Data and behavior boundaries

- The stored idempotency key belongs to an authenticated user and one address. The same key returns the same order ID, even if the cart has since changed. The order response reflects the order's current status.
- A return is one full purchased line on a paid, delivered order. Only an administrator can approve or reject it. Approved refunds are linked to the original line and exactly one wallet credit. The original payment remains a record of the purchase.
- The three pending shop upgrades add no seed rows. The restored history contains previously applied catalog updates. The shop preview creates fixture data and roles locally.
