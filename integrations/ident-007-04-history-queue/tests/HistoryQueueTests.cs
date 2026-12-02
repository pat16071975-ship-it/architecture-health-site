// ONLY disposable GitHub-hosted Windows CI. Uses the ORIGINAL IDENT-006C
// DPAPI Journal and Cycle against synthetic data and fake in-process IReceiver.
// No SQL connection, receiver HTTP, actual machine secrets, or service start.
using System.Security;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

internal static class HistoryQueueTests
{
    private static int total;
    private const string Org="11111111-1111-4111-8111-111111111111";
    private const string Source="22222222-2222-4222-8222-222222222222";
    private const string Stream="33333333-3333-4333-8333-333333333333";
    private static readonly DateTimeOffset Now=new(2026,11,3,8,5,0,TimeSpan.Zero);
    private static readonly byte[] Token=Encoding.ASCII.GetBytes(new string('a',64));
    private static HistoricalSqlExecutor.Identity Id()=>new(Org,Source,Stream,"Asia/Novosibirsk");

    private static void Check(bool value,string label="ASSERT_FAILED")
    {if(!value)throw new Exception(label);}
    private static void Test(string name,Action action)
    {action();total++;Console.WriteLine("TEST="+name+"; PASS");}
    private static void Reject(string expected,Action action)
    {
        try{action();}catch(Blocked ex){Check(ex.Message==expected,"WRONG_STOP:"+ex.Message);return;}
        throw new Exception("EXPECTED_BLOCKED_"+expected);
    }
    private static void RetryExpected(Action action)
    {
        try{action();}catch(Retry){return;}
        throw new Exception("EXPECTED_RETRY");
    }

    private static byte[] Seed()
    {
        var before=new HistoricalSqlExecutor.Observation(new DateOnly(2026,10,1),
            500,Now.AddMinutes(-5));
        var window=HistoricalSqlExecutor.PlanFirstWindow(Id(),before,
            Now.AddMinutes(-4).AddSeconds(-1));
        var payments=new HistoricalSqlExecutor.PaymentSnapshot(18,2,
            Now.AddMinutes(-4),Now.AddMinutes(-3),
            new List<SqlReader.Row>{
                new("2026-10-01",1,1,"100.00","0","100.00"),
                new("2026-10-12",1,1,"150.00","0","150.00")
            },window);
        var after=new HistoricalSqlExecutor.Observation(before.Day,500,Now.AddMinutes(-2));
        return HistoricalSqlExecutor.BuildSeed(Id(),before,payments,after,
            Guid.Parse("44444444-4444-4444-8444-444444444444"),Now);
    }

    private static byte[] Template()=>JsonSerializer.SerializeToUtf8Bytes(new{
        organization_id=Org,source_timezone="Asia/Novosibirsk",
        sql_host="synthetic.example.test",sql_port=15000,
        sql_database="PZ",sql_user="readonly-synthetic",
        certificate_sha256=new string('b',64),
        https_origin="https://synthetic.example.test",interval_minutes=30,
        lookback_days=31,max_history_bytes=33554432,min_free_bytes=16777216
    });

    private static HistoryQueueBridge.BootstrapCandidate Candidate(byte[]? seed=null,
        byte[]? template=null,HistoricalSqlExecutor.Identity? identity=null)
    {
        return HistoryQueueBridge.ValidateFreshBootstrap(
            identity??Id(),template??Template(),seed??Seed(),Token,Now);
    }

    private static void ProtectFilesForSyntheticAdminFixture(string path)
    {
        // Production packet/ACK files are created by the service SID; in CI
        // the synthetic test executable is an interactive admin. Normalize
        // *only* test fixture owners before simulating a service restart.
        foreach(string file in Directory.GetFiles(path))
        {
            var info=new FileInfo(file);
            var acl=info.GetAccessControl(AccessControlSections.Owner);
            acl.SetOwner(PrivateStore.Admin);
            info.SetAccessControl(acl);
        }
    }

    private sealed class FakeReceiver(Settings cfg) : IReceiver
    {
        internal readonly Dictionary<long,byte[]> Accepted=new();
        internal bool DropFirstAck=true,Offline;
        internal int Calls;
        public Task<long> Status(CancellationToken ct)
        {
            if(Offline)throw new Retry("SYNTHETIC_OFFLINE");
            return Task.FromResult((long)Accepted.Count);
        }
        public Task<byte[]> Send(byte[] packet,CancellationToken ct)
        {
            if(Offline)throw new Retry("SYNTHETIC_OFFLINE");
            Calls++;
            var b=Batch.Read(packet,cfg,Now.AddDays(200));
            if(Accepted.TryGetValue(b.Sequence,out var first))
            {
                Check(first.AsSpan().SequenceEqual(packet),"ACK_RETRY_BYTES_CHANGED");
            }
            else
            {
                Check(b.Sequence==Accepted.Count+1,"NONCONTIGUOUS_SYNTHETIC");
                Accepted.Add(b.Sequence,packet.ToArray());
            }
            if(DropFirstAck)
            {
                DropFirstAck=false;
                throw new Retry("ACK_LOST_AFTER_COMMIT");
            }
            return Task.FromResult(JsonSerializer.SerializeToUtf8Bytes(new{
                contract_version=1,dataset=Guard.Dataset,source_id=cfg.Source,
                stream_id=cfg.Stream,batch_id=b.Id,sequence=b.Sequence,
                payload_sha256=b.Digest,
                accepted_at=Guard.UtcText(Now),status=Calls==1?"accepted":"already_accepted"
            }));
        }
    }

