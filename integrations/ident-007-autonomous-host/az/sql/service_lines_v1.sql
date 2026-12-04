SELECT l.ID AS line_id,o.ID AS order_id,o.DateTimeOrder,o.DateTimeBill,o.IsBillFormed,
 o.ID_Patients,o.ID_Receptions,o.ID_Staffs,o.ID_OwnCompanies,l.ID_ServiceCodes,
 s.ID_ServiceItems,s.ID_ServiceGroups,l.ID_ServiceGroupCodes,i.Name AS service_name,
 l.CountService,p.Price,l.DiscountSum,l.DeferredDiscountSum,l.IsWarranty,l.ID_Returns,
 l.ID_Companies,l.CompanyPaymentState,l.DateTimeCompanyPaid
FROM dbo.Orders o
LEFT JOIN dbo.OrderServiceRelation l ON l.ID_Orders=o.ID
LEFT JOIN dbo.ServiceItemContents s ON s.ID=l.ID_ServiceCodes
LEFT JOIN dbo.ServiceItems i ON i.ID=s.ID_ServiceItems
LEFT JOIN dbo.ServiceItemPrices p ON p.ID=l.ID_ServicePrices
WHERE o.DateTimeBill>=@from AND o.DateTimeBill<@to AND o.IsBillFormed=1
ORDER BY o.ID,l.ID;
SELECT c.ID,c.ID_ServiceFolders,c.ID_ServiceFoldersParent,c.DateTimeFrom,c.DateTimeTo,f.Name
FROM dbo.ServiceFolderContents c JOIN dbo.ServiceFolders f ON f.ID=c.ID_ServiceFolders ORDER BY c.ID;
SELECT ID_Orders,Amount,AmountWithDiscount FROM dbo.RenderedServicesJournal
WHERE DateTimeOrder>=@from AND DateTimeOrder<@to ORDER BY ID_Orders;
SELECT ID_Orders,Amount,AmountWithDiscount FROM dbo.OrderPaymentsJournal
WHERE DateTimeBill>=@from AND DateTimeBill<@to AND IsBillFormed=1 ORDER BY ID_Orders;
