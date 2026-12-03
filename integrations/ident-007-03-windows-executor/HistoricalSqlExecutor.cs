// IDENT-007-03: SOURCE-ONLY, Windows x64, restricted first-history SQL executor.
// No Main(), no installer, no service entry point, no file writes, no HTTPS.
// SQL operations are exclusively controlled SELECT against the independently
// reviewed PZ READ-ONLY account; never accept arbitrary remote SQL.
using System.Data;
using System.Data.Common;
using System.Globalization;
using System.Security;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Security.Principal;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using Microsoft.Data.SqlClient;

internal static class HistoricalSqlExecutor
{
    internal const string FirstHash = "7e018289a329cb19f877a9d58378c055992d1fe41b2667896fff8228eefbec37";
    internal const string GuardHash = "bd7f4dd022e859ae95c172b540518475a7748bb2"; // Git blob, not SHA256; see resource guard below.
    internal const int MaximumPayload = 512 * 1024;
    private static readonly string[] ExpectedChecks = {
        "identity","roles","server_effective","database_effective",
        "server_grants","database_grants","ownership","payments_effective"
    };
    internal sealed record Identity(string Organization,string Source,string Stream,string ZoneName)
    {
        internal void Validate()
        {
            foreach(var value in new[]{Organization,Source,Stream})
                Guard.Uuid(value);
            Guard.Require(Source!=Stream && ZoneName=="Asia/Novosibirsk","PILOT_SOURCE_BINDING");
            _=Guard.Zone(ZoneName);
        }
    }
    internal sealed record Observation(DateOnly Day,long Records,DateTimeOffset At);
    // The source-local calendar boundary is fixed BEFORE the SQL SELECT. The
    // same object binds @end_date_exclusive and the batch coverage even if
    // Asia/Novosibirsk crosses midnight while SQL or ACK checks are running.
    internal sealed record ReadWindow(DateOnly From,DateOnly ToExclusive,DateTimeOffset PlannedAt);
    internal sealed record PaymentSnapshot(int Precision,int Scale,DateTimeOffset Started,
        DateTimeOffset Finished,List<SqlReader.Row> Rows,ReadWindow Window);

    internal static ReadWindow PlanFirstWindow(Identity identity,Observation before,
        DateTimeOffset plannedAt)
    {
        identity.Validate();
        Guard.Require(before.At<=plannedAt,"WINDOW_PLANNING_ORDER");
        DateOnly today=Guard.LocalDay(plannedAt,Guard.Zone(identity.ZoneName));
        Guard.Require(before.Day<=today,"FIRST_DATE_IN_FUTURE");
        DateOnly end=DateOnly.FromDayNumber(Math.Min(before.Day.DayNumber+31,today.DayNumber+1));
        Guard.Require(end>before.Day && end.DayNumber-before.Day.DayNumber<=31,
            "SEED_WINDOW");
        return new ReadWindow(before.Day,end,plannedAt);
    }

    private static byte[] EmbeddedBytes(string name)
    {
        using var stream=typeof(HistoricalSqlExecutor).Assembly.GetManifestResourceStream(name)
            ?? throw new Blocked("HISTORICAL_SQL_RESOURCE_MISSING");
        using var ms=new MemoryStream();
        stream.CopyTo(ms);
        Guard.Require(ms.Length>0 && ms.Length<=16*1024,"SQL_RESOURCE_SIZE");
        return ms.ToArray();
    }
    private static string CanonicalSql(string name,string sha)
    {
        var bytes=EmbeddedBytes(name);
        string text;
        try{text=new UTF8Encoding(false,true).GetString(bytes).Replace("\r\n","\n").Replace("\r","\n");}
        catch(DecoderFallbackException){throw new Blocked("SQL_RESOURCE_UTF8");}
        Guard.Require(Guard.Hash(Encoding.UTF8.GetBytes(text))==sha,"SQL_RESOURCE_FINGERPRINT");
        return text;
    }
    internal static string ReadFirstQuery()=>CanonicalSql("ident.first.sql",FirstHash);
    internal static string ReadPaymentsQuery()=>CanonicalSql("ident.payments.sql",Guard.Query);

