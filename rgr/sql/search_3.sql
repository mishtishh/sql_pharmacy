-- Parameters: chain LIKE pattern, minimum/maximum quantity, minimum number of lots.
SELECT ch.chain_name, a.pharmacy_name, count(*) AS lot_count,
       sum(i.quantity) AS total_quantity,
       round(sum(i.quantity * i.retail_price), 2) AS total_value
FROM pharmacy_chain ch
JOIN pharmacy a ON a.chain_id = ch.chain_id
JOIN inventory i ON i.pharmacy_id = a.pharmacy_id
WHERE ch.chain_name LIKE %s AND i.quantity BETWEEN %s AND %s
GROUP BY ch.chain_id, ch.chain_name, a.pharmacy_id, a.pharmacy_name
HAVING count(*) >= %s
ORDER BY lot_count DESC, a.pharmacy_id
LIMIT 25;