    private static void ProtectedQueueRoundtrip(string journalDirectory)
    {
        byte[] seed=Seed();
        var candidate=Candidate(seed);
        var cfg=Settings.Read(candidate.Config);
        Journal.Seed(cfg,journalDirectory,seed,Now);
        Journal current=new(cfg,journalDirectory,Now);
        Check(current.HasPending && current.Acked==0 && current.LastSequence==1);
        byte[] cipher=File.ReadAllBytes(Directory.GetFiles(journalDirectory,"packet-*").Single());
        Check(!cipher.AsSpan().SequenceEqual(seed),"PACKET_NOT_ENCRYPTED_AT_REST");
        var receiver=new FakeReceiver(cfg);
        int collected=0;
        var clock=Now;
        byte[] Collect(DateOnly first,DateOnly end,CancellationToken ct)
        {
            collected++;
            Check(end>first && end.DayNumber-first.DayNumber<=31);
            var snapshot=new SqlReader.Result(18,2,
                Guard.UtcText(clock.AddSeconds(-1)),Guard.UtcText(clock),
                new List<SqlReader.Row>());
            return Batch.Create(cfg,current.LastSequence+1,first,end,snapshot);
        }
        Cycle Build()=>HistoryQueueBridge.BindExistingCycle(Id(),cfg,current,receiver,
                                                            Collect,()=>clock);

        Test("ORIGINAL_JOURNAL_FIRST_PACKET_ENCRYPTED",()=>{
            Check(current.Last.Digest==Guard.Hash(seed));
            Check(current.Start==new DateOnly(2026,10,1));
            Check(current.CoveredEnd==new DateOnly(2026,11,1));
        });
        Test("DURABLE_COMMIT_WITH_LOST_ACK_NO_NEW_SQL",()=>{
            RetryExpected(()=>Build().Tick(default).GetAwaiter().GetResult());
            Check(receiver.Accepted.Count==1 && collected==0 && current.Acked==0);
            Check(receiver.Accepted[1].AsSpan().SequenceEqual(seed),"RESEED_RETRY");
        });
        Test("RESTART_RESENDS_EXACT_SEED_THEN_ACK",()=>{
            current=new Journal(cfg,journalDirectory,Now);
            Check(Build().Tick(default).GetAwaiter().GetResult()=="ACK_PERSISTED");
            Check(current.Acked==1 && receiver.Accepted.Count==1 && collected==0);
            ProtectFilesForSyntheticAdminFixture(journalDirectory);
            current=new Journal(cfg,journalDirectory,Now);
            Check(!current.HasPending && current.Acked==1);
        });
        Test("REMOTE_PREFIX_ROLLBACK_AND_AHEAD_REJECTED",()=>{
            Reject("REMOTE_HISTORY_CONFLICT",()=>current.VerifyRemote(0));
            Reject("REMOTE_HISTORY_CONFLICT",()=>current.VerifyRemote(2));
        });
        Test("CATCHUP_31_DAY_ORIGINAL_CYCLE_OFFLINE_ONE_PENDING",()=>{
            receiver.Offline=true;
            clock=Now.AddDays(70);
            var plan=current.Plan(clock)!.Value;
            Check(plan.From>=current.Start && plan.From<=current.CoveredEnd);
            Check(plan.End>current.CoveredEnd && plan.End.DayNumber-plan.From.DayNumber<=31);
            Check(Build().Tick(default).GetAwaiter().GetResult()=="PACKET_PERSISTED");
            Check(current.LastSequence==2 && current.HasPending && collected==1);
            // No new collection until a durable ACK is saved.
            RetryExpected(()=>Build().Tick(default).GetAwaiter().GetResult());
            Check(current.LastSequence==2 && collected==1);
            ProtectFilesForSyntheticAdminFixture(journalDirectory);
            current=new Journal(cfg,journalDirectory,clock);
            Check(current.LastSequence==2 && current.Acked==1 && collected==1);
        });
        Test("OFFLINE_REPLAY_ACK_AND_RESTART_WITH_NO_DUPLICATE",()=>{
            receiver.Offline=false;
            var bytes=current.PendingBytes(clock);
            try
            {
                Check(Build().Tick(default).GetAwaiter().GetResult()=="ACK_PERSISTED");
                Check(receiver.Accepted.Count==2 && current.Acked==2 &&
                      receiver.Accepted[2].AsSpan().SequenceEqual(bytes),"PENDING_EXACT_BYTES");
            }
            finally{CryptographicOperations.ZeroMemory(bytes);}
            ProtectFilesForSyntheticAdminFixture(journalDirectory);
            current=new Journal(cfg,journalDirectory,clock);
            Check(current.Acked==2 && current.LastSequence==2 && !current.HasPending);
        });
        Test("FOREIGN_IDENTITY_BLOCKED_BEFORE_CYCLE",()=>{
            var foreign=new HistoricalSqlExecutor.Identity(Org,Source,
                "55555555-5555-4555-8555-555555555555","Asia/Novosibirsk");
            Reject("BOOTSTRAP_OR_SENDER_IDENTITY_MISMATCH",()=>
                HistoryQueueBridge.BindExistingCycle(foreign,cfg,current,receiver,
                    Collect,()=>clock));
        });
    }

