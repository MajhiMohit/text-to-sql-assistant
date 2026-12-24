# Evaluation question review

All reference SQL below was executed through the validated read-only database path.
Each preview shows at most the first five rows. This is the question set for review; no live LLM evaluation has been run.

## easy-01 (easy)

**Question:** Across all available order records, how many orders are there? Return one total count; row order is not applicable. Return exactly this column: order_count.

**Row order matters:** no

**Reference SQL:**

```sql
SELECT COUNT(*) AS order_count
FROM orders
```

**First rows (1 returned):**

| order_count |
| --- |
| 99441 |

## easy-02 (easy)

**Question:** Across the full dataset, how many orders have status delivered? Return one total count; row order is not applicable. Return exactly this column: delivered_order_count.

**Row order matters:** no

**Reference SQL:**

```sql
SELECT COUNT(*) AS delivered_order_count
FROM orders
WHERE order_status = 'delivered'
```

**First rows (1 returned):**

| delivered_order_count |
| --- |
| 96478 |

## easy-03 (easy)

**Question:** Across all available order records, count orders by status and sort status codes A to Z. Return exactly these columns in order: order_status, order_count.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT order_status, COUNT(*) AS order_count
FROM orders
GROUP BY order_status
ORDER BY order_status ASC
```

**First rows (8 returned):**

| order_status | order_count |
| --- | --- |
| approved | 2 |
| canceled | 625 |
| created | 5 |
| delivered | 96478 |
| invoiced | 314 |

_Preview: first 5 of 8 returned rows._

## easy-04 (easy)

**Question:** Across the full dataset, what is total item-price revenue for delivered orders, excluding freight? Return one amount rounded to two decimals; row order is not applicable. Return exactly this column: delivered_item_revenue.

**Row order matters:** no

**Reference SQL:**

```sql
SELECT ROUND(SUM(price), 2) AS delivered_item_revenue
FROM sales
WHERE order_status = 'delivered'
```

**First rows (1 returned):**

| delivered_item_revenue |
| --- |
| 13221498.11 |

## easy-05 (easy)

**Question:** Across the full dataset, what is the total freight charged on delivered order items? Return one amount rounded to two decimals; row order is not applicable. Return exactly this column: delivered_freight.

**Row order matters:** no

**Reference SQL:**

```sql
SELECT ROUND(SUM(freight_value), 2) AS delivered_freight
FROM sales
WHERE order_status = 'delivered'
```

**First rows (1 returned):**

| delivered_freight |
| --- |
| 2198275.64 |

## easy-06 (easy)

**Question:** Across all order items regardless of order status, what is the average item price? Return one amount rounded to two decimals; row order is not applicable. Return exactly this column: average_item_price.

**Row order matters:** no

**Reference SQL:**

```sql
SELECT ROUND(AVG(price), 2) AS average_item_price
FROM sales
```

**First rows (1 returned):**

| average_item_price |
| --- |
| 120.65 |

## easy-07 (easy)

**Question:** Across payment records for all orders and dates, return total payment value by payment type, sorted by payment type A to Z and rounded to two decimals. Return exactly these columns in order: payment_type, total_payment_value.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT payment_type, ROUND(SUM(payment_value), 2) AS total_payment_value
FROM order_payments
GROUP BY payment_type
ORDER BY payment_type ASC
```

**First rows (5 returned):**

| payment_type | total_payment_value |
| --- | --- |
| boleto | 2869361.27 |
| credit_card | 12542084.19 |
| debit_card | 217989.79 |
| not_defined | 0.0 |
| voucher | 379436.87 |

## easy-08 (easy)

**Question:** Across all review records and dates, what is the average review score? Return one number rounded to two decimals; row order is not applicable. Return exactly this column: average_review_score.

**Row order matters:** no

**Reference SQL:**

```sql
SELECT ROUND(AVG(review_score), 2) AS average_review_score
FROM order_reviews
```

**First rows (1 returned):**

| average_review_score |
| --- |
| 4.09 |

## easy-09 (easy)

**Question:** Across the full dataset, count delivered orders by customer state. Sort state codes A to Z. Return exactly these columns in order: customer_state, delivered_order_count.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT customer_state, COUNT(DISTINCT order_id) AS delivered_order_count
FROM sales
WHERE order_status = 'delivered'
GROUP BY customer_state
ORDER BY customer_state ASC
```

**First rows (27 returned):**

| customer_state | delivered_order_count |
| --- | --- |
| AC | 80 |
| AL | 397 |
| AM | 145 |
| AP | 67 |
| BA | 3256 |

_Preview: first 5 of 27 returned rows._

## easy-10 (easy)

**Question:** Across the product catalog, count products by their English category name, falling back to the original category name when no translation exists; products with no category belong to a NULL group. Sort category names A to Z with NULL first. Return exactly these columns in order: category, product_count.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT COALESCE(t.product_category_name_english, p.product_category_name) AS category,
       COUNT(*) AS product_count
FROM products AS p
LEFT JOIN category_translation AS t
  ON t.product_category_name = p.product_category_name
GROUP BY COALESCE(t.product_category_name_english, p.product_category_name)
ORDER BY category ASC
```

**First rows (74 returned):**

| category | product_count |
| --- | --- |
| NULL | 610 |
| agro_industry_and_commerce | 74 |
| air_conditioning | 124 |
| art | 55 |
| arts_and_craftmanship | 19 |

_Preview: first 5 of 74 returned rows._

## easy-11 (easy)

**Question:** Across the full seller catalog, count sellers by state and sort state codes A to Z. Return exactly these columns in order: seller_state, seller_count.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT seller_state, COUNT(*) AS seller_count
FROM sellers
GROUP BY seller_state
ORDER BY seller_state ASC
```

**First rows (23 returned):**

| seller_state | seller_count |
| --- | --- |
| AC | 1 |
| AM | 1 |
| BA | 19 |
| CE | 13 |
| DF | 30 |

_Preview: first 5 of 23 returned rows._

## easy-12 (easy)

**Question:** For delivered orders purchased from 2018-01-01 inclusive through 2019-01-01 exclusive, count orders by purchase month. Include months with at least one delivered order and sort months chronologically. Return exactly these columns in order: purchase_month, delivered_order_count.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT substr(order_date, 1, 7) AS purchase_month,
       COUNT(DISTINCT order_id) AS delivered_order_count
FROM sales
WHERE order_status = 'delivered'
  AND order_date >= '2018-01-01'
  AND order_date < '2019-01-01'
GROUP BY substr(order_date, 1, 7)
ORDER BY purchase_month ASC
```

