// Optional AZ v2 profiles inside the SAME Windows service as finance v1/CRM.
// A binary update alone cannot enable new delivery. Each dataset can be
// registered/activated independently after the receiver is ready.
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

internal sealed class AzReportCredentials:IDisposable
{
    private const string Purpose="ident007-az-v2-registration-v1";
    internal static string PathName=>Path.Combine(PrivateStore.Root,"ident007.az-v2.registration.bin");
    internal static string Q08PathName=>Path.Combine(PrivateStore.Root,"ident007.az-v2.q08.registration.bin");
    private const string Q08Purpose="ident007-az-v2-q08-registration-v1";
    private readonly string registrationPath;
    private readonly byte[]? legacySeal;
    internal static string Marker(string dataset)
    {
        Guard.Require(AzReportQueries.Datasets.Contains(dataset,StringComparer.Ordinal)||dataset==AzPaidPeriod.Dataset,"AZ_DATASET");
        return Path.Combine(PrivateStore.Root,"ident007.az-v2."+dataset+".delivery");
    }
    internal static bool IsActive(string dataset)=>File.Exists(Marker(dataset))||Directory.Exists(Marker(dataset));
    internal static bool AnyActive=>AzReportQueries.Datasets.Any(IsActive)||IsActive(AzPaidPeriod.Dataset);
    private readonly byte[] seal,secret;
    private readonly Dictionary<string,byte[]> tokens;
    internal Settings Finance{get;}
    internal IReadOnlyDictionary<string,AzV2Binding> Bindings{get;}
    private AzReportCredentials(Settings f,byte[] sealedHash,byte[] key,Dictionary<string,AzV2Binding> bindings,Dictionary<string,byte[]> bearer,
        string? path=null,byte[]? originalSeal=null)
    {Finance=f;seal=sealedHash;secret=key;Bindings=bindings;tokens=bearer;registrationPath=path??PathName;legacySeal=originalSeal;}
    internal AzPatientKeys PatientKeys()=>new(Finance.Organization,Finance.Source,secret);
    internal byte[] Token(string dataset)=>tokens[dataset].ToArray();
    internal byte[] StoreBinding(AzV2Binding b)=>SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(new{
        organization=Finance.Organization,source=b.Source,stream=b.Stream,dataset=b.Dataset,scope=b.Scope,query=b.QueryHash,
        zone=b.Zone,origin=b.Origin.GetLeftPart(UriPartial.Authority),patient_key_binding=Guard.Hash(secret)}));
    internal static AzReportCredentials Open(Settings cfg)
    {
        byte[] cipher=PrivateStore.Read(PathName,Dpapi.PrivateStoreLimit,false),raw=Array.Empty<byte>(),key=Array.Empty<byte>();
        var tokens=new Dictionary<string,byte[]>(StringComparer.Ordinal);
        try
        {
            raw=Dpapi.Transform(cipher,cfg.Binding,Purpose,false);
            using var doc=Guard.Parse(raw);var d=Guard.Object(doc.RootElement,"organization_id","source_id","source_timezone","https_origin","patient_key_secret","streams");
            string T(string k)=>Guard.Text(d,k);
            Guard.Require(T("organization_id")==cfg.Organization&&T("source_id")==cfg.Source&&T("source_timezone")==cfg.ZoneName&&
                T("https_origin")==cfg.Origin.GetLeftPart(UriPartial.Authority)&&Guard.Hex(T("patient_key_secret")),"AZ_REGISTRATION_BINDING");
            key=Convert.FromHexString(T("patient_key_secret"));
            var bindings=new Dictionary<string,AzV2Binding>(StringComparer.Ordinal);
            var ids=new HashSet<string>(StringComparer.Ordinal){cfg.Stream};
            var hashes=new HashSet<string>(StringComparer.Ordinal){cfg.TokenHash};
            var streams=d["streams"];
            Guard.Require(streams.ValueKind==JsonValueKind.Array&&streams.GetArrayLength()==AzReportQueries.Datasets.Length,"AZ_STREAM_COUNT");
            foreach(var item in streams.EnumerateArray())
            {
                var s=Guard.Object(item,"dataset","stream_id","token","query_sha256");
                string dataset=Guard.Text(s,"dataset"),stream=Guard.Uuid(Guard.Text(s,"stream_id")),token=Guard.Text(s,"token");
                Guard.Require(AzReportQueries.Datasets.Contains(dataset,StringComparer.Ordinal)&&ids.Add(stream)&&Guard.Hex(token)&&
                    !tokens.ContainsKey(dataset),"AZ_STREAM_ID");
                byte[] bytes=Encoding.ASCII.GetBytes(token);
                try
                {
                    string hash=Guard.Hash(bytes),query=AzReportQueries.Hash(dataset);
                    Guard.Require(hashes.Add(hash)&&query==Guard.Text(s,"query_sha256"),"AZ_STREAM_HASH");
                    var b=new AzV2Binding(cfg.Source,stream,dataset,cfg.ZoneName,"whole_source_database",query,cfg.Origin,hash)
                    {RevisionQueryHash=dataset switch {"service_lines_v1"=>AzV2Binding.ServiceControlsR2Query,
                        "completed_visits_v1"=>AzV2Binding.VisitKindsR3Query,"cash_operations_v1"=>AzV2Binding.CashLinksR3Query,_=>null}};
                    b.Validate();bindings.Add(dataset,b);tokens.Add(dataset,bytes);bytes=Array.Empty<byte>();
                }
                finally{CryptographicOperations.ZeroMemory(bytes);}
            }
            Guard.Require(AzReportQueries.Datasets.All(bindings.ContainsKey),"AZ_STREAM_MISSING");
            var result=new AzReportCredentials(cfg,SHA256.HashData(cipher),key,bindings,tokens);key=Array.Empty<byte>();return result;
        }
        catch{foreach(var bytes in tokens.Values)CryptographicOperations.ZeroMemory(bytes);throw;}
        finally{CryptographicOperations.ZeroMemory(cipher);CryptographicOperations.ZeroMemory(raw);CryptographicOperations.ZeroMemory(key);}
    }
    // Q08 has a separately sealed registration. Never rewrite the legacy
    // seven-stream registration or its markers/outbox/HMAC key to add Q08.
    internal static AzReportCredentials OpenQ08(Settings cfg)
    {
        using var original=Open(cfg);
        byte[] cipher=PrivateStore.Read(Q08PathName,Dpapi.PrivateStoreLimit,false),raw=Array.Empty<byte>(),token=Array.Empty<byte>();
        try
        {
            raw=Dpapi.Transform(cipher,cfg.Binding,Q08Purpose,false);
            using var doc=Guard.Parse(raw);
            var d=Guard.Object(doc.RootElement,"organization_id","source_id","source_timezone","https_origin",
                "legacy_registration_sha256","stream_id","token","query_sha256");
            string T(string k)=>Guard.Text(d,k);
            string query=AzReportQueries.Hash(AzPaidPeriod.Dataset),stream=Guard.Uuid(T("stream_id"));
            Guard.Require(T("organization_id")==cfg.Organization&&T("source_id")==cfg.Source&&
                T("source_timezone")==cfg.ZoneName&&T("https_origin")==cfg.Origin.GetLeftPart(UriPartial.Authority)&&
                T("legacy_registration_sha256")==Convert.ToHexString(original.seal).ToLowerInvariant()&&
                T("query_sha256")==query&&Guard.Hex(T("token"))&&stream!=cfg.Stream&&
                original.Bindings.Values.All(b=>b.Stream!=stream),"Q08_REGISTRATION_BINDING");
            token=Encoding.ASCII.GetBytes(T("token"));string verifier=Guard.Hash(token);
            Guard.Require(verifier!=cfg.TokenHash&&original.Bindings.Values.All(b=>b.TokenHash!=verifier),"Q08_TOKEN_COLLISION");
            var binding=new AzV2Binding(cfg.Source,stream,AzPaidPeriod.Dataset,cfg.ZoneName,
                "whole_source_database",query,cfg.Origin,verifier);
            binding.Validate();
            var result=new AzReportCredentials(cfg,SHA256.HashData(cipher),original.secret.ToArray(),
                new(StringComparer.Ordinal){{AzPaidPeriod.Dataset,binding}},
                new(StringComparer.Ordinal){{AzPaidPeriod.Dataset,token}},Q08PathName,original.seal.ToArray());
            token=Array.Empty<byte>();
            return result;
        }
        finally{CryptographicOperations.ZeroMemory(cipher);CryptographicOperations.ZeroMemory(raw);CryptographicOperations.ZeroMemory(token);}
    }
    internal static void PrepareQ08(Settings cfg)
    {
        PrivateStore.AssertAdmin();PrivateStore.VerifyLayout();
        if(File.Exists(Q08PathName)||Directory.Exists(Q08PathName))
        {using var existing=OpenQ08(cfg);existing.Receipt();return;}
        Guard.Require(!IsActive(AzPaidPeriod.Dataset),"Q08_REGISTRATION_MISSING");
        using var original=Open(cfg);
        byte[] token=RandomNumberGenerator.GetBytes(32),raw=Array.Empty<byte>(),cipher=Array.Empty<byte>();
        try
        {
            raw=JsonSerializer.SerializeToUtf8Bytes(new{organization_id=cfg.Organization,source_id=cfg.Source,
                source_timezone=cfg.ZoneName,https_origin=cfg.Origin.GetLeftPart(UriPartial.Authority),
                legacy_registration_sha256=Convert.ToHexString(original.seal).ToLowerInvariant(),
                stream_id=Guid.NewGuid().ToString("D"),token=Convert.ToHexString(token).ToLowerInvariant(),
                query_sha256=AzReportQueries.Hash(AzPaidPeriod.Dataset)});
            cipher=Dpapi.Transform(raw,cfg.Binding,Q08Purpose,true);
            PrivateStore.Publish(Q08PathName,cipher,adminOwner:true);
        }
        finally{CryptographicOperations.ZeroMemory(token);CryptographicOperations.ZeroMemory(raw);CryptographicOperations.ZeroMemory(cipher);}
        using var saved=OpenQ08(cfg);saved.Receipt();
    }
    internal void VerifyActivation(string dataset)
    {
        byte[] marker=PrivateStore.Read(Marker(dataset),32,false);
        byte[] current=PrivateStore.Read(registrationPath,Dpapi.PrivateStoreLimit,false);
        byte[] config=PrivateStore.Read(PrivateStore.ConfigPath,8192,false);
        try
        {
            Guard.Require(Bindings.ContainsKey(dataset)&&marker.Length==32&&CryptographicOperations.FixedTimeEquals(marker,seal)&&
                CryptographicOperations.FixedTimeEquals(SHA256.HashData(current),seal)&&
                CryptographicOperations.FixedTimeEquals(SHA256.HashData(config),Finance.Binding),"AZ_ACTIVATION_MISMATCH");
            if(legacySeal is not null)
            {
                byte[] original=PrivateStore.Read(PathName,Dpapi.PrivateStoreLimit,false);
                try{Guard.Require(CryptographicOperations.FixedTimeEquals(SHA256.HashData(original),legacySeal),"Q08_LEGACY_REGISTRATION_CHANGED");}
                finally{CryptographicOperations.ZeroMemory(original);}
            }
        }
        finally{CryptographicOperations.ZeroMemory(marker);CryptographicOperations.ZeroMemory(current);CryptographicOperations.ZeroMemory(config);}
    }
    private void Receipt()
    {
        // Verifiers only. No raw bearer, HMAC key or SQL password.
        Console.WriteLine(JsonSerializer.Serialize(new{organization_id=Finance.Organization,source_id=Finance.Source,
            source_timezone=Finance.ZoneName,scope="whole_source_database",
            streams=(registrationPath==Q08PathName?new[]{AzPaidPeriod.Dataset}:AzReportQueries.Datasets).Select(name=>new{dataset=name,stream_id=Bindings[name].Stream,
                token_sha256=Bindings[name].TokenHash,query_sha256=Bindings[name].QueryHash}).ToArray()}));
        Console.WriteLine("AZ_V2_REGISTRATION=READY; TOKEN_PLAINTEXT=NONE; SQL=NONE; HTTP=NONE");
    }
    internal static void Prepare(Settings cfg)
    {
        PrivateStore.AssertAdmin();PrivateStore.VerifyLayout();
        if(File.Exists(PathName)){using var old=Open(cfg);old.Receipt();return;}
        Guard.Require(!AnyActive,"AZ_REGISTRATION_MISSING");
        byte[] key=RandomNumberGenerator.GetBytes(32);
        var streams=new List<object>();
        try
        {
            foreach(string dataset in AzReportQueries.Datasets)
            {
                byte[] token=RandomNumberGenerator.GetBytes(32);
                try{streams.Add(new{dataset,stream_id=Guid.NewGuid().ToString("D"),token=Convert.ToHexString(token).ToLowerInvariant(),
                    query_sha256=AzReportQueries.Hash(dataset)});}
                finally{CryptographicOperations.ZeroMemory(token);}
            }
            byte[] raw=JsonSerializer.SerializeToUtf8Bytes(new{organization_id=cfg.Organization,source_id=cfg.Source,
                source_timezone=cfg.ZoneName,https_origin=cfg.Origin.GetLeftPart(UriPartial.Authority),
                patient_key_secret=Convert.ToHexString(key).ToLowerInvariant(),streams});
            byte[] cipher=Array.Empty<byte>();
            try{cipher=Dpapi.Transform(raw,cfg.Binding,Purpose,true);PrivateStore.Publish(PathName,cipher,adminOwner:true);}
            finally{CryptographicOperations.ZeroMemory(raw);CryptographicOperations.ZeroMemory(cipher);}
        }
        finally{CryptographicOperations.ZeroMemory(key);}
        using var saved=Open(cfg);saved.Receipt();
    }
    internal static void Authorize(Settings cfg,string dataset)
    {
        PrivateStore.AssertAdmin();PrivateStore.VerifyLayout();using var c=dataset==AzPaidPeriod.Dataset?OpenQ08(cfg):Open(cfg);
        Guard.Require(c.Bindings.ContainsKey(dataset),"AZ_DATASET");
        if(!IsActive(dataset))PrivateStore.Publish(Marker(dataset),c.seal,adminOwner:true);
        c.VerifyActivation(dataset);
        Console.WriteLine("AZ_V2_DELIVERY=AUTHORIZED; DATASET="+dataset+"; SERVICE_CHANGE=NONE; SQL=NONE; HTTP=NONE");
    }
    public void Dispose()
    {foreach(var t in tokens.Values)CryptographicOperations.ZeroMemory(t);CryptographicOperations.ZeroMemory(secret);CryptographicOperations.ZeroMemory(seal);if(legacySeal is not null)CryptographicOperations.ZeroMemory(legacySeal);}
}

