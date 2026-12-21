-- Check three independent identities in integer units. Expect no nonzero groups.
-- A transfer credits one location and debits another. It adds no new receipt.
WITH site_deltas AS (
    SELECT item, dst AS k, units AS n FROM movements WHERE dst IS NOT NULL
    UNION ALL SELECT item, src, -units FROM movements WHERE src IS NOT NULL
    UNION ALL SELECT item, site, -units FROM stock
),
receipt_deltas AS (
    SELECT item, event AS k, units AS n FROM movements WHERE src IS NULL
    UNION ALL SELECT item, receipt, -units FROM stock
    UNION ALL SELECT item, receipt, -units FROM sold
),
sale_deltas AS (
    SELECT item, event AS k, units AS n FROM movements WHERE dst IS NULL
    UNION ALL SELECT item, sale, -units FROM sold
),
checks AS (
    SELECT 'location' AS kind, item, k, SUM(n) AS delta FROM site_deltas GROUP BY item, k
    UNION ALL
    SELECT 'receipt', item, k, SUM(n) FROM receipt_deltas GROUP BY item, k
    UNION ALL
    SELECT 'sale', item, k, SUM(n) FROM sale_deltas GROUP BY item, k
)
SELECT kind, COUNT(*) AS keys_checked, SUM(delta <> 0) AS mismatches,
       SUM(ABS(delta)) AS unit_difference
FROM checks GROUP BY kind ORDER BY kind;