**First rows (8 returned):**

| purchase_month | delivered_order_count |
| --- | --- |
| 2018-01 | 7069 |
| 2018-02 | 6555 |
| 2018-03 | 7003 |
| 2018-04 | 6798 |
| 2018-05 | 6749 |

_Preview: first 5 of 8 returned rows._

## easy-13 (easy)

**Question:** For delivered order items purchased from 2018-07-01 inclusive through 2018-08-01 exclusive, return item-price revenue excluding freight by category; items with no category belong to a NULL group. Sort category names A to Z with NULL first and round revenue to two decimals. Return exactly these columns in order: category, item_revenue.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT category_english AS category,
       ROUND(SUM(price), 2) AS item_revenue
FROM sales
WHERE order_status = 'delivered'
  AND order_date >= '2018-07-01'
  AND order_date < '2018-08-01'
GROUP BY category_english
ORDER BY category ASC
```

**First rows (67 returned):**

| category | item_revenue |
| --- | --- |
| NULL | 4612.0 |
| agro_industry_and_commerce | 6669.82 |
| air_conditioning | 2657.86 |
| art | 1843.2 |
| arts_and_craftmanship | 654.57 |

_Preview: first 5 of 67 returned rows._

## easy-14 (easy)

**Question:** For delivered order items purchased from 2018-07-01 inclusive through 2018-08-01 exclusive, return the five categories with the greatest item-price revenue excluding freight; items with no category form a NULL category. Sort revenue descending, break ties by category name A to Z with NULL first, and return exactly five rows. Return exactly these columns in order: category, item_revenue.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT category_english AS category,
       ROUND(SUM(price), 2) AS item_revenue
FROM sales
WHERE order_status = 'delivered'
  AND order_date >= '2018-07-01'
  AND order_date < '2018-08-01'
GROUP BY category_english
ORDER BY item_revenue DESC, category ASC
LIMIT 5
```

**First rows (5 returned):**

| category | item_revenue |
| --- | --- |
| health_beauty | 103524.22 |
| watches_gifts | 95164.79 |
| housewares | 62583.3 |
| bed_bath_table | 54405.23 |
| sports_leisure | 54015.89 |

## easy-15 (easy)

**Question:** For orders purchased in calendar year 2017, return the number of orders by status. Include every status present and sort status codes A to Z. Return exactly these columns in order: order_status, order_count.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT order_status, COUNT(*) AS order_count
FROM orders
WHERE order_purchase_timestamp >= '2017-01-01'
  AND order_purchase_timestamp < '2018-01-01'
GROUP BY order_status
ORDER BY order_status ASC
```

**First rows (8 returned):**

| order_status | order_count |
| --- | --- |
| approved | 2 |
| canceled | 265 |
| created | 4 |
| delivered | 43428 |
| invoiced | 175 |

_Preview: first 5 of 8 returned rows._

## medium-01 (medium)

**Question:** For delivered orders purchased from 2017-01-01 inclusive through 2019-01-01 exclusive and with a recorded customer delivery timestamp, what is the average number of days from purchase to customer delivery? Return one number rounded to two decimals; row order is not applicable. Return exactly this column: average_delivery_days.

**Row order matters:** no

**Reference SQL:**

```sql
SELECT ROUND(AVG(julianday(order_delivered_customer_date) -
                 julianday(order_purchase_timestamp)), 2) AS average_delivery_days
FROM orders
WHERE order_status = 'delivered'
  AND order_delivered_customer_date IS NOT NULL
  AND order_purchase_timestamp >= '2017-01-01'
  AND order_purchase_timestamp < '2019-01-01'
```

**First rows (1 returned):**

| average_delivery_days |
| --- |
| 12.54 |

## medium-02 (medium)

**Question:** For delivered orders purchased during 2018, return the ten orders with the greatest total item-price revenue excluding freight. Sort revenue descending, break ties by order ID A to Z, and return exactly ten rows. Return exactly these columns in order: order_id, item_revenue.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT order_id, ROUND(SUM(price), 2) AS item_revenue
FROM sales
WHERE order_status = 'delivered'
  AND order_date >= '2018-01-01'
  AND order_date < '2019-01-01'
GROUP BY order_id
ORDER BY item_revenue DESC, order_id ASC
LIMIT 10
```

**First rows (10 returned):**

| order_id | item_revenue |
| --- | --- |
| 736e1922ae60d0d6a89247b851902527 | 7160.0 |
| fefacc66af859508bf1a7934eab1e97f | 6729.0 |
| 8dbc85d1447242f3b127dda390d56e19 | 4590.0 |
| d2f270487125ddc41fd134c4003ad1d7 | 4400.0 |
| 426a9742b533fc6fed17d1fd6d143d7e | 4399.87 |

_Preview: first 5 of 10 returned rows._

## medium-03 (medium)

**Question:** For delivered order items purchased during 2018, calculate item-price revenue excluding freight by month. Include months with at least one delivered item and sort chronologically; round revenue to two decimals. Return exactly these columns in order: purchase_month, item_revenue.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT substr(order_date, 1, 7) AS purchase_month,
       ROUND(SUM(price), 2) AS item_revenue
FROM sales
WHERE order_status = 'delivered'
  AND order_date >= '2018-01-01'
  AND order_date < '2019-01-01'
GROUP BY substr(order_date, 1, 7)
ORDER BY purchase_month ASC
```

**First rows (8 returned):**

| purchase_month | item_revenue |
| --- | --- |
| 2018-01 | 924645.0 |
| 2018-02 | 826437.13 |
| 2018-03 | 953356.25 |
| 2018-04 | 973534.09 |
| 2018-05 | 977544.69 |

_Preview: first 5 of 8 returned rows._

## medium-04 (medium)

**Question:** Across all delivered order items and dates, return the ten sellers with the greatest item-price revenue excluding freight. Sort revenue descending, break ties by seller ID A to Z, and return exactly ten sellers. Return exactly these columns in order: seller_id, item_revenue.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT i.seller_id, ROUND(SUM(i.price), 2) AS item_revenue
FROM order_items AS i
JOIN orders AS o ON o.order_id = i.order_id
WHERE o.order_status = 'delivered'
GROUP BY i.seller_id
ORDER BY item_revenue DESC, i.seller_id ASC
LIMIT 10
```