    // Embedded original guard/schema are NOT changed. Their exact Git blobs are
    // pinned in CI; the executor has no external SQL text or editor input.
    private static string ReadGuard()=>ReadEmbeddedLegacy("ident.guard.sql");
    private static string ReadSchema()=>ReadEmbeddedLegacy("ident.schema.sql");
    private static string ReadEmbeddedLegacy(string name)
    {
        byte[] raw=EmbeddedBytes(name);
        try{return new UTF8Encoding(false,true).GetString(raw).Replace("\r\n","\n").Replace("\r","\n");}
        catch(DecoderFallbackException){throw new Blocked("SQL_RESOURCE_UTF8");}
    }

    private static void AssertWindowsAndService()
    {
        Guard.Require(OperatingSystem.IsWindows() && Environment.Is64BitProcess,
            "WINDOWS_X64_REQUIRED");
        using var id=WindowsIdentity.GetCurrent();
        var service=(SecurityIdentifier)new NTAccount("NT SERVICE","AzIdent006C")
            .Translate(typeof(SecurityIdentifier));
        Guard.Require(id.User==service &&
            !new WindowsPrincipal(id).IsInRole(WindowsBuiltInRole.Administrator),
            "IDENT006C_SERVICE_IDENTITY_REQUIRED");
    }

    private static FileStream LockAndCheckCertificate(SqlReader.Config config)
    {
        Guard.Require(Guard.Hex(config.CertificateSha256) &&
            Path.IsPathFullyQualified(config.CertificatePath) &&
            Path.GetFileName(config.CertificatePath)=="server.cer",
            "PIN_FILE_INVALID");
        Guard.Require((File.GetAttributes(config.CertificatePath)&FileAttributes.ReparsePoint)==0,
            "PIN_REPARSE_POINT");
        var file=new FileStream(config.CertificatePath,FileMode.Open,FileAccess.Read,FileShare.Read);
        try
        {
            Guard.Require(file.Length is >0 and <=65536,"PIN_SIZE");
            var bytes=new byte[(int)file.Length];
            file.ReadExactly(bytes);
            Guard.Require(Guard.Hash(bytes)==config.CertificateSha256,"PIN_SHA256");
            using var cert=X509CertificateLoader.LoadCertificate(bytes);
            Guard.Require(cert.RawData.AsSpan().SequenceEqual(bytes) && !cert.HasPrivateKey &&
                DateTime.UtcNow>=cert.NotBefore.ToUniversalTime() &&
                DateTime.UtcNow<=cert.NotAfter.ToUniversalTime(),"PIN_DER_OR_VALIDITY");
            CryptographicOperations.ZeroMemory(bytes);
            return file;
        }
        catch{file.Dispose();throw;}
    }

    private static void CheckRights(SqlCommand cmd)
    {
        cmd.CommandText="SELECT DB_NAME(), HAS_PERMS_BY_NAME(N'dbo.PaymentsIn',N'OBJECT',N'SELECT')";
        using(var reader=cmd.ExecuteReader())
        {
            Guard.Require(reader.Read() && reader.FieldCount==2 &&
                !reader.IsDBNull(0) && !reader.IsDBNull(1) &&
                reader.GetString(0)=="PZ" && reader.GetInt32(1)==1 &&
                !reader.Read() && !reader.NextResult(), "SQL_SOURCE_PREFLIGHT");
        }
        cmd.CommandText=ReadGuard();
        var remaining=new HashSet<string>(ExpectedChecks,StringComparer.Ordinal);
        using var r=cmd.ExecuteReader();
        while(r.Read())
        {
            Guard.Require(r.FieldCount==2 && !r.IsDBNull(0) && !r.IsDBNull(1) &&
                remaining.Remove(r.GetString(0)) && r.GetInt32(1)==1,"SQL_PERMISSION_GUARD");
        }
        Guard.Require(remaining.Count==0 && !r.NextResult(),"SQL_PERMISSION_GUARD");
    }

