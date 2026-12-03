// CRM is an optional profile of the same installed IDENT-007 executable.
// Separate explicit registration/activation. Merely upgrading source/binary
// cannot start CRM traffic or modify the already authorized financial stream.
using System.Collections.Concurrent;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using Microsoft.Data.SqlClient;

internal sealed class CrmCredentials:IDisposable
{
    internal static string RegistrationPath=>Path.Combine(PrivateStore.Root,"ident007.crm.registration.bin");
    internal static string ActivationPath=>Path.Combine(PrivateStore.Root,"ident007.crm.delivery");
    private const string Purpose="ident007-crm-registration-v1";
    internal CrmRegistration Registration{get;}
    internal IReadOnlyDictionary<string,CrmBinding> Bindings{get;}
    private readonly Dictionary<string,byte[]> tokens;
    private readonly byte[] sealedHash;
    private CrmCredentials(CrmRegistration reg,Dictionary<string,CrmBinding> bindings,Dictionary<string,byte[]> secrets,byte[] hash)
    {Registration=reg;Bindings=bindings;tokens=secrets;sealedHash=hash;}
    internal byte[] Token(string entity)=>tokens[entity].ToArray();
    internal static bool Activated=>File.Exists(ActivationPath)||Directory.Exists(ActivationPath);
    private static CrmCredentials Open(Settings finance)
    {
        byte[] cipher=PrivateStore.Read(RegistrationPath,Dpapi.PrivateStoreLimit,false);
        byte[] raw=Array.Empty<byte>();var secrets=new Dictionary<string,byte[]>(StringComparer.Ordinal);
        try
        {
            raw=Dpapi.Transform(cipher,finance.Binding,Purpose,false);
            using var doc=Guard.Parse(raw);Crm.NoDuplicates(doc.RootElement);
            var d=Crm.Fields(doc.RootElement,"registration streams");
            var reg=CrmRegistration.Read(d["registration"],finance);
            var streams=d["streams"];Guard.Require(streams.ValueKind==JsonValueKind.Array&&streams.GetArrayLength()==6,"CRM_STREAM_COUNT");
            var bindings=new Dictionary<string,CrmBinding>(StringComparer.Ordinal);
            var ids=new HashSet<string>(StringComparer.Ordinal){finance.Stream};
            var hashes=new HashSet<string>(StringComparer.Ordinal){finance.TokenHash};
            foreach(var item in streams.EnumerateArray())
            {
                var s=Crm.Fields(item,"entity_type stream_id token");
                string entity=Crm.T(s["entity_type"]),id=Guard.Uuid(Crm.T(s["stream_id"])),token=Crm.T(s["token"],64);
                Crm.EntityIndex(entity);Guard.Require(Guard.Hex(token)&&ids.Add(id),"CRM_STREAM_ID");
                byte[] bytes=Encoding.ASCII.GetBytes(token);string hash=Guard.Hash(bytes);
                try
                {
                    Guard.Require(hashes.Add(hash)&&!secrets.ContainsKey(entity),"CRM_TOKEN_UNIQUE");
                    string queryHash=CrmProfiles.Hash(entity);_=CrmProfiles.Read(entity);
                    var binding=new CrmBinding(reg,entity,id,queryHash,hash);binding.Validate();
                    bindings.Add(entity,binding);secrets.Add(entity,bytes);bytes=Array.Empty<byte>();
                }
                finally{Crm.Wipe(bytes);}
            }
            Guard.Require(Crm.Entities.All(bindings.ContainsKey),"CRM_STREAM_MISSING");
            return new(reg,bindings,secrets,SHA256.HashData(cipher));
        }
        catch{foreach(var secret in secrets.Values)Crm.Wipe(secret);throw;}
        finally{Crm.Wipe(cipher);Crm.Wipe(raw);}
    }
    internal static CrmCredentials OpenActive(Settings finance)
    {
        var c=Open(finance);
        try{c.VerifyActivation();return c;}catch{c.Dispose();throw;}
    }
    internal void VerifyActivation()
    {
        byte[] marker=PrivateStore.Read(ActivationPath,32,false);
        byte[] cipher=PrivateStore.Read(RegistrationPath,Dpapi.PrivateStoreLimit,false);
        try{Guard.Require(marker.Length==32&&CryptographicOperations.FixedTimeEquals(marker,sealedHash)&&
            CryptographicOperations.FixedTimeEquals(SHA256.HashData(cipher),sealedHash),"CRM_ACTIVATION_MISMATCH");}
        finally{Crm.Wipe(marker);Crm.Wipe(cipher);}
    }
    private void RegistrationReceipt()
    {
        // Verifiers only. No raw bearer, password, patient, SQL host or packet.
        Console.WriteLine(JsonSerializer.Serialize(Crm.Obj(("environment",Registration.Environment),
            ("organization_id",Registration.Organization),("clinic_id",Registration.Clinic),("source_id",Registration.Source),
            ("source_unit_id",Registration.Unit),("source_timezone",Registration.ZoneName),
            ("whole_patient_registry_authorized",Registration.WholeRegistry),("allowed_branch_ids",Registration.Branches),
            ("allowed_practitioner_ids",Registration.Staff),
            ("streams",Crm.Entities.Select(e=>new{entity_type=e,stream_id=Bindings[e].Stream,
                token_sha256=Bindings[e].TokenHash,query_sha256=Bindings[e].QueryHash}).ToArray()))));
        Console.WriteLine("CRM_REGISTRATION=READY; TOKEN_PLAINTEXT=NONE; SQL=NONE; HTTP=NONE");
    }
    internal static void Prepare(Settings finance,string path)
    {
        PrivateStore.AssertAdmin();PrivateStore.VerifyLayout();
        Guard.Require(!Activated,"CRM_ALREADY_AUTHORIZED");
        byte[] input=PrivateStore.ReadInput(path,8192);
        try
        {
            using var doc=Guard.Parse(input,8192);Crm.NoDuplicates(doc.RootElement);
            var reg=CrmRegistration.Read(doc.RootElement,finance);
            if(File.Exists(RegistrationPath))
            {
                using var old=Open(finance);
                Guard.Require(JsonSerializer.Serialize(old.Registration.Input())==JsonSerializer.Serialize(reg.Input()),"CRM_REGISTRATION_CHANGED");
                old.RegistrationReceipt();return;
            }
            var streams=new List<object>();
            foreach(string entity in Crm.Entities)
            {
                _=CrmProfiles.Read(entity);
                byte[] secret=RandomNumberGenerator.GetBytes(32);
                try{streams.Add(new{entity_type=entity,stream_id=Crm.Uuid(),token=Convert.ToHexString(secret).ToLowerInvariant()});}
                finally{Crm.Wipe(secret);}
            }
            byte[] raw=JsonSerializer.SerializeToUtf8Bytes(new{registration=reg.Input(),streams});
            byte[] cipher=Array.Empty<byte>();
            try{cipher=Dpapi.Transform(raw,finance.Binding,Purpose,true);PrivateStore.Publish(RegistrationPath,cipher,adminOwner:true);}
            finally{Crm.Wipe(raw);Crm.Wipe(cipher);}
            using var saved=Open(finance);saved.RegistrationReceipt();
        }
        finally{Crm.Wipe(input);}
    }
    internal static void Authorize(Settings finance)
    {
        PrivateStore.AssertAdmin();PrivateStore.VerifyLayout();using var c=Open(finance);
        if(!Activated)PrivateStore.Publish(ActivationPath,c.sealedHash,adminOwner:true);
        c.VerifyActivation();
        Console.WriteLine("CRM_DELIVERY=AUTHORIZED; SERVICE_CHANGE=NONE; SQL=NONE; HTTP=NONE");
    }
    public void Dispose(){foreach(var secret in tokens.Values)Crm.Wipe(secret);Crm.Wipe(sealedHash);}
}
internal sealed class CrmDelivery(CrmBinding binding,CrmOutbox outbox,ICrmReceiver receiver,
    Func<DateTimeOffset?,CancellationToken,Task<IReadOnlyList<CrmSnapshot>>> extract,Func<DateTimeOffset> clock)
{
    internal CrmRemoteStatus? Remote{get;private set;}
    internal async Task<string> Tick(CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        if(outbox.HasPending)
        {
            Remote=await receiver.Status(ct).ConfigureAwait(false);
            outbox.VerifyRemote(Remote);
            byte[] raw=outbox.PendingBytes(clock());
            try
            {
                byte[] ack=await receiver.Send(raw,ct).ConfigureAwait(false);
                try{outbox.Ack(ack,clock());}finally{Crm.Wipe(ack);}
            }
            finally{Crm.Wipe(raw);}
            return "ACK_PERSISTED";
        }
        var previous=outbox.LastObserved;var now=clock();
        if(previous.HasValue)
        {
            Guard.Require(previous.Value<=now.AddMinutes(5),"CRM_CLOCK_REGRESSION");
            if(now-previous.Value<TimeSpan.FromMinutes(Crm.PeriodMinutes))return "IDLE";
        }
        // A temporary outage permits one locally buffered round. An explicit
        // paused status or conflicting history never allocates new sequence.
        CrmRemoteStatus? status=null;
        try{status=await receiver.Status(ct).ConfigureAwait(false);}
        catch(Retry){ct.ThrowIfCancellationRequested();}
        if(status is not null){Remote=status;outbox.VerifyRemote(status);}
        var snapshots=await extract(previous,ct).ConfigureAwait(false);
        if(snapshots.Count==0)throw new Retry("CRM_PROFILE_UNAVAILABLE");
        var rawRound=CrmPacketizer.Build(binding,snapshots,checked(outbox.LastSequence+1),clock());
        try{ct.ThrowIfCancellationRequested();outbox.Append(rawRound,clock());}
        finally{foreach(var part in rawRound)Crm.Wipe(part);}
        return "SNAPSHOT_PERSISTED";
    }
}
internal sealed class CrmCalendarSource(Settings finance,CrmCredentials credentials,CrmInterestCache? interests,
    IReadOnlyDictionary<string,CrmOutbox> outboxes)
{
    private readonly SemaphoreSlim mutex=new(1,1);
    private CrmRound? current;
    internal async Task<IReadOnlyList<CrmSnapshot>> Read(string entity,DateTimeOffset? previous,CancellationToken ct)
    {
        // Q1 has no dependency on interests, calendar or other streams.
        if(entity=="patient_index")
            return await Task.Run<IReadOnlyList<CrmSnapshot>>(()=>{
                Guard.Require(credentials.Registration.WholeRegistry,"CRM_PATIENT_REGISTRY_NOT_AUTHORIZED");
                using var session=new CrmSqlSession(finance,credentials.Registration,ct);
                var result=CrmExtract.Index(session,credentials.Bindings[entity],ct);
                return result.Snapshots.TryGetValue(entity,out var data)?data:Array.Empty<CrmSnapshot>();
            },ct).ConfigureAwait(false);
        await mutex.WaitAsync(ct).ConfigureAwait(false);
        try
        {
            var now=DateTimeOffset.UtcNow;
            if(current is null||now-current.Observed>=TimeSpan.FromMinutes(Crm.PeriodMinutes)||
                (previous.HasValue&&current.Observed<=previous.Value))
            {
                // Capture one immutable completed revision for the related
                // Q2/Q3/Q6 reads, even if refresh finishes during SQL.
                var interest=interests?.Current;
                var reserves=outboxes.TryGetValue("schedule_block",out var rz)?rz.Known():Array.Empty<CrmKnown>();
                var visits=outboxes.TryGetValue("appointment",out var vz)?vz.Known():Array.Empty<CrmKnown>();
                current=await Task.Run(()=>{
                    using var session=new CrmSqlSession(finance,credentials.Registration,ct);
                    return CrmExtract.Calendar(session,credentials.Bindings,interest,reserves,visits,ct);
                },ct).ConfigureAwait(false);
            }
            var result=current??throw new Retry("CRM_PROFILE_UNAVAILABLE");
            if(!result.Snapshots.TryGetValue(entity,out var snapshots))return Array.Empty<CrmSnapshot>();
            if(!outboxes.ContainsKey("schedule_block")||!outboxes.ContainsKey("appointment"))
                return snapshots.Select(s=>s.Entity is "work_interval" or "schedule_block" or "appointment" or "practitioner"
                    ?s with{Complete=false}:s).ToArray();
            return snapshots;
        }
        finally{mutex.Release();}
    }
}
internal static class CrmHost
{
    private static string Code(Exception e)
    {
        if(e is Blocked or Retry&&Regex.IsMatch(e.Message,@"\ACRM_[A-Z0-9_]{1,100}\z"))return e.Message;
        return e is SqlException sql?(sql.Number is 18456 or 18452?"CRM_SQL_AUTHENTICATION":"CRM_SQL_CONNECTION_OR_QUERY"):"CRM_LOCAL_RUNTIME_FAILURE";
    }
    private static void Status(string name,object value)
    {
        // Only technical codes/counts. Never raw exceptions, query output,
        // bearer, patient IDs or plaintext payloads.
        try
        {
            Guard.Require(Regex.IsMatch(name,@"\A[a-z0-9_-]{1,100}\z"),"CRM_STATUS_NAME");
            string path=Path.Combine(PrivateStore.State,"crm-status-"+name+".json");
            if(File.Exists(path))_=PrivateStore.Read(path,8192,true);
            PrivateStore.Publish(path,JsonSerializer.SerializeToUtf8Bytes(value),replace:true);
        }
        catch{}
    }
    private static async Task Pause(CancellationToken ct)
    {try{await Task.Delay(Timeout.Infinite,ct).ConfigureAwait(false);}catch(OperationCanceledException) when(ct.IsCancellationRequested){}}
    private static async Task Worker(CrmBinding b,CrmCredentials credentials,CrmOutbox box,CrmCalendarSource source,
        CrmInterestCache? interests,CancellationToken ct)
    {
        using var receiver=new CrmReceiver(b,()=>credentials.Token(b.Entity));
        var delivery=new CrmDelivery(b,box,receiver,(previous,cancel)=>source.Read(b.Entity,previous,cancel),()=>DateTimeOffset.UtcNow);
        int backoff=30;
        void Report(string status)=>Status(b.Stream,new{entity_type=b.Entity,status,time_utc=Crm.Utc(DateTimeOffset.UtcNow),
            local_sequence=box.LastSequence,acked_sequence=box.Acked,last_observed_at=box.LastObserved is DateTimeOffset t?Crm.Utc(t):null,
            last_applied_sequence=delivery.Remote?.Applied,projection_state=delivery.Remote?.Projection,
            last_error_code=delivery.Remote?.Error,interests_stale=interests?.Stale});
        try
        {
            while(!ct.IsCancellationRequested)
            {
                try
                {
                    credentials.VerifyActivation();
                    string result=await delivery.Tick(ct).ConfigureAwait(false);
                    Report(result);backoff=30;
                    await Task.Delay(TimeSpan.FromSeconds(result=="IDLE"?5:1),ct).ConfigureAwait(false);
                }
                catch(Retry e)
                {Report(Code(e));await Task.Delay(TimeSpan.FromSeconds(backoff),ct).ConfigureAwait(false);backoff=Math.Min(900,backoff*2);}
                catch(SqlException e) when(e.Number is not (18456 or 18452))
                {Report(Code(e));await Task.Delay(TimeSpan.FromSeconds(backoff),ct).ConfigureAwait(false);backoff=Math.Min(900,backoff*2);}
                catch(OperationCanceledException) when(ct.IsCancellationRequested){throw;}
                catch(Exception e){Report("BLOCKED_"+Code(e));await Pause(ct).ConfigureAwait(false);}
            }
        }
        catch(OperationCanceledException) when(ct.IsCancellationRequested){}
    }
    private static async Task RefreshInterests(CrmCredentials credentials,CrmInterestCache cache,CancellationToken ct)
    {
        var b=credentials.Bindings["patient_details"];
        using var receiver=new CrmReceiver(b,()=>credentials.Token(b.Entity));
        int backoff=30;
        try
        {
            while(!ct.IsCancellationRequested)
            {
                try
                {
                    credentials.VerifyActivation();await cache.Refresh(receiver,ct).ConfigureAwait(false);
                    Status("interests",new{status="CURRENT",time_utc=Crm.Utc(DateTimeOffset.UtcNow),stale=false,patient_count=cache.Current?.Patients.Length});
                    backoff=30;await Task.Delay(TimeSpan.FromMinutes(Crm.PeriodMinutes),ct).ConfigureAwait(false);
                }
                catch(Retry e)
                {
                    cache.MarkStale();Status("interests",new{status=Code(e),stale=true,has_complete_revision=cache.Current is not null});
                    await Task.Delay(TimeSpan.FromSeconds(backoff),ct).ConfigureAwait(false);backoff=Math.Min(900,backoff*2);
                }
                catch(OperationCanceledException) when(ct.IsCancellationRequested){throw;}
                catch(Exception e)
                {cache.MarkStale();Status("interests",new{status="BLOCKED_"+Code(e),stale=true,has_complete_revision=cache.Current is not null});await Pause(ct).ConfigureAwait(false);}
            }
        }
        catch(OperationCanceledException) when(ct.IsCancellationRequested){}
    }
    private static async Task RunCrm(Settings cfg,CancellationToken ct)
    {
        try
        {
            using var creds=CrmCredentials.OpenActive(cfg);
            var boxes=new Dictionary<string,CrmOutbox>(StringComparer.Ordinal);
            var locks=new List<FileStream>();
            try
            {
                foreach(string entity in Crm.Entities)
                {
                    var b=creds.Bindings[entity];
                    try
                    {
                        string path=Path.Combine(PrivateStore.State,"crm-lock-"+b.Stream+".bin");
                        if(File.Exists(path))PrivateStore.AssertAcl(new FileInfo(path),true);
                        var file=PrivateStore.OpenLock(path);locks.Add(file);
                        boxes.Add(entity,new CrmOutbox(b,new CrmPrivateFiles(b,cfg),DateTimeOffset.UtcNow));
                    }
                    catch(Exception e){Status(b.Stream,new{entity_type=entity,status="BLOCKED_"+Code(e)});}
                }
                CrmInterestCache? interests=null;
                try{interests=new CrmInterestCache(new CrmPrivateInterests(creds.Bindings["patient_details"],cfg));}
                catch(Exception e){Status("interests",new{status="BLOCKED_"+Code(e),stale=true});}
                var source=new CrmCalendarSource(cfg,creds,interests,boxes);
                var workers=boxes.Select(kv=>Task.Run(()=>Worker(creds.Bindings[kv.Key],creds,kv.Value,source,interests,ct),CancellationToken.None)).ToList();
                if(interests is CrmInterestCache cache)workers.Add(Task.Run(()=>RefreshInterests(creds,cache,ct),CancellationToken.None));
                Status("host",new{status="RUNNING",flows=workers.Count,interval_minutes=Crm.PeriodMinutes});
                if(workers.Count==0)await Pause(ct).ConfigureAwait(false);
                else await Task.WhenAll(workers).ConfigureAwait(false);
            }
            finally{foreach(var file in locks)file.Dispose();}
        }
        catch(OperationCanceledException) when(ct.IsCancellationRequested){}
        catch(Exception e){Status("host",new{status="BLOCKED_"+Code(e)});await Pause(ct).ConfigureAwait(false);}
    }
    private static async Task Finance(CancellationToken ct)
    {
        // Existing Runner and v1 queue/SQL/ACK are unchanged. If it returns
        // a fatal process code while CRM is enabled, restart only that worker,
        // analogous to the original SCM recovery, not the healthy CRM streams.
        while(!ct.IsCancellationRequested)
        {
            int code=await Runner.Run(ct).ConfigureAwait(false);
            if(ct.IsCancellationRequested)return;
            try{await Task.Delay(TimeSpan.FromSeconds(code==0?1:30),ct).ConfigureAwait(false);}
            catch(OperationCanceledException) when(ct.IsCancellationRequested){return;}
        }
    }
    internal static async Task<int> Run(Settings cfg,CancellationToken ct)
    {
        if(!CrmCredentials.Activated)return await Runner.Run(ct).ConfigureAwait(false);
        await Task.WhenAll(Task.Run(()=>Finance(ct),CancellationToken.None),
            Task.Run(()=>RunCrm(cfg,ct),CancellationToken.None)).ConfigureAwait(false);
        return 0;
    }
}
