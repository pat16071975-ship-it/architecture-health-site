WITH referenced_staff AS (
 SELECT ID_Staffs AS staff_id FROM dbo.Orders
 UNION SELECT ID_Staffs FROM dbo.Receptions
 UNION SELECT ID_Staffs FROM dbo.PaymentsIn WHERE ID_Staffs IS NOT NULL)
SELECT s.ID_Persons AS provider_id,p.Surname,p.Name,p.Patronymic,s.Archive
FROM referenced_staff r JOIN dbo.Staffs s ON s.ID_Persons=r.staff_id
JOIN dbo.Persons p ON p.ID=s.ID_Persons ORDER BY s.ID_Persons;