internal sealed class AzInvoiceChangeTracker(Settings cfg,AzV2Binding binding,byte[] storeBinding)
{
    // One instance per already locked service_lines stream. The state contains
    // dates, digests and ACK sequence barriers only. No raw invoice/PII data.
    private readonly string path=Path.Combine(PrivateStore.State,"az-v2-invoice-index-"+binding.Stream+"-"+binding.ActiveQueryHash+".bin");
    private readonly string purpose="az-v2-invoice-index-v1/"+binding.Stream+"/"+binding.ActiveQueryHash;
    private AzInvoiceChangeState? state;
    private bool loaded;
    private DateTimeOffset retryAfter=DateTimeOffset.MinValue;

    private AzInvoiceChangeState? Load(DateOnly start,DateOnly end,long acked,DateTimeOffset now)
    {
        if(!File.Exists(path)&&!Directory.Exists(path))return null;
        byte[] cipher=PrivateStore.Read(path,Dpapi.PrivateStoreLimit,true),raw=Array.Empty<byte>();
        try{raw=Dpapi.Transform(cipher,storeBinding,purpose,false);return AzInvoiceChangeState.Decode(raw,start,end,acked,now);}
        finally{CryptographicOperations.ZeroMemory(cipher);CryptographicOperations.ZeroMemory(raw);}
    }

