-- Q08: historical source facts, never a precomputed patient payment allocation.
-- All source branches; no patient names, contacts or clinical text. The existing
-- SQL guard and snapshot transaction are reused. @from and @to are local dates.
SELECT p.ID_Persons AS patient_id,p.InitialBalance AS initial_balance
FROM dbo.Patients p
WHERE EXISTS(SELECT 1 FROM dbo.Orders o WHERE o.ID_Patients=p.ID_Persons AND o.IsBillFormed=1 AND o.DateTimeBill<@to)
   OR EXISTS(SELECT 1 FROM dbo.PaymentsIn m WHERE m.ID_Patients=p.ID_Persons AND m.DateTimePayment<@to)
   OR EXISTS(SELECT 1 FROM dbo.TransferPatientMoneyOperations t
             WHERE (t.ID_PatientsTransferFrom=p.ID_Persons OR t.ID_PatientsTransferTo=p.ID_Persons)
               AND t.DateTimePayment<@to)
ORDER BY p.ID_Persons;
SELECT o.ID AS order_id,o.ID_Patients AS patient_id,o.ID_Staffs AS provider_id,
 o.ID_OwnCompanies AS branch_id,o.DateTimeOrder AS order_time,o.DateTimeBill AS bill_time,
 l.ID AS line_id,fc.ID_ServiceFolders AS direction_id,l.CountService AS quantity,pr.Price AS price,l.DiscountSum AS discount,
 l.DeferredDiscountSum AS deferred,l.ID_SanationTypes AS sanation_type,l.IsWarranty AS warranty,l.ID_Returns AS return_id,
 l.ID_Companies AS company_id,l.CompanyPaymentState AS company_state,l.DateTimeCompanyPaid AS company_paid_at
FROM dbo.Orders o
LEFT JOIN dbo.OrderServiceRelation l ON l.ID_Orders=o.ID
LEFT JOIN dbo.ServiceItemPrices pr ON pr.ID=l.ID_ServicePrices
LEFT JOIN dbo.ServiceFolderContents fc ON fc.ID=l.ID_ServiceGroupCodes
WHERE o.IsBillFormed=1 AND o.DateTimeBill<@to
ORDER BY o.ID_Patients,o.DateTimeOrder,o.ID,l.ID;
SELECT m.ID AS payment_id,m.ID_Patients AS patient_id,m.ID_OwnCompanies AS branch_id,
 m.DateTimePayment AS payment_time,m.ID_Staffs AS target_staff,m.ID_ServiceGroups AS target_direction,m.Payment AS amount
FROM dbo.PaymentsIn m WHERE m.DateTimePayment<@to
ORDER BY m.ID_Patients,m.DateTimePayment,m.ID;
-- Native return payment maps Returns.Amount without a sign conversion.
-- Read linked metadata even for future returns on historical order lines;
-- only DateTimeReturned < @to contributes to a period.
SELECT r.ID AS return_id,r.ID_Orders AS order_id,o.ID_Patients AS patient_id,
 o.ID_OwnCompanies AS branch_id,r.DateTimeReturned AS return_time,r.Amount AS amount
FROM dbo.Returns r JOIN dbo.Orders o ON o.ID=r.ID_Orders
WHERE r.DateTimeReturned<@to OR (o.IsBillFormed=1 AND o.DateTimeBill<@to)
ORDER BY o.ID_Patients,r.ID;
SELECT ID AS transfer_id,ID_PatientsTransferFrom AS from_patient,ID_PatientsTransferTo AS to_patient,
 DateTimePayment AS transfer_time,Payment AS amount
FROM dbo.TransferPatientMoneyOperations WHERE DateTimePayment<@to ORDER BY ID;
-- Native deferred-discount eligibility: active record, billed sanction
-- order, original order/sanation group. Keep raw identities for validation
-- before summing positive DeferredDiscountSum from the original lines.
SELECT d.ID AS deferred_id,d.ID_Orders AS order_id,o.ID_Patients AS patient_id,
 o.ID_OwnCompanies AS branch_id,d.DateTimePayment AS payment_time,
 d.ID_SanationTypes AS sanation_type,d.IsCanceled AS canceled,
 d.ID_OrdersSanation AS sanation_order_id,s.ID_Patients AS sanation_patient_id,
 s.ID_OwnCompanies AS sanation_branch_id,s.DateTimeBill AS sanation_bill_time,
 CAST(CASE WHEN s.IsBillFormed=1 THEN 1 ELSE 0 END AS bit) AS sanation_bill_formed
FROM dbo.DeferredOrderDiscounts d JOIN dbo.Orders o ON o.ID=d.ID_Orders
LEFT JOIN dbo.Orders s ON s.ID=d.ID_OrdersSanation
WHERE d.DateTimePayment<@to OR (o.IsBillFormed=1 AND o.DateTimeBill<@to)
ORDER BY o.ID_Patients,d.ID;