    internal static int Main(string[] args)
    {
        try
        {
            Check(args.Length==1 && OperatingSystem.IsWindows() && Environment.Is64BitProcess,
                  "SYNTHETIC_WINDOWS_REQUIRED");
            Check(Environment.GetEnvironmentVariable("GITHUB_ACTIONS")=="true" &&
                  Environment.GetEnvironmentVariable("RUNNER_OS")=="Windows" &&
                  Environment.GetEnvironmentVariable("RUNNER_ENVIRONMENT")=="github-hosted" &&
                  Environment.GetEnvironmentVariable("GITHUB_REF")==
                  "refs/heads/feat/ident-007-04-history-queue-adapter-20261202",
                  "DISPOSABLE_CI_ONLY");
            string journal=Path.GetFullPath(args[0]);
            Check(Directory.Exists(journal) && journal.StartsWith(
                  Path.GetFullPath(Environment.GetEnvironmentVariable("RUNNER_TEMP")!),
                  StringComparison.OrdinalIgnoreCase), "PRIVATE_LAB_PATH_REQUIRED");
            PrivateStore.AssertAcl(new DirectoryInfo(journal),true);
            Test("FIRST_00703_PACKET_BOUND_TO_ORIGINAL_006C",()=>{
                byte[] raw=Seed();
                var candidate=Candidate(raw);
                var cfg=Settings.Read(candidate.Config);
                var first=Batch.Read(raw,cfg,Now);
                Check(first.Sequence==1 && first.Digest==cfg.SeedDigest &&
                      first.From==new DateOnly(2026,10,1) && cfg.Database=="PZ");
            });
            Test("FOREIGN_ORGANIZATION_REJECTED",()=>{
                var wrong=new HistoricalSqlExecutor.Identity(
                    "77777777-7777-4777-8777-777777777777",Source,Stream,"Asia/Novosibirsk");
                Reject("BOOTSTRAP_OR_SENDER_IDENTITY_MISMATCH",()=>Candidate(identity:wrong));
            });
            Test("FOREIGN_STREAM_OR_SOURCE_REJECTED",()=>{
                var wrong=new HistoricalSqlExecutor.Identity(
                    Org,"77777777-7777-4777-8777-777777777777",Stream,"Asia/Novosibirsk");
                Reject("BOOTSTRAP_OR_SENDER_IDENTITY_MISMATCH",()=>Candidate(identity:wrong));
            });
            Test("WRONG_SEED_HASH_STOPS",()=>{
                byte[] raw=Seed();
                var candidate=Candidate(raw);
                var cfg=Settings.Read(candidate.Config);
                var corrupted=Encoding.UTF8.GetBytes(Encoding.UTF8.GetString(raw)
                    .Replace("100.00","101.00",StringComparison.Ordinal));
                Check(!raw.AsSpan().SequenceEqual(corrupted),"NOT_CORRUPTED");
                Reject("SEED_DIGEST",()=>{
                    var parsed=Batch.Read(corrupted,cfg,Now);
                    Guard.Require(parsed.Digest==cfg.SeedDigest,"SEED_DIGEST");
                });
            });
            Test("INVALID_TOKEN_AND_SERVER_STOP",()=>{
                var token=Encoding.ASCII.GetBytes(new string('z',64));
                Reject("BOOTSTRAP_INPUT",()=>
                    HistoryQueueBridge.ValidateFreshBootstrap(Id(),Template(),Seed(),token,Now));
                var template=Encoding.UTF8.GetBytes(Encoding.UTF8.GetString(Template())
                     .Replace("\"sql_database\":\"PZ\"",
                              "\"sql_database\":\"OTHER\"",StringComparison.Ordinal));
                Reject("BOOTSTRAP_OR_SENDER_IDENTITY_MISMATCH",()=>Candidate(template:template));
            });
            ProtectedQueueRoundtrip(journal);
            Console.WriteLine($"IDENT00704_PROTECTED_QUEUE_SYNTHETIC={total}/{total} PASS");
            Console.WriteLine("REAL_IDENT=NONE; HTTPS=FAKE; OPENAI_TUNNEL=NONE; PRODUCTION=NONE");
            return 0;
        }
        catch(Exception ex)
        {
            Console.Error.WriteLine("SYNTHETIC_FAILURE="+ex.GetType().Name+"; "+ex.Message);
            return 1;
        }
    }
}