**First rows (10 returned):**

| seller_id | item_revenue |
| --- | --- |
| 4869f7a5dfa277a7dca6462dcf3b52b2 | 226987.93 |
| 53243585a1d6dc2643021fd1853d8905 | 217940.44 |
| 4a3ca9315b744ce9f8e9374361493884 | 196882.12 |
| fa1c13f2614d7b5c4749cbc52fecda94 | 190917.14 |
| 7c67e1448b00f6e969d365cea6b010ab | 186570.05 |

_Preview: first 5 of 10 returned rows._

## medium-05 (medium)

**Question:** For delivered orders purchased during 2018, calculate each customer state's average order item-price revenue, where each order's revenue is the sum of its item prices excluding freight. Return the five states with the highest average; sort average descending, break ties by state code A to Z, and round averages to two decimals. Return exactly these columns in order: customer_state, average_order_revenue.

**Row order matters:** yes

**Reference SQL:**

```sql
WITH order_revenue AS (
  SELECT order_id, customer_state, SUM(price) AS item_revenue
  FROM sales
  WHERE order_status = 'delivered'
    AND order_date >= '2018-01-01'
    AND order_date < '2019-01-01'
  GROUP BY order_id, customer_state
)
SELECT customer_state,
       ROUND(AVG(item_revenue), 2) AS average_order_revenue
FROM order_revenue
GROUP BY customer_state
ORDER BY average_order_revenue DESC, customer_state ASC
LIMIT 5
```

**First rows (5 returned):**

| customer_state | average_order_revenue |
| --- | --- |
| RR | 255.14 |
| PB | 232.59 |
| RO | 197.83 |
| AC | 196.85 |
| RN | 192.1 |

## medium-06 (medium)

**Question:** For delivered orders purchased during 2018, return the average value of each payment record by payment type. Sort payment types A to Z and round averages to two decimals. Return exactly these columns in order: payment_type, average_payment_value.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT p.payment_type,
       ROUND(AVG(p.payment_value), 2) AS average_payment_value
FROM order_payments AS p
JOIN orders AS o ON o.order_id = p.order_id
WHERE o.order_status = 'delivered'
  AND o.order_purchase_timestamp >= '2018-01-01'
  AND o.order_purchase_timestamp < '2019-01-01'
GROUP BY p.payment_type
ORDER BY p.payment_type ASC
```

**First rows (4 returned):**

| payment_type | average_payment_value |
| --- | --- |
| boleto | 143.26 |
| credit_card | 162.57 |
| debit_card | 154.19 |
| voucher | 68.29 |

## medium-07 (medium)

**Question:** For reviews created from 2018-01-01 inclusive through 2019-01-01 exclusive, return the number of reviews for each score value. Sort score ascending. Return exactly these columns in order: review_score, review_count.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT review_score, COUNT(*) AS review_count
FROM order_reviews
WHERE review_creation_date >= '2018-01-01'
  AND review_creation_date < '2019-01-01'
GROUP BY review_score
ORDER BY review_score ASC
```

**First rows (5 returned):**

| review_score | review_count |
| --- | --- |
| 1 | 6739 |
| 2 | 1793 |
| 3 | 4568 |
| 4 | 10651 |
| 5 | 32413 |

## medium-08 (medium)

**Question:** For reviews attached to orders purchased during 2018, calculate the percentage of reviews that gave score 5 for each purchase month. Sort months chronologically and round percentages to two decimals. Return exactly these columns in order: purchase_month, five_star_review_percent.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT substr(o.order_purchase_timestamp, 1, 7) AS purchase_month,
       ROUND(100.0 * SUM(CASE WHEN r.review_score = 5 THEN 1 ELSE 0 END) /
             COUNT(*), 2) AS five_star_review_percent
FROM order_reviews AS r
JOIN orders AS o ON o.order_id = r.order_id
WHERE o.order_purchase_timestamp >= '2018-01-01'
  AND o.order_purchase_timestamp < '2019-01-01'
GROUP BY substr(o.order_purchase_timestamp, 1, 7)
ORDER BY purchase_month ASC
```

**First rows (10 returned):**

| purchase_month | five_star_review_percent |
| --- | --- |
| 2018-01 | 56.55 |
| 2018-02 | 50.9 |
| 2018-03 | 49.07 |
| 2018-04 | 59.43 |
| 2018-05 | 60.67 |

_Preview: first 5 of 10 returned rows._

## medium-09 (medium)

**Question:** For delivered order items purchased from 2018-01-01 inclusive through 2018-04-01 exclusive, return item count and average item price by category; items with no category belong to a NULL group. Sort category names A to Z with NULL first and round average price to two decimals. Return exactly these columns in order: category, item_count, average_item_price.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT category_english AS category, COUNT(*) AS item_count,
       ROUND(AVG(price), 2) AS average_item_price
FROM sales
WHERE order_status = 'delivered'
  AND order_date >= '2018-01-01'
  AND order_date < '2018-04-01'
GROUP BY category_english
ORDER BY category ASC
```

**First rows (70 returned):**

| category | item_count | average_item_price |
| --- | --- | --- |
| NULL | 443 | 113.57 |
| agro_industry_and_commerce | 70 | 262.85 |
| air_conditioning | 65 | 150.91 |
| art | 38 | 111.03 |
| audio | 75 | 230.07 |

_Preview: first 5 of 70 returned rows._

## medium-10 (medium)

**Question:** For delivered order items purchased during 2018, return the five seller states with the greatest total freight charges. Sort freight descending, break ties by state code A to Z, and round totals to two decimals. Return exactly these columns in order: seller_state, total_freight.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT seller_state, ROUND(SUM(freight_value), 2) AS total_freight
FROM sales
WHERE order_status = 'delivered'
  AND order_date >= '2018-01-01'
  AND order_date < '2019-01-01'
