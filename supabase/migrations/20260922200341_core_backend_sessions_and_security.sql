
CREATE TABLE IF NOT EXISTS public.shop_auth_sessions (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES public.shop_users(id) ON DELETE CASCADE,
    refresh_token_hash TEXT NOT NULL UNIQUE,
    csrf_token_hash TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_used_at TIMESTAMPTZ,
    rotated_at TIMESTAMPTZ
);
ALTER TABLE public.shop_auth_sessions ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.shop_auth_sessions FROM anon, authenticated;
CREATE INDEX IF NOT EXISTS idx_shop_auth_sessions_active_user
    ON public.shop_auth_sessions (user_id, expires_at DESC)
    WHERE revoked_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_shop_cart_items_product_id ON public.shop_cart_items(product_id);
CREATE INDEX IF NOT EXISTS idx_shop_order_items_product_id ON public.shop_order_items(product_id);
CREATE INDEX IF NOT EXISTS idx_shop_order_status_history_changed_by ON public.shop_order_status_history(changed_by);
CREATE INDEX IF NOT EXISTS idx_shop_password_resets_user_id ON public.shop_password_resets(user_id);
CREATE INDEX IF NOT EXISTS idx_shop_wishlist_product_id ON public.shop_wishlist(product_id);
CREATE INDEX IF NOT EXISTS idx_shop_orders_user_created_at ON public.shop_orders(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_shop_products_category_id_id ON public.shop_products(category_id, id);
CREATE OR REPLACE FUNCTION public.cancel_order(
    p_order_id INTEGER,
    p_requesting_user_id UUID,
    p_is_admin BOOLEAN
) RETURNS VOID
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
    v_order RECORD;
    v_wallet_id INTEGER;
    v_item RECORD;
BEGIN
    SELECT * INTO v_order FROM shop_orders WHERE id = p_order_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Order % not found', p_order_id;
    END IF;
    IF NOT p_is_admin AND v_order.user_id <> p_requesting_user_id THEN
        RAISE EXCEPTION 'Order % does not belong to this user', p_order_id;
    END IF;
    IF v_order.status <> 'Paid' THEN
        RAISE EXCEPTION 'Only Paid orders can be cancelled (current status: %)', v_order.status;
    END IF;
    IF v_order.fulfillment_status IS NOT NULL THEN
        RAISE EXCEPTION 'Order cannot be cancelled once shipment has started';
    END IF;
    SELECT id INTO v_wallet_id FROM shop_wallets WHERE user_id = v_order.user_id FOR UPDATE;
    IF v_wallet_id IS NULL THEN
        RAISE EXCEPTION 'No wallet found for user %', v_order.user_id;
    END IF;
    FOR v_item IN SELECT product_id, quantity FROM shop_order_items WHERE order_id = p_order_id LOOP
        UPDATE shop_inventory
        SET quantity = quantity + v_item.quantity, updated_at = NOW()
        WHERE product_id = v_item.product_id;
    END LOOP;
    UPDATE shop_wallets SET balance = balance + v_order.total_amount WHERE id = v_wallet_id;
    INSERT INTO shop_wallet_transactions (wallet_id, amount, type)
    VALUES (v_wallet_id, v_order.total_amount, 'Credit');
    UPDATE shop_orders SET status = 'Cancelled', cancelled_at = NOW() WHERE id = p_order_id;
END;
$$;
ALTER FUNCTION public.check_verified_purchase() SET search_path = public, pg_temp;
ALTER FUNCTION public.checkout(UUID, INTEGER) SET search_path = public, pg_temp;
ALTER FUNCTION public.log_fulfillment_status_change() SET search_path = public, pg_temp;
ALTER FUNCTION public.match_documents(vector, INTEGER, jsonb) SET search_path = public, pg_temp;
ALTER FUNCTION public.update_updated_at() SET search_path = public, pg_temp;
CREATE SCHEMA IF NOT EXISTS private;
REVOKE ALL ON SCHEMA private FROM PUBLIC, anon, authenticated;
ALTER TABLE IF EXISTS public.checkpoint_migrations SET SCHEMA private;
ALTER TABLE IF EXISTS public.checkpoints SET SCHEMA private;
ALTER TABLE IF EXISTS public.checkpoint_blobs SET SCHEMA private;
ALTER TABLE IF EXISTS public.checkpoint_writes SET SCHEMA private;
