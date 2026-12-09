// Same source, login and encrypted READ-ONLY policy as the installed v1.
// Business commands are compiled SELECT resources and a fixed local invoice index SELECT. No DDL/DML,
// stored-procedure calls, arbitrary receiver-supplied SQL or settings writes.
using System.Data;
using System.Data.SqlTypes;
using System.Text;
using Microsoft.Data.SqlClient;

internal static class AzReportSql
{
    private static void ExistingGuard(SqlConnection conn,CancellationToken ct)
    {
        using var resource=typeof(SqlReader).Assembly.GetManifestResourceStream("ident.guard.sql")
            ??throw new Blocked("AZ_GUARD_RESOURCE");
        using var reader=new StreamReader(resource,new UTF8Encoding(false,true));
        using var cmd=conn.CreateCommand();cmd.CommandTimeout=30;cmd.CommandText=reader.ReadToEnd();
        using var cancellation=ct.Register(()=>{try{cmd.Cancel();}catch{}});
        var checks=new HashSet<string>(StringComparer.Ordinal){
            "identity","roles","server_effective","database_effective","server_grants","database_grants","ownership","payments_effective"};
        using var rows=cmd.ExecuteReader();
        while(rows.Read())Guard.Require(rows.FieldCount==2&&!rows.IsDBNull(0)&&!rows.IsDBNull(1)&&
            checks.Remove(rows.GetString(0))&&rows.GetInt32(1)==1,"AZ_SQL_READONLY_GUARD");
        Guard.Require(checks.Count==0&&!rows.NextResult(),"AZ_SQL_GUARD_INCOMPLETE");
    }
    private static IReadOnlyList<IReadOnlyList<AzRaw>> ReadSets(SqlCommand cmd,CancellationToken ct)
    {
        var result=new List<IReadOnlyList<AzRaw>>();
        using var r=cmd.ExecuteReader();
        do
        {
            ct.ThrowIfCancellationRequested();
            string[] names=Enumerable.Range(0,r.FieldCount).Select(r.GetName).ToArray();
            Guard.Require(names.Distinct(StringComparer.Ordinal).Count()==names.Length,"AZ_SQL_DUPLICATE_COLUMN");
            var list=new List<AzRaw>();
            while(r.Read())
            {
                ct.ThrowIfCancellationRequested();
                var row=new Dictionary<string,object?>(StringComparer.Ordinal);
                for(int i=0;i<names.Length;i++)
                {
                    object? value=r.IsDBNull(i)?null:r.GetFieldType(i)==typeof(decimal)?AzMoney.FromSql(r.GetSqlDecimal(i)):r.GetValue(i);
                    row.Add(names[i],value);
                }
                list.Add(new(row));
            }
            result.Add(list);
        }while(r.NextResult());
        return result;
    }

    // This local inventory is not a new receiver query or a new dataset.
    // Compare the actual projected invoice content, not only timestamps:
    // edits with unchanged DateTimeChanged and removed/moved rows are detected.
    internal const string InvoiceIndexSql="""
        SELECT o.DateTimeBill,o.ID,o.DateTimeOrder,o.DateTimeBillFormed,o.IsBillFormed,
         o.ID_Patients,o.ID_Receptions,o.ID_Staffs,o.ID_OwnCompanies,o.DateTimeChanged,
         l.ID,l.ID_ServiceCodes,l.ID_ServiceGroupCodes,l.ID_ServicePrices,
         l.CountService,l.DiscountSum,l.DeferredDiscountSum,l.IsWarranty,l.ID_Returns,
         l.ID_Companies,l.CompanyPaymentState,l.DateTimeCompanyPaid,l.DateTimeChanged,
         s.ID_ServiceItems,s.ID_ServiceGroups,i.Name,p.Price
        FROM dbo.Orders o
        LEFT JOIN dbo.OrderServiceRelation l ON l.ID_Orders=o.ID
        LEFT JOIN dbo.ServiceItemContents s ON s.ID=l.ID_ServiceCodes
        LEFT JOIN dbo.ServiceItems i ON i.ID=s.ID_ServiceItems
        LEFT JOIN dbo.ServiceItemPrices p ON p.ID=l.ID_ServicePrices
        WHERE o.DateTimeBill>=@from AND o.DateTimeBill<@to AND o.IsBillFormed=1
        ORDER BY o.DateTimeBill,o.ID,l.ID;
        """;