    private void Save(AzInvoiceChangeState next,DateOnly start)
    {
        byte[] raw=next.Encode(start),cipher=Array.Empty<byte>();
        try
        {
            cipher=Dpapi.Transform(raw,storeBinding,purpose,true);
            if(File.Exists(path)||Directory.Exists(path))
            {
                byte[] old=PrivateStore.Read(path,Dpapi.PrivateStoreLimit,true);
                CryptographicOperations.ZeroMemory(old);
            }
            var drive=new DriveInfo(Path.GetPathRoot(path)!);
            if(drive.AvailableFreeSpace<checked(cfg.Reserve+(long)cipher.Length+65536))
                throw new Retry("AZ_INVOICE_INDEX_CAPACITY");
            PrivateStore.Publish(path,cipher,replace:true);
        }
        finally{CryptographicOperations.ZeroMemory(raw);CryptographicOperations.ZeroMemory(cipher);}
    }

    private void Status(string status,DateTimeOffset now)
    {
        try
        {
            string target=Path.Combine(PrivateStore.State,"az-v2-invoice-index-status-"+binding.Stream+".json");
            if(File.Exists(target))_=PrivateStore.Read(target,8192,true);
            PrivateStore.Publish(target,JsonSerializer.SerializeToUtf8Bytes(new{
                status,time_utc=AzNormalize.Utc(now),pending_days=state?.Pending.Count,
                last_scan_utc=state is null?null:AzNormalize.Utc(state.Scanned)}),replace:true);
        }
        catch{} // Diagnostics are not part of the queue or its ACK protocol.
    }

