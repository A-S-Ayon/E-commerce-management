# Supabase migration release

The connected Supabase project uses repository root `.` and treats `feature_1` as its production GitHub branch. With **Deploy to production** enabled, merging files under `supabase/migrations` into `feature_1` can apply them to the live database. GitHub Actions previews the changes using disposable PostgreSQL. It does not require project credentials. Hosted Supabase preview branches are optional.

## Before the production merge

1. Review the live commerce schema and migration history in the approved project. The supplied schema export is the compatibility reference for these two migrations. Confirm the order columns and existing function signatures, and check that the new migration versions and table names are unused. The local bootstrap SQL in `schema.sql` and `db/migrations` is for empty databases only.
2. Confirm the Render database role can read and write the new tables with RLS enabled. The migrations grant no Data API access to `anon`, `authenticated`, or `service_role`. If Render connects through a separate non-owner PostgreSQL role, arrange the smallest necessary table, sequence, and RLS permissions in a separately reviewed change. Render’s connection details should stay in Render.
3. Verify the PR migration-preview and integration tests. Check backup and restore options and schedule the merge with the Render deploy order in mind. If Render automatically deploys the app on merge, coordinate the migration first, for example by temporarily pausing the app auto-deploy or rolling out a migration-only PR ahead of the app change.
4. After an approved merge, verify that Supabase applied both migration versions before releasing the new app. Run a storefront smoke test using approved test data, including a repeated checkout with the same key and a return that credits the wallet once.

The GitHub integration handles production migration delivery. A second GitHub Actions production database job would give the same migrations two deployment paths.

## Rollback

Keep schema changes additive wherever possible. If app behavior regresses, return Render to the last working release and inspect the migration status. Preserve checkout keys, return records, and wallet credits. If the SQL function needs correction, use a reviewed forward migration rather than removing migration history or dropping feature data.

## Data and behavior boundaries

- The stored idempotency key belongs to an authenticated user and one address. The same key returns the same order ID, even if the cart has since changed. The order response reflects the order's current status.
- A return is one full purchased line on a paid, delivered order. Only an administrator can approve or reject it. Approved refunds are linked to the original line and exactly one wallet credit. The original payment remains a record of the purchase.
- Production migrations contain no seed rows. Seed data and fixture roles are created locally for preview.