    internal static SortedDictionary<DateOnly,string> InvoiceIndex(Settings cfg,AzV2Binding binding,
        DateOnly start,DateOnly end,CancellationToken ct)
    {
        PrivateStore.AssertService();
        binding.Validate();
        Guard.Require(binding.Dataset=="service_lines_v1"&&cfg.Database=="PZ"&&binding.Source==cfg.Source&&
            binding.Zone==cfg.ZoneName&&binding.Origin==cfg.Origin&&binding.Scope=="whole_source_database"&&
            start==AzReportSchedule.PriorityStart&&end>start&&
            end<=Guard.LocalDay(DateTimeOffset.UtcNow,cfg.Zone).AddDays(1),"AZ_INVOICE_INDEX_BINDING");
        var input=new SqlReader.Config(cfg.Host,cfg.Port,cfg.Database,cfg.User,PrivateStore.Pin,cfg.PinHash,"","",Guard.Query);
        var options=SqlReader.BuildConnectionOptions(input);
        using var password=Dpapi.ReadPassword(cfg);
        using var conn=new SqlConnection(options.ConnectionString,new SqlCredential(cfg.User,password));
        try
        {
            conn.OpenAsync(ct).GetAwaiter().GetResult();
            Guard.Require(conn.Database==cfg.Database,"AZ_SQL_DATABASE");ExistingGuard(conn,ct);
            using var tx=conn.BeginTransaction(IsolationLevel.Snapshot);
            using var cmd=conn.CreateCommand();cmd.Transaction=tx;cmd.CommandTimeout=60;cmd.CommandText=InvoiceIndexSql;
            cmd.Parameters.Add("@from",SqlDbType.DateTime).Value=start.ToDateTime(TimeOnly.MinValue);
            cmd.Parameters.Add("@to",SqlDbType.DateTime).Value=end.ToDateTime(TimeOnly.MinValue);
            using var cancellation=ct.Register(()=>{try{cmd.Cancel();}catch{}});
            using var index=new AzInvoiceDayIndex();
            using(var rows=cmd.ExecuteReader())
            {
                while(rows.Read())
                {
                    ct.ThrowIfCancellationRequested();
                    var day=DateOnly.FromDateTime(rows.GetDateTime(0));
                    Guard.Require(day>=start&&day<end,"AZ_INVOICE_INDEX_ROW_RANGE");
                    var values=new object?[rows.FieldCount];
                    for(int i=0;i<values.Length;i++)
                        values[i]=rows.IsDBNull(i)?null:rows.GetFieldType(i)==typeof(decimal)?
                            AzMoney.Format(AzMoney.FromSql(rows.GetSqlDecimal(i))):rows.GetValue(i);
                    index.Add(day,values);
                }
                Guard.Require(!rows.NextResult(),"AZ_INVOICE_INDEX_RESULT_COUNT");
            }
            ct.ThrowIfCancellationRequested();tx.Commit();return index.Complete();
        }
        catch(SqlException e) when(e.Number is 18456 or 18452){throw new Blocked("AZ_INVOICE_INDEX_AUTH");}
        catch(SqlException){ct.ThrowIfCancellationRequested();throw new Retry("AZ_INVOICE_INDEX_SQL");}
    }

