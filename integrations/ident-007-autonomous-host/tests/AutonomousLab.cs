// Only compiled into the separate test executable; no SQL or HTTP in this build.
using System.Security;
using System.Security.Cryptography;
using System.Text.Json;

internal static class AutonomousLab
{
    internal static void FinanceCadence()
    {
        var zone=Guard.Zone("Asia/Novosibirsk");
        // 23:30 in Novosibirsk on Dec 3; next exact slot is Dec 4 03:00.
        var observed=new DateTimeOffset(2026,12,3,16,30,0,TimeSpan.Zero);
        var end=Guard.LocalDay(observed,zone).AddDays(1);
        var next=new DateTimeOffset(2026,12,3,20,0,0,TimeSpan.Zero);
        Guard.Require(Journal.FinanceIntervalMinutes==720,"LAB_INTERVAL");
        Guard.Require(Journal.FinanceRefreshDue(end.AddDays(-31),observed,observed,zone),"LAB_HISTORY_IMMEDIATE");
        Guard.Require(Journal.FinanceRefreshDue(end.AddDays(-1),observed,observed,zone),"LAB_HISTORY_LAST_DAY");
        Guard.Require(!Journal.FinanceRefreshDue(end,observed,observed.AddMinutes(30),zone),"LAB_MIDNIGHT_NOT_EARLY");
        Guard.Require(!Journal.FinanceRefreshDue(end,observed,next.AddTicks(-1),zone),"LAB_BEFORE_03");
        Guard.Require(Journal.FinanceRefreshDue(end,observed,next,zone),"LAB_AT_03");
        Guard.Require(Journal.FinanceRefreshDue(end,observed,observed.AddDays(3),zone),"LAB_OFFLINE_CATCHUP");
        var afternoon=new DateTimeOffset(2026,12,4,8,0,0,TimeSpan.Zero);
        // The 03:00 run has reached today's complete local-day boundary.
        // Otherwise immediate historical catch-up correctly overrides slots.
        var afterNight=Guard.LocalDay(next,zone).AddDays(1);
        Guard.Require(!Journal.FinanceRefreshDue(afterNight,next,afternoon.AddTicks(-1),zone),"LAB_BEFORE_15");
        Guard.Require(Journal.FinanceRefreshDue(afterNight,next,afternoon,zone),"LAB_AT_15");
        Guard.Require(!Journal.FinanceRefreshDue(afterNight,afternoon,afternoon.AddMinutes(5),zone),"LAB_NO_DUPLICATE");
        var evening=new DateTimeOffset(2026,12,4,14,30,0,TimeSpan.Zero); // Dec 4 21:30 Novosibirsk.
        Guard.Require(!Journal.FinanceRefreshDue(afterNight,afternoon,evening.AddTicks(-1),zone),"LAB_BEFORE_2130");
        Guard.Require(Journal.FinanceRefreshDue(afterNight,afternoon,evening,zone),"LAB_AT_2130");
        Guard.Require(!Journal.FinanceRefreshDue(afterNight,evening,evening.AddMinutes(5),zone),"LAB_2130_NO_DUPLICATE");
        var nextNight=new DateTimeOffset(2026,12,4,20,0,0,TimeSpan.Zero); // Dec 5 03:00 local.
        Guard.Require(!Journal.FinanceRefreshDue(afterNight,evening,nextNight.AddTicks(-1),zone),"LAB_AFTER_2130_BEFORE_03");
        Guard.Require(Journal.FinanceRefreshDue(afterNight,evening,nextNight,zone),"LAB_NEXT_03");
        Guard.Require(!Journal.FinanceRefreshDue(Guard.LocalDay(nextNight,zone).AddDays(1),nextNight,nextNight.AddMinutes(5),zone),"LAB_NEXT_03_NO_DUPLICATE");
        Console.WriteLine("FINANCE_CADENCE=PASS; SLOTS=03:00,15:00,21:30; ZONE=Asia/Novosibirsk; HISTORY_CATCHUP=IMMEDIATE; CASES=15");
    }

