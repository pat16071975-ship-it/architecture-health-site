// IDENT-007-03 synthetic-only Windows CI entrypoint.
// The product is a library with NO Main, installer, file writes, API or SCM.
using System.Data;
using System.Data.Common;
using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.Data.SqlClient;

internal static class HistoryTests
{
    private static int count;
    private static void Test(string name, Action fn)
    {
        fn(); count++;
        Console.WriteLine("TEST=" + name + "; PASS");
    }
    private static void Check(bool truth)
    { if (!truth) throw new Exception("TEST_ASSERT"); }
    private static void Rejected(string code, Action fn)
    {
        try { fn(); }
        catch (Blocked x)
        {
            Check(x.Message == code);
            return;
        }
        throw new Exception("TEST_EXPECTED_BLOCKED_" + code);
    }

    private const string Org = "11111111-1111-4111-8111-111111111111";
    private const string Source = "22222222-2222-4222-8222-222222222222";
    private const string Stream = "33333333-3333-4333-8333-333333333333";
    private const string BatchId = "44444444-4444-4444-8444-444444444444";
    private static readonly DateTimeOffset Now = new(2026,11,3,8,5,0,TimeSpan.Zero);
    private static readonly HistoryIdentity Identity = new(Org,Source,Stream,"Asia/Novosibirsk");

    private static SqlReader.Config Config(string? database = null, string? sqlHash = null, string? server = null) =>
        new(server ?? "127.0.0.1", 15000, database ?? "PZ", "synthetic_readonly",
            @"C:\Program Files\AZ-IDENT006C\app\server.cer", new string('a',64),
            "2026-10-01", "2026-11-01", sqlHash ?? Guard.Query);

    private static FirstDayEvidence First(long total=500) =>
        new(new DateOnly(2026,10,1), total, Now.AddMinutes(-5));
    private static FirstDayEvidence Last(long total=500) =>
        new(new DateOnly(2026,10,1), total, Now.AddMinutes(-2));

    private static SqlReader.Row Row(
        string date="2026-10-01", long count=1, long patients=1,
        string positive="100.00", string negative="0", string net="100.00") =>
        new(date,count,patients,positive,negative,net);

    private static SqlReader.Result PaymentResult(
        params SqlReader.Row[] records) =>
        new(6,2,Guard.UtcText(Now.AddMinutes(-4)),
            Guard.UtcText(Now.AddMinutes(-3)),records.ToList());

    private static HistorySeedCandidate Seed(SqlReader.Result? data=null,
        FirstDayEvidence? before=null, FirstDayEvidence? after=null,
        HistoryIdentity? ids=null, string batchId=BatchId) =>
        HistorySeed.Build(ids ?? Identity,before ?? First(),
            data ?? PaymentResult(Row(),Row("2026-10-12",1,1,"150.00","0","150.00")),
            after ?? Last(),batchId,Now);

    private static Settings SyntheticSettings(byte[] packet)
    {
        byte[] config = JsonSerializer.SerializeToUtf8Bytes(new
        {
            organization_id=Org,source_id=Source,stream_id=Stream,source_timezone="Asia/Novosibirsk",
            sql_host="127.0.0.1",sql_port=15000,sql_database="PZ",sql_user="synthetic_readonly",
            certificate_sha256=new string('a',64),https_origin="https://ident-synthetic.example",
            interval_minutes=30,lookback_days=31,max_history_bytes=33554432,
            min_free_bytes=16777216,token_sha256=new string('b',64),
            initial_batch_sha256=Guard.Hash(packet)
        });
        return Settings.Read(config);
    }

    private static DataTable FirstTable(string? day="2026-10-01", long count=500)
    {
        var table = new DataTable("first");
        table.Columns.Add("first_payment_day",typeof(string));
        table.Columns.Add("payment_records_count",typeof(long));
        table.Rows.Add(day is null?DBNull.Value:day,count);
        return table;
    }

    private static FirstDayEvidence Read(DataTable table)
    {
        using DbDataReader reader=table.CreateDataReader();
        return FirstDateReader.ReadResult(reader,Now);
    }

