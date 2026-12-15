
-- Fix existing mismatched covers
UPDATE shop_products SET image_url = 'https://covers.openlibrary.org/b/isbn/9780735211292-L.jpg' WHERE id = 156; -- Atomic Habits
UPDATE shop_products SET image_url = 'https://covers.openlibrary.org/b/isbn/9781455586691-L.jpg' WHERE id = 157; -- Deep Work

-- Add new books
INSERT INTO shop_products (category_id, name, description, price, image_url, is_active) VALUES
(24, 'The Alchemist', 'Paulo Coelho''s allegorical novel following Santiago, an Andalusian shepherd, on his journey to find a worldly treasure and discover his personal legend.', 12.99, 'https://covers.openlibrary.org/b/isbn/9780062315007-L.jpg', true),
(24, 'Sapiens: A Brief History of Humankind', 'Yuval Noah Harari''s exploration of how Homo sapiens came to dominate the planet, tracing the Cognitive, Agricultural, and Scientific Revolutions.', 18.99, 'https://covers.openlibrary.org/b/isbn/9780062316097-L.jpg', true),
(24, '1984', 'George Orwell''s dystopian classic about Winston Smith''s struggle against a totalitarian surveillance state ruled by Big Brother.', 9.99, 'https://covers.openlibrary.org/b/isbn/9780451524935-L.jpg', true),
(24, 'The Hobbit', 'J.R.R. Tolkien''s classic fantasy adventure following Bilbo Baggins on a quest across Middle-earth, the prelude to The Lord of the Rings.', 10.99, 'https://covers.openlibrary.org/b/isbn/9780547928227-L.jpg', true),
(24, 'Dune', 'Frank Herbert''s science fiction epic set on the desert planet Arrakis, following Paul Atreides amid politics, religion, and ecology.', 10.99, 'https://covers.openlibrary.org/b/isbn/9780441013593-L.jpg', true),
(24, 'Thinking, Fast and Slow', 'Daniel Kahneman''s landmark work on the two systems that drive human thought: fast, intuitive thinking and slow, deliberate reasoning.', 17.99, 'https://covers.openlibrary.org/b/isbn/9780374533557-L.jpg', true),
(24, 'The Great Gatsby', 'F. Scott Fitzgerald''s Jazz Age classic narrated by Nick Carraway, chronicling Jay Gatsby''s obsession with Daisy Buchanan.', 9.99, 'https://covers.openlibrary.org/b/isbn/9780743273565-L.jpg', true),
(24, 'To Kill a Mockingbird', 'Harper Lee''s Pulitzer Prize-winning novel set in Depression-era Alabama, seen through the eyes of Scout Finch.', 14.99, 'https://covers.openlibrary.org/b/isbn/9780061120084-L.jpg', true);

-- Add inventory rows for the new products
INSERT INTO shop_inventory (product_id, quantity)
SELECT id, 50 FROM shop_products
WHERE category_id = 24 AND name IN ('The Alchemist','Sapiens: A Brief History of Humankind','1984','The Hobbit','Dune','Thinking, Fast and Slow','The Great Gatsby','To Kill a Mockingbird');
