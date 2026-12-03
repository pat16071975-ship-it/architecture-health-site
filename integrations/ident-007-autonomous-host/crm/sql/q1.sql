SELECT p.ID_Persons AS patient_id, p.ExternalUID,
       x.Surname, x.Name, x.Patronymic, x.Birthday,
       x.Phone, x.MobilePhone, p.CardNumber,
       p.Status, p.MinStatus, p.ID_ArchivingReasons,
       p.DateTimeChanged AS patient_changed,
       x.DateTimeChanged AS person_changed
FROM dbo.Patients AS p
JOIN dbo.Persons AS x ON x.ID = p.ID_Persons
WHERE @whole_patient_registry_authorized = 1
ORDER BY p.ID_Persons;
