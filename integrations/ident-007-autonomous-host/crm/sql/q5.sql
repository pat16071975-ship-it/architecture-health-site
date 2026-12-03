WITH allowed_branch AS (
    SELECT DISTINCT n.i.value('(text())[1]', 'int') AS id
    FROM @branch_ids.nodes('/ids/i') AS n(i)
), known AS (
    SELECT DISTINCT n.i.value('(text())[1]', 'int') AS id
    FROM @known_ids.nodes('/ids/i') AS n(i)
)
SELECT z.ID, z.ID_Staffs, z.ID_Armchairs, a.ID_OwnCompanies AS branch_id,
       z.PlanStart, z.PlanEnd, z.ID_TimeReserveTypes,
       z.DateTimeChanged, z.RowVersion,
       CONVERT(bit, CASE WHEN EXISTS (
           SELECT 1 FROM dbo.CurrentTimeTable AS c
           WHERE c.ID_TimeReserves = z.ID AND c.IsHeaderCell = 0
             AND c.ID_Armchairs = z.ID_Armchairs
       ) THEN 1 ELSE 0 END) AS calendar_linked
FROM dbo.TimeReserves AS z
JOIN dbo.Armchairs AS a ON a.ID = z.ID_Armchairs
JOIN allowed_branch AS b ON b.id = a.ID_OwnCompanies
WHERE (@mode = 0 AND z.PlanStart < @to
       AND (z.PlanEnd > @from OR z.PlanStart >= @from))
   OR (@mode = 2 AND EXISTS (SELECT 1 FROM known AS k WHERE k.id = z.ID))
ORDER BY z.ID;
