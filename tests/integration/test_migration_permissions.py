import psycopg


def test_commerce_migrations_deny_web_role_access(postgres_dsn):
    with psycopg.connect(postgres_dsn) as conn:
        results = conn.execute("""
            SELECT c.relrowsecurity,
                   has_table_privilege(role.name, c.oid, 'SELECT'),
                   has_table_privilege(role.name, c.oid, 'INSERT'),
                   has_table_privilege(role.name, c.oid, 'UPDATE'),
                   has_table_privilege(role.name, c.oid, 'DELETE')
            FROM pg_class c
            CROSS JOIN (VALUES ('anon'), ('authenticated'), ('service_role')) role(name)
            WHERE c.oid IN ('public.shop_checkout_requests'::regclass, 'public.shop_order_returns'::regclass)
            """).fetchall()
    assert results == [(True, False, False, False, False)] * 6
