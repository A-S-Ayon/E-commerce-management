-- Empty PostgreSQL 16 databases only. Shop objects from schema.sql at a8e5ac0.
-- Use local serial sequences and the installing owner, without hosted grants.
BEGIN;

SET LOCAL search_path = public, pg_temp;
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;

CREATE TYPE public.fulfillment_status AS ENUM (
    'Shipped',
    'Out for Delivery',
    'Delivered'
);

CREATE TYPE public.order_status AS ENUM (
    'Pending',
    'Paid',
    'Cancelled'
);

CREATE TYPE public.payment_method AS ENUM (
    'Wallet'
);

CREATE TYPE public.payment_status AS ENUM (
    'Success',
    'Failed'
);

CREATE TYPE public.wallet_tx_type AS ENUM (
    'Credit',
    'Debit'
);

CREATE TABLE public.shop_audit_logs (
    id serial PRIMARY KEY,
    admin_id uuid NOT NULL,
    action text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.shop_cart_items (
    id serial PRIMARY KEY,
    cart_id integer NOT NULL,
    product_id integer NOT NULL,
    quantity integer NOT NULL,
    CONSTRAINT cart_items_quantity_check CHECK ((quantity > 0))
);

CREATE TABLE public.shop_categories (
    id serial PRIMARY KEY,
    name character varying(100) NOT NULL
);

CREATE TABLE public.shop_invoices (
    id serial PRIMARY KEY,
    order_id integer NOT NULL,
    invoice_number character varying(50) NOT NULL,
    generated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.shop_order_items (
    id serial PRIMARY KEY,
    order_id integer NOT NULL,
    product_id integer NOT NULL,
    quantity integer NOT NULL,
    unit_price numeric(12,2) NOT NULL,
    CONSTRAINT order_items_quantity_check CHECK ((quantity > 0)),
    CONSTRAINT order_items_unit_price_check CHECK ((unit_price > (0)::numeric))
);

CREATE TABLE public.shop_orders (
    id serial PRIMARY KEY,
    user_id uuid NOT NULL,
    total_amount numeric(12,2) NOT NULL,
    status public.order_status DEFAULT 'Pending'::public.order_status NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    recipient_name character varying(150),
    phone character varying(30),
    address_line1 character varying(255),
    address_line2 character varying(255),
    city character varying(100),
    state character varying(100),
    postal_code character varying(20),
    country character varying(100),
    fulfillment_status public.fulfillment_status,
    fulfillment_updated_at timestamp with time zone,
    received_confirmed_at timestamp with time zone,
    status_change_actor_id uuid,
    customer_name character varying(150),
    customer_email character varying(255),
    cancelled_at timestamp with time zone,
    estimated_delivery_min date,
    estimated_delivery_max date,
    CONSTRAINT orders_total_amount_check CHECK ((total_amount >= (0)::numeric))
);

CREATE TABLE public.shop_payments (
    id serial PRIMARY KEY,
    order_id integer NOT NULL,
    payment_method public.payment_method DEFAULT 'Wallet'::public.payment_method NOT NULL,
    amount numeric(12,2) NOT NULL,
    status public.payment_status NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT payments_amount_check CHECK ((amount > (0)::numeric))
);

CREATE TABLE public.shop_products (
    id serial PRIMARY KEY,
    category_id integer NOT NULL,
    name character varying(200) NOT NULL,
    description text,
    price numeric(12,2) NOT NULL,
    image_url text,
    is_active boolean DEFAULT true NOT NULL,
    CONSTRAINT products_price_check CHECK ((price > (0)::numeric))
);

CREATE TABLE public.shop_addresses (
    id serial PRIMARY KEY,
    user_id uuid NOT NULL,
    label character varying(50),
    recipient_name character varying(150) NOT NULL,
    phone character varying(30),
    address_line1 character varying(255) NOT NULL,
    address_line2 character varying(255),
    city character varying(100) NOT NULL,
    state character varying(100),
    postal_code character varying(20) NOT NULL,
    country character varying(100) NOT NULL,
    is_default boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.shop_auth_sessions (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    refresh_token_hash text NOT NULL,
    csrf_token_hash text NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    revoked_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_used_at timestamp with time zone,
    rotated_at timestamp with time zone
);

CREATE TABLE public.shop_carts (
    id serial PRIMARY KEY,
    user_id uuid NOT NULL
);

CREATE TABLE public.shop_inventory (
    product_id integer NOT NULL,
    quantity integer DEFAULT 0 NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT inventory_quantity_check CHECK ((quantity >= 0))
);

CREATE TABLE public.shop_order_status_history (
    id serial PRIMARY KEY,
    order_id integer NOT NULL,
    status public.fulfillment_status NOT NULL,
    changed_by uuid,
    changed_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.shop_password_resets (
    id serial PRIMARY KEY,
    user_id uuid NOT NULL,
    token text NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    used boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.shop_reviews (
    id serial PRIMARY KEY,
    user_id uuid NOT NULL,
    product_id integer NOT NULL,
    rating smallint NOT NULL,
    comment text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT shop_reviews_rating_check CHECK (((rating >= 1) AND (rating <= 5)))
);

CREATE TABLE public.shop_roles (
    id serial PRIMARY KEY,
    role_name character varying(50) NOT NULL
);

CREATE TABLE public.shop_users (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    name character varying(150) NOT NULL,
    email character varying(255) NOT NULL,
    password_hash text NOT NULL,
    role_id integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    is_verified boolean DEFAULT false NOT NULL
);

CREATE TABLE public.shop_verification_codes (
    id serial PRIMARY KEY,
    user_id uuid NOT NULL,
    code character varying(6) NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    used boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.shop_wallet_transactions (
    id serial PRIMARY KEY,
    wallet_id integer NOT NULL,
    amount numeric(12,2) NOT NULL,
    type public.wallet_tx_type NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT wallet_transactions_amount_check CHECK ((amount > (0)::numeric))
);

CREATE TABLE public.shop_wallets (
    id serial PRIMARY KEY,
    user_id uuid NOT NULL,
    balance numeric(12,2) DEFAULT 0 NOT NULL,
    CONSTRAINT wallets_balance_check CHECK ((balance >= (0)::numeric))
);

CREATE TABLE public.shop_wishlist (
    id serial PRIMARY KEY,
    user_id uuid NOT NULL,
    product_id integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.shop_cart_items
    ADD CONSTRAINT cart_items_cart_id_product_id_key UNIQUE (cart_id, product_id);

ALTER TABLE ONLY public.shop_categories
    ADD CONSTRAINT categories_name_key UNIQUE (name);

ALTER TABLE ONLY public.shop_inventory
    ADD CONSTRAINT inventory_pkey PRIMARY KEY (product_id);

ALTER TABLE ONLY public.shop_invoices
    ADD CONSTRAINT invoices_invoice_number_key UNIQUE (invoice_number);

ALTER TABLE ONLY public.shop_invoices
    ADD CONSTRAINT invoices_order_id_key UNIQUE (order_id);

ALTER TABLE ONLY public.shop_auth_sessions
    ADD CONSTRAINT shop_auth_sessions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.shop_auth_sessions
    ADD CONSTRAINT shop_auth_sessions_refresh_token_hash_key UNIQUE (refresh_token_hash);

ALTER TABLE ONLY public.shop_carts
    ADD CONSTRAINT shop_carts_user_id_key UNIQUE (user_id);

ALTER TABLE ONLY public.shop_password_resets
    ADD CONSTRAINT shop_password_resets_token_key UNIQUE (token);

ALTER TABLE ONLY public.shop_reviews
    ADD CONSTRAINT shop_reviews_user_id_product_id_key UNIQUE (user_id, product_id);

ALTER TABLE ONLY public.shop_roles
    ADD CONSTRAINT shop_roles_role_name_key UNIQUE (role_name);

ALTER TABLE ONLY public.shop_users
    ADD CONSTRAINT shop_users_email_key UNIQUE (email);

ALTER TABLE ONLY public.shop_users
    ADD CONSTRAINT shop_users_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.shop_wishlist
    ADD CONSTRAINT shop_wishlist_user_id_product_id_key UNIQUE (user_id, product_id);

ALTER TABLE ONLY public.shop_wallets
    ADD CONSTRAINT wallets_user_id_key UNIQUE (user_id);

ALTER TABLE ONLY public.shop_audit_logs
    ADD CONSTRAINT audit_logs_admin_id_fkey FOREIGN KEY (admin_id) REFERENCES public.shop_users(id);

ALTER TABLE ONLY public.shop_cart_items
    ADD CONSTRAINT cart_items_cart_id_fkey FOREIGN KEY (cart_id) REFERENCES public.shop_carts(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_cart_items
    ADD CONSTRAINT cart_items_product_id_fkey FOREIGN KEY (product_id) REFERENCES public.shop_products(id);

ALTER TABLE ONLY public.shop_inventory
    ADD CONSTRAINT inventory_product_id_fkey FOREIGN KEY (product_id) REFERENCES public.shop_products(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_invoices
    ADD CONSTRAINT invoices_order_id_fkey FOREIGN KEY (order_id) REFERENCES public.shop_orders(id);

ALTER TABLE ONLY public.shop_order_items
    ADD CONSTRAINT order_items_order_id_fkey FOREIGN KEY (order_id) REFERENCES public.shop_orders(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_order_items
    ADD CONSTRAINT order_items_product_id_fkey FOREIGN KEY (product_id) REFERENCES public.shop_products(id);

ALTER TABLE ONLY public.shop_orders
    ADD CONSTRAINT orders_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.shop_users(id);

ALTER TABLE ONLY public.shop_payments
    ADD CONSTRAINT payments_order_id_fkey FOREIGN KEY (order_id) REFERENCES public.shop_orders(id);

ALTER TABLE ONLY public.shop_products
    ADD CONSTRAINT products_category_id_fkey FOREIGN KEY (category_id) REFERENCES public.shop_categories(id);

ALTER TABLE ONLY public.shop_addresses
    ADD CONSTRAINT shop_addresses_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.shop_users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_auth_sessions
    ADD CONSTRAINT shop_auth_sessions_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.shop_users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_carts
    ADD CONSTRAINT shop_carts_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.shop_users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_order_status_history
    ADD CONSTRAINT shop_order_status_history_changed_by_fkey FOREIGN KEY (changed_by) REFERENCES public.shop_users(id);

ALTER TABLE ONLY public.shop_order_status_history
    ADD CONSTRAINT shop_order_status_history_order_id_fkey FOREIGN KEY (order_id) REFERENCES public.shop_orders(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_password_resets
    ADD CONSTRAINT shop_password_resets_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.shop_users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_reviews
    ADD CONSTRAINT shop_reviews_product_id_fkey FOREIGN KEY (product_id) REFERENCES public.shop_products(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_reviews
    ADD CONSTRAINT shop_reviews_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.shop_users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_users
    ADD CONSTRAINT shop_users_role_id_fkey FOREIGN KEY (role_id) REFERENCES public.shop_roles(id);

ALTER TABLE ONLY public.shop_verification_codes
    ADD CONSTRAINT shop_verification_codes_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.shop_users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_wishlist
    ADD CONSTRAINT shop_wishlist_product_id_fkey FOREIGN KEY (product_id) REFERENCES public.shop_products(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_wishlist
    ADD CONSTRAINT shop_wishlist_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.shop_users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_wallet_transactions
    ADD CONSTRAINT wallet_transactions_wallet_id_fkey FOREIGN KEY (wallet_id) REFERENCES public.shop_wallets(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shop_wallets
    ADD CONSTRAINT wallets_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.shop_users(id) ON DELETE CASCADE;

CREATE INDEX idx_audit_logs_admin_id ON public.shop_audit_logs USING btree (admin_id);

CREATE INDEX idx_cart_items_cart_id ON public.shop_cart_items USING btree (cart_id);

CREATE INDEX idx_order_items_order_id ON public.shop_order_items USING btree (order_id);

CREATE INDEX idx_orders_user_id ON public.shop_orders USING btree (user_id);

CREATE INDEX idx_payments_order_id ON public.shop_payments USING btree (order_id);

CREATE INDEX idx_products_category_id ON public.shop_products USING btree (category_id);

CREATE INDEX idx_products_name_trgm ON public.shop_products USING gin (name public.gin_trgm_ops);

CREATE INDEX idx_shop_addresses_user_id ON public.shop_addresses USING btree (user_id);

CREATE INDEX idx_shop_auth_sessions_active_user ON public.shop_auth_sessions USING btree (user_id, expires_at DESC) WHERE (revoked_at IS NULL);

CREATE INDEX idx_shop_cart_items_product_id ON public.shop_cart_items USING btree (product_id);

CREATE INDEX idx_shop_order_items_product_id ON public.shop_order_items USING btree (product_id);

CREATE INDEX idx_shop_order_status_history_changed_by ON public.shop_order_status_history USING btree (changed_by);

CREATE INDEX idx_shop_order_status_history_order_id ON public.shop_order_status_history USING btree (order_id);

CREATE INDEX idx_shop_orders_user_created_at ON public.shop_orders USING btree (user_id, created_at DESC);

CREATE INDEX idx_shop_password_resets_token ON public.shop_password_resets USING btree (token);

CREATE INDEX idx_shop_password_resets_user_id ON public.shop_password_resets USING btree (user_id);

CREATE INDEX idx_shop_products_category_id_id ON public.shop_products USING btree (category_id, id);

CREATE INDEX idx_shop_reviews_product_id ON public.shop_reviews USING btree (product_id);

CREATE INDEX idx_shop_users_role_id ON public.shop_users USING btree (role_id);

CREATE INDEX idx_shop_verification_codes_user_id ON public.shop_verification_codes USING btree (user_id);

CREATE INDEX idx_shop_wishlist_product_id ON public.shop_wishlist USING btree (product_id);

CREATE INDEX idx_shop_wishlist_user_id ON public.shop_wishlist USING btree (user_id);

CREATE INDEX idx_wallet_tx_wallet_id ON public.shop_wallet_transactions USING btree (wallet_id);

CREATE OR REPLACE VIEW public.shop_product_catalog_view AS
 SELECT p.id AS product_id,
    p.name,
    p.description,
    p.price,
    p.image_url,
    p.is_active,
    c.name AS category_name,
    i.quantity AS stock_quantity
   FROM ((public.shop_products p
     JOIN public.shop_categories c ON ((c.id = p.category_id)))
     JOIN public.shop_inventory i ON ((i.product_id = p.id)));

CREATE OR REPLACE FUNCTION public.check_verified_purchase() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'public', 'pg_temp'
    AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM shop_order_items oi
        JOIN shop_orders o ON o.id = oi.order_id
        WHERE o.user_id = NEW.user_id
          AND oi.product_id = NEW.product_id
          AND o.status = 'Paid'
    ) THEN
        RAISE EXCEPTION 'You can only review products you have purchased';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.log_fulfillment_status_change() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'public', 'pg_temp'
    AS $$
DECLARE
    expected fulfillment_status;
BEGIN
    IF NEW.fulfillment_status IS DISTINCT FROM OLD.fulfillment_status
       AND NEW.fulfillment_status IS NOT NULL THEN

        -- Enforce sequential, forward-only transitions at the DB level.
        -- This is defense-in-depth: even if something bypasses the API
        -- (a direct SQL update, a future admin tool, a bug), the DB
        -- itself refuses to skip or reverse a step.
        expected := CASE
            WHEN OLD.fulfillment_status IS NULL THEN 'Shipped'
            WHEN OLD.fulfillment_status = 'Shipped' THEN 'Out for Delivery'
            WHEN OLD.fulfillment_status = 'Out for Delivery' THEN 'Delivered'
            ELSE NULL
        END;

        IF NEW.fulfillment_status IS DISTINCT FROM expected THEN
            RAISE EXCEPTION 'Invalid fulfillment transition: % -> % (expected %)',
                OLD.fulfillment_status, NEW.fulfillment_status, expected;
        END IF;

        -- Require the caller to identify who made this change.
        -- Prevents changed_by silently reusing a stale value from
        -- a previous update, or logging NULL when it shouldn't.
        IF NEW.status_change_actor_id IS NULL THEN
            RAISE EXCEPTION 'status_change_actor_id must be set when changing fulfillment_status';
        END IF;

        INSERT INTO shop_order_status_history (order_id, status, changed_by)
        VALUES (NEW.id, NEW.fulfillment_status, NEW.status_change_actor_id);

        -- Set the timestamp here, in the same trigger — since this is
        -- BEFORE UPDATE, modifying NEW actually changes what gets written.
        NEW.fulfillment_updated_at := NOW();
    END IF;

    -- Always clear the scratch column before the row is persisted,
    -- regardless of which branch ran above — so it never lingers
    -- looking like a real current owner field.
    NEW.status_change_actor_id := NULL;

    RETURN NEW;
END;
$$;

CREATE OR REPLACE TRIGGER trg_log_fulfillment_status BEFORE UPDATE ON public.shop_orders FOR EACH ROW EXECUTE FUNCTION public.log_fulfillment_status_change();

CREATE OR REPLACE TRIGGER trg_verified_purchase BEFORE INSERT ON public.shop_reviews FOR EACH ROW EXECUTE FUNCTION public.check_verified_purchase();

ALTER TABLE public.shop_addresses ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_audit_logs ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_auth_sessions ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_cart_items ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_carts ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_categories ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_inventory ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_invoices ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_order_items ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_order_status_history ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_orders ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_password_resets ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_payments ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_products ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_reviews ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_roles ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_users ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_verification_codes ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_wallet_transactions ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_wallets ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.shop_wishlist ENABLE ROW LEVEL SECURITY;

INSERT INTO public.shop_roles (role_name) VALUES ('Admin'), ('Customer');

COMMIT;
