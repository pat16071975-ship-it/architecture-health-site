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
 l.DeferredDiscountSum AS deferred,l.IsWarranty AS warranty,l.ID_Returns AS return_id,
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
SELECT DISTINCT x.patient_id FROM (
 SELECT o.ID_Patients AS patient_id FROM dbo.Returns r JOIN dbo.Orders o ON o.ID=r.ID_Orders WHERE r.DateTimeReturned<@to
 UNION SELECT o.ID_Patients FROM dbo.DeferredOrderDiscounts d JOIN dbo.Orders o ON o.ID=d.ID_Orders WHERE d.DateTimePayment<@to
 UNION SELECT o.ID_Patients FROM dbo.DeferredOrderDiscounts d JOIN dbo.Orders o ON o.ID=d.ID_OrdersSanation WHERE d.DateTimePayment<@to
) x WHERE x.patient_id IS NOT NULL ORDER BY x.patient_id;
SELECT ID AS transfer_id,ID_PatientsTransferFrom AS from_patient,ID_PatientsTransferTo AS to_patient,
 DateTimePayment AS transfer_time,Payment AS amount
FROM dbo.TransferPatientMoneyOperations WHERE DateTimePayment<@to ORDER BY ID;
