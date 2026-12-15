BEGIN;

SET LOCAL lock_timeout = '5s';
-- Block writers through cleanup and index creation, while allowing reads.
LOCK TABLE public.shop_addresses IN SHARE ROW EXCLUSIVE MODE;

-- Keep the highest ID among existing defaults. Never promote a non-default.
WITH ranked AS (
    SELECT id, row_number() OVER (PARTITION BY user_id ORDER BY id DESC) AS position
    FROM public.shop_addresses
    WHERE is_default
)
UPDATE public.shop_addresses AS address
SET is_default = false
FROM ranked
WHERE address.id = ranked.id AND ranked.position > 1;

CREATE UNIQUE INDEX shop_addresses_one_default_per_user
    ON public.shop_addresses (user_id) WHERE is_default;

COMMIT;
