# Diagnostic rerun of the six saved failures

This was a separate diagnostic run through the existing pipeline and prompt. It did not write to `data/eval-progress.json` or `eval/results.md`; the original 44/50 score is unchanged.

Each requested question was run once through `run_question` (including its configured SQL repair behavior). The API key is not included in this report.

## medium-13 - FAIL on diagnostic rerun

**Question:** For delivered order items purchased during 2017, count distinct products sold by category; products with no category belong to a NULL group. Sort product count descending, break ties by category name A to Z with NULL first, and return the ten largest categories. Return exactly these columns in order: category, distinct_products_sold.

**Reference SQL:**

```sql
SELECT COALESCE(t.product_category_name_english,
                p.product_category_name) AS category,
       COUNT(DISTINCT i.product_id) AS distinct_products_sold
FROM order_items AS i
JOIN orders AS o ON o.order_id = i.order_id
JOIN products AS p ON p.product_id = i.product_id
LEFT JOIN category_translation AS t
  ON t.product_category_name = p.product_category_name
WHERE o.order_status = 'delivered'
  AND o.order_purchase_timestamp >= '2017-01-01'
  AND o.order_purchase_timestamp < '2018-01-01'
GROUP BY COALESCE(t.product_category_name_english,
                  p.product_category_name)
ORDER BY distinct_products_sold DESC, category ASC
LIMIT 10
```

**Reference result:** 10 returned rows; showing first 5.

| category | distinct_products_sold |
| --- | --- |
| bed_bath_table | 1626 |
| sports_leisure | 1579 |
| furniture_decor | 1551 |
| health_beauty | 1032 |
| housewares | 1018 |

**Generated SQL attempts:**

Attempt 1:

```sql
SELECT COALESCE(p.product_category_name, 'NULL') AS category, COUNT(DISTINCT oi.product_id) AS distinct_products_sold FROM order_items oi JOIN orders o ON oi.order_id = o.order_id JOIN products p ON oi.product_id = p.product_id WHERE o.order_status = 'delivered' AND o.order_purchase_timestamp >= '2017-01-01' AND o.order_purchase_timestamp < '2018-01-01' GROUP BY category ORDER BY distinct_products_sold DESC, CASE WHEN category = 'NULL' THEN 0 ELSE 1 END, category ASC LIMIT 10
```

**Generated result:** 10 returned rows; showing first 5.

| category | distinct_products_sold |
| --- | --- |
| cama_mesa_banho | 1626 |
| esporte_lazer | 1579 |
| moveis_decoracao | 1551 |
| beleza_saude | 1032 |
| utilidades_domesticas | 1018 |

**Error:** None; the validated query executed.

**First differing row (position 1):**

- Reference: `('bed_bath_table', 1626)`
- Generated: `('cama_mesa_banho', 1626)`

**Diagnostic comparison:** FAIL on this rerun.

**Likely cause:** Unclear question. The wording says “category” without specifying the English translated label, while the reference uses the English translation and the generated SQL returned the original Portuguese category names. The counts match, but the category values do not.

## hard-02 - PASS on diagnostic rerun

**Question:** For delivered items purchased during 2017, find the highest item-price revenue category for every customer state; items with no category form a NULL category. Exclude freight, break ties by category A to Z with NULL first, return exactly one category per state, and sort state codes A to Z. Return exactly these columns in order: customer_state, category, item_revenue.

**Reference SQL:**

```sql
WITH state_category AS (
  SELECT customer_state, category_english AS category, SUM(price) AS revenue
  FROM sales
  WHERE order_status = 'delivered'
    AND order_date >= '2017-01-01'
    AND order_date < '2018-01-01'
  GROUP BY customer_state, category_english
), ranked AS (
  SELECT customer_state, category, revenue,
         ROW_NUMBER() OVER (
           PARTITION BY customer_state
           ORDER BY revenue DESC, category ASC
         ) AS position
  FROM state_category
)
SELECT customer_state, category, ROUND(revenue, 2) AS item_revenue
FROM ranked
WHERE position = 1
ORDER BY customer_state ASC
```

**Reference result:** 27 returned rows; showing first 5.