    private static (int Precision,int Scale) CheckSchema(SqlCommand cmd)
    {
        cmd.CommandText=ReadSchema();
        var required=new Dictionary<string,string>(StringComparer.Ordinal){
            ["DatePayment"]="date",["ID_Patients"]="int",["Payment"]="decimal"
        };
        int precision=0,scale=0;
        using var r=cmd.ExecuteReader();
        while(r.Read())
        {
            var key=r.GetString(0);
            Guard.Require(r.FieldCount==5 && required.Remove(key,out var expected) &&
                expected==r.GetString(1) && !r.GetBoolean(2),"SQL_SCHEMA_MISMATCH");
            if(key=="Payment"){precision=r.GetByte(3);scale=r.GetByte(4);}
        }
        Guard.Require(required.Count==0 && !r.NextResult() &&
            precision is >=1 and <=38 && scale>=0 && scale<=precision,
            "SQL_SCHEMA_MISMATCH");
        return (precision,scale);
    }

    // Public to the assembly's synthetic tests, not exposed to any unauthenticated
    // runtime entry point. The SQL result must contain EXACTLY one typed row.
    internal static (DateOnly Day,long Records) ParseFirst(DbDataReader r)
    {
        Guard.Require(r.FieldCount==2 && r.Read() && !r.IsDBNull(0) &&
            !r.IsDBNull(1),"FIRST_RESULT_EMPTY");
        Guard.Require(r.GetDataTypeName(0).Equals("char",StringComparison.OrdinalIgnoreCase) ||
            r.GetFieldType(0)==typeof(string), "FIRST_DATE_TYPE");
        DateOnly first=Guard.Date(r.GetString(0));
        long count=r.GetInt64(1);
        Guard.Require(count>0 && !r.Read() && !r.NextResult(),"FIRST_RESULT_SHAPE");
        return (first,count);
    }

    internal static (DateOnly Day,long Records) CheckFirst(
        DateOnly first, long records, DateTimeOffset at,DateTimeOffset now)
    {
        Guard.Require(records>0 && records<=long.MaxValue &&
            at<=now.AddMinutes(5) && first<=Guard.LocalDay(at,Guard.Zone("Asia/Novosibirsk")),
            "FIRST_EVIDENCE_INVALID");
        return (first,records);
    }

    private static Observation QueryFirst(SqlCommand cmd,CancellationToken cancel)
    {
        cancel.ThrowIfCancellationRequested();
        cmd.Parameters.Clear();
        cmd.CommandText=ReadFirstQuery();
        using var r=cmd.ExecuteReader();
        var parsed=ParseFirst(r);
        var at=DateTimeOffset.UtcNow;
        CheckFirst(parsed.Day,parsed.Records,at,DateTimeOffset.UtcNow);
        return new Observation(parsed.Day,parsed.Records,at);
    }

    private static PaymentSnapshot QueryWindow(SqlCommand cmd,ReadWindow window,
        int precision,int scale,CancellationToken cancel)
    {
        cancel.ThrowIfCancellationRequested();
        DateOnly start=window.From,stop=window.ToExclusive;
        Guard.Require((stop.DayNumber-start.DayNumber) is >=1 and <=31 &&
            window.PlannedAt<=DateTimeOffset.UtcNow.AddMinutes(5),"WINDOW_INVALID");
        cmd.Parameters.Clear();
        cmd.CommandText=ReadPaymentsQuery();
        cmd.Parameters.Add("@start_date",SqlDbType.Date).Value=start.ToDateTime(TimeOnly.MinValue);
        cmd.Parameters.Add("@end_date_exclusive",SqlDbType.Date).Value=stop.ToDateTime(TimeOnly.MinValue);
        var rows=new List<SqlReader.Row>();
        var seen=new HashSet<string>(StringComparer.Ordinal);
        var started=DateTimeOffset.UtcNow;
        using(var r=cmd.ExecuteReader())
        {
            while(r.Read())
            {
                Guard.Require(r.FieldCount==6 && rows.Count<31,"PAYMENT_RESULT_SHAPE");
                string d=r.GetString(0);
                DateOnly day=Guard.Date(d);
                Guard.Require(day>=start && day<stop && seen.Add(d),"PAYMENT_RESULT_DATES");
                rows.Add(new SqlReader.Row(d,r.GetInt64(1),r.GetInt64(2),
                    r.GetString(3),r.GetString(4),r.GetString(5)));
            }
            Guard.Require(!r.NextResult(),"PAYMENT_EXTRA_RESULT_SET");
        }
        var finished=DateTimeOffset.UtcNow;
        cancel.ThrowIfCancellationRequested();
        return new PaymentSnapshot(precision,scale,started,finished,rows,window);
    }

