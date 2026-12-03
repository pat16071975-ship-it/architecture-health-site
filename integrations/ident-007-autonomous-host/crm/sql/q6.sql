WITH allowed_branch AS (
    SELECT DISTINCT n.i.value('(text())[1]', 'int') AS id
    FROM @branch_ids.nodes('/ids/i') AS n(i)
), interest AS (
    SELECT DISTINCT n.i.value('(text())[1]', 'int') AS id
    FROM @patient_ids.nodes('/ids/i') AS n(i)
), known AS (
    SELECT DISTINCT n.i.value('(text())[1]', 'int') AS id
    FROM @known_ids.nodes('/ids/i') AS n(i)
)
SELECT r.ID, r.ExternalUID, r.ID_Patients, r.ID_Staffs, r.ID_Armchairs,
       a.ID_OwnCompanies AS branch_id, r.PlanStart, r.PlanEnd,
       r.ReceptionAdded, r.PatientAppeared, r.ReceptionStarted,
       r.ReceptionEnded, r.ReceptionCanceled, r.ID_ReceptionCancelReasons,
       old.ID AS transfer_from_in_scope,
       CASE WHEN r.ID_ReceptionsTransferFrom IS NULL THEN 0 ELSE 1 END AS has_transfer_from,
       nxt.successor_count, nxt.successor_id,
       r.DateTimeChanged, r.RowVersion
FROM dbo.Receptions AS r
JOIN dbo.Armchairs AS a ON a.ID = r.ID_Armchairs
JOIN allowed_branch AS b ON b.id = a.ID_OwnCompanies
OUTER APPLY (
    SELECT p.ID FROM dbo.Receptions AS p
    JOIN dbo.Armchairs AS pa ON pa.ID = p.ID_Armchairs
    JOIN allowed_branch AS pb ON pb.id = pa.ID_OwnCompanies
    WHERE p.ID = r.ID_ReceptionsTransferFrom
) AS old
OUTER APPLY (
    SELECT COUNT_BIG(*) AS successor_count, MIN(n.ID) AS successor_id
    FROM dbo.Receptions AS n
    JOIN dbo.Armchairs AS na ON na.ID = n.ID_Armchairs
    JOIN allowed_branch AS nb ON nb.id = na.ID_OwnCompanies
    WHERE n.ID_ReceptionsTransferFrom = r.ID
) AS nxt
WHERE (@mode = 0 AND r.PlanStart < @to
       AND (r.PlanEnd > @from OR r.PlanStart >= @from))
   OR (@mode = 1 AND EXISTS (SELECT 1 FROM interest AS i WHERE i.id = r.ID_Patients)
       AND (r.PlanStart >= @history_from OR r.PlanEnd > @history_from))
   OR (@mode = 2 AND EXISTS (SELECT 1 FROM known AS k WHERE k.id = r.ID))
ORDER BY r.ID;