| customer_state | category | item_revenue |
| --- | --- | --- |
| AC | sports_leisure | 1404.8 |
| AL | health_beauty | 7817.26 |
| AM | computers | 1340.0 |
| AP | computers | 1437.0 |
| BA | health_beauty | 21581.13 |

**Generated SQL attempts:**

Attempt 1:

```sql
WITH ranked_categories AS (SELECT customer_state, COALESCE(category_english, 'NULL') AS category, SUM(price) AS item_revenue, ROW_NUMBER() OVER (PARTITION BY customer_state ORDER BY SUM(price) DESC, COALESCE(category_english, 'NULL') ASC) AS rn FROM sales WHERE order_status = 'delivered' AND order_date >= '2017-01-01' AND order_date < '2018-01-01' GROUP BY customer_state, category) SELECT customer_state, category, item_revenue FROM ranked_categories WHERE rn = 1 ORDER BY customer_state ASC
```

**Generated result:** 27 returned rows; showing first 5.

| customer_state | category | item_revenue |
| --- | --- | --- |
| AC | sports_leisure | 1404.8 |
| AL | health_beauty | 7817.26 |
| AM | computers | 1340.0 |
| AP | computers | 1437.0 |
| BA | health_beauty | 21581.13 |

**Error:** None; the validated query executed.

**Diagnostic comparison:** PASS on this rerun.

**First differing row:** None; compared values and required order match.

**Likely cause:** This rerun passes. The cause of the earlier incorrect score cannot be determined because its generated SQL and result rows were not saved.

## hard-08 - FAIL on diagnostic rerun

**Question:** For sellers with at least 20 distinct delivered orders purchased during 2017, return delivered order count, average review score, and percentage of their delivered orders received after estimate. Associate an order with a seller if that seller supplied at least one item in it; count each seller-order pair once. Include only orders with both delivery timestamps in the delay denominator, comparing calendar dates only; delivery on the estimated calendar date is on time. Sort by delivered order count descending, break ties by seller ID A to Z, and round averages and percentages to two decimals. Return exactly these columns in order: seller_id, delivered_order_count, average_review_score, late_order_percent.

**Reference SQL:**

```sql
WITH seller_orders AS (
  SELECT DISTINCT i.seller_id, o.order_id, o.order_delivered_customer_date,
         o.order_estimated_delivery_date
  FROM order_items AS i
  JOIN orders AS o ON o.order_id = i.order_id
  WHERE o.order_status = 'delivered'
    AND o.order_purchase_timestamp >= '2017-01-01'
    AND o.order_purchase_timestamp < '2018-01-01'
), seller_counts AS (
  SELECT seller_id, COUNT(*) AS delivered_order_count
  FROM seller_orders
  GROUP BY seller_id
  HAVING COUNT(*) >= 20
), review_scores AS (
  SELECT so.seller_id, AVG(r.review_score) AS average_review_score
  FROM seller_orders AS so
  JOIN order_reviews AS r ON r.order_id = so.order_id
  GROUP BY so.seller_id
), delays AS (
  SELECT seller_id,
         AVG(CASE WHEN date(order_delivered_customer_date) >
                            date(order_estimated_delivery_date)
                  THEN 1.0 ELSE 0.0 END) AS late_rate
  FROM seller_orders
  WHERE order_delivered_customer_date IS NOT NULL
    AND order_estimated_delivery_date IS NOT NULL
  GROUP BY seller_id
)
SELECT c.seller_id, c.delivered_order_count,
       ROUND(r.average_review_score, 2) AS average_review_score,
       ROUND(100.0 * d.late_rate, 2) AS late_order_percent
FROM seller_counts AS c
LEFT JOIN review_scores AS r ON r.seller_id = c.seller_id
LEFT JOIN delays AS d ON d.seller_id = c.seller_id
ORDER BY c.delivered_order_count DESC, c.seller_id ASC
```

**Reference result:** 429 returned rows; showing first 5.

