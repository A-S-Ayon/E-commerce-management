import psycopg
import pytest


def test_commerce_migrations_deny_web_role_access(upgrade_database):
    with psycopg.connect(upgrade_database) as conn:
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


def test_upgrade_preserves_addresses_and_enforces_one_default(upgrade_database):
    with psycopg.connect(upgrade_database) as conn:
        rows = conn.execute("""
            SELECT address_line1, is_default FROM shop_addresses ORDER BY id
            """).fetchall()
        assert rows == [("A", False), ("B", True), ("C", False), ("D", True), ("E", False)]
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute("UPDATE shop_addresses SET is_default = true WHERE address_line1 = 'A'")
