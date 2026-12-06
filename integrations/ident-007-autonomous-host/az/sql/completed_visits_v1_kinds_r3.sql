SELECT r.ID,r.ID_Patients,r.ID_Staffs,a.ID_OwnCompanies,r.PlanStart,r.PlanEnd,
 r.PatientAppeared,r.ReceptionStarted,r.ReceptionEnded,r.ReceptionCanceled,r.ID_ReceptionCancelReasons,
 r.DateTimeChanged,r.RowVersion,p.FirstConsultation,p.FirstTreat
FROM dbo.Receptions r LEFT JOIN dbo.Armchairs a ON a.ID=r.ID_Armchairs
LEFT JOIN dbo.Patients p ON p.ID_Persons=r.ID_Patients
WHERE r.ReceptionStarted>=@from AND r.ReceptionStarted<@to AND r.ReceptionEnded IS NOT NULL
 AND r.ReceptionEnded>r.ReceptionStarted AND r.ReceptionEnded<@as_of
 AND r.ReceptionCanceled IS NULL AND r.ID_ReceptionCancelReasons IS NULL
ORDER BY r.ID;