| seller_id | delivered_order_count | average_review_score | late_order_percent |
| --- | --- | --- | --- |
| cc419e0650a3c5ba77189a1882b7556a | 1173 | 4.17 | 3.84 |
| 4a3ca9315b744ce9f8e9374361493884 | 1097 | 3.85 | 8.75 |
| 6560211a19b47992c3666cc44a7e94c0 | 836 | 4.0 | 4.9 |
| 7a67c85e85bb2ce8582c35f2203ad736 | 784 | 4.34 | 3.32 |
| 1f50f920176fa81dab994f9023523100 | 782 | 4.16 | 9.21 |

**Generated SQL attempts:**

Attempt 1:

```sql
WITH seller_orders AS (SELECT DISTINCT oi.seller_id, o.order_id FROM order_items oi JOIN orders o ON oi.order_id = o.order_id WHERE o.order_status = 'delivered' AND o.order_purchase_timestamp >= '2017-01-01' AND o.order_purchase_timestamp < '2018-01-01'), seller_qualifying AS (SELECT seller_id FROM seller_orders GROUP BY seller_id HAVING COUNT(DISTINCT order_id) >= 20), seller_order_details AS (SELECT so.seller_id, so.order_id, o.order_delivered_customer_date, o.order_estimated_delivery_date, r.review_score FROM seller_orders so JOIN seller_qualifying sq ON so.seller_id = sq.seller_id JOIN orders o ON so.order_id = o.order_id LEFT JOIN order_reviews r ON so.order_id = r.order_id), seller_agg AS (SELECT seller_id, COUNT(DISTINCT order_id) AS delivered_order_count, AVG(review_score) AS avg_score, SUM(CASE WHEN order_delivered_customer_date IS NOT NULL AND order_estimated_delivery_date IS NOT NULL AND date(order_delivered_customer_date) > date(order_estimated_delivery_date) THEN 1 ELSE 0 END) * 100.0 / SUM(CASE WHEN order_delivered_customer_date IS NOT NULL AND order_estimated_delivery_date IS NOT NULL THEN 1 ELSE 0 END) AS late_pct FROM seller_order_details GROUP BY seller_id) SELECT seller_id, delivered_order_count, ROUND(avg_score, 2) AS average_review_score, ROUND(late_pct, 2) AS late_order_percent FROM seller_agg ORDER BY delivered_order_count DESC, seller_id ASC
```

**Generated result:** 429 returned rows; showing first 5.

| seller_id | delivered_order_count | average_review_score | late_order_percent |
| --- | --- | --- | --- |
| cc419e0650a3c5ba77189a1882b7556a | 1173 | 4.17 | 3.74 |
| 4a3ca9315b744ce9f8e9374361493884 | 1097 | 3.85 | 8.66 |
| 6560211a19b47992c3666cc44a7e94c0 | 836 | 4.0 | 5.0 |
| 7a67c85e85bb2ce8582c35f2203ad736 | 784 | 4.34 | 3.31 |
| 1f50f920176fa81dab994f9023523100 | 782 | 4.16 | 9.31 |

**Error:** None; the validated query executed.

**First differing row (position 1):**

- Reference: `('cc419e0650a3c5ba77189a1882b7556a', 1173, 4.17, 3.84)`
- Generated: `('cc419e0650a3c5ba77189a1882b7556a', 1173, 4.17, 3.74)`

**Diagnostic comparison:** FAIL on this rerun.

**Likely cause:** Model error. The generated query joins reviews into seller-order rows before computing late-delivery percentage, so orders with multiple reviews are counted multiple times in that percentage. The reference calculates delay over distinct seller-order pairs.

## hard-11 - FAIL on diagnostic rerun

**Question:** For delivered orders purchased during 2018, return the ten customer states with the greatest number of distinct customers who bought items from at least three distinct non-NULL categories. Identify customers by customer_unique_id; measure categories within each state. Break ties by state code A to Z and return exactly ten states. Return exactly these columns in order: customer_state, multi_category_customer_count.

**Reference SQL:**