GROUP BY seller_state
ORDER BY total_freight DESC, seller_state ASC
LIMIT 5
```

**First rows (5 returned):**

| seller_state | total_freight |
| --- | --- |
| SP | 810514.4 |
| PR | 117399.03 |
| MG | 104013.21 |
| RJ | 56671.84 |
| SC | 55172.6 |

## medium-11 (medium)

**Question:** For delivered orders purchased during 2018, return each customer state's percentage of all delivered orders in that same period. Sort state codes A to Z and round percentages to two decimals. Return exactly these columns in order: customer_state, order_percent.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT customer_state,
       ROUND(100.0 * COUNT(DISTINCT order_id) /
             (SELECT COUNT(DISTINCT order_id)
              FROM sales
              WHERE order_status = 'delivered'
                AND order_date >= '2018-01-01'
                AND order_date < '2019-01-01'), 2) AS order_percent
FROM sales
WHERE order_status = 'delivered'
  AND order_date >= '2018-01-01'
  AND order_date < '2019-01-01'
GROUP BY customer_state
ORDER BY customer_state ASC
```

**First rows (27 returned):**

| customer_state | order_percent |
| --- | --- |
| AC | 0.05 |
| AL | 0.38 |
| AM | 0.14 |
| AP | 0.07 |
| BA | 3.27 |

_Preview: first 5 of 27 returned rows._

## medium-12 (medium)

**Question:** For payment records on delivered orders purchased during 2018, calculate the average installment count by payment type. Sort by average installments descending, break ties by payment type A to Z, and round averages to two decimals. Return exactly these columns in order: payment_type, average_installments.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT p.payment_type,
       ROUND(AVG(p.payment_installments), 2) AS average_installments
FROM order_payments AS p
JOIN orders AS o ON o.order_id = p.order_id
WHERE o.order_status = 'delivered'
  AND o.order_purchase_timestamp >= '2018-01-01'
  AND o.order_purchase_timestamp < '2019-01-01'
GROUP BY p.payment_type
ORDER BY average_installments DESC, p.payment_type ASC
```

**First rows (4 returned):**

| payment_type | average_installments |
| --- | --- |
| credit_card | 3.3 |
| boleto | 1.0 |
| debit_card | 1.0 |
| voucher | 1.0 |

## medium-13 (medium)

**Question:** For delivered order items purchased during 2017, count distinct products sold by category; products with no category belong to a NULL group. Sort product count descending, break ties by category name A to Z with NULL first, and return the ten largest categories. Return exactly these columns in order: category, distinct_products_sold.

**Row order matters:** yes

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

**First rows (10 returned):**

| category | distinct_products_sold |
| --- | --- |
| bed_bath_table | 1626 |
| sports_leisure | 1579 |
| furniture_decor | 1551 |
| health_beauty | 1032 |
| housewares | 1018 |

_Preview: first 5 of 10 returned rows._

## medium-14 (medium)

**Question:** For delivered order items purchased during 2018, count items for each customer-state and seller-state pair. Sort item count descending, then customer state A to Z, then seller state A to Z; return ten pairs. Return exactly these columns in order: customer_state, seller_state, item_count.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT customer_state, seller_state, COUNT(*) AS item_count
FROM sales
WHERE order_status = 'delivered'
  AND order_date >= '2018-01-01'
  AND order_date < '2019-01-01'
GROUP BY customer_state, seller_state
ORDER BY item_count DESC, customer_state ASC, seller_state ASC
LIMIT 10
```

**First rows (10 returned):**

| customer_state | seller_state | item_count |
| --- | --- | --- |
| SP | SP | 20715 |
| RJ | SP | 4774 |
| MG | SP | 4476 |
| RS | SP | 2108 |
| SP | PR | 2056 |

_Preview: first 5 of 10 returned rows._

## medium-15 (medium)

**Question:** For delivered orders purchased during 2018 with both customer-delivery and estimated-delivery timestamps, calculate average delivery variance in whole calendar days by customer state: compare date(delivery) with date(estimate), so delivery on the same date has zero variance; positive means later and negative means earlier. Sort state codes A to Z and round averages to two decimals. Return exactly these columns in order: customer_state, average_days_vs_estimate.

**Row order matters:** yes

**Reference SQL:**

```sql
WITH order_states AS (
  SELECT o.order_id, c.customer_state
  FROM orders AS o
  JOIN customers AS c ON c.customer_id = o.customer_id
  WHERE o.order_status = 'delivered'
    AND o.order_purchase_timestamp >= '2018-01-01'
    AND o.order_purchase_timestamp < '2019-01-01'
)
SELECT s.customer_state,
       ROUND(AVG(julianday(date(o.order_delivered_customer_date)) -
                 julianday(date(o.order_estimated_delivery_date))), 2)
         AS average_days_vs_estimate
FROM orders AS o
JOIN order_states AS s ON s.order_id = o.order_id
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
  AND o.order_estimated_delivery_date IS NOT NULL
GROUP BY s.customer_state
ORDER BY s.customer_state ASC
```

**First rows (27 returned):**

| customer_state | average_days_vs_estimate |
| --- | --- |
| AC | -23.11 |
| AL | -8.78 |
| AM | -22.04 |
| AP | -22.54 |
| BA | -9.98 |

_Preview: first 5 of 27 returned rows._

## medium-16 (medium)

**Question:** For delivered orders purchased during 2018 with both delivery timestamps, calculate the percentage delivered after the estimate by customer state, comparing calendar dates only; delivery on the estimated calendar date is on time. Sort state codes A to Z and round percentages to two decimals. Return exactly these columns in order: customer_state, late_delivery_percent.

**Row order matters:** yes

**Reference SQL:**

```sql
WITH order_states AS (
  SELECT o.order_id, c.customer_state
  FROM orders AS o
  JOIN customers AS c ON c.customer_id = o.customer_id
  WHERE o.order_status = 'delivered'
    AND o.order_purchase_timestamp >= '2018-01-01'
    AND o.order_purchase_timestamp < '2019-01-01'
)
SELECT s.customer_state,
       ROUND(100.0 * AVG(CASE
         WHEN date(o.order_delivered_customer_date) >
              date(o.order_estimated_delivery_date) THEN 1.0
         ELSE 0.0 END), 2) AS late_delivery_percent
FROM orders AS o
JOIN order_states AS s ON s.order_id = o.order_id
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
  AND o.order_estimated_delivery_date IS NOT NULL
GROUP BY s.customer_state
ORDER BY s.customer_state ASC
```

**First rows (27 returned):**

| customer_state | late_delivery_percent |
| --- | --- |
| AC | 3.7 |
| AL | 22.22 |
| AM | 4.17 |
| AP | 0.0 |
| BA | 14.08 |

_Preview: first 5 of 27 returned rows._