    internal static AzReportData Extract(Settings cfg,AzV2Binding binding,AzWindow window,AzPatientKeys keys,CancellationToken ct)
    {
        PrivateStore.AssertService();
        Guard.Require(cfg.Database=="PZ"&&binding.Source==cfg.Source&&binding.Zone==cfg.ZoneName&&
            binding.Origin==cfg.Origin&&binding.Scope=="whole_source_database","AZ_SQL_BINDING");
        string sql=AzReportQueries.ReadActive(binding);
        Guard.Require(Guard.Hash(Encoding.UTF8.GetBytes(sql))==binding.ActiveQueryHash,"AZ_SQL_QUERY_HASH");
        var started=DateTimeOffset.UtcNow;var zone=cfg.Zone;
        if(!AzReportQueries.Dictionary(binding.Dataset))
            Guard.Require(window.From.HasValue&&window.End.HasValue&&window.End.Value.DayNumber-window.From.Value.DayNumber is >=1 and <=31&&
                window.End.Value<=Guard.LocalDay(started,zone).AddDays(1),"AZ_SQL_WINDOW");
        else Guard.Require(!window.From.HasValue&&!window.End.HasValue,"AZ_SQL_DICTIONARY_WINDOW");
        var input=new SqlReader.Config(cfg.Host,cfg.Port,cfg.Database,cfg.User,PrivateStore.Pin,cfg.PinHash,"","",Guard.Query);
        var options=SqlReader.BuildConnectionOptions(input);
        using var password=Dpapi.ReadPassword(cfg);
        using var conn=new SqlConnection(options.ConnectionString,new SqlCredential(cfg.User,password));
        try
        {
            conn.OpenAsync(ct).GetAwaiter().GetResult();
            Guard.Require(conn.Database==cfg.Database,"AZ_SQL_DATABASE");
            ExistingGuard(conn,ct);
            using var tx=conn.BeginTransaction(IsolationLevel.Snapshot);
            DateTime local=TimeZoneInfo.ConvertTime(DateTimeOffset.UtcNow,zone).DateTime;
            DateTime asOf=new SqlDateTime(local).Value;
            if(asOf>local)asOf=new SqlDateTime(local.AddMilliseconds(-4)).Value;
            using var cmd=conn.CreateCommand();cmd.Transaction=tx;cmd.CommandTimeout=60;cmd.CommandText=sql;
            if(!AzReportQueries.Dictionary(binding.Dataset))
            {
                cmd.Parameters.Add("@from",SqlDbType.DateTime).Value=window.From!.Value.ToDateTime(TimeOnly.MinValue);
                cmd.Parameters.Add("@to",SqlDbType.DateTime).Value=window.End!.Value.ToDateTime(TimeOnly.MinValue);
                if(binding.Dataset=="completed_visits_v1")cmd.Parameters.Add("@as_of",SqlDbType.DateTime).Value=asOf;
            }
            using var cancel=ct.Register(()=>{try{cmd.Cancel();}catch{}});
            var sets=ReadSets(cmd,ct);
            // Normalize from the coherent snapshot. SQL failures never produce
            // an empty complete window. The transaction closes before HTTPS.
            var result=AzNormalize.Build(binding.Dataset,window,started,DateTimeOffset.UtcNow,sets,keys,zone,asOf,correctedServiceControls:binding.RevisionQueryHash==AzV2Binding.ServiceControlsR2Query,visitKindsR2:AzV2Binding.IsVisitKindsQuery(binding.RevisionQueryHash),cashCoreR2:AzV2Binding.IsCashCoreQuery(binding.RevisionQueryHash),cashReportLinksR3:binding.RevisionQueryHash==AzV2Binding.CashLinksR3Query);
            ct.ThrowIfCancellationRequested();tx.Commit();
            return result with{Observed=DateTimeOffset.UtcNow};
        }
        catch(SqlException e) when(e.Number is 18456 or 18452){throw new Blocked("AZ_SQL_AUTHENTICATION");}
        catch(SqlException){ct.ThrowIfCancellationRequested();throw new Retry("AZ_SQL_CONNECTION_OR_QUERY");}
    }
}
