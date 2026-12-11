BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE TABLE public.shop_order_returns (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_item_id integer NOT NULL UNIQUE REFERENCES public.shop_order_items(id) ON DELETE RESTRICT,
    reason varchar(500) NOT NULL CHECK (length(btrim(reason)) > 0),
    status text NOT NULL DEFAULT 'requested' CHECK (status IN ('requested', 'approved', 'rejected')),
    created_at timestamptz NOT NULL DEFAULT now(),
    decided_at timestamptz,
    decided_by uuid REFERENCES public.shop_users(id) ON DELETE RESTRICT,
    refund_amount numeric(12,2),
    wallet_transaction_id integer UNIQUE REFERENCES public.shop_wallet_transactions(id) ON DELETE RESTRICT,
    restocked boolean NOT NULL DEFAULT false,
    CHECK (
        (status = 'requested' AND decided_at IS NULL AND decided_by IS NULL
            AND refund_amount IS NULL AND wallet_transaction_id IS NULL AND NOT restocked)
        OR (status = 'rejected' AND decided_at IS NOT NULL AND decided_by IS NOT NULL
            AND refund_amount IS NULL AND wallet_transaction_id IS NULL AND NOT restocked)
        OR (status = 'approved' AND decided_at IS NOT NULL AND decided_by IS NOT NULL
            AND refund_amount IS NOT NULL AND refund_amount > 0 AND wallet_transaction_id IS NOT NULL)
    )
);

CREATE INDEX shop_order_returns_pending_idx ON public.shop_order_returns (id)
    WHERE status = 'requested';

ALTER TABLE public.shop_order_returns ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.shop_order_returns FROM PUBLIC;
REVOKE ALL ON SEQUENCE public.shop_order_returns_id_seq FROM PUBLIC;
DO $$
DECLARE
    web_role text;
BEGIN
    FOR web_role IN SELECT rolname FROM pg_roles
        WHERE rolname IN ('anon', 'authenticated', 'service_role')
    LOOP
        EXECUTE format('REVOKE ALL ON TABLE public.shop_order_returns FROM %I', web_role);
        EXECUTE format('REVOKE ALL ON SEQUENCE public.shop_order_returns_id_seq FROM %I', web_role);
    END LOOP;
END;
$$;

COMMIT;