## medium-17 (medium)

**Question:** For delivered orders purchased during 2018, return the ten orders with the highest total freight charges. Sort freight descending, break ties by order ID A to Z, and round totals to two decimals. Return exactly these columns in order: order_id, total_freight.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT order_id, ROUND(SUM(freight_value), 2) AS total_freight
FROM sales
WHERE order_status = 'delivered'
  AND order_date >= '2018-01-01'
  AND order_date < '2019-01-01'
GROUP BY order_id
ORDER BY total_freight DESC, order_id ASC
LIMIT 10
```

**First rows (10 returned):**

| order_id | total_freight |
| --- | --- |
| cf4659487be50c0c317cff3564c4a840 | 1794.96 |
| cfed507ac357129f750f05a0d7d71b15 | 711.33 |
| 71dab1155600756af6de79de92e712e3 | 626.64 |
| 17784b9fbb37fb0bdc230d8ed6f6b355 | 502.98 |
| c52c7fbe316b5b9d549e8a25206b8a1f | 458.73 |

_Preview: first 5 of 10 returned rows._

## medium-18 (medium)

**Question:** For delivered orders purchased during 2018, calculate the average number of items per order for each purchase month. Include months with delivered orders and sort chronologically; round averages to two decimals. Return exactly these columns in order: purchase_month, average_items_per_order.

**Row order matters:** yes

**Reference SQL:**

```sql
WITH item_counts AS (
  SELECT order_id, substr(order_date, 1, 7) AS purchase_month,
         COUNT(*) AS item_count
  FROM sales
  WHERE order_status = 'delivered'
    AND order_date >= '2018-01-01'
    AND order_date < '2019-01-01'
  GROUP BY order_id, substr(order_date, 1, 7)
)
SELECT purchase_month, ROUND(AVG(item_count), 2) AS average_items_per_order
FROM item_counts
GROUP BY purchase_month
ORDER BY purchase_month ASC
```

**First rows (8 returned):**

| purchase_month | average_items_per_order |
| --- | --- |
| 2018-01 | 1.14 |
| 2018-02 | 1.15 |
| 2018-03 | 1.14 |
| 2018-04 | 1.15 |
| 2018-05 | 1.16 |

_Preview: first 5 of 8 returned rows._

## medium-19 (medium)

**Question:** For payment records on delivered orders purchased during 2018, return total payment value and average installment count by payment type. Sort payment types A to Z and round both measures to two decimals. Return exactly these columns in order: payment_type, total_payment_value, average_installments.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT p.payment_type,
       ROUND(SUM(p.payment_value), 2) AS total_payment_value,
       ROUND(AVG(p.payment_installments), 2) AS average_installments
FROM order_payments AS p
JOIN orders AS o ON o.order_id = p.order_id
WHERE o.order_status = 'delivered'
  AND o.order_purchase_timestamp >= '2018-01-01'
  AND o.order_purchase_timestamp < '2019-01-01'
GROUP BY p.payment_type
ORDER BY p.payment_type ASC
```

**First rows (4 returned):**

| payment_type | total_payment_value | average_installments |
| --- | --- | --- |
| boleto | 1432274.41 | 1.0 |
| credit_card | 6676846.6 | 3.3 |
| debit_card | 166221.4 | 1.0 |
| voucher | 177632.79 | 1.0 |

## medium-20 (medium)

**Question:** For delivered orders purchased during 2018, how many distinct customers placed at least two such orders? Identify a customer by customer_unique_id. Return one count; row order is not applicable. Return exactly this column: repeat_customer_count.

**Row order matters:** no

**Reference SQL:**

```sql
WITH customer_orders AS (
  SELECT c.customer_unique_id, COUNT(DISTINCT o.order_id) AS order_count
  FROM orders AS o
  JOIN customers AS c ON c.customer_id = o.customer_id
  WHERE o.order_status = 'delivered'
    AND o.order_purchase_timestamp >= '2018-01-01'
    AND o.order_purchase_timestamp < '2019-01-01'
  GROUP BY c.customer_unique_id
)
SELECT COUNT(*) AS repeat_customer_count
FROM customer_orders
WHERE order_count >= 2
```

**First rows (1 returned):**

| repeat_customer_count |
| --- |
| 1086 |

## hard-01 (hard)

**Question:** For delivered items purchased during 2018 Q1 (2018-01-01 inclusive through 2018-04-01 exclusive), find the highest-revenue category for each month using item price excluding freight; items with no category form a NULL category. Break monthly revenue ties by category A to Z with NULL first and return one category per month, months chronologically. Return exactly these columns in order: purchase_month, category, item_revenue.

**Row order matters:** yes

**Reference SQL:**

```sql
WITH monthly_category AS (
  SELECT substr(order_date, 1, 7) AS purchase_month,
         category_english AS category,
         SUM(price) AS item_revenue
  FROM sales
  WHERE order_status = 'delivered'
    AND order_date >= '2018-01-01'
    AND order_date < '2018-04-01'
  GROUP BY substr(order_date, 1, 7), category_english
), ranked AS (
  SELECT purchase_month, category, item_revenue,
         ROW_NUMBER() OVER (
           PARTITION BY purchase_month
           ORDER BY item_revenue DESC, category ASC
         ) AS position
  FROM monthly_category
)
SELECT purchase_month, category, ROUND(item_revenue, 2) AS item_revenue
FROM ranked
WHERE position = 1
ORDER BY purchase_month ASC
```

**First rows (3 returned):**

| purchase_month | category | item_revenue |
| --- | --- | --- |
| 2018-01 | sports_leisure | 86172.83 |
| 2018-02 | computers_accessories | 100131.99 |
| 2018-03 | watches_gifts | 95661.18 |

## hard-02 (hard)

**Question:** For delivered items purchased during 2017, find the highest item-price revenue category for every customer state; items with no category form a NULL category. Exclude freight, break ties by category A to Z with NULL first, return exactly one category per state, and sort state codes A to Z. Return exactly these columns in order: customer_state, category, item_revenue.

**Row order matters:** yes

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

**First rows (27 returned):**

| customer_state | category | item_revenue |
| --- | --- | --- |
| AC | sports_leisure | 1404.8 |
| AL | health_beauty | 7817.26 |
| AM | computers | 1340.0 |
| AP | computers | 1437.0 |
| BA | health_beauty | 21581.13 |