    internal static SecureString Password()
    {
        var p=new SecureString();foreach(char c in "SYNTHETIC-LAB-ONLY")p.AppendChar(c);p.MakeReadOnly();return p;
    }
    internal static void RequireSynthetic(Settings cfg)
    {
        Guard.Require(cfg.Host=="synthetic.invalid"&&cfg.User=="synthetic_readonly"&&
            cfg.Database=="PZ"&&cfg.Origin.AbsoluteUri=="https://synthetic.invalid/","SYNTHETIC_CONFIG_REQUIRED");
    }
    internal static byte[] Seed(HistoricalSqlExecutor.Identity id,SqlReader.Config source,SecureString pw,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        foreach(var options in new[]{SqlReader.BuildConnectionOptions(source),HistoricalSqlExecutor.BuildConnectionOptions(source)})
        {
            Guard.Require(options.Encrypt==Microsoft.Data.SqlClient.SqlConnectionEncryptOption.Mandatory&&options.TrustServerCertificate&&
                string.IsNullOrEmpty(options.ServerCertificate)&&options.ApplicationIntent.ToString()=="ReadOnly"&&
                !options.IntegratedSecurity&&options.InitialCatalog=="PZ","SQL_ENCRYPTED_NO_PIN_POLICY");
        }
        Guard.Require(source.ServerName=="synthetic.invalid"&&source.SqlUser=="synthetic_readonly"&&
            source.Database=="PZ"&&source.QuerySha256==Guard.Query,"SYNTHETIC_SOURCE_REQUIRED");
        using var expected=Password();
        byte[] a=Dpapi.PasswordBytes(pw),b=Dpapi.PasswordBytes(expected);
        try{Guard.Require(CryptographicOperations.FixedTimeEquals(a,b),"SYNTHETIC_PASSWORD_HANDOFF");}
        finally{CryptographicOperations.ZeroMemory(a);CryptographicOperations.ZeroMemory(b);}
        var now=DateTimeOffset.UtcNow.AddSeconds(-5);
        var first=Guard.LocalDay(now,Guard.Zone(id.ZoneName)).AddDays(-40);
        var before=new HistoricalSqlExecutor.Observation(first,1,now);
        var window=HistoricalSqlExecutor.PlanFirstWindow(id,before,now.AddSeconds(1));
        var rows=new List<SqlReader.Row>{new(Guard.Day(first),1,1,"12.34","0","12.34")};
        var snapshot=new HistoricalSqlExecutor.PaymentSnapshot(18,2,now.AddSeconds(2),now.AddSeconds(3),rows,window);
        return HistoricalSqlExecutor.BuildSeed(id,before,snapshot,new HistoricalSqlExecutor.Observation(first,1,now.AddSeconds(4)),Guid.NewGuid(),DateTimeOffset.UtcNow);
    }
    private sealed class FakeReceiver(Settings cfg,long remote):IReceiver
    {
        private long accepted=remote;
        public Task<long> Status(CancellationToken ct)=>Task.FromResult(accepted);
        public Task<byte[]> Send(byte[] packet,CancellationToken ct)
        {
            ct.ThrowIfCancellationRequested();
            var batch=Batch.Read(packet,cfg,DateTimeOffset.UtcNow);
            Guard.Require(batch.Sequence==accepted+1,"SYNTHETIC_SEQUENCE");
            accepted=batch.Sequence;
            return Task.FromResult(JsonSerializer.SerializeToUtf8Bytes(new{
                contract_version=1,dataset=Guard.Dataset,source_id=cfg.Source,stream_id=cfg.Stream,
                batch_id=batch.Id,sequence=batch.Sequence,payload_sha256=batch.Digest,
                accepted_at=Guard.UtcText(DateTimeOffset.UtcNow),status="accepted"}));
        }
    }
    internal static async Task<int> Deliver(Settings cfg,HistoricalSqlExecutor.Identity id,CancellationToken ct)
    {
        PrivateStore.AssertService();RequireSynthetic(cfg);
        using var gate=PrivateStore.OpenLock(Path.Combine(PrivateStore.State,"service.lock"));
        // Test actual cross-identity unwrapping of original credentials.
        using var pw=Dpapi.ReadPassword(cfg);using var expected=Password();
        byte[] p=Dpapi.PasswordBytes(pw),e=Dpapi.PasswordBytes(expected),token=Dpapi.ReadToken(cfg);
        try{Guard.Require(CryptographicOperations.FixedTimeEquals(p,e)&&token.Length==64,"SYNTHETIC_PROVISION_CREDENTIALS");}
        finally{CryptographicOperations.ZeroMemory(p);CryptographicOperations.ZeroMemory(e);CryptographicOperations.ZeroMemory(token);}
        CrmLab.Protected(cfg);
        AzReportLab.Protected(cfg);
        var j=new Journal(cfg,PrivateStore.JournalDir,DateTimeOffset.UtcNow);
        var remote=new FakeReceiver(cfg,j.Acked);
        var cycle=HistoryQueueBridge.BindExistingCycle(id,cfg,j,remote,(_,_,_)=>throw new Blocked("LAB_NO_SQL"),()=>DateTimeOffset.UtcNow);
        if(j.HasPending)Guard.Require(await cycle.Tick(ct).ConfigureAwait(false)=="ACK_PERSISTED","LAB_ACK");
        Guard.Require(j.LastSequence==1&&j.Acked==1,"LAB_DURABLE_FIRST_ACK");
        Guard.Require(j.Plan(DateTimeOffset.UtcNow) is not null,"LAB_HISTORICAL_PLAN_IMMEDIATE");
        try{await Task.Delay(Timeout.Infinite,ct).ConfigureAwait(false);}
        catch(OperationCanceledException) when(ct.IsCancellationRequested){}
        return 0;
    }
}
