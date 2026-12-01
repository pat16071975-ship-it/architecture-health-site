-- IDENT-007 first-payment preflight; SQL Server 2014 / compatibility 110.
-- Execute only after the audited SQL read-only guard, schema and exact TLS DER pin.
SELECT
    CONVERT(char(10), MIN(DatePayment), 23) AS first_payment_day,
    COUNT_BIG(*) AS payment_records_count
FROM dbo.PaymentsIn;
