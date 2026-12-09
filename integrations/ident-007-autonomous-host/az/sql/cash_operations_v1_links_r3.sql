SELECT p.ID,p.DatePayment,p.DateTimePayment,p.ID_Patients,p.ID_OwnCompanies,p.ID_Staffs,
 p.Payment,p.DateTimeChanged,p.ID_CashDescs,pt.Name AS payment_type,
 c.ID AS check_id,c.CheckType,c.ID_CashRegisterChecks AS reverse_check_id,
 d.CashRegisterDeviceSerialNumber AS serial_number,d.CashRegisterDeviceRegistrationNumber AS registration_number,
 k.ID AS register_id,cp.payment_rows,cp.check_amount,
 b.bill_match_count,b.bill_id,b.bill_provider_id
FROM dbo.PaymentsIn p
LEFT JOIN dbo.CashDescs cd ON cd.ID=p.ID_CashDescs
LEFT JOIN dbo.PaymentInTypes pt ON pt.ID=cd.ID_PaymentInTypes
LEFT JOIN dbo.CashRegisterChecks c ON c.ID_PaymentsIn=p.ID
LEFT JOIN dbo.CashRegisterCheckDevices d ON d.ID=c.ID_CashRegisterCheckDevices
LEFT JOIN dbo.CashRegisters k ON k.SerialNumber=d.CashRegisterDeviceSerialNumber AND k.MachineNumber=d.CashRegisterDeviceRegistrationNumber
OUTER APPLY (SELECT COUNT_BIG(*) AS payment_rows,SUM(Amount) AS check_amount
 FROM dbo.CashRegisterCheckPayments q WHERE q.ID_CashRegisterChecks=c.ID) cp
OUTER APPLY (SELECT COUNT_BIG(*) AS bill_match_count,
 CASE WHEN COUNT_BIG(*)=1 THEN MIN(o.ID) END AS bill_id,
 CASE WHEN COUNT_BIG(*)=1 THEN MIN(o.ID_Staffs) END AS bill_provider_id
 FROM dbo.Orders o WHERE o.IsBillFormed=1 AND o.ID_Patients=p.ID_Patients
 AND o.ID_OwnCompanies=p.ID_OwnCompanies AND o.DateTimeBill=p.DateTimePayment) b
WHERE p.DatePayment>=@from AND p.DatePayment<@to ORDER BY p.ID,c.ID,k.ID;
SELECT CONVERT(date, DatePayment) AS control_day, COUNT_BIG(*) AS payment_count,
 SUM(Payment) AS net_amount,
 SUM(CASE WHEN Payment>0 THEN Payment ELSE 0 END) AS positive_amount
FROM dbo.PaymentsIn WHERE DatePayment>=@from AND DatePayment<@to
GROUP BY CONVERT(date, DatePayment) ORDER BY control_day;