_Preview: first 5 of 27 returned rows._

## hard-03 (hard)

**Question:** For delivered items purchased during 2018, calculate monthly item-price revenue excluding freight for each seller, but show only the ten sellers with the greatest full-year revenue. For each shown seller and active month, include that month's revenue and the change from the seller's previous active month; order by seller ID A to Z, then month chronologically, and round monetary values to two decimals. Return exactly these columns in order: seller_id, purchase_month, item_revenue, change_from_previous_active_month.

**Row order matters:** yes

**Reference SQL:**

```sql
WITH seller_year AS (
  SELECT seller_id, SUM(price) AS yearly_revenue
  FROM order_items AS i
  JOIN orders AS o ON o.order_id = i.order_id
  WHERE o.order_status = 'delivered'
    AND o.order_purchase_timestamp >= '2018-01-01'
    AND o.order_purchase_timestamp < '2019-01-01'
  GROUP BY seller_id
), top_sellers AS (
  SELECT seller_id
  FROM seller_year
  ORDER BY yearly_revenue DESC, seller_id ASC
  LIMIT 10
), monthly AS (
  SELECT i.seller_id,
         substr(o.order_purchase_timestamp, 1, 7) AS purchase_month,
         SUM(i.price) AS item_revenue
  FROM order_items AS i
  JOIN orders AS o ON o.order_id = i.order_id
  JOIN top_sellers AS t ON t.seller_id = i.seller_id
  WHERE o.order_status = 'delivered'
    AND o.order_purchase_timestamp >= '2018-01-01'
    AND o.order_purchase_timestamp < '2019-01-01'
  GROUP BY i.seller_id, substr(o.order_purchase_timestamp, 1, 7)
), compared AS (
  SELECT seller_id, purchase_month, item_revenue,
         item_revenue - LAG(item_revenue) OVER (
           PARTITION BY seller_id ORDER BY purchase_month
         ) AS change_from_previous_active_month
  FROM monthly
)
SELECT seller_id, purchase_month,
       ROUND(item_revenue, 2) AS item_revenue,
       ROUND(change_from_previous_active_month, 2)
         AS change_from_previous_active_month
FROM compared
ORDER BY seller_id ASC, purchase_month ASC
```

**First rows (79 returned):**

| seller_id | purchase_month | item_revenue | change_from_previous_active_month |
| --- | --- | --- | --- |
| 1025f0e2d44d7041d6cf58b6550e0bfa | 2018-01 | 8808.7 | NULL |
| 1025f0e2d44d7041d6cf58b6550e0bfa | 2018-02 | 4256.8 | -4551.9 |
| 1025f0e2d44d7041d6cf58b6550e0bfa | 2018-03 | 12553.67 | 8296.87 |
| 1025f0e2d44d7041d6cf58b6550e0bfa | 2018-04 | 15110.65 | 2556.98 |
| 1025f0e2d44d7041d6cf58b6550e0bfa | 2018-05 | 17491.96 | 2381.31 |

_Preview: first 5 of 79 returned rows._

## hard-04 (hard)

**Question:** For customer cohorts whose first-ever order was purchased from 2017-01-01 inclusive through 2019-01-01 exclusive, return the first-order month, the number of distinct customers in that cohort, and how many of those customers placed at least one delivered order during that same first-order month. Identify customers by customer_unique_id; sort cohorts chronologically. Return exactly these columns in order: cohort_month, customer_count, customers_with_delivered_order_in_first_month.

**Row order matters:** yes

**Reference SQL:**

```sql
WITH customer_orders AS (
  SELECT c.customer_unique_id, o.order_id, o.order_status,
         o.order_purchase_timestamp,
         MIN(o.order_purchase_timestamp) OVER (
           PARTITION BY c.customer_unique_id
         ) AS first_purchase
  FROM orders AS o
  JOIN customers AS c ON c.customer_id = o.customer_id
), cohorts AS (
  SELECT DISTINCT customer_unique_id,
         substr(first_purchase, 1, 7) AS cohort_month
  FROM customer_orders
  WHERE first_purchase >= '2017-01-01'
    AND first_purchase < '2019-01-01'
), delivered_first_month AS (
  SELECT DISTINCT co.customer_unique_id
  FROM customer_orders AS co
  WHERE co.order_status = 'delivered'
    AND substr(co.order_purchase_timestamp, 1, 7) =
        substr(co.first_purchase, 1, 7)
)
SELECT c.cohort_month, COUNT(*) AS customer_count,
       SUM(CASE WHEN d.customer_unique_id IS NOT NULL THEN 1 ELSE 0 END)
         AS customers_with_delivered_order_in_first_month
FROM cohorts AS c
LEFT JOIN delivered_first_month AS d
  ON d.customer_unique_id = c.customer_unique_id
GROUP BY c.cohort_month
ORDER BY c.cohort_month ASC
```

**First rows (22 returned):**

| cohort_month | customer_count | customers_with_delivered_order_in_first_month |
| --- | --- | --- |
| 2017-01 | 764 | 717 |
| 2017-02 | 1752 | 1627 |
| 2017-03 | 2636 | 2502 |
| 2017-04 | 2352 | 2254 |
| 2017-05 | 3596 | 3451 |

_Preview: first 5 of 22 returned rows._

## hard-05 (hard)

**Question:** For payment records belonging to delivered orders purchased during 2018, calculate each payment type's percentage of total payment value. Sort payment types A to Z and round percentages to two decimals. Return exactly these columns in order: payment_type, payment_value_percent.

**Row order matters:** yes

**Reference SQL:**

```sql
WITH payment_totals AS (
  SELECT p.payment_type, SUM(p.payment_value) AS payment_value
  FROM order_payments AS p
  JOIN orders AS o ON o.order_id = p.order_id
  WHERE o.order_status = 'delivered'
    AND o.order_purchase_timestamp >= '2018-01-01'
    AND o.order_purchase_timestamp < '2019-01-01'
  GROUP BY p.payment_type
)
SELECT payment_type,
       ROUND(100.0 * payment_value / SUM(payment_value) OVER (), 2)
         AS payment_value_percent
FROM payment_totals
ORDER BY payment_type ASC
```

**First rows (4 returned):**

| payment_type | payment_value_percent |
| --- | --- |
| boleto | 16.94 |
| credit_card | 78.99 |
| debit_card | 1.97 |
| voucher | 2.1 |