```sql
WITH customer_categories AS (
  SELECT s.customer_state, c.customer_unique_id,
         COUNT(DISTINCT category_english) AS category_count
  FROM sales AS s
  JOIN orders AS o ON o.order_id = s.order_id
  JOIN customers AS c ON c.customer_id = o.customer_id
  WHERE s.order_status = 'delivered'
    AND s.order_date >= '2018-01-01'
    AND s.order_date < '2019-01-01'
  GROUP BY s.customer_state, c.customer_unique_id
)
SELECT customer_state,
       SUM(CASE WHEN category_count >= 3 THEN 1 ELSE 0 END)
         AS multi_category_customer_count
FROM customer_categories
GROUP BY customer_state
ORDER BY multi_category_customer_count DESC, customer_state ASC
LIMIT 10
```

**Reference result:** 10 returned rows; showing first 5.

| customer_state | multi_category_customer_count |
| --- | --- |
| SP | 17 |
| MG | 6 |
| RS | 5 |
| RJ | 4 |
| BA | 2 |

**Generated SQL attempts:**

Attempt 1:

```sql
SELECT customers.customer_state AS customer_state, COUNT(DISTINCT customers.customer_unique_id) AS multi_category_customer_count FROM orders JOIN customers ON orders.customer_id = customers.customer_id JOIN order_items ON orders.order_id = order_items.order_id JOIN products ON order_items.product_id = products.product_id LEFT JOIN category_translation ON products.product_category_name = category_translation.product_category_name WHERE orders.order_status = 'delivered' AND orders.order_purchase_timestamp >= '2018-01-01' AND orders.order_purchase_timestamp < '2019-01-01' AND COALESCE(category_translation.product_category_name_english, products.product_category_name) IS NOT NULL GROUP BY customers.customer_state HAVING COUNT(DISTINCT COALESCE(category_translation.product_category_name_english, products.product_category_name)) >= 3 ORDER BY multi_category_customer_count DESC, customer_state ASC LIMIT 10
```

**Generated result:** 10 returned rows; showing first 5.

| customer_state | multi_category_customer_count |
| --- | --- |
| SP | 22581 |
| RJ | 6132 |
| MG | 5883 |
| RS | 2631 |
| PR | 2623 |

**Error:** None; the validated query executed.

**First differing row (position 1):**

- Reference: `('SP', 17)`
- Generated: `('SP', 22581)`

**Diagnostic comparison:** FAIL on this rerun.

**Likely cause:** Model error. The generated query groups only by state and applies the “at least three categories” condition to the whole state, then counts every customer in that state. The reference first calculates category counts per customer within each state, then counts qualifying customers.

## hard-12 - FAIL on diagnostic rerun

**Question:** For delivered orders purchased during 2018, find each category's share of total item-price revenue excluding freight and its cumulative revenue share when categories (including a NULL category for items without a category) are ordered by revenue descending, ties by category A to Z with NULL first. Return all categories in that exact order and round both percentages to two decimals. Return exactly these columns in order: category, revenue_share_percent, cumulative_revenue_share_percent.

**Reference SQL:**

```sql
WITH category_revenue AS (
  SELECT category_english AS category, SUM(price) AS revenue
  FROM sales
  WHERE order_status = 'delivered'
    AND order_date >= '2018-01-01'
    AND order_date < '2019-01-01'
  GROUP BY category_english
), shares AS (
  SELECT category, revenue,
         100.0 * revenue / SUM(revenue) OVER () AS revenue_share,
         100.0 * SUM(revenue) OVER (
           ORDER BY revenue DESC, category ASC
           ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
         ) / SUM(revenue) OVER () AS cumulative_revenue_share
  FROM category_revenue
)
SELECT category, ROUND(revenue_share, 2) AS revenue_share_percent,
       ROUND(cumulative_revenue_share, 2) AS cumulative_revenue_share_percent
FROM shares
ORDER BY revenue DESC, category ASC
```

**Reference result:** 73 returned rows; showing first 5.

| category | revenue_share_percent | cumulative_revenue_share_percent |
| --- | --- | --- |
| health_beauty | 10.47 | 10.47 |
| watches_gifts | 9.53 | 20.0 |
| bed_bath_table | 7.38 | 27.37 |
| sports_leisure | 7.16 | 34.54 |
| computers_accessories | 6.88 | 41.41 |

**Generated SQL attempts:**

Attempt 1:

