// Standalone SOURCE-ONLY disposable Windows x64 synthetic test entry point.
// Never invokes Execute: it cannot connect to IDENT/SQL or publish data.
using System.Data;
using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

internal static class HistoryTests
{
    private static int total;
    private static readonly string Org="11111111-1111-4111-8111-111111111111";
    private static readonly string Source="22222222-2222-4222-8222-222222222222";
    private static readonly string Stream="33333333-3333-4333-8333-333333333333";
    private static readonly Guid BatchId=Guid.Parse("44444444-4444-4444-8444-444444444444");
    private static readonly DateTimeOffset Now=new(2026,11,3,8,5,0,TimeSpan.Zero);
    private static HistoricalSqlExecutor.Identity Id()=>new(Org,Source,Stream,"Asia/Novosibirsk");
    private static HistoricalSqlExecutor.Observation Before()=>new(new DateOnly(2026,10,1),500,Now.AddMinutes(-5));
    private static HistoricalSqlExecutor.Observation After()=>new(new DateOnly(2026,10,1),500,Now.AddMinutes(-2));
    private static HistoricalSqlExecutor.PaymentSnapshot Payment(string amount="100.00",int p=18,int s=2)=>
        new(p,s,Now.AddMinutes(-4),Now.AddMinutes(-3),
            new List<SqlReader.Row>{
                new("2026-10-01",1,1,amount,"0",amount),
                new("2026-10-12",1,1,"150.00","0","150.00")
            },HistoricalSqlExecutor.PlanFirstWindow(Id(),Before(),Now.AddMinutes(-4).AddSeconds(-1)));
    private static void Require(bool yes){if(!yes)throw new Exception("TEST_ASSERT");}
    private static void Test(string name,Action action){action();total++;Console.WriteLine("TEST="+name+"; PASS");}
    private static void Reject(string expected,Action action)
    {
        try{action();}catch(Blocked e){Require(e.Message==expected);return;}
        throw new Exception("EXPECTED_BLOCKED_"+expected);
    }
    private static byte[] Seed(HistoricalSqlExecutor.Observation? before=null,
        HistoricalSqlExecutor.PaymentSnapshot? payment=null,
        HistoricalSqlExecutor.Observation? after=null,
        HistoricalSqlExecutor.Identity? id=null,Guid? batch=null)=>
        HistoricalSqlExecutor.BuildSeed(id??Id(),before??Before(),payment??Payment(),after??After(),
            batch??BatchId,Now);
    private static Settings SyntheticSettings(byte[] raw)
    {
        var config=JsonSerializer.SerializeToUtf8Bytes(new{
            organization_id=Org,source_id=Source,stream_id=Stream,
            source_timezone="Asia/Novosibirsk",sql_host="synthetic.example.test",
            sql_port=15000,sql_database="PZ",sql_user="readonly-synthetic",
            certificate_sha256=new string('a',64),https_origin="https://synthetic.example.test",
            interval_minutes=30,lookback_days=31,max_history_bytes=33554432,
            min_free_bytes=16777216,token_sha256=new string('b',64),
            initial_batch_sha256=Guard.Hash(raw)
        });
        return Settings.Read(config);
    }
    private static void TestSeedContract(byte[] raw)
    {
        var cfg=SyntheticSettings(raw);
        var packet=Batch.Read(raw,cfg,Now);
        Require(packet.Sequence==1 && packet.From==new DateOnly(2026,10,1) &&
            packet.End==new DateOnly(2026,11,1) && packet.Digest==Guard.Hash(raw));
    }

    private static DataTable FirstResult(string? day,long count)
    {
        var table=new DataTable("first");
        table.Columns.Add("first_payment_day",typeof(string));
        table.Columns.Add("payment_records_count",typeof(long));
        table.Rows.Add(day is null?DBNull.Value:day,count);
        return table;
    }