## hard-06 (hard)

**Question:** For reviews attached to delivered orders purchased during 2017 or 2018 with both delivery timestamps, classify each review as early, on_time, or late by comparing calendar dates only; delivery on the estimated calendar date is on_time. Return review count and average score by class, sorted by class A to Z, with the average rounded to two decimals. Return exactly these columns in order: delivery_class, review_count, average_review_score.

**Row order matters:** yes

**Reference SQL:**

```sql
WITH classified AS (
  SELECT r.review_id, r.review_score,
         CASE
           WHEN date(o.order_delivered_customer_date) <
                date(o.order_estimated_delivery_date) THEN 'early'
           WHEN date(o.order_delivered_customer_date) >
                date(o.order_estimated_delivery_date) THEN 'late'
           ELSE 'on_time'
         END AS delivery_class
  FROM order_reviews AS r
  JOIN orders AS o ON o.order_id = r.order_id
  WHERE o.order_status = 'delivered'
    AND o.order_delivered_customer_date IS NOT NULL
    AND o.order_estimated_delivery_date IS NOT NULL
    AND o.order_purchase_timestamp >= '2017-01-01'
    AND o.order_purchase_timestamp < '2019-01-01'
)
SELECT delivery_class, COUNT(*) AS review_count,
       ROUND(AVG(review_score), 2) AS average_review_score
FROM classified
GROUP BY delivery_class
ORDER BY delivery_class ASC
```

**First rows (3 returned):**

| delivery_class | review_count | average_review_score |
| --- | --- | --- |
| early | 88390 | 4.29 |
| late | 6406 | 2.27 |
| on_time | 1291 | 4.03 |

## hard-07 (hard)

**Question:** For delivered order items purchased during 2018, calculate each category's freight share as total freight divided by total item price plus total freight; items with no category form a NULL category. Return the eight highest shares, sort percentage descending, break ties by category A to Z with NULL first, and round percentages to two decimals. Return exactly these columns in order: category, freight_share_percent.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT category_english AS category,
       ROUND(100.0 * SUM(freight_value) /
             (SUM(price) + SUM(freight_value)), 2) AS freight_share_percent
FROM sales
WHERE order_status = 'delivered'
  AND order_date >= '2018-01-01'
  AND order_date < '2019-01-01'
GROUP BY category_english
ORDER BY freight_share_percent DESC, category ASC
LIMIT 8
```

**First rows (8 returned):**

| category | freight_share_percent |
| --- | --- |
| home_comfort_2 | 46.78 |
| cds_dvds_musicals | 44.72 |
| dvds_blu_ray | 32.37 |
| furniture_mattress_and_upholstery | 31.59 |
| flowers | 31.0 |

_Preview: first 5 of 8 returned rows._

## hard-08 (hard)

**Question:** For sellers with at least 20 distinct delivered orders purchased during 2017, return delivered order count, average review score, and percentage of their delivered orders received after estimate. Associate an order with a seller if that seller supplied at least one item in it; count each seller-order pair once. Include only orders with both delivery timestamps in the delay denominator, comparing calendar dates only; delivery on the estimated calendar date is on time. Sort by delivered order count descending, break ties by seller ID A to Z, and round averages and percentages to two decimals. Return exactly these columns in order: seller_id, delivered_order_count, average_review_score, late_order_percent.

**Row order matters:** yes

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

**First rows (429 returned):**

| seller_id | delivered_order_count | average_review_score | late_order_percent |
| --- | --- | --- | --- |
| cc419e0650a3c5ba77189a1882b7556a | 1173 | 4.17 | 3.84 |
| 4a3ca9315b744ce9f8e9374361493884 | 1097 | 3.85 | 8.75 |
| 6560211a19b47992c3666cc44a7e94c0 | 836 | 4.0 | 4.9 |
| 7a67c85e85bb2ce8582c35f2203ad736 | 784 | 4.34 | 3.32 |
| 1f50f920176fa81dab994f9023523100 | 782 | 4.16 | 9.21 |

_Preview: first 5 of 429 returned rows._

## hard-09 (hard)

**Question:** For delivered orders purchased during 2018, calculate each month's repeat-customer rate: distinct customer_unique_id values with more than one delivered order in that same month divided by distinct customer_unique_id values with at least one delivered order in that month. Sort months chronologically and round percentages to two decimals. Return exactly these columns in order: purchase_month, active_customers, repeat_customers, repeat_customer_percent.

**Row order matters:** yes

**Reference SQL:**

```sql
WITH customer_month_orders AS (
  SELECT substr(o.order_purchase_timestamp, 1, 7) AS purchase_month,
         c.customer_unique_id, COUNT(DISTINCT o.order_id) AS order_count
  FROM orders AS o
  JOIN customers AS c ON c.customer_id = o.customer_id
  WHERE o.order_status = 'delivered'
    AND o.order_purchase_timestamp >= '2018-01-01'
    AND o.order_purchase_timestamp < '2019-01-01'
  GROUP BY substr(o.order_purchase_timestamp, 1, 7), c.customer_unique_id
)
SELECT purchase_month, COUNT(*) AS active_customers,
       SUM(CASE WHEN order_count > 1 THEN 1 ELSE 0 END)
         AS repeat_customers,
       ROUND(100.0 * SUM(CASE WHEN order_count > 1 THEN 1 ELSE 0 END) /
             COUNT(*), 2) AS repeat_customer_percent
FROM customer_month_orders
GROUP BY purchase_month
ORDER BY purchase_month ASC
```

**First rows (8 returned):**

| purchase_month | active_customers | repeat_customers | repeat_customer_percent |
| --- | --- | --- | --- |
| 2018-01 | 6974 | 94 | 1.35 |
| 2018-02 | 6400 | 146 | 2.28 |
| 2018-03 | 6914 | 88 | 1.27 |
| 2018-04 | 6744 | 52 | 0.77 |
| 2018-05 | 6693 | 53 | 0.79 |

_Preview: first 5 of 8 returned rows._

## hard-10 (hard)

**Question:** For all orders purchased during 2018 regardless of status, calculate monthly order count and canceled-order percentage. Sort months chronologically and round percentages to two decimals. Return exactly these columns in order: purchase_month, order_count, canceled_order_percent.

**Row order matters:** yes

**Reference SQL:**

```sql
SELECT substr(order_purchase_timestamp, 1, 7) AS purchase_month,
       COUNT(*) AS order_count,
       ROUND(100.0 * SUM(CASE WHEN order_status = 'canceled' THEN 1 ELSE 0 END) /
             COUNT(*), 2) AS canceled_order_percent
