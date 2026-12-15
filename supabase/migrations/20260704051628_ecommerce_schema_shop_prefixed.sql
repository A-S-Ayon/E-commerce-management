CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Enums
CREATE TYPE order_status   AS ENUM ('Pending', 'Paid', 'Cancelled');
CREATE TYPE payment_status AS ENUM ('Success', 'Failed');
CREATE TYPE payment_method AS ENUM ('Wallet');
CREATE TYPE wallet_tx_type AS ENUM ('Credit', 'Debit');

-- roles
CREATE TABLE shop_roles (
  id        SERIAL PRIMARY KEY,
  role_name VARCHAR(50) NOT NULL UNIQUE
);

INSERT INTO shop_roles (role_name) VALUES ('Admin'), ('Customer');

-- users (renamed to avoid collision with existing public.users)
CREATE TABLE shop_users (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name          VARCHAR(150) NOT NULL,
  email         VARCHAR(255) NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role_id       INT NOT NULL REFERENCES shop_roles(id),
  created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_shop_users_role_id ON shop_users(role_id);

-- categories
CREATE TABLE categories (
  id   SERIAL PRIMARY KEY,
  name VARCHAR(100) NOT NULL UNIQUE
);

-- products
CREATE TABLE products (
  id          SERIAL PRIMARY KEY,
  category_id INT NOT NULL REFERENCES categories(id),
  name        VARCHAR(200) NOT NULL,
  description TEXT,
  price       NUMERIC(12,2) NOT NULL CHECK (price > 0),
  image_url   TEXT,
  is_active   BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE INDEX idx_products_category_id ON products(category_id);
CREATE INDEX idx_products_name_trgm ON products USING GIN (name gin_trgm_ops);

-- inventory
CREATE TABLE inventory (
  product_id INT PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
  quantity   INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- wallets
CREATE TABLE wallets (
  id       SERIAL PRIMARY KEY,
  user_id  UUID NOT NULL UNIQUE REFERENCES shop_users(id) ON DELETE CASCADE,
  balance  NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (balance >= 0)
);

-- wallet_transactions
CREATE TABLE wallet_transactions (
  id         SERIAL PRIMARY KEY,
  wallet_id  INT NOT NULL REFERENCES wallets(id) ON DELETE CASCADE,
  amount     NUMERIC(12,2) NOT NULL CHECK (amount > 0),
  type       wallet_tx_type NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_wallet_tx_wallet_id ON wallet_transactions(wallet_id);

-- carts
CREATE TABLE shop_carts (
  id      SERIAL PRIMARY KEY,
  user_id UUID NOT NULL UNIQUE REFERENCES shop_users(id) ON DELETE CASCADE
);

-- cart_items
CREATE TABLE cart_items (
  id         SERIAL PRIMARY KEY,
  cart_id    INT NOT NULL REFERENCES shop_carts(id) ON DELETE CASCADE,
  product_id INT NOT NULL REFERENCES products(id),
  quantity   INTEGER NOT NULL CHECK (quantity > 0),
  UNIQUE (cart_id, product_id)
);

CREATE INDEX idx_cart_items_cart_id ON cart_items(cart_id);

-- orders
CREATE TABLE orders (
  id           SERIAL PRIMARY KEY,
  user_id      UUID NOT NULL REFERENCES shop_users(id),
  total_amount NUMERIC(12,2) NOT NULL CHECK (total_amount >= 0),
  status       order_status NOT NULL DEFAULT 'Pending',
  created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_orders_user_id ON orders(user_id);

-- order_items
CREATE TABLE order_items (
  id         SERIAL PRIMARY KEY,
  order_id   INT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  product_id INT NOT NULL REFERENCES products(id),
  quantity   INTEGER NOT NULL CHECK (quantity > 0),
  unit_price NUMERIC(12,2) NOT NULL CHECK (unit_price > 0)
);

CREATE INDEX idx_order_items_order_id ON order_items(order_id);

-- payments
CREATE TABLE payments (
  id             SERIAL PRIMARY KEY,
  order_id       INT NOT NULL REFERENCES orders(id),
  payment_method payment_method NOT NULL DEFAULT 'Wallet',
  amount         NUMERIC(12,2) NOT NULL CHECK (amount > 0),
  status         payment_status NOT NULL,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_payments_order_id ON payments(order_id);

-- invoices
CREATE TABLE invoices (
  id             SERIAL PRIMARY KEY,
  order_id       INT NOT NULL UNIQUE REFERENCES orders(id),
  invoice_number VARCHAR(50) NOT NULL UNIQUE,
  generated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- audit_logs
CREATE TABLE audit_logs (
  id         SERIAL PRIMARY KEY,
  admin_id   UUID NOT NULL REFERENCES shop_users(id),
  action     TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_audit_logs_admin_id ON audit_logs(admin_id);

-- checkout function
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
  FROM wallets WHERE user_id = p_user_id FOR UPDATE;

  FOR v_item IN
    SELECT ci.product_id, ci.quantity, p.price
    FROM cart_items ci
    JOIN products p ON p.id = ci.product_id
    WHERE ci.cart_id = v_cart_id
  LOOP
    SELECT quantity INTO v_stock FROM inventory
    WHERE product_id = v_item.product_id FOR UPDATE;

    IF v_stock IS NULL OR v_stock < v_item.quantity THEN
      RAISE EXCEPTION 'Insufficient stock for product %', v_item.product_id;
    END IF;

    v_total := v_total + (v_item.price * v_item.quantity);
  END LOOP;

  IF v_balance < v_total THEN
    RAISE EXCEPTION 'Insufficient wallet balance';
  END IF;

  UPDATE wallets SET balance = balance - v_total WHERE id = v_wallet_id;
  INSERT INTO wallet_transactions (wallet_id, amount, type)
  VALUES (v_wallet_id, v_total, 'Debit');

  INSERT INTO orders (user_id, total_amount, status)
  VALUES (p_user_id, v_total, 'Paid')
  RETURNING id INTO v_order_id;

  FOR v_item IN
    SELECT ci.product_id, ci.quantity, p.price
    FROM cart_items ci
    JOIN products p ON p.id = ci.product_id
    WHERE ci.cart_id = v_cart_id
  LOOP
    INSERT INTO order_items (order_id, product_id, quantity, unit_price)
    VALUES (v_order_id, v_item.product_id, v_item.quantity, v_item.price);

    UPDATE inventory SET quantity = quantity - v_item.quantity, updated_at = NOW()
    WHERE product_id = v_item.product_id;
  END LOOP;

  INSERT INTO payments (order_id, payment_method, amount, status)
  VALUES (v_order_id, 'Wallet', v_total, 'Success');

  INSERT INTO invoices (order_id, invoice_number)
  VALUES (v_order_id, 'INV-' || v_order_id || '-' || to_char(NOW(), 'YYYYMMDDHH24MISS'));

  DELETE FROM cart_items WHERE cart_id = v_cart_id;

  RETURN v_order_id;
END;
$$ LANGUAGE plpgsql;