    private static void Run()
    {
        Test("SQL_RESOURCES_PINNED_4_OF_4",()=>{
            foreach(var (logical,digest) in new[]{
                ("ident007.firstday.sql",FirstDateReader.FirstDateSha256),
                ("ident.guard.sql",FirstDateReader.GuardSha256),
                ("ident.schema.sql",FirstDateReader.SchemaSha256),
                ("ident.payments.sql",FirstDateReader.PaymentsSha256)})
                Check(Guard.Hash(Encoding.UTF8.GetBytes(FirstDateReader.ReadPinnedSql(logical,digest)))==digest);
            Check(FirstDateReader.PaymentsSha256==Guard.Query);
        });
        Test("FIRST_DAY_SQL_FIXED_SELECT_ONLY",()=>{
            string sql=FirstDateReader.ReadPinnedSql("ident007.firstday.sql",FirstDateReader.FirstDateSha256);
            Check(sql.Contains("MIN(DatePayment)",StringComparison.Ordinal) &&
                sql.Contains("COUNT_BIG(*)",StringComparison.Ordinal) &&
                sql.Contains("dbo.PaymentsIn",StringComparison.Ordinal) &&
                !sql.Contains("NOLOCK",StringComparison.OrdinalIgnoreCase) &&
                !sql.Contains("INSERT ",StringComparison.OrdinalIgnoreCase) &&
                !sql.Contains("UPDATE ",StringComparison.OrdinalIgnoreCase));
            Rejected("SQL_RESOURCE_NOT_APPROVED",
                ()=>FirstDateReader.ReadPinnedSql("ident007.firstday.sql",Guard.Query));
            Rejected("SQL_RESOURCE_NOT_APPROVED",
                ()=>FirstDateReader.ReadPinnedSql("synthetic.arbitrary.sql",FirstDateReader.FirstDateSha256));
        });
        Test("PINNED_TLS_SQL_CONNECTION_BUILDER",()=>{
            var cfg=FirstDateReader.Settings(Config());
            Check(cfg.InitialCatalog=="PZ" && cfg.Encrypt==SqlConnectionEncryptOption.Mandatory &&
                !cfg.TrustServerCertificate && cfg.ServerCertificate.EndsWith(@"server.cer",StringComparison.Ordinal) &&
                !cfg.Pooling && cfg.ConnectRetryCount==0 && cfg.ConnectTimeout==10 &&
                cfg.DataSource=="tcp:127.0.0.1,15000" && cfg.ApplicationName.Contains("READ-ONLY"));
        });
        Test("NON_PZ_WRONG_QUERY_UNSAFE_HOST_REFUSED",()=>{
            Rejected("PILOT_DATABASE_OR_QUERY_MISMATCH",()=>FirstDateReader.Settings(Config(database:"OTHER")));
            Rejected("PILOT_DATABASE_OR_QUERY_MISMATCH",()=>FirstDateReader.Settings(Config(sqlHash:new string('f',64))));
            Rejected("SQL_CONFIG_INVALID",()=>FirstDateReader.Settings(Config(server:"tcp:bad;Encrypt=false")));
            var bad=Config() with { CertificatePath=@"C:\temporary.crt" };
            Rejected("SQL_CONFIG_INVALID",()=>FirstDateReader.Settings(bad));
        });
        Test("ONE_FIRST_DATE_AND_LONG_COUNT",()=>{
            var item=Read(FirstTable());
            Check(item.FirstDay==new DateOnly(2026,10,1) && item.SourceRecords==500 && item.ObservedAt==Now);
        });
        Test("EMPTY_NULL_DATE_REJECTED",()=>{
            Rejected("NO_HISTORICAL_PAYMENTS",()=>Read(new DataTable("empty")
            {
                Columns = {{"first_payment_day",typeof(string)},{"payment_records_count",typeof(long)}}
            }));
            Rejected("NO_HISTORICAL_PAYMENTS",()=>Read(FirstTable(null,0)));
        });
        Test("ZERO_COUNT_AND_EXTRA_RECORD_REJECTED",()=>{
            Rejected("FIRST_DAY_COUNT_OR_EXTRA_RESULT",()=>Read(FirstTable("2026-10-01",0)));
            var table=FirstTable();table.Rows.Add("2026-10-02",1L);
            Rejected("FIRST_DAY_COUNT_OR_EXTRA_RESULT",()=>Read(table));
        });
        Test("EXTRA_RESULT_SET_REJECTED",()=>{
            using var set=new DataSet(); set.Tables.Add(FirstTable());set.Tables.Add(FirstTable());
            using var reader=set.CreateDataReader();
            Rejected("FIRST_DAY_COUNT_OR_EXTRA_RESULT",()=>FirstDateReader.ReadResult(reader,Now));
        });
        Test("FIRST_DAY_SHAPE_AND_DATE_REJECTED",()=>{
            var bad=FirstTable();
            bad.Columns[0].ColumnName="wrong";
            Rejected("FIRST_DAY_RESULT_SHAPE",()=>Read(bad));
            Rejected("FIRST_DAY_INVALID",()=>Read(FirstTable("2026-02-30",1)));
            Rejected("FIRST_DAY_IN_FUTURE",()=>Read(FirstTable("2026-11-05",1)));
        });
        Test("BATCH1_MATCHES_ORIGINAL_006C_CONTRACT",()=>{
            var candidate=Seed();
            var cfg=SyntheticSettings(candidate.RawPacket);
            var batch=Batch.Read(candidate.RawPacket,cfg,Now);
            Check(batch.Sequence==1 && batch.From==candidate.FirstDay &&
                batch.End==candidate.CoveredToExclusive &&
                batch.Digest==candidate.Sha256 && batch.Scale==2 &&
                !candidate.IndependentlyVerified);
            using var document=JsonDocument.Parse(candidate.RawPacket);
            var root=document.RootElement;
            Check(root.GetProperty("rows").GetArrayLength()==31 &&
                root.GetProperty("rows")[1].GetProperty("net_amount").GetString()=="0" &&
                root.GetProperty("rows")[0].GetProperty("net_amount").GetString()=="100.00" &&
                root.GetProperty("schema").GetProperty("payment_precision").GetInt32()==6 &&
                root.GetProperty("schema").GetProperty("payment_scale").GetInt32()==2 &&
                root.GetProperty("query_sha256").GetString()==Guard.Query);
        });
        Test("MONEY_SUM_DECIMAL_38_SCALE_ALLOWED",()=>{
            string total=new string('9',36)+".99";
            var result=PaymentResult(Row(positive:total,net:total));
            var candidate=Seed(result);
            Batch.Read(candidate.RawPacket,SyntheticSettings(candidate.RawPacket),Now);
            Check(JsonDocument.Parse(candidate.RawPacket).RootElement
                .GetProperty("schema").GetProperty("payment_precision").GetInt32()==6);
        });
        Test("SUM_DECIMAL_38_OVERFLOW_REJECTED",()=>{
            string over=new string('9',37)+".00";
            Rejected("DECIMAL_PRECISION",()=>Seed(PaymentResult(Row(positive:over,net:over))));
        });
        Test("CHANGED_EARLIEST_DATE_REFUSED",()=>{
            Rejected("FIRST_DATE_OR_COUNT_DRIFT",
                ()=>Seed(after:Last() with {FirstDay = new DateOnly(2026,9,30)}));
        });
        Test("CHANGED_TOTAL_SOURCE_COUNT_REFUSED",()=>{
            Rejected("FIRST_DATE_OR_COUNT_DRIFT",()=>Seed(after:Last(501)));
        });
        Test("BAD_OBSERVATION_ORDER_REFUSED",()=>{
            Rejected("OBSERVATION_ORDER",()=>Seed(
                PaymentResult(Row()) with { Started=Guard.UtcText(Now.AddMinutes(-6)) }));
            Rejected("OBSERVATION_ORDER",()=>Seed(
                PaymentResult(Row()) with { Finished=Guard.UtcText(Now.AddMinutes(-1)) }));
        });
        Test("SOURCE_FIRST_DAY_MUST_OCCUR_IN_AGGREGATE",()=>{
            Rejected("EARLIEST_DAY_NOT_COLLECTED",
                ()=>Seed(PaymentResult(Row("2026-10-12"))));
            Rejected("EARLIEST_DAY_NOT_COLLECTED",
                ()=>Seed(PaymentResult(Row(count:0,patients:0,positive:"0",net:"0"))));
        });
        Test("DUPLICATE_DAY_AND_FUTURE_DAY_REFUSED",()=>{
            Rejected("DUPLICATE_OR_INVALID_PAYMENT_DAY",
                ()=>Seed(PaymentResult(Row(),Row())));
            Rejected("DUPLICATE_OR_INVALID_PAYMENT_DAY",
                ()=>Seed(PaymentResult(Row(),Row("2026-11-02"))));
        });
        Test("ZERO_AND_NEGATIVE_COUNTS_REFUSED",()=>{
            Rejected("AGGREGATE_COUNT",
                ()=>Seed(PaymentResult(Row(count:-1))));
            Rejected("AGGREGATE_COUNT",
                ()=>Seed(PaymentResult(Row(count:1,patients:2))));
            Rejected("AGGREGATE_COUNT",
                ()=>Seed(PaymentResult(Row(count:Guard.MaxSequence+1))));
        });
        Test("MONEY_BALANCE_AND_COUNT_INTEGRITY",()=>{
            Rejected("AGGREGATE_MONEY_OR_PATIENT",
                ()=>Seed(PaymentResult(Row(positive:"100.00",negative:"-2.00",net:"100.00"))));
            Rejected("AGGREGATE_MONEY_OR_PATIENT",
                ()=>Seed(PaymentResult(Row(count:1,patients:0,positive:"100.00",net:"100.00"))));
            Rejected("DECIMAL_STRING",
                ()=>Seed(PaymentResult(Row(positive:"100,00",net:"100,00"))));
        });
        Test("SOURCE_TOTAL_CANNOT_BE_EXCEEDED",()=>{
            Rejected("AGGREGATE_GREATER_THAN_SOURCE",
                ()=>Seed(PaymentResult(Row(count:501)),before:First(500),after:Last(500))));
        });
        Test("WRONG_IDS_AND_SOURCE_ZONE_REFUSED",()=>{
            Rejected("INVALID_UUID",()=>Seed(ids:Identity with {SourceId="wrong"}));
            Rejected("PILOT_TIMEZONE",()=>Seed(ids:Identity with {SourceTimezone="UTC"}));
            Rejected("IDENTITY_COLLISION",()=>Seed(ids:Identity with {StreamId=Source}));
        });
        Test("WINDOW_OVERFLOW_AND_FUTURE_START_REFUSED",()=>{
            Rejected("FIRST_DAY_IN_FUTURE",()=>Seed(before:First() with {FirstDay=new DateOnly(2026,12,1)}));
            Check(HistorySeed.FirstWindow(First() with {FirstDay =new DateOnly(2026,11,3)}, Identity, Now)
                  ==(new DateOnly(2026,11,3),new DateOnly(2026,11,4)));
        });
        Test("ORIGINAL_SQL_NOT_MODIFIED_OR_REPLACED",()=>{
            Check(FirstDateReader.ReadPinnedSql("ident.payments.sql",FirstDateReader.PaymentsSha256)
                .Contains("FROM dbo.PaymentsIn",StringComparison.Ordinal));
            Check(FirstDateReader.ReadPinnedSql("ident.guard.sql",FirstDateReader.GuardSha256)
                .Contains("N'ownership'",StringComparison.Ordinal));
        });
        Test("NO_REAL_SQL_OR_EXTERNAL_IO_IN_TEST",()=>{
            Check(Environment.GetEnvironmentVariable("AZ_IDENT_LIVE_SQL") is null);
            // Every test above only executes pure parsers/builders and builder config.
            // FirstDateReader.Read() and HistorySeed.CaptureWindows() not called.
        });
    }

    private static int Main(string[] args)
    {
        try
        {
            Check(args.Length==0 && OperatingSystem.IsWindows() && Environment.Is64BitProcess);
            Check(Environment.GetEnvironmentVariable("GITHUB_ACTIONS")=="true" &&
                Environment.GetEnvironmentVariable("RUNNER_OS")=="Windows" &&
                Environment.GetEnvironmentVariable("GITHUB_REF")==
                    "refs/heads/feat/ident-007-03-windows-sql-executor-sourceonly-20261201");
            Run();
            Console.WriteLine($"IDENT00703_SYNTHETIC_TESTS={count}/{count} PASS; SQL=NONE; SERVICE=NONE; PATIENT_DATA=NONE");
            return 0;
        }
        catch(Exception ex)
        {
            // The test runner must never print any secret or source data.
            Console.Error.WriteLine("IDENT00703_TEST_FAILURE="+ex.GetType().Name);
            return 1;
        }
    }
}