    internal AzWindow? Plan(AzWindow? normal,AzV2Packet[] history,long acked,DateTimeOffset now,CancellationToken ct)
        =>PlanCore(normal,history,acked,now,ct,(start,end)=>AzReportSql.InvoiceIndex(cfg,binding,start,end,ct));

#if IDENT007_AUTONOMOUS_LAB
    internal AzWindow? PlanSynthetic(AzWindow? normal,AzV2Packet[] history,long acked,DateTimeOffset now,
        Func<DateOnly,DateOnly,SortedDictionary<DateOnly,string>> scan)
    {
        PrivateStore.AssertService();AutonomousLab.RequireSynthetic(cfg);
        return PlanCore(normal,history,acked,now,CancellationToken.None,scan);
    }
#endif

    private AzWindow? PlanCore(AzWindow? normal,AzV2Packet[] history,long acked,DateTimeOffset now,CancellationToken ct,
        Func<DateOnly,DateOnly,SortedDictionary<DateOnly,string>> scan)
    {
        var start=AzReportSchedule.PriorityStart;var end=Guard.LocalDay(now,cfg.Zone).AddDays(1);
        ct.ThrowIfCancellationRequested();
        // Keep the original current window schedule even when detection is
        // unavailable. Detection never changes credentials, report SQL or ACKs.
        if(now>=retryAfter)
        {
            try
            {
                if(!loaded){state=Load(start,end,acked,now);loaded=true;}
                if(IndependentStreams.DueAtAzSlot(now,state?.Scanned,cfg.Zone))
                {
                    var fresh=scan(start,end);
                    var next=AzInvoiceChangeState.Refresh(state,fresh,history,acked,start,end,now);
                    ct.ThrowIfCancellationRequested();
                    // Commit the changed baseline AND pending days together,
                    // before any packet extraction. A restart can replan them.
                    Save(next,start);state=next;Status("INDEX_READY",now);
                }
            }
            catch(OperationCanceledException) when(ct.IsCancellationRequested){throw;}
            catch(Exception)
            {
                ct.ThrowIfCancellationRequested();
                retryAfter=now.AddMinutes(5);Status("INDEX_RETRY_REGULAR_SCHEDULE_PRESERVED",now);
                // No failed scan can advance the baseline or clear a day.
                return normal;
            }
        }
        if(!loaded||state is null||state.Acked>acked)return normal;
        return AzReportSchedule.PreferInvoiceChange(normal,state.Next(history),start,end);
    }
}

