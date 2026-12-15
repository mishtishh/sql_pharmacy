-- One parameter: number of products and corresponding inventory rows to add.
-- All random values and foreign-key selection are evaluated by PostgreSQL.
WITH refs AS MATERIALIZED (
    SELECT ARRAY(SELECT category_id FROM category ORDER BY category_id) AS categories,
           ARRAY(SELECT manufacturer_id FROM manufacturer ORDER BY manufacturer_id) AS manufacturers,
           ARRAY(SELECT pharmacy_id FROM pharmacy ORDER BY pharmacy_id) AS pharmacies
), ids AS MATERIALIZED (
    SELECT nextval(pg_get_serial_sequence('public.product', 'product_id')) AS id
    FROM generate_series(1, %s)
), new_products AS (
    INSERT INTO product
        (product_id, category_id, manufacturer_id, product_name, dosage_form, prescription_required)
    SELECT id,
           categories[1 + floor(random() * cardinality(categories))::int],
           manufacturers[1 + floor(random() * cardinality(manufacturers))::int],
           'Тестовий товар #' || id,
           (ARRAY['таблетки', 'капсули', 'сироп', 'порошок'])[1 + floor(random()*4)::int],
           random() < 0.4
    FROM ids CROSS JOIN refs
    RETURNING product_id
), new_inventory AS (
    INSERT INTO inventory (pharmacy_id, product_id, expiry_date, quantity, retail_price)
    SELECT pharmacies[1 + floor(random() * cardinality(pharmacies))::int],
           product_id,
           DATE '2027-01-01' + floor(random()*1095)::int,
           floor(random()*501)::int,
           round((10 + random()*1990)::numeric, 2)
    FROM new_products CROSS JOIN refs
    RETURNING product_id
)
SELECT (SELECT count(*) FROM new_products) AS products_added,
       (SELECT count(*) FROM new_inventory) AS inventory_added;