FROM orders
WHERE order_purchase_timestamp >= '2018-01-01'
  AND order_purchase_timestamp < '2019-01-01'
GROUP BY substr(order_purchase_timestamp, 1, 7)
ORDER BY purchase_month ASC
```

**First rows (10 returned):**

| purchase_month | order_count | canceled_order_percent |
| --- | --- | --- |
| 2018-01 | 7269 | 0.47 |
| 2018-02 | 6728 | 1.09 |
| 2018-03 | 7211 | 0.36 |
| 2018-04 | 6939 | 0.22 |
| 2018-05 | 6873 | 0.35 |

_Preview: first 5 of 10 returned rows._

## hard-11 (hard)

**Question:** For delivered orders purchased during 2018, return the ten customer states with the greatest number of distinct customers who bought items from at least three distinct non-NULL categories. Identify customers by customer_unique_id; measure categories within each state. Break ties by state code A to Z and return exactly ten states. Return exactly these columns in order: customer_state, multi_category_customer_count.

**Row order matters:** yes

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

**First rows (10 returned):**

| customer_state | multi_category_customer_count |
| --- | --- |
| SP | 17 |
| MG | 6 |
| RS | 5 |
| RJ | 4 |
| BA | 2 |

_Preview: first 5 of 10 returned rows._

## hard-12 (hard)

**Question:** For delivered orders purchased during 2018, find each category's share of total item-price revenue excluding freight and its cumulative revenue share when categories (including a NULL category for items without a category) are ordered by revenue descending, ties by category A to Z with NULL first. Return all categories in that exact order and round both percentages to two decimals. Return exactly these columns in order: category, revenue_share_percent, cumulative_revenue_share_percent.

**Row order matters:** yes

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

**First rows (73 returned):**

| category | revenue_share_percent | cumulative_revenue_share_percent |
| --- | --- | --- |
| health_beauty | 10.47 | 10.47 |
| watches_gifts | 9.53 | 20.0 |
| bed_bath_table | 7.38 | 27.37 |
| sports_leisure | 7.16 | 34.54 |
| computers_accessories | 6.88 | 41.41 |

_Preview: first 5 of 73 returned rows._

## hard-13 (hard)

**Question:** For delivered order items purchased during 2018 Q1, divide items into four price quartiles using NTILE(4), ordered by item price ascending and then order ID and item ID ascending to break ties. Return item count and average freight per quartile, ordered from quartile 1 to 4, with average freight rounded to two decimals. Return exactly these columns in order: price_quartile, item_count, average_freight.

**Row order matters:** yes

**Reference SQL:**

```sql
WITH quartiled AS (
  SELECT i.order_id, i.order_item_id, i.price, i.freight_value,
         NTILE(4) OVER (
           ORDER BY i.price ASC, i.order_id ASC, i.order_item_id ASC
         ) AS price_quartile
  FROM order_items AS i
  JOIN orders AS o ON o.order_id = i.order_id
  WHERE o.order_status = 'delivered'
    AND o.order_purchase_timestamp >= '2018-01-01'
    AND o.order_purchase_timestamp < '2018-04-01'
)
SELECT price_quartile, COUNT(*) AS item_count,
       ROUND(AVG(freight_value), 2) AS average_freight
FROM quartiled
GROUP BY price_quartile
ORDER BY price_quartile ASC
```

**First rows (4 returned):**

| price_quartile | item_count | average_freight |
| --- | --- | --- |
| 1 | 5893 | 14.36 |
| 2 | 5893 | 16.34 |
| 3 | 5893 | 19.76 |
| 4 | 5893 | 27.64 |

## hard-14 (hard)

**Question:** For delivered order items purchased during 2018, return monthly item-price revenue excluding freight and the cumulative revenue from the first month with delivered sales through each month. Include only months with delivered items, sort chronologically, and round amounts to two decimals. Return exactly these columns in order: purchase_month, item_revenue, cumulative_item_revenue.

**Row order matters:** yes

**Reference SQL:**

```sql
WITH monthly AS (
  SELECT substr(order_date, 1, 7) AS purchase_month, SUM(price) AS revenue
  FROM sales
  WHERE order_status = 'delivered'
    AND order_date >= '2018-01-01'
    AND order_date < '2019-01-01'
  GROUP BY substr(order_date, 1, 7)
)
SELECT purchase_month, ROUND(revenue, 2) AS item_revenue,
       ROUND(SUM(revenue) OVER (
         ORDER BY purchase_month
         ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
       ), 2) AS cumulative_item_revenue
FROM monthly
ORDER BY purchase_month ASC
```

**First rows (8 returned):**

| purchase_month | item_revenue | cumulative_item_revenue |
| --- | --- | --- |
| 2018-01 | 924645.0 | 924645.0 |
| 2018-02 | 826437.13 | 1751082.13 |
| 2018-03 | 953356.25 | 2704438.38 |
| 2018-04 | 973534.09 | 3677972.47 |
| 2018-05 | 977544.69 | 4655517.16 |

_Preview: first 5 of 8 returned rows._

## hard-15 (hard)

**Question:** For delivered order items purchased during 2018, rank sellers within each category (including a NULL category for items without a category) by item-price revenue excluding freight. Return the top two sellers per category, break revenue ties by seller ID A to Z, sort final rows by category A to Z with NULL first then rank ascending, and round revenue to two decimals. Return exactly these columns in order: category, seller_id, seller_rank, item_revenue.

**Row order matters:** yes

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

**First rows (143 returned):**

| category | seller_id | seller_rank | item_revenue |
| --- | --- | --- | --- |
| NULL | c826c40d7b19f62a09e2d7c5e7295ee2 | 1 | 33525.26 |
| NULL | 1ca7077d890b907f89be8c954a02686a | 2 | 5548.9 |
| agro_industry_and_commerce | e59aa562b9f8076dd550fcddf0e73491 | 1 | 23379.3 |
| agro_industry_and_commerce | 6bd69102ab48df500790a8cecfc285c2 | 2 | 2510.0 |
| air_conditioning | fcdd820084f17e9982427971e4e9d47f | 1 | 4640.0 |

_Preview: first 5 of 143 returned rows._
