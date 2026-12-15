-- Parameters: product LIKE pattern, prescription_required boolean.
SELECT p.product_id, p.product_name, p.dosage_form,
       c.category_name, m.manufacturer_name, p.prescription_required
FROM product p
JOIN category c ON c.category_id = p.category_id
JOIN manufacturer m ON m.manufacturer_id = p.manufacturer_id
WHERE p.product_name LIKE %s AND p.prescription_required = %s
ORDER BY p.product_id
LIMIT 25;
