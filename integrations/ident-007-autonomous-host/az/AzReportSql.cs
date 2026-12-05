// Same source, login and encrypted READ-ONLY policy as the installed v1.
// The only business commands are compiled SELECT resources. No DDL/DML,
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
            var result=AzNormalize.Build(binding.Dataset,window,started,DateTimeOffset.UtcNow,sets,keys,zone,asOf,correctedServiceControls:binding.RevisionQueryHash==AzV2Binding.ServiceControlsR2Query,visitKindsR2:binding.RevisionQueryHash==AzV2Binding.VisitKindsR2Query,cashCoreR2:binding.RevisionQueryHash==AzV2Binding.CashCoreR2Query);
            ct.ThrowIfCancellationRequested();tx.Commit();
            return result with{Observed=DateTimeOffset.UtcNow};
        }
        catch(SqlException e) when(e.Number is 18456 or 18452){throw new Blocked("AZ_SQL_AUTHENTICATION");}
        catch(SqlException){ct.ThrowIfCancellationRequested();throw new Retry("AZ_SQL_CONNECTION_OR_QUERY");}
    }
}