    internal static int Main(string[] args)
    {
        try
        {
            Require(args.Length==0 && OperatingSystem.IsWindows() && Environment.Is64BitProcess);
            Test("PINNED_FIRST_SQL_ONLY",()=>{
                string s=HistoricalSqlExecutor.ReadFirstQuery();
                Require(s.Contains("MIN(DatePayment)",StringComparison.Ordinal) &&
                    s.Contains("COUNT_BIG(*)",StringComparison.Ordinal) &&
                    s.Contains("dbo.PaymentsIn",StringComparison.Ordinal) &&
                    !s.Contains("NOLOCK",StringComparison.OrdinalIgnoreCase) &&
                    !s.Contains("DELETE",StringComparison.OrdinalIgnoreCase));
                Require(HistoricalSqlExecutor.ReadPaymentsQuery().Contains("@start_date",StringComparison.Ordinal));
            });
            Test("FIRST_SQL_TYPED_RESULT",()=>{
                using var r=FirstResult("2026-10-01",500).CreateDataReader();
                var f=HistoricalSqlExecutor.ParseFirst(r);
                Require(f.Day==new DateOnly(2026,10,1)&&f.Records==500);
            });
            Test("FIRST_SQL_EMPTY_NULL_STOP",()=>{
                using var r=FirstResult(null,0).CreateDataReader();
                Reject("FIRST_RESULT_EMPTY",()=>HistoricalSqlExecutor.ParseFirst(r));
            });
            Test("FIRST_SQL_ZERO_COUNT_STOP",()=>{
                using var r=FirstResult("2026-10-01",0).CreateDataReader();
                Reject("FIRST_RESULT_SHAPE",()=>HistoricalSqlExecutor.ParseFirst(r));
            });
            Test("FIRST_SQL_EXTRA_RESULT_SET_STOP",()=>{
                using var r=new DataTableReader(new[]{
                    FirstResult("2026-10-01",500),FirstResult("2026-10-02",1)});
                Reject("FIRST_RESULT_SHAPE",()=>HistoricalSqlExecutor.ParseFirst(r));
            });
            Test("FIRST_SQL_MULTIPLE_ROWS_STOP",()=>{
                var table=FirstResult("2026-10-01",500);
                table.Rows.Add("2026-10-02",600L);
                using var r=table.CreateDataReader();
                Reject("FIRST_RESULT_SHAPE",()=>HistoricalSqlExecutor.ParseFirst(r));
            });
            Test("FIRST_SQL_FUTURE_DATE_STOP",()=>{
                Reject("FIRST_EVIDENCE_INVALID",()=>HistoricalSqlExecutor.CheckFirst(
                    new DateOnly(2026,12,1),500,Now,Now));
            });
            Test("SOURCE_BINDING_REQUIRED",()=>{
                Reject("INVALID_UUID",()=>Seed(id:new("bad",Source,Stream,"Asia/Novosibirsk")));
            });
            Test("SOURCE_STREAM_COLLISION_STOP",()=>{
                Reject("PILOT_SOURCE_BINDING",()=>Seed(id:new(Org,Source,Source,"Asia/Novosibirsk")));
            });
            Test("SOURCE_TIMEZONE_FIXED",()=>{
                Reject("PILOT_SOURCE_BINDING",()=>Seed(id:new(Org,Source,Stream,"UTC")));
            });
            Test("SEED_1_ORIGINAL_CSHARP_CONTRACT",()=>{
                byte[] raw=Seed();
                TestSeedContract(raw);
                using var doc=JsonDocument.Parse(raw);
                Require(doc.RootElement.GetProperty("rows").GetArrayLength()==31);
                Require(doc.RootElement.GetProperty("rows")[1].GetProperty("net_amount").GetString()=="0");
                Require(doc.RootElement.GetProperty("query_sha256").GetString()==Guard.Query);
                Require(doc.RootElement.GetProperty("schema").GetProperty("payment_precision").GetInt32()==18);
            });
            Test("SEED_DETERMINISTIC_WITH_FIXED_BATCH",()=>{
                Require(Seed().AsSpan().SequenceEqual(Seed()));
            });
            Test("SEED_NEW_BATCH_DIFFERENT",()=>{
                Require(!Seed().AsSpan().SequenceEqual(Seed(batch:Guid.NewGuid())));
            });
            Test("BEFORE_AFTER_MIN_CHANGED_STOP",()=>{
                Reject("FIRST_DAY_DRIFT_OR_CONCURRENT_CHANGE",()=>Seed(after:new(
                    new DateOnly(2026,9,30),500,Now.AddMinutes(-2))));
            });
            Test("BEFORE_AFTER_COUNT_CHANGED_STOP",()=>{
                Reject("FIRST_DAY_DRIFT_OR_CONCURRENT_CHANGE",()=>Seed(after:new(
                    new DateOnly(2026,10,1),501,Now.AddMinutes(-2))));
            });
            Test("NO_EARLY_COLLECTION_STOP",()=>{
                Reject("SEED_OBSERVATION_ORDER",()=>Seed(payment:Payment() with{
                    Started=Now.AddMinutes(-6)}));
            });
            Test("NO_LATE_COLLECTION_STOP",()=>{
                Reject("SEED_OBSERVATION_ORDER",()=>Seed(payment:Payment() with{
                    Finished=Now.AddMinutes(-1)}));
            });
            Test("FIRST_DAY_MUST_BE_OBSERVED",()=>{
                var p=Payment() with { Rows=new List<SqlReader.Row>{
                    new("2026-10-02",1,1,"100.00","0","100.00")}};
                Reject("SEED_FIRST_DATE_NOT_FOUND",()=>Seed(payment:p));
            });
            Test("DUPLICATE_DAY_STOP",()=>{
                var p=Payment() with { Rows=new List<SqlReader.Row>{
                    new("2026-10-01",1,1,"100.00","0","100.00"),
                    new("2026-10-01",1,1,"100.00","0","100.00")}};
                Reject("SEED_SQL_DAY_INVALID",()=>Seed(payment:p));
            });
            Test("OUTSIDE_WINDOW_STOP",()=>{
                var p=Payment() with { Rows=new List<SqlReader.Row>{
                    new("2026-10-01",1,1,"100.00","0","100.00"),
                    new("2026-11-02",1,1,"100.00","0","100.00")}};
                Reject("SEED_SQL_DAY_INVALID",()=>Seed(payment:p));
            });
            Test("NOVOSIBIRSK_MIDNIGHT_EXACT_SQL_WINDOW_AND_006C_CONTRACT",()=>{
                // 2026-11-03 16:59:56Z is Novosibirsk 23:59:56.
                // Midnight occurs between the guarded query and seed encoding.
                // A fresh time-based upper bound would append an unread Nov 4
                // as a fraudulent zero row. Original IDENT-006C must accept
                // exactly the frozen queried day Nov 3, not any extra day.
                DateTimeOffset planned=new(2026,11,3,16,59,56,TimeSpan.Zero);
                DateTimeOffset started=new(2026,11,3,16,59,58,TimeSpan.Zero);
                DateTimeOffset finished=new(2026,11,3,17,0,1,TimeSpan.Zero);
                DateTimeOffset finishNow=new(2026,11,3,17,0,4,TimeSpan.Zero);
                var before=new HistoricalSqlExecutor.Observation(
                    new DateOnly(2026,11,3),500,new(2026,11,3,16,59,53,TimeSpan.Zero));
                var after=new HistoricalSqlExecutor.Observation(
                    new DateOnly(2026,11,3),500,new(2026,11,3,17,0,3,TimeSpan.Zero));
                var bound=HistoricalSqlExecutor.PlanFirstWindow(Id(),before,planned);
                Require(bound.From==new DateOnly(2026,11,3) &&
                    bound.ToExclusive==new DateOnly(2026,11,4));
                var queried=new HistoricalSqlExecutor.PaymentSnapshot(18,2,started,finished,
                    new List<SqlReader.Row>{
                        new("2026-11-03",1,1,"100.00","0","100.00")
                    },bound);
                byte[] raw=HistoricalSqlExecutor.BuildSeed(
                    Id(),before,queried,after,BatchId,finishNow);
                using(var doc=JsonDocument.Parse(raw))
                {
                    Require(doc.RootElement.GetProperty("date_from").GetString()=="2026-11-03" &&
                        doc.RootElement.GetProperty("date_to_exclusive").GetString()=="2026-11-04" &&
                        doc.RootElement.GetProperty("rows").GetArrayLength()==1 &&
                        doc.RootElement.GetProperty("rows")[0].GetProperty("date").GetString()=="2026-11-03");
                }
                // Validate using the untouched original IDENT-006C code, not
                // the new builder's own parser.
                var packet=Batch.Read(raw,SyntheticSettings(raw),finishNow);
                Require(packet.From==bound.From && packet.End==bound.ToExclusive);
            });
            Test("NOVOSIBIRSK_MIDNIGHT_UNREAD_DAY_REJECTED",()=>{
                DateTimeOffset planned=new(2026,11,3,16,59,56,TimeSpan.Zero);
                DateTimeOffset started=new(2026,11,3,16,59,58,TimeSpan.Zero);
                DateTimeOffset finished=new(2026,11,3,17,0,1,TimeSpan.Zero);
                DateTimeOffset finishNow=new(2026,11,3,17,0,4,TimeSpan.Zero);
                var before=new HistoricalSqlExecutor.Observation(
                    new DateOnly(2026,11,3),500,new(2026,11,3,16,59,53,TimeSpan.Zero));
                var after=new HistoricalSqlExecutor.Observation(
                    new DateOnly(2026,11,3),500,new(2026,11,3,17,0,3,TimeSpan.Zero));
                var bound=HistoricalSqlExecutor.PlanFirstWindow(Id(),before,planned);
                var queried=new HistoricalSqlExecutor.PaymentSnapshot(18,2,started,finished,
                    new List<SqlReader.Row>{
                        new("2026-11-03",1,1,"100.00","0","100.00")
                    },bound);
                // Simulate unauthorized broadening of the original SQL upper
                // date boundary after midnight. An unqueried day is not zero.
                Reject("SEED_QUERY_WINDOW_MISMATCH",()=>
                    HistoricalSqlExecutor.BuildSeed(Id(),before,
                        queried with {Window=bound with {ToExclusive=new DateOnly(2026,11,5)}},
                        after,BatchId,finishNow));
                // Even a calendar-consistent new plan made AFTER midnight
                // cannot replace the window used to bind the earlier SELECT.
                var afterMidnight=HistoricalSqlExecutor.PlanFirstWindow(
                    Id(),before,new(2026,11,3,17,0,2,TimeSpan.Zero));
                Require(afterMidnight.ToExclusive==new DateOnly(2026,11,5));
                Reject("SEED_QUERY_WINDOW_MISMATCH",()=>
                    HistoricalSqlExecutor.BuildSeed(Id(),before,
                        queried with {Window=afterMidnight},after,BatchId,finishNow));
                // The original IDENT-006C contract still accepts the genuine
                // one-day packet, making the negative test unambiguous.
                byte[] actual=HistoricalSqlExecutor.BuildSeed(
                    Id(),before,queried,after,BatchId,finishNow);
                var validated=Batch.Read(actual,SyntheticSettings(actual),finishNow);
                Require(validated.End==bound.ToExclusive);
            });
            Test("SOURCE_PRECISION_PRESERVED_LARGE_SUM_ALLOWED",()=>{
                var big=new string('9',36)+".99";
                var p=Payment() with { Precision=6,Scale=2,Rows=new List<SqlReader.Row>{
                    new("2026-10-01",1,1,big,"0",big)} };
                var raw=Seed(payment:p);
                TestSeedContract(raw);
                using var doc=JsonDocument.Parse(raw);
                Require(doc.RootElement.GetProperty("rows")[0].GetProperty("net_amount").GetString()==big &&
                    doc.RootElement.GetProperty("schema").GetProperty("payment_precision").GetInt32()==6);
            });
            Test("SUM_DECIMAL38_OVERFLOW_STOP",()=>{
                var bad=new string('9',37)+".00";
                var p=Payment() with { Precision=6,Scale=2,Rows=new List<SqlReader.Row>{
                    new("2026-10-01",1,1,bad,"0",bad)}};
                Reject("DECIMAL_PRECISION",()=>Seed(payment:p));
            });
            Test("BALANCED_MONEY_REQUIRED",()=>{
                var p=Payment() with { Rows=new List<SqlReader.Row>{
                    new("2026-10-01",1,1,"100.00","0","99.99")}};
                Reject("SEED_MONEY",()=>Seed(payment:p));
            });
            Test("NO_BAD_PATIENT_COUNT",()=>{
                var p=Payment() with { Rows=new List<SqlReader.Row>{
                    new("2026-10-01",1,2,"100.00","0","100.00")}};
                Reject("SEED_COUNTS",()=>Seed(payment:p));
            });
            Test("NO_MISSING_HISTORY_ZERO_PROVENANCE",()=>{
                var p=Payment() with { Rows=new List<SqlReader.Row>()};
                Reject("SEED_FIRST_DATE_NOT_FOUND",()=>Seed(payment:p));
            });
            Console.WriteLine($"HISTORICAL_SQL_EXECUTOR_SYNTHETIC_TESTS={total}/{total} PASS");
            Console.WriteLine("LIVE_SQL=NONE; SERVICE=NONE; HTTPS=NONE; PRODUCTION=NONE");
            return 0;
        }
        catch(Exception e)
        {
            Console.Error.WriteLine("SYNTHETIC_FAILURE="+e.GetType().Name+"; "+e.Message);
            return 1;
        }
    }
}