```sql
WITH cat_rev AS (SELECT COALESCE(category_english, 'NULL') AS category, SUM(price) AS revenue FROM sales WHERE order_status = 'delivered' AND order_date >= '2018-01-01' AND order_date < '2019-01-01' GROUP BY category), total_rev AS (SELECT SUM(revenue) AS total FROM cat_rev), ranked AS (SELECT c.category, c.revenue, (c.revenue * 100.0 / t.total) AS revenue_share_percent, SUM(c.revenue) OVER (ORDER BY c.revenue DESC, CASE WHEN c.category = 'NULL' THEN 0 ELSE 1 END, c.category ASC) * 100.0 / t.total AS cumulative_revenue_share_percent FROM cat_rev c CROSS JOIN total_rev t) SELECT category, ROUND(revenue_share_percent, 2) AS revenue_share_percent, ROUND(cumulative_revenue_share_percent, 2) AS cumulative_revenue_share_percent FROM ranked ORDER BY revenue DESC, CASE WHEN category = 'NULL' THEN 0 ELSE 1 END, category ASC
```

**Generated result:** 73 returned rows; showing first 5.

| category | revenue_share_percent | cumulative_revenue_share_percent |
| --- | --- | --- |
| health_beauty | 10.47 | 10.47 |
| watches_gifts | 9.53 | 20.0 |
| bed_bath_table | 7.38 | 27.37 |
| sports_leisure | 7.16 | 34.54 |
| computers_accessories | 6.88 | 41.41 |

**Error:** None; the validated query executed.

**First differing row (position 23):**

- Reference: `(None, 0.98, 87.07)`
- Generated: `('NULL', 0.98, 87.07)`

**Diagnostic comparison:** FAIL on this rerun.

**Likely cause:** Model error. The generated SQL converts missing categories to the text value `'NULL'`; the reference returns a SQL `NULL`. The first difference is this value mismatch.

## hard-15 - FAIL on diagnostic rerun

**Question:** For delivered order items purchased during 2018, rank sellers within each category (including a NULL category for items without a category) by item-price revenue excluding freight. Return the top two sellers per category, break revenue ties by seller ID A to Z, sort final rows by category A to Z with NULL first then rank ascending, and round revenue to two decimals. Return exactly these columns in order: category, seller_id, seller_rank, item_revenue.

**Reference SQL:**

```sql
WITH seller_category AS (
  SELECT COALESCE(t.product_category_name_english,
                  p.product_category_name) AS category,
         i.seller_id, SUM(i.price) AS revenue
  FROM order_items AS i
  JOIN orders AS o ON o.order_id = i.order_id
  JOIN products AS p ON p.product_id = i.product_id
  LEFT JOIN category_translation AS t
    ON t.product_category_name = p.product_category_name
  WHERE o.order_status = 'delivered'
    AND o.order_purchase_timestamp >= '2018-01-01'
    AND o.order_purchase_timestamp < '2019-01-01'
  GROUP BY COALESCE(t.product_category_name_english,
                    p.product_category_name), i.seller_id
), ranked AS (
  SELECT category, seller_id, revenue,
         ROW_NUMBER() OVER (
           PARTITION BY category
           ORDER BY revenue DESC, seller_id ASC
         ) AS seller_rank
  FROM seller_category
)
SELECT category, seller_id, seller_rank,
       ROUND(revenue, 2) AS item_revenue
FROM ranked
WHERE seller_rank <= 2
ORDER BY category ASC, seller_rank ASC
```

**Reference result:** 143 returned rows; showing first 5.

| category | seller_id | seller_rank | item_revenue |
| --- | --- | --- | --- |
| NULL | c826c40d7b19f62a09e2d7c5e7295ee2 | 1 | 33525.26 |
| NULL | 1ca7077d890b907f89be8c954a02686a | 2 | 5548.9 |
| agro_industry_and_commerce | e59aa562b9f8076dd550fcddf0e73491 | 1 | 23379.3 |
| agro_industry_and_commerce | 6bd69102ab48df500790a8cecfc285c2 | 2 | 2510.0 |
| air_conditioning | fcdd820084f17e9982427971e4e9d47f | 1 | 4640.0 |

**Generated SQL attempts:**

Attempt 1:

```sql
WITH ranked_sellers AS (SELECT COALESCE(category_english, 'NULL') AS category, seller_id, ROUND(SUM(price), 2) AS item_revenue, DENSE_RANK() OVER (PARTITION BY COALESCE(category_english, 'NULL') ORDER BY SUM(price) DESC, seller_id ASC) AS seller_rank FROM sales WHERE order_status = 'delivered' AND order_date >= '2018-01-01' AND order_date < '2019-01-01' GROUP BY category, seller_id) SELECT category, seller_id, seller_rank, item_revenue FROM ranked_sellers WHERE seller_rank <= 2 ORDER BY CASE WHEN category = 'NULL' THEN 0 ELSE 1 END, category ASC, seller_rank ASC
```

Attempt 2:

```sql
WITH sales_with_seller AS (SELECT COALESCE(s.category_english, 'NULL') AS category, oi.seller_id, oi.price, o.order_status, date(o.order_purchase_timestamp) AS order_date FROM order_items oi JOIN orders o ON oi.order_id = o.order_id LEFT JOIN (SELECT DISTINCT product_category_name, product_category_name_english FROM category_translation) ct ON 1=0 LEFT JOIN sales s ON s.order_id = oi.order_id AND s.price = oi.price), ranked_sellers AS (SELECT COALESCE(category_english, 'NULL') AS category, seller_id, ROUND(SUM(price), 2) AS item_revenue, DENSE_RANK() OVER (PARTITION BY COALESCE(category_english, 'NULL') ORDER BY SUM(price) DESC, seller_id ASC) AS seller_rank FROM sales WHERE order_status = 'delivered' AND order_date >= '2018-01-01' AND order_date < '2019-01-01' GROUP BY category, seller_id) SELECT category, seller_id, seller_rank, item_revenue FROM (SELECT COALESCE(sales.category_english, 'NULL') AS category, order_items.seller_id, ROUND(SUM(order_items.price), 2) AS item_revenue, DENSE_RANK() OVER (PARTITION BY COALESCE(sales.category_english, 'NULL') ORDER BY SUM(order_items.price) DESC, order_items.seller_id ASC) AS seller_rank FROM order_items JOIN orders ON order_items.order_id = orders.order_id JOIN sales ON sales.order_id = order_items.order_id AND sales.price = order_items.price WHERE orders.order_status = 'delivered' AND orders.order_purchase_timestamp >= '2018-01-01' AND orders.order_purchase_timestamp < '2019-01-01' GROUP BY category, order_items.seller_id) WHERE seller_rank <= 2 ORDER BY CASE WHEN category = 'NULL' THEN 0 ELSE 1 END, category ASC, seller_rank ASC
```

**Generated result:** 143 returned rows; showing first 5.

| category | seller_id | seller_rank | item_revenue |
| --- | --- | --- | --- |
| NULL | c826c40d7b19f62a09e2d7c5e7295ee2 | 1 | 36427.1 |
| NULL | 1ca7077d890b907f89be8c954a02686a | 2 | 9508.76 |
| agro_industry_and_commerce | e59aa562b9f8076dd550fcddf0e73491 | 1 | 24944.3 |
| agro_industry_and_commerce | 6bd69102ab48df500790a8cecfc285c2 | 2 | 2510.0 |
| air_conditioning | fcdd820084f17e9982427971e4e9d47f | 1 | 14510.0 |

**Error:** None; the validated query executed.

**Repair error:** Attempt 1 failed locally with `OperationalError: no such column: seller_id` because the `sales` view does not expose a seller ID. Attempt 2 executed, but produced incorrect results.

**First differing row (position 1):**

- Reference: `(None, 'c826c40d7b19f62a09e2d7c5e7295ee2', 1, 33525.26)`
- Generated: `('NULL', 'c826c40d7b19f62a09e2d7c5e7295ee2', 1, 36427.1)`

**Diagnostic comparison:** FAIL on this rerun.

**Likely cause:** Model error. The first attempt selects a nonexistent `seller_id` from `sales`. The repair joins `sales` to `order_items` using only `order_id` and `price`, which can match multiple items and inflate or misattribute revenue; it also represents missing categories as the string `'NULL'` instead of SQL `NULL`.
