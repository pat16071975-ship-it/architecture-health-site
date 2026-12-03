WITH allowed_branch AS (
    SELECT DISTINCT n.i.value('(text())[1]', 'int') AS id
    FROM @branch_ids.nodes('/ids/i') AS n(i)
), allowed_staff AS (
    SELECT DISTINCT n.i.value('(text())[1]', 'int') AS id
    FROM @practitioner_ids.nodes('/ids/i') AS n(i)
), referenced_reception AS (
    SELECT DISTINCT n.i.value('(text())[1]', 'int') AS id
    FROM @referenced_reception_ids.nodes('/ids/i') AS n(i)
), referenced_reserve AS (
    SELECT DISTINCT n.i.value('(text())[1]', 'int') AS id
    FROM @referenced_reserve_ids.nodes('/ids/i') AS n(i)
), associations AS (
    SELECT c.ID_Staffs AS staff_id, c.ID_Armchairs AS chair_id
    FROM dbo.CurrentTimeTable AS c
    WHERE c.DateOfWork >= @date_from AND c.DateOfWork < @date_to
      AND c.IsHeaderCell = 0 AND c.IsWorkingTime = 1
      AND c.ID_Staffs IS NOT NULL
    UNION
    SELECT r.ID_Staffs, r.ID_Armchairs
    FROM dbo.Receptions AS r
    WHERE r.PlanStart < @to
      AND (r.PlanEnd > @from OR r.PlanStart >= @from)
    UNION
    SELECT z.ID_Staffs, z.ID_Armchairs
    FROM dbo.TimeReserves AS z
    WHERE z.PlanStart < @to
      AND (z.PlanEnd > @from OR z.PlanStart >= @from)
      AND z.ID_Staffs IS NOT NULL
    UNION
    SELECT r.ID_Staffs, r.ID_Armchairs
    FROM dbo.Receptions AS r
    JOIN referenced_reception AS ref ON ref.id = r.ID
    UNION
    SELECT z.ID_Staffs, z.ID_Armchairs
    FROM dbo.TimeReserves AS z
    JOIN referenced_reserve AS ref ON ref.id = z.ID
    WHERE z.ID_Staffs IS NOT NULL
), scoped AS (
    SELECT DISTINCT s.staff_id, a.ID AS chair_id,
           a.NameArmchair, o.ID AS branch_id,
           o.BranchName, o.Name AS company_name
    FROM associations AS s
    JOIN dbo.Armchairs AS a ON a.ID = s.chair_id
    JOIN dbo.OwnCompanies AS o ON o.ID = a.ID_OwnCompanies
    JOIN allowed_branch AS b ON b.id = o.ID
)
SELECT s.ID_Persons AS staff_id, s.ExternalUID,
       x.Surname, x.Name, x.Patronymic, s.Archive,
       n.ID AS specialty_id, n.Name AS specialty_name,
       s.DateTimeChanged, s.RowVersion,
       c.branch_id, c.BranchName, c.company_name,
       c.chair_id, c.NameArmchair
FROM dbo.Staffs AS s
JOIN dbo.Persons AS x ON x.ID = s.ID_Persons
LEFT JOIN dbo.NSI_Specializations AS n ON n.UID = s.UID_NSI_Specializations
LEFT JOIN scoped AS c ON c.staff_id = s.ID_Persons
WHERE c.staff_id IS NOT NULL OR EXISTS (
    SELECT 1 FROM allowed_staff AS a WHERE a.id = s.ID_Persons
)
ORDER BY s.ID_Persons, c.branch_id, c.chair_id;
