CREATE OR REPLACE FUNCTION checkout(p_user_id UUID)
RETURNS INT AS $$
DECLARE
    v_cart_id     INT;
    v_wallet_id   INT;
    v_balance     NUMERIC(12,2);
    v_total       NUMERIC(12,2) := 0;
    v_order_id    INT;
    v_item        RECORD;
    v_stock       INTEGER;
BEGIN
    SELECT id INTO v_cart_id FROM shop_carts WHERE user_id = p_user_id;
    IF v_cart_id IS NULL THEN
        RAISE EXCEPTION 'No cart found for user %', p_user_id;
    END IF;

    SELECT id, balance INTO v_wallet_id, v_balance
    FROM shop_wallets WHERE user_id = p_user_id FOR UPDATE;

    IF v_wallet_id IS NULL THEN
        RAISE EXCEPTION 'No wallet found for user %', p_user_id;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM shop_cart_items WHERE cart_id = v_cart_id) THEN
        RAISE EXCEPTION 'Cart is empty';
    END IF;

    FOR v_item IN
        SELECT ci.product_id, ci.quantity, p.price
        FROM shop_cart_items ci
        JOIN shop_products p ON p.id = ci.product_id
        WHERE ci.cart_id = v_cart_id
    LOOP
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

    INSERT INTO shop_orders (user_id, total_amount, status)
    VALUES (p_user_id, v_total, 'Paid')
    RETURNING id INTO v_order_id;

    FOR v_item IN
        SELECT ci.product_id, ci.quantity, p.price
        FROM shop_cart_items ci
        JOIN shop_products p ON p.id = ci.product_id
        WHERE ci.cart_id = v_cart_id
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
$$ LANGUAGE plpgsql;