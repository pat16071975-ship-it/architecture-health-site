WITH allowed_branch AS (
    SELECT DISTINCT n.i.value('(text())[1]', 'int') AS id
    FROM @branch_ids.nodes('/ids/i') AS n(i)
), interest AS (
    SELECT DISTINCT n.i.value('(text())[1]', 'int') AS id
    FROM @patient_ids.nodes('/ids/i') AS n(i)
), allowed_staff AS (
    SELECT DISTINCT n.i.value('(text())[1]', 'int') AS id
    FROM @practitioner_ids.nodes('/ids/i') AS n(i)
), visits AS (
    SELECT r.ID_Patients AS patient_id,
           MIN(r.ReceptionStarted) AS first_started,
           MAX(r.ReceptionStarted) AS last_started,
           COUNT_BIG(*) AS completed_count
    FROM dbo.Receptions AS r
    JOIN interest AS i ON i.id = r.ID_Patients
    JOIN dbo.Armchairs AS a ON a.ID = r.ID_Armchairs
    JOIN allowed_branch AS b ON b.id = a.ID_OwnCompanies
    WHERE r.ReceptionCanceled IS NULL
      AND r.ID_ReceptionCancelReasons IS NULL
      AND r.ReceptionStarted IS NOT NULL
      AND r.ReceptionEnded > r.ReceptionStarted
      AND r.ReceptionEnded < @as_of_local
      AND (r.PatientAppeared IS NULL OR r.PatientAppeared < @as_of_local)
    GROUP BY r.ID_Patients
), related AS (
    SELECT d.ID_Patients, d.ID_Staffs
    FROM dbo.TreatDoctors AS d
    JOIN interest AS i ON i.id = d.ID_Patients
    JOIN allowed_staff AS s ON s.id = d.ID_Staffs
)
SELECT p.ID_Persons AS patient_id, x.Email, x.Sex,
       v.first_started, v.last_started,
       COALESCE(v.completed_count, CONVERT(bigint,0)) AS completed_count,
       d.ID_Staffs AS related_staff_id
FROM interest AS i
JOIN dbo.Patients AS p ON p.ID_Persons = i.id
JOIN dbo.Persons AS x ON x.ID = p.ID_Persons
LEFT JOIN visits AS v ON v.patient_id = p.ID_Persons
LEFT JOIN related AS d ON d.ID_Patients = p.ID_Persons
ORDER BY p.ID_Persons, d.ID_Staffs;
