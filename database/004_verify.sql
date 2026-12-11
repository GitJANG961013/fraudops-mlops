USE fraudops;
SELECT TABLE_NAME, COUNT(*) AS column_count,
       SUM(COLUMN_COMMENT = '') AS missing_comments
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = 'fraudops'
GROUP BY TABLE_NAME ORDER BY TABLE_NAME;

SELECT TransactionID, TransactionAmt, isFraud,
       TransactionAmt = CASE TransactionID
         WHEN 2987000 THEN 68.5 WHEN 2987001 THEN 29.0
         WHEN 2987002 THEN 59.0 WHEN 2987003 THEN 50.0
         WHEN 2987004 THEN 50.0 END AS amount_matches_csv
FROM raw_train_transaction
WHERE TransactionID BETWEEN 2987000 AND 2987004
ORDER BY TransactionID;

SELECT TABLE_NAME, TABLE_COMMENT
FROM information_schema.TABLES WHERE TABLE_SCHEMA = 'fraudops';