internal static class AzReportHost
{
    private static void Report(AzV2Binding b,string code,AzV2Outbox? box)
    {
        try
        {
            string path=Path.Combine(PrivateStore.State,"az-v2-status-"+b.Stream+".json");
            if(File.Exists(path))_=PrivateStore.Read(path,8192,true);
            var last=box?.Last;
            PrivateStore.Publish(path,JsonSerializer.SerializeToUtf8Bytes(new{dataset=b.Dataset,status=code,time_utc=AzNormalize.Utc(DateTimeOffset.UtcNow),
                local_sequence=box?.LastSequence,acked_sequence=box?.Acked,last_observed_at=last is null?null:AzNormalize.Utc(last.Observed),
                last_coverage=last?.Coverage,last_from=last?.From is DateOnly from?Guard.Day(from):null,last_to_exclusive=last?.End is DateOnly to?Guard.Day(to):null}),replace:true);
        }
        catch{}
    }
    private static void ReportServiceDiagnostics(AzV2Binding b,AzReportData result)
    {
        if(result.ServiceDiagnostics is not { } diagnosis)return;
        // Local protected aggregate evidence. No patient IDs, raw SQL rows,
        // bearer, credentials or changes to registered packet/schema/hash.
        // Failure to write diagnostics must not interrupt delivery or finance.
        try
        {
            string path=Path.Combine(PrivateStore.State,"az-v2-service-diagnostics-"+b.Stream+".json");
            if(File.Exists(path))_=PrivateStore.Read(path,16384,true);
            byte[] raw=JsonSerializer.SerializeToUtf8Bytes(new{dataset=b.Dataset,query_sha256=b.ActiveQueryHash,
                date_from=result.Window.From is DateOnly from?Guard.Day(from):null,
                date_to_exclusive=result.Window.End is DateOnly end?Guard.Day(end):null,
                query_started_at=AzNormalize.Utc(result.Started),observed_at=AzNormalize.Utc(result.Observed),
                coverage=result.Coverage,diagnosis});
            Guard.Require(raw.Length<=16384,"AZ_DIAGNOSTIC_SIZE");
            PrivateStore.Publish(path,raw,replace:true);
        }
        catch{}
    }
    private static async Task Pause(CancellationToken ct)
    {try{await Task.Delay(Timeout.Infinite,ct).ConfigureAwait(false);}catch(OperationCanceledException) when(ct.IsCancellationRequested){}}
    private static async Task RunAz(Settings cfg,CancellationToken ct)
    {
        try
        {
            using var original=AzReportCredentials.Open(cfg);
            var workers=new List<IndependentStreams.Worker>();var resources=new List<IDisposable>();
            try
            {
                var registrations=new List<AzReportCredentials>{original};
                if(AzReportCredentials.IsActive(AzPaidPeriod.Dataset))
                {
                    try
                    {
                        var q08=AzReportCredentials.OpenQ08(cfg);resources.Add(q08);registrations.Add(q08);
                    }
                    catch(Exception)
                    {
                        // An unavailable optional Q08 registration must not
                        // interrupt any of the seven existing AZ streams.
                        try
                        {
                            string path=Path.Combine(PrivateStore.State,"az-v2-q08-host-status.json");
                            if(File.Exists(path))_=PrivateStore.Read(path,8192,true);
                            PrivateStore.Publish(path,JsonSerializer.SerializeToUtf8Bytes(new{status="BLOCKED_Q08_REGISTRATION"}),replace:true);
                        }
                        catch{}
                    }
                }
                foreach(var creds in registrations)
                foreach(string dataset in creds.Bindings.Keys.Where(AzReportCredentials.IsActive))
                {
                    var b=creds.Bindings[dataset];
                    try
                    {
                        creds.VerifyActivation(dataset);
                        string path=Path.Combine(PrivateStore.State,"az-v2-lock-"+b.Stream+".bin");
                        if(File.Exists(path))PrivateStore.AssertAcl(new FileInfo(path),true);
                        resources.Add(PrivateStore.OpenLock(path));
                        var files=new AzV2PrivateFiles(Path.Combine(PrivateStore.State,"az-v2-"+b.Stream),b,creds.StoreBinding(b),cfg.MaxBytes,cfg.Reserve);
                        var box=new AzV2Outbox(b,files,DateTimeOffset.UtcNow,r=>AzReportWire.ValidatePart(r,b),p=>AzReportWire.ValidateSnapshot(p,b));
                        var receiver=new AzV2Receiver(b,()=>creds.Token(dataset));resources.Add(receiver);
                        var keys=creds.PatientKeys();resources.Add(keys);
                        AzWindow? plan=null;
                        AzManualRefresh? refresh=null;
                        DateTimeOffset nextRefreshPoll=DateTimeOffset.MinValue;
                        var invoiceChanges=dataset=="service_lines_v1"?new AzInvoiceChangeTracker(cfg,b,creds.StoreBinding(b)):null;
                        var cycle=new AzV2Cycle(box,receiver,(_,now)=>{
                            var history=box.History().Where(p=>p.QueryHash==b.ActiveQueryHash).ToArray();
                            plan=refresh?.Plan(dataset,history,now,cfg.Zone);
                            if(plan is not null)return true;
                            plan=AzReportSchedule.Plan(dataset,AzReportSchedule.PriorityStart,history,now,cfg.Zone);
                            if(invoiceChanges is not null)plan=invoiceChanges.Plan(plan,history,box.Acked,now,ct);
                            return plan is not null;
                        },
                            (seq,_,cancel)=>Task.Run<IReadOnlyList<byte[]>>(()=>{
                                var window=plan??throw new Blocked("AZ_PLAN_MISSING");
                                var result=AzReportSql.Extract(cfg,b,window,keys,cancel);
                                ReportServiceDiagnostics(b,result);
                                return AzReportWire.Pack(b,result,seq,DateTimeOffset.UtcNow);
                            },cancel),()=>DateTimeOffset.UtcNow);
                        workers.Add(new IndependentStreams.Worker(b.Stream,async cancel=>{
                            creds.VerifyActivation(dataset);
                            var now=DateTimeOffset.UtcNow;
                            // The optional control read must not stop scheduled
                            // collection when the server is old or unavailable.
                            // The ordinary cycle still owns all SQL and ACKs.
                            if(!box.HasPending&&now>=nextRefreshPoll)
                            {
                                nextRefreshPoll=now.AddSeconds(15);
                                try{refresh=await receiver.Refresh(cancel).ConfigureAwait(false);}
                                catch(Retry){}
                                catch(Blocked){}
                            }
                            return await cycle.Tick(cancel).ConfigureAwait(false);
                        },code=>Report(b,code,box)));
                    }
                    catch(Exception){Report(b,"BLOCKED_AZ_STARTUP",null);}
                }
                if(workers.Count==0)await Pause(ct).ConfigureAwait(false);
                else await IndependentStreams.Run(workers,ct).ConfigureAwait(false);
            }
            finally{foreach(var r in resources)r.Dispose();}
        }
        catch(OperationCanceledException) when(ct.IsCancellationRequested){}
        catch(Exception)
        {
            // A malformed or unavailable AZ registration cannot terminate
            // the already authorized financial/CRM workload.
            try
            {
                string p=Path.Combine(PrivateStore.State,"az-v2-host-status.json");
                if(File.Exists(p))_=PrivateStore.Read(p,8192,true);
                PrivateStore.Publish(p,JsonSerializer.SerializeToUtf8Bytes(new{status="BLOCKED_AZ_REGISTRATION"}),replace:true);
            }catch{}
            await Pause(ct).ConfigureAwait(false);
        }
    }
    private static async Task Existing(Settings cfg,CancellationToken ct)
    {
        // If the original workload exits unexpectedly while AZ is enabled,
        // restart it independently instead of stopping all AZ streams.
        while(!ct.IsCancellationRequested)
        {
            int code=await CrmHost.Run(cfg,ct).ConfigureAwait(false);
            if(ct.IsCancellationRequested)return;
            try{await Task.Delay(TimeSpan.FromSeconds(code==0?1:30),ct).ConfigureAwait(false);}
            catch(OperationCanceledException) when(ct.IsCancellationRequested){return;}
        }
    }
    internal static async Task<int> Run(Settings cfg,CancellationToken ct)
    {
        if(!AzReportCredentials.AnyActive)return await CrmHost.Run(cfg,ct).ConfigureAwait(false);
        await Task.WhenAll(Task.Run(()=>Existing(cfg,ct),CancellationToken.None),
            Task.Run(()=>RunAz(cfg,ct),CancellationToken.None)).ConfigureAwait(false);
        return 0;
    }
}