    internal static byte[] BuildSeed(Identity identity,Observation before,
        PaymentSnapshot result,Observation after,Guid batchId,DateTimeOffset now)
    {
        identity.Validate();
        Guard.Require(batchId!=Guid.Empty &&
            before.Day==after.Day && before.Records==after.Records &&
            before.Records>0,"FIRST_DAY_DRIFT_OR_CONCURRENT_CHANGE");
        Guard.Require(before.At<=result.Started && result.Started<=result.Finished &&
            result.Finished<=after.At && after.At<=now.AddMinutes(5),
            "SEED_OBSERVATION_ORDER");
        // Do NOT recompute source-local 'today' at seed serialization time.
        // Recomputing after midnight would silently append an SQL-unread day
        // as a fabricated zero. Recheck the frozen query window instead.
        var window=result.Window ?? throw new Blocked("SEED_QUERY_WINDOW_MISMATCH");
        var expected=PlanFirstWindow(identity,before,window.PlannedAt);
        Guard.Require(window.From==expected.From &&
            window.ToExclusive==expected.ToExclusive &&
            window.PlannedAt<=result.Started && window.PlannedAt<=now &&
            window.ToExclusive<=Guard.LocalDay(result.Finished,Guard.Zone(identity.ZoneName)).AddDays(1),
            "SEED_QUERY_WINDOW_MISMATCH");
        DateOnly end=window.ToExclusive;
        Guard.Require(result.Precision is >=1 and <=38 &&
            result.Scale>=0 && result.Scale<=result.Precision,"SEED_SCHEMA");
        var sourceRows=new Dictionary<string,SqlReader.Row>(StringComparer.Ordinal);
        foreach(var row in result.Rows)
        {
            var d=Guard.Date(row.date);
            Guard.Require(d>=before.Day && d<end && sourceRows.TryAdd(row.date,row),
                "SEED_SQL_DAY_INVALID");
            Guard.Require(row.records_count>=0 && row.records_count<=Guard.MaxSequence &&
                row.paying_patients>=0 && row.paying_patients<=row.records_count,
                "SEED_COUNTS");
            var pos=Guard.Money(row.positive_amount,result.Scale);
            var neg=Guard.Money(row.negative_amount,result.Scale);
            var net=Guard.Money(row.net_amount,result.Scale);
            Guard.Require(pos>=0 && neg<=0 && pos+neg==net &&
                (row.paying_patients>0)==(pos>0) &&
                (row.records_count>0 ||
                 (row.paying_patients==0 && pos==0 && neg==0 && net==0)),
                "SEED_MONEY");
        }
        Guard.Require(sourceRows.TryGetValue(Guard.Day(before.Day),out var firstRow) &&
            firstRow.records_count>0, "SEED_FIRST_DATE_NOT_FOUND");
        var rows=new List<SqlReader.Row>();
        for(var d=before.Day;d<end;d=d.AddDays(1))
        {
            string key=Guard.Day(d);
            rows.Add(sourceRows.TryGetValue(key,out var row)?row:
                new SqlReader.Row(key,0,0,"0","0","0"));
        }
        byte[] raw=JsonSerializer.SerializeToUtf8Bytes(new {
            contract_version=1,dataset=Guard.Dataset,scope="whole_source_database",
            source_id=identity.Source,stream_id=identity.Stream,
            batch_id=batchId.ToString("D"),sequence=1,source_timezone=identity.ZoneName,
            date_from=Guard.Day(before.Day),date_to_exclusive=Guard.Day(end),
            query_started_at=Guard.UtcText(result.Started),
            observed_at=Guard.UtcText(result.Finished),
            coverage="full_query_window_as_observed",
            query_sha256=Guard.Query,
            schema=new{payment_precision=result.Precision,payment_scale=result.Scale},
            rows
        });
        Guard.Require(raw.Length is >0 and <=MaximumPayload,"SEED_TOO_LARGE");
        // No persistence or receiver activity; bootstrap + first ACK are a
        // separately authorized and independently audited future step.
        return raw;
    }

