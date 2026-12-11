-- Upgrade the existing commerce schema in knowledge. The local bootstrap is separate.
BEGIN;

SET LOCAL lock_timeout = '5s';

DO $$
BEGIN
    IF (SELECT count(*) FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'shop_orders'
          AND column_name IN (
              'customer_name', 'customer_email', 'cancelled_at',
              'estimated_delivery_min', 'estimated_delivery_max'
          )) <> 5
       OR to_regprocedure('public.checkout(uuid,integer)') IS NULL
       OR to_regprocedure('public.cancel_order(integer,uuid,boolean)') IS NULL THEN
        RAISE EXCEPTION 'Existing commerce order contract is missing; review the baseline before applying this migration';
    END IF;
END;
$$;

CREATE TABLE public.shop_checkout_requests (
    user_id uuid NOT NULL REFERENCES public.shop_users(id) ON DELETE CASCADE,
    idempotency_key varchar(128) NOT NULL CHECK (length(idempotency_key) > 0),
    address_id integer NOT NULL,
    order_id integer UNIQUE REFERENCES public.shop_orders(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, idempotency_key)
);

ALTER TABLE public.shop_checkout_requests ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.shop_checkout_requests FROM PUBLIC;
DO $$
DECLARE
    web_role text;
BEGIN
    FOR web_role IN SELECT rolname FROM pg_roles
        WHERE rolname IN ('anon', 'authenticated', 'service_role')
    LOOP
        EXECUTE format('REVOKE ALL ON TABLE public.shop_checkout_requests FROM %I', web_role);
    END LOOP;
END;
$$;

CREATE OR REPLACE FUNCTION "public"."checkout"("p_user_id" "uuid", "p_address_id" integer) RETURNS integer
    LANGUAGE "plpgsql"
    SET "search_path" TO 'public', 'pg_temp'
    AS $$
DECLARE
    v_cart_id   INT;
    v_cart_items jsonb;
    v_wallet_id INT;
    v_balance   NUMERIC(12,2);
    v_total     NUMERIC(12,2) := 0;
    v_order_id  INT;
    v_item      RECORD;
    v_stock     INTEGER;
    v_addr      RECORD;
    v_user      RECORD;
BEGIN
    SELECT name, email INTO v_user FROM shop_users WHERE id = p_user_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'User not found %', p_user_id;
    END IF;

    SELECT recipient_name, phone, address_line1, address_line2, city, state, postal_code, country
    INTO v_addr
    FROM shop_addresses
    WHERE id = p_address_id AND user_id = p_user_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Address not found for user %', p_user_id;
    END IF;

    SELECT id INTO v_cart_id FROM shop_carts WHERE user_id = p_user_id FOR UPDATE;
    IF v_cart_id IS NULL THEN
        RAISE EXCEPTION 'No cart found for user %', p_user_id;
    END IF;

    SELECT id, balance INTO v_wallet_id, v_balance
    FROM shop_wallets WHERE user_id = p_user_id FOR UPDATE;

    IF v_wallet_id IS NULL THEN
        RAISE EXCEPTION 'No wallet found for user %', p_user_id;
    END IF;

    -- Cart mutations take the same parent row lock. Keep the accepted prices
    -- and quantities from this one statement for the remainder of checkout.
    SELECT jsonb_agg(jsonb_build_object(
        'product_id', ci.product_id, 'quantity', ci.quantity,
        'price', p.price, 'is_active', p.is_active
    ))
    INTO v_cart_items
    FROM shop_cart_items ci
    JOIN shop_products p ON p.id = ci.product_id
    WHERE ci.cart_id = v_cart_id;

    IF v_cart_items IS NULL THEN
        RAISE EXCEPTION 'Cart is empty';
    END IF;

    FOR v_item IN
        SELECT * FROM jsonb_to_recordset(v_cart_items)
            AS item(product_id integer, quantity integer, price numeric, is_active boolean)
        ORDER BY product_id
    LOOP
        IF NOT v_item.is_active THEN
            RAISE EXCEPTION 'Product is unavailable';
        END IF;

        SELECT quantity INTO v_stock FROM shop_inventory
        WHERE product_id = v_item.product_id FOR UPDATE;

        IF v_stock IS NULL OR v_stock < v_item.quantity THEN
            RAISE EXCEPTION 'Insufficient stock for product %', v_item.product_id;
        END IF;

        v_total := v_total + (v_item.price * v_item.quantity);
    END LOOP;

    IF v_balance < v_total THEN
        RAISE EXCEPTION 'Insufficient wallet balance';
    END IF;

    UPDATE shop_wallets SET balance = balance - v_total WHERE id = v_wallet_id;
    INSERT INTO shop_wallet_transactions (wallet_id, amount, type)
    VALUES (v_wallet_id, v_total, 'Debit');

    INSERT INTO shop_orders (
        user_id, total_amount, status,
        recipient_name, phone, address_line1, address_line2, city, state, postal_code, country,
        customer_name, customer_email,
        estimated_delivery_min, estimated_delivery_max
    )
    VALUES (
        p_user_id, v_total, 'Paid',
        v_addr.recipient_name, v_addr.phone, v_addr.address_line1, v_addr.address_line2,
        v_addr.city, v_addr.state, v_addr.postal_code, v_addr.country,
        v_user.name, v_user.email,
        CURRENT_DATE + INTERVAL '5 days', CURRENT_DATE + INTERVAL '7 days'
    )
    RETURNING id INTO v_order_id;

    FOR v_item IN
        SELECT * FROM jsonb_to_recordset(v_cart_items)
            AS item(product_id integer, quantity integer, price numeric)
        ORDER BY product_id
    LOOP
        INSERT INTO shop_order_items (order_id, product_id, quantity, unit_price)
        VALUES (v_order_id, v_item.product_id, v_item.quantity, v_item.price);

        UPDATE shop_inventory SET quantity = quantity - v_item.quantity, updated_at = NOW()
        WHERE product_id = v_item.product_id;
    END LOOP;

    INSERT INTO shop_payments (order_id, payment_method, amount, status)
    VALUES (v_order_id, 'Wallet', v_total, 'Success');

    INSERT INTO shop_invoices (order_id, invoice_number)
    VALUES (v_order_id, 'INV-' || v_order_id || '-' || to_char(NOW(), 'YYYYMMDDHH24MISS'));

    DELETE FROM shop_cart_items WHERE cart_id = v_cart_id;

    RETURN v_order_id;
END;
$$;

CREATE OR REPLACE FUNCTION "public"."cancel_order"("p_order_id" integer, "p_requesting_user_id" "uuid", "p_is_admin" boolean) RETURNS "void"
    LANGUAGE "plpgsql"
    SET "search_path" TO 'public', 'pg_temp'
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
    FOR v_item IN
        SELECT product_id, quantity FROM shop_order_items
        WHERE order_id = p_order_id ORDER BY product_id
    LOOP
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

COMMIT;
