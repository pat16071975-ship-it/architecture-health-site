SELECT k.ID,k.Label,k.SerialNumber,k.MachineNumber,
 CASE WHEN EXISTS (SELECT 1 FROM dbo.CashRegisterCheckDevices d
 WHERE d.CashRegisterDeviceSerialNumber=k.SerialNumber
 AND d.CashRegisterDeviceRegistrationNumber=k.MachineNumber) THEN 1 ELSE 0 END AS fiscal_pair_observed
FROM dbo.CashRegisters k ORDER BY k.ID;
