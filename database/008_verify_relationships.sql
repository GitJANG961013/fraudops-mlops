-- Identity는 해당 train/test 거래와 연결되어야 합니다.
SELECT 'train_identity_without_transaction' AS check_name, COUNT(*) AS orphan_count
FROM fraudops.raw_train_identity i
LEFT JOIN fraudops.raw_train_transaction t ON t.TransactionID = i.TransactionID
WHERE t.TransactionID IS NULL
UNION ALL
SELECT 'test_identity_without_transaction', COUNT(*)
FROM fraudops.raw_test_identity i
LEFT JOIN fraudops.raw_test_transaction t ON t.TransactionID = i.TransactionID
WHERE t.TransactionID IS NULL;
