WITH allowed_branch AS (
    SELECT DISTINCT n.i.value('(text())[1]', 'int') AS id
    FROM @branch_ids.nodes('/ids/i') AS n(i)
)
SELECT c.ID, c.ID_Staffs, c.DateOfWork, c.ID_Armchairs,
       a.ID_OwnCompanies AS branch_id, c.ID_Times,
       t.TimeStartValue, t.TimeEndValue, c.IsWorkingTime,
       c.ID_Receptions, c.ID_TimeReserves, c.DateTimeChanged, c.RowVersion
FROM dbo.CurrentTimeTable AS c
JOIN dbo.Times AS t ON t.ID = c.ID_Times
JOIN dbo.Armchairs AS a ON a.ID = c.ID_Armchairs
JOIN allowed_branch AS b ON b.id = a.ID_OwnCompanies
WHERE c.IsHeaderCell = 0
  AND c.DateOfWork >= @date_from AND c.DateOfWork < @date_to
ORDER BY c.ID;
