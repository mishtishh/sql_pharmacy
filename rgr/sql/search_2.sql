-- Parameters: city LIKE pattern, minimum/maximum price, earliest/latest expiry.
SELECT a.pharmacy_name, a.city, p.product_name,
       i.quantity, i.retail_price, i.expiry_date
FROM inventory i
JOIN pharmacy a ON a.pharmacy_id = i.pharmacy_id
JOIN product p ON p.product_id = i.product_id
WHERE a.city LIKE %s
  AND i.retail_price BETWEEN %s AND %s
  AND i.expiry_date BETWEEN %s AND %s
ORDER BY i.expiry_date, i.pharmacy_id, i.product_id
LIMIT 25;