    internal static SqlConnectionStringBuilder BuildConnectionOptions(SqlReader.Config sqlConfig)
    {
        return new SqlConnectionStringBuilder {
            DataSource=$"tcp:{sqlConfig.ServerName},{sqlConfig.Port}",
            InitialCatalog="PZ",Encrypt=SqlConnectionEncryptOption.Mandatory,
#if IDENT007_SQL_ENCRYPTED
            TrustServerCertificate=true,
#else
            TrustServerCertificate=false,ServerCertificate=sqlConfig.CertificatePath,
#endif
            Pooling=false,ConnectRetryCount=0,ConnectTimeout=10,
            ApplicationIntent=ApplicationIntent.ReadOnly,
            ApplicationName="IDENT-007-03 pinned SELECT-only history"
        };
    }

    internal static byte[] Execute(Identity identity,SqlReader.Config sqlConfig,
        SecureString password,CancellationToken cancel)
    {
        AssertWindowsAndService();
        identity.Validate();
        Guard.Require(sqlConfig.Database=="PZ" &&
            sqlConfig.QuerySha256==Guard.Query &&
            Regex.IsMatch(sqlConfig.ServerName??"","\\A[A-Za-z0-9][A-Za-z0-9.\\-]{0,252}\\z") &&
            sqlConfig.Port is >=1 and <=65535 &&
            !string.IsNullOrWhiteSpace(sqlConfig.SqlUser) &&
            password.IsReadOnly() && password.Length>0,
            "SQL_CONFIG_INVALID");
        // All SQL resources must be valid before opening a SQL connection.
        _=ReadFirstQuery();
        _=ReadPaymentsQuery();
        _=ReadGuard();
        _=ReadSchema();
#if !IDENT007_SQL_ENCRYPTED
        using var pin=LockAndCheckCertificate(sqlConfig);
#endif
        var options=BuildConnectionOptions(sqlConfig);
        using var connection=new SqlConnection(options.ConnectionString,
            new SqlCredential(sqlConfig.SqlUser,password));
        cancel.ThrowIfCancellationRequested();
        connection.OpenAsync(cancel).GetAwaiter().GetResult();
        Guard.Require(connection.Database=="PZ","DATABASE_MISMATCH");
        using var cmd=connection.CreateCommand();
        cmd.CommandTimeout=30;
        using var registration=cancel.Register(()=>{try{cmd.Cancel();}catch{}});
        CheckRights(cmd);
        var (p,s)=CheckSchema(cmd);
        // Same restricted SQL session for both first-date reads and the
        // payments query; NOT a transactional snapshot or blocking transaction.
        var before=QueryFirst(cmd,cancel);
        // Freeze once, immediately after the first-date query and before
        // binding SQL parameters. The batch MUST reuse this exact window.
        var window=PlanFirstWindow(identity,before,DateTimeOffset.UtcNow);
        var result=QueryWindow(cmd,window,p,s,cancel);
        var after=QueryFirst(cmd,cancel);
        return BuildSeed(identity,before,result,after,Guid.NewGuid(),DateTimeOffset.UtcNow);
    }
}
