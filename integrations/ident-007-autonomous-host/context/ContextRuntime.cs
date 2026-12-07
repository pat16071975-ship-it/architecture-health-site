// Separate dormant workers and encrypted durable outbox. Nothing starts without its own sealed marker.
using System.Data;
using System.Net;
using System.Net.Http.Headers;
using System.Security.Authentication;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using Microsoft.Data.SqlClient;

internal sealed record ContextHead(long Sequence,string? Batch,string? Digest,long Applied)
{
    internal static readonly ContextHead Empty=new(0,null,null,0);
    internal void Validate()
    {
        Guard.Require(Sequence>=0&&Sequence<=Guard.MaxSequence&&Applied>=0&&Applied<=Sequence,"CONTEXT_HEAD");
        if(Sequence==0)Guard.Require(Batch is null&&Digest is null,"CONTEXT_HEAD_EMPTY");
        else Guard.Require(Batch is not null&&Digest is not null&&Guard.Uuid(Batch)==Batch&&Guard.Hex(Digest),"CONTEXT_HEAD_ID");
    }
}
internal sealed record ContextPage(long Sequence,string Batch,string Snapshot,int Index,bool Last,string Digest)
{
    internal static ContextPage Read(byte[] raw,ContextProfile p)
    {
        using var doc=Guard.Parse(raw);Crm.NoDuplicates(doc.RootElement);
        var r=doc.RootElement;
        Guard.Require(r.GetProperty("dataset").GetString()==ContextCatalog.Dataset&&r.GetProperty("stream_id").GetString()==p.Stream&&
            r.GetProperty("source_id").GetString()==p.Source&&r.GetProperty("entity_type").GetString()==p.Entity&&
            r.GetProperty("query_sha256").GetString()==p.Manifest,"CONTEXT_LOCAL_PACKET_BINDING");
        var snap=r.GetProperty("snapshot");
        return new(Guard.Int(r.GetProperty("sequence"),1),Guard.Uuid(r.GetProperty("batch_id").GetString()!),
            Guard.Uuid(snap.GetProperty("id").GetString()!),(int)Guard.Int(snap.GetProperty("page_index"),0,int.MaxValue),
            Crm.Bool(snap.GetProperty("is_last")),Guard.Hash(raw));
    }
}
internal sealed class ContextReject(string code):Exception(code){}
internal interface IContextReceiver
{
    Task<ContextHead> Status(CancellationToken ct);
    Task<ContextHead> Send(byte[] raw,ContextPage page,ContextHead previous,CancellationToken ct);
}
internal sealed class ContextReceiver(ContextProfile p,Func<byte[]> readToken):IContextReceiver,IDisposable
{
    private readonly HttpClient http=new(Handler()){Timeout=Timeout.InfiniteTimeSpan};
    private static SocketsHttpHandler Handler()
    {
        var h=new SocketsHttpHandler{UseProxy=false,AllowAutoRedirect=false,UseCookies=false,AutomaticDecompression=DecompressionMethods.None,
            ConnectTimeout=TimeSpan.FromSeconds(10),MaxResponseHeadersLength=16,MaxConnectionsPerServer=1,PooledConnectionLifetime=TimeSpan.FromMinutes(5)};
        h.SslOptions.EnabledSslProtocols=SslProtocols.Tls12|SslProtocols.Tls13;return h;
    }
    private async Task<byte[]> Request(string route,byte[]? body,CancellationToken ct)
    {
        using var timeout=CancellationTokenSource.CreateLinkedTokenSource(ct);timeout.CancelAfter(TimeSpan.FromSeconds(60));
        byte[] token=readToken();
        try
        {
            Guard.Require(token.Length==64&&Guard.Hex(Encoding.ASCII.GetString(token)),"CONTEXT_TOKEN");
            using var req=new HttpRequestMessage(body is null?HttpMethod.Get:HttpMethod.Post,ContextCatalog.Origin+ContextCatalog.Route+route){
                Version=HttpVersion.Version11,VersionPolicy=HttpVersionPolicy.RequestVersionExact};
            req.Headers.Authorization=new AuthenticationHeaderValue("Bearer",Encoding.ASCII.GetString(token));
            req.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));
            if(body is not null){Guard.Require(body.Length<=Guard.MaxPayload,"CONTEXT_PACKET_SIZE");req.Content=new ByteArrayContent(body);req.Content.Headers.ContentType=new MediaTypeHeaderValue("application/json");req.Content.Headers.ContentLength=body.Length;}
            using var res=await http.SendAsync(req,HttpCompletionOption.ResponseHeadersRead,timeout.Token).ConfigureAwait(false);
            if((int)res.StatusCode>=500||(int)res.StatusCode==429)throw new Retry("CONTEXT_RECEIVER_TEMPORARY_FAILURE");
            var type=res.Content.Headers.ContentType;
            Guard.Require(type is not null&&type.MediaType=="application/json"&&res.Content.Headers.ContentEncoding.Count==0&&
                (type.CharSet is null||type.CharSet.Equals("utf-8",StringComparison.OrdinalIgnoreCase))&&
                (!res.Content.Headers.ContentLength.HasValue||res.Content.Headers.ContentLength.Value<=8192),"CONTEXT_RESPONSE_FRAMING");
            using var s=await res.Content.ReadAsStreamAsync(timeout.Token).ConfigureAwait(false);
            byte[] buf=new byte[8193];int n=0;
            try
            {
                while(n<buf.Length){int read=await s.ReadAsync(buf.AsMemory(n),timeout.Token).ConfigureAwait(false);if(read==0)break;n+=read;}
                Guard.Require(n>0&&n<=8192,"CONTEXT_RESPONSE_SIZE");
                if(res.StatusCode!=HttpStatusCode.OK)
                {
                    using var err=Guard.Parse(buf.AsSpan(0,n).ToArray(),8192);var d=Guard.Object(err.RootElement,"code","request_id","retryable");
                    string code=Guard.Text(d,"code");_=Guard.Uuid(Guard.Text(d,"request_id"));
                    int status=(int)res.StatusCode;
                    Guard.Require((status,code) is (401,"AUTH_INVALID") or (403,"OPERATION_FORBIDDEN") or (403,"SOURCE_BINDING_MISMATCH") or
                        (400,"CONTRACT_INVALID") or (409,"SEQUENCE_CONFLICT") or (409,"SNAPSHOT_CONFLICT") or
                        (409,"INTEREST_REVISION_EXPIRED") or (413,"PAYLOAD_TOO_LARGE") or (422,"ENTITY_UNSUPPORTED") or (422,"ROW_INVALID"),"CONTEXT_ERROR_CONTRACT");
                    throw new ContextReject(code);
                }
                return buf.AsSpan(0,n).ToArray();
            }finally{Crm.Wipe(buf);}
        }
        catch(OperationCanceledException) when(!ct.IsCancellationRequested){throw new Retry("CONTEXT_HTTP_TIMEOUT");}
        catch(HttpRequestException){throw new Retry("CONTEXT_NETWORK_OR_TLS");}
        catch(IOException){throw new Retry("CONTEXT_NETWORK_OR_TLS");}
        finally{Crm.Wipe(token);}
    }
    private void Binding(Dictionary<string,JsonElement> r)
    {
        Guard.Require(Guard.Int(r,"contract_version",1,1)==1&&Guard.Text(r,"dataset")==ContextCatalog.Dataset&&
            Guard.Text(r,"entity_type")==p.Entity&&Guard.Text(r,"source_id")==p.Source&&Guard.Text(r,"stream_id")==p.Stream,"CONTEXT_REMOTE_BINDING");
    }
    public async Task<ContextHead> Status(CancellationToken ct)
    {
        byte[] raw=await Request("status",null,ct).ConfigureAwait(false);
        try
        {
            using var doc=Guard.Parse(raw,8192);Crm.NoDuplicates(doc.RootElement);
            var r=Guard.Object(doc.RootElement,"contract_version","dataset","entity_type","source_id","stream_id","max_sequence",
                "last_applied_sequence","last_batch_id","last_payload_sha256","last_accepted_at","projection_state","last_error_code");
            Binding(r);
            var h=new ContextHead(Guard.Int(r,"max_sequence"),r["last_batch_id"].GetString(),r["last_payload_sha256"].GetString(),Guard.Int(r,"last_applied_sequence"));
            h.Validate();
            Guard.Require(Guard.Text(r,"projection_state")==(h.Sequence==0?"not_started":h.Sequence==h.Applied?"current":"pending")&&r["last_error_code"].ValueKind==JsonValueKind.Null,"CONTEXT_REMOTE_STATUS");
            if(h.Sequence>0)_=Guard.Utc(Guard.Text(r,"last_accepted_at"));
            return h;
        }finally{Crm.Wipe(raw);}
    }
    public async Task<ContextHead> Send(byte[] raw,ContextPage page,ContextHead previous,CancellationToken ct)
    {
        byte[] ack=await Request("batches",raw,ct).ConfigureAwait(false);
        try
        {
            using var doc=Guard.Parse(ack,8192);Crm.NoDuplicates(doc.RootElement);
            var r=Guard.Object(doc.RootElement,"contract_version","dataset","entity_type","source_id","stream_id","batch_id","sequence","payload_sha256","accepted_at","status");
            Binding(r);
            Guard.Require(Guard.Text(r,"status")=="accepted"&&Guard.Int(r,"sequence",1)==page.Sequence&&Guard.Text(r,"batch_id")==page.Batch&&
                Guard.Text(r,"payload_sha256")==page.Digest&&page.Sequence==previous.Sequence+1,"CONTEXT_ACK");
            _=Guard.Utc(Guard.Text(r,"accepted_at"));
            return new(page.Sequence,page.Batch,page.Digest,page.Last?page.Sequence:previous.Applied);
        }finally{Crm.Wipe(ack);}
    }
    public void Dispose()=>http.Dispose();
}
internal interface IContextDisk
{
    string[] Names();
    byte[]? Read(string name);
    void Write(string name,byte[] raw,bool replace=false);
    void Remove(string name);
}
internal sealed class ContextDisk:IContextDisk
{
    private readonly string dir,stream;
    private readonly Settings cfg;
    internal static string DirectoryFor(ContextProfile p)=>Path.Combine(PrivateStore.State,"crm-context-"+p.Stream);
    internal ContextDisk(Settings cfg,ContextProfile p)
    {
        PrivateStore.AssertService();this.cfg=cfg;stream=p.Stream;dir=DirectoryFor(p);
        Directory.CreateDirectory(dir);PrivateStore.AssertAcl(new DirectoryInfo(dir),true);
    }
    private string PathFor(string name)
    {
        Guard.Require(Regex.IsMatch(name,@"\A(?:head|pending|poll-[a-f0-9]{64}|known-[a-f0-9]{64}|page-[a-f0-9]{32}-[0-9]{8})\.bin\z"),"CONTEXT_FILE_NAME");
        PrivateStore.AssertAcl(new DirectoryInfo(dir),true);return Path.Combine(dir,name);
    }
    public string[] Names()=>Directory.EnumerateFiles(dir).Select(Path.GetFileName).OfType<string>().Where(n=>!n.StartsWith(".tmp-",StringComparison.Ordinal)).ToArray();
    public byte[]? Read(string name)
    {
        string path=PathFor(name);
        if(!File.Exists(path)){Guard.Require(!Directory.Exists(path),"CONTEXT_FILE_PATH");return null;}
        byte[] cipher=PrivateStore.Read(path,Dpapi.PrivateStoreLimit,true);
        try{return Dpapi.Transform(cipher,cfg.Binding,"context/"+stream+"/"+name,false);}finally{Crm.Wipe(cipher);}
    }
    public void Write(string name,byte[] raw,bool replace=false)
    {
        string path=PathFor(name);
        if(replace&&File.Exists(path)){byte[]? previous=Read(name);if(previous is not null)Crm.Wipe(previous);}
        byte[] cipher=Dpapi.Transform(raw,cfg.Binding,"context/"+stream+"/"+name,true);
        try
        {
            long occupied=Names().Sum(n=>new FileInfo(Path.Combine(dir,n)).Length);
            if(cipher.Length>cfg.MaxBytes||occupied>cfg.MaxBytes-cipher.Length||
                new DriveInfo(Path.GetPathRoot(dir)!).AvailableFreeSpace<checked(cfg.Reserve+cipher.Length))throw new Retry("CONTEXT_QUEUE_CAPACITY");
            PrivateStore.Publish(path,cipher,replace:replace);
        }finally{Crm.Wipe(cipher);}
    }
    public void Remove(string name)
    {byte[]? raw=Read(name);if(raw is null)return;Crm.Wipe(raw);File.Delete(PathFor(name));}
}
internal sealed record ContextPoll(string Scanned,string? WindowTo,string? Fingerprint);
internal sealed record ContextKnown(string Kind,string Pk,Dictionary<string,string> References);
internal sealed record ContextPending(string Stage,long First,int Pages,string ScopeKey,string Scanned,string? WindowTo,string Fingerprint);
internal sealed class ContextQueue(IContextDisk disk,ContextProfile profile)
{
    internal ContextHead Head=>Get<ContextHead>("head.bin")??ContextHead.Empty;
    internal bool Pending=>Get<ContextPending>("pending.bin") is not null;
    private T? Get<T>(string name) where T:class
    {byte[]? raw=disk.Read(name);if(raw is null)return null;try{return JsonSerializer.Deserialize<T>(raw)??throw new Blocked("CONTEXT_STATE_FORMAT");}finally{Crm.Wipe(raw);}}
    private void Put<T>(string name,T value,bool replace=true)
    {byte[] raw=JsonSerializer.SerializeToUtf8Bytes(value);try{disk.Write(name,raw,replace);}finally{Crm.Wipe(raw);}}
    private static string Key(string value)=>Guard.Hash(Encoding.UTF8.GetBytes(value));
    private static string PollName(string key)=>"poll-"+Key(key)+".bin";
    private static string KnownName(string kind,string pk)=>"known-"+Key(kind+":"+pk)+".bin";
    private static string PageName(string stage,int i)=>"page-"+stage+"-"+i.ToString("D8",Guard.Inv)+".bin";
    internal ContextPoll? Poll(string key)=>Get<ContextPoll>(PollName(key));
    internal IEnumerable<ContextKnown> Known()=>disk.Names().Where(n=>n.StartsWith("known-",StringComparison.Ordinal)).Select(n=>Get<ContextKnown>(n)).OfType<ContextKnown>();
    internal void Observe(ContextScope s,DateTimeOffset scanned,string fingerprint)=>Put(PollName(s.Key),new ContextPoll(Guard.UtcText(scanned),s.to,fingerprint));
    private static readonly HashSet<string> staff=new(StringComparer.Ordinal){"staff_id","supervisor_id","practitioner_id","interaction_staff","communication_staff","created_by","changed_by","inserted_by","booked_by","notified_by","cancelled_by","completed_by","record_added_by","requested_staff_id"};
    internal static string? RefKind(string field,string recordKind)=>field switch{
        "contact_group_id"=>"contact_group","topic_id"=>"contact_topic","job_type_id"=>"job_type","cancel_reason_id"=>"cancel_reason",
        "profession_id"=>"profession","parent_id" when recordKind=="profession"=>"profession","direction_id"=>"direction",
        _ when staff.Contains(field)=>"staff_ref",_=>null};
    private void Remember(byte[] raw)
    {
        using var doc=Guard.Parse(raw);foreach(var row in doc.RootElement.GetProperty("records").EnumerateArray())
        {
            string kind=row.GetProperty("record_kind").GetString()!,ext=row.GetProperty("external_id").GetString()!;
            Guard.Require(ext.StartsWith(kind+":",StringComparison.Ordinal),"CONTEXT_KNOWN_KEY");
            string pk=ext[(kind.Length+1)..];_=Crm.IntId(pk);
            string file=KnownName(kind,pk);
            var old=Get<ContextKnown>(file);
            var refs=old?.References??new Dictionary<string,string>(StringComparer.Ordinal);
            var unavailable=row.GetProperty("unavailable_fields").EnumerateArray().Select(x=>x.GetString()!).ToHashSet(StringComparer.Ordinal);
            foreach(var value in row.GetProperty("data").EnumerateObject())
            {
                if(RefKind(value.Name,kind) is null||unavailable.Contains(value.Name))continue;
                if(value.Value.ValueKind==JsonValueKind.Null)refs.Remove(value.Name);
                else{string id=value.Value.GetString()!;_=Crm.IntId(id);refs[value.Name]=id;}
            }
            Put(file,new ContextKnown(kind,pk,refs));
        }
    }
    internal void Stage(ContextScope scope,DateTimeOffset scanned,string fingerprint,IReadOnlyList<byte[]> pages)
    {
        Guard.Require(!Pending&&pages.Count>0,"CONTEXT_PENDING_FIRST");
        var h=Head;h.Validate();string stage=Guid.NewGuid().ToString("N");string? snapshot=null;
        foreach(var n in disk.Names().Where(n=>n.StartsWith("page-",StringComparison.Ordinal)))disk.Remove(n);
        for(int i=0;i<pages.Count;i++)
        {
            var p=ContextPage.Read(pages[i],profile);snapshot??=p.Snapshot;
            Guard.Require(p.Sequence==h.Sequence+i+1&&p.Index==i&&p.Last==(i==pages.Count-1)&&p.Snapshot==snapshot,"CONTEXT_PENDING_SEQUENCE");
            disk.Write(PageName(stage,i),pages[i]);
        }
        Put("pending.bin",new ContextPending(stage,h.Sequence+1,pages.Count,scope.Key,Guard.UtcText(scanned),scope.to,fingerprint),false);
    }
    internal static void VerifyRemote(ContextHead local,ContextHead remote,ContextPage? next)
    {
        local.Validate();remote.Validate();
        if(remote==local)return;
        Guard.Require(next is not null&&remote.Sequence==local.Sequence+1&&remote.Sequence==next.Sequence&&
            remote.Batch==next.Batch&&remote.Digest==next.Digest&&remote.Applied==(next.Last?next.Sequence:local.Applied),"CONTEXT_REMOTE_CONFLICT");
    }
    internal async Task<bool> DeferUnaccepted(IContextReceiver receiver,string code,CancellationToken ct)
    {
        var pending=Get<ContextPending>("pending.bin");
        if(pending is null)return false;
        var local=Head;
        if(local.Sequence!=pending.First-1||local.Sequence!=local.Applied)return false;
        byte[] raw=disk.Read(PageName(pending.Stage,0))??throw new Blocked("CONTEXT_PENDING_PAGE_MISSING");
        try {
            using var doc=Guard.Parse(raw);var s=doc.RootElement.GetProperty("scope");string kind=s.GetProperty("record_kind").GetString()!;
            int mode=s.GetProperty("mode").GetInt32();
            bool canDefer=code=="INTEREST_REVISION_EXPIRED"&&mode==2||code=="OPERATION_FORBIDDEN"&&mode==1&&ContextCatalog.Current.Queries[kind].Dictionary;
            if(!canDefer)return false;
            if(await receiver.Status(ct).ConfigureAwait(false)!=local)return false;
            var prior=Poll(pending.ScopeKey);
            Put(PollName(pending.ScopeKey),new ContextPoll(Guard.UtcText(DateTimeOffset.UtcNow),prior?.WindowTo,prior?.Fingerprint));
            disk.Remove("pending.bin");
            for(int i=0;i<pending.Pages;i++)disk.Remove(PageName(pending.Stage,i));
            return true;
        }finally{Crm.Wipe(raw);}
    }
    internal async Task Flush(IContextReceiver receiver,CancellationToken ct)
    {
        var pending=Get<ContextPending>("pending.bin");
        if(pending is null)return;
        Guard.Require(Regex.IsMatch(pending.Stage,@"\A[a-f0-9]{32}\z")&&pending.First>=1&&pending.Pages>0,"CONTEXT_PENDING_STATE");
        var local=Head;local.Validate();long last=checked(pending.First+pending.Pages-1);
        Guard.Require(local.Sequence>=pending.First-1&&local.Sequence<=last,"CONTEXT_PENDING_HEAD");
        string? snap=null;
        for(int i=0;i<pending.Pages;i++)
        {
            byte[] raw=disk.Read(PageName(pending.Stage,i))??throw new Blocked("CONTEXT_PENDING_PAGE_MISSING");
            try
            {
                var page=ContextPage.Read(raw,profile);snap??=page.Snapshot;
                Guard.Require(page.Sequence==pending.First+i&&page.Index==i&&page.Last==(i==pending.Pages-1)&&page.Snapshot==snap,"CONTEXT_PENDING_PAGE");
                if(page.Sequence<=local.Sequence)
                {
                    if(page.Sequence==local.Sequence)Guard.Require(page.Batch==local.Batch&&page.Digest==local.Digest,"CONTEXT_LOCAL_HEAD_CONFLICT");
                    continue;
                }
                ct.ThrowIfCancellationRequested();
                VerifyRemote(local,await receiver.Status(ct).ConfigureAwait(false),page);
                // Even if remote already committed, re-send the exact bytes for its durable receipt.
                local=await receiver.Send(raw,page,local,ct).ConfigureAwait(false);local.Validate();
                Guard.Require(local.Sequence==page.Sequence&&local.Batch==page.Batch&&local.Digest==page.Digest,"CONTEXT_ACK_STATE");
                Put("head.bin",local);
            }finally{Crm.Wipe(raw);}
        }
        Guard.Require(local.Sequence==last&&local.Applied==last,"CONTEXT_SNAPSHOT_NOT_APPLIED");
        VerifyRemote(local,await receiver.Status(ct).ConfigureAwait(false),null);
        for(int i=0;i<pending.Pages;i++)
        {
            byte[] raw=disk.Read(PageName(pending.Stage,i))??throw new Blocked("CONTEXT_PENDING_PAGE_MISSING");
            try{Remember(raw);}finally{Crm.Wipe(raw);}
        }
        Put(PollName(pending.ScopeKey),new ContextPoll(pending.Scanned,pending.WindowTo,pending.Fingerprint));
        // Durable checkpoint and reference ledger precede removal of the commit marker.
        disk.Remove("pending.bin");
        for(int i=0;i<pending.Pages;i++)disk.Remove(PageName(pending.Stage,i));
    }
}
internal static class ContextSql
{
    internal static (DateTimeOffset AsOf,List<ContextRow> Rows) Read(Settings cfg,ContextProfile p,ContextQuery q,ContextScope s,CancellationToken ct)
    {
        PrivateStore.AssertService();s.Validate(p,q,DateTimeOffset.UtcNow);
        var options=SqlReader.BuildConnectionOptions(new SqlReader.Config(cfg.Host,cfg.Port,cfg.Database,cfg.User,PrivateStore.Pin,cfg.PinHash,"","",Guard.Query));
        using var password=Dpapi.ReadPassword(cfg);
        using var conn=new SqlConnection(options.ConnectionString,new SqlCredential(cfg.User,password));
        conn.OpenAsync(ct).GetAwaiter().GetResult();Guard.Require(conn.Database=="PZ"&&cfg.Source==p.Source&&cfg.ZoneName==p.Zone,"CONTEXT_SQL_BINDING");
        using(var resource=typeof(SqlReader).Assembly.GetManifestResourceStream("ident.guard.sql")??throw new Blocked("CONTEXT_GUARD_RESOURCE"))
        using(var reader=new StreamReader(resource,new UTF8Encoding(false,true)))
        using(var guard=conn.CreateCommand())
        {
            guard.CommandTimeout=30;guard.CommandText=reader.ReadToEnd();
            var checks=new HashSet<string>(StringComparer.Ordinal){"identity","roles","server_effective","database_effective","server_grants","database_grants","ownership","payments_effective"};
            using var cancel=ct.Register(()=>{try{guard.Cancel();}catch{}});
            using var result=guard.ExecuteReader();
            while(result.Read())Guard.Require(result.FieldCount==2&&!result.IsDBNull(0)&&!result.IsDBNull(1)&&checks.Remove(result.GetString(0))&&result.GetInt32(1)==1,"CONTEXT_SQL_READONLY_GUARD");
            Guard.Require(checks.Count==0&&!result.NextResult(),"CONTEXT_SQL_GUARD_INCOMPLETE");
        }
        using var tx=conn.BeginTransaction(IsolationLevel.Snapshot);
        var asOf=DateTimeOffset.UtcNow;var zone=Guard.Zone(p.Zone);
        using var cmd=conn.CreateCommand();cmd.Transaction=tx;cmd.CommandText=q.Sql;cmd.CommandTimeout=60;
        object Id(string? id)=>id is null?DBNull.Value:Crm.IntId(id);
        object Local(string? value)=>value is null?DBNull.Value:Crm.Local(Guard.Utc(value),zone);
        void Param(string name,SqlDbType type,object value)=>cmd.Parameters.Add(name,type).Value=value;
        Param("@branch",SqlDbType.Int,Crm.IntId(p.Branch));Param("@mode",SqlDbType.Int,s.mode);
        Param("@id",SqlDbType.Int,Id(s.external_pk));Param("@patient_id",SqlDbType.Int,Id(s.patient_id));
        Param("@from",SqlDbType.DateTime,Local(s.from));Param("@to",SqlDbType.DateTime,Local(s.to));
        Param("@provider",SqlDbType.Int,DBNull.Value);cmd.Parameters.Add("@channel_uid",SqlDbType.NVarChar,800).Value=DBNull.Value;
        Param("@own_phone",SqlDbType.BigInt,DBNull.Value);Param("@phone_side",SqlDbType.Int,DBNull.Value);Param("@whole_registry_authorized",SqlDbType.Bit,false);
        var rows=new List<ContextRow>();
        using(var cancel=ct.Register(()=>{try{cmd.Cancel();}catch{}}))
        using(var r=cmd.ExecuteReader())
        {
            var names=Enumerable.Range(0,r.FieldCount).Select(r.GetName).ToArray();
            Guard.Require(names.SequenceEqual(q.Fields),"CONTEXT_SQL_ALIASES");
            var seen=new HashSet<string>(StringComparer.Ordinal);
            while(r.Read())
            {
                ct.ThrowIfCancellationRequested();var data=new Dictionary<string,object?>(StringComparer.Ordinal);
                for(int i=0;i<names.Length;i++)data.Add(names[i],r.IsDBNull(i)?null:r.GetValue(i));
                var row=ContextRows.Normalize(q,s,data,zone);Guard.Require(seen.Add(row.external_id),"CONTEXT_DUPLICATE_SOURCE_PK");rows.Add(row);
            }
            Guard.Require(!r.NextResult()&&(s.mode!=1||rows.Count<=1),"CONTEXT_SQL_RESULT");
        }
        tx.Commit();return (asOf,rows.OrderBy(r=>r.external_id,StringComparer.Ordinal).ToList());
    }
}
internal static class ContextHost
{
    // Exact IDs only; do not even read the context catalog when the new streams
    // are inactive. No change to existing financial/CRM runtime.
    private static readonly string[] streams={"f4ed568c-7ea0-5695-80ec-9cd33c0ad40b","f34c3581-5fa8-519b-abac-c7117d1baa08","fc33cb6e-1a29-5f76-98db-b7f8d6e56931"};
    internal sealed record Activation(string RegistrationSeal,string InitialFrom);
    private static string MarkerPurpose(ContextProfile p)=>"context-activation/"+p.Stream+"/"+p.Manifest;
    private static Activation ReadActivation(Settings cfg,ContextProfile p)
    {
        byte[] cipher=PrivateStore.Read(ContextCredentials.Marker(p),Dpapi.PrivateStoreLimit,false),raw=Array.Empty<byte>(),seal=Array.Empty<byte>();
        try
        {
            raw=Dpapi.Transform(cipher,cfg.Binding,MarkerPurpose(p),false);
            var a=JsonSerializer.Deserialize<Activation>(raw)??throw new Blocked("CONTEXT_ACTIVATION");
            seal=ContextCredentials.Seal(cfg,p);
            Guard.Require(a.RegistrationSeal==Convert.ToHexString(seal).ToLowerInvariant()&&Guard.Utc(a.InitialFrom)<=DateTimeOffset.UtcNow,"CONTEXT_ACTIVATION_MISMATCH");
            return a;
        }finally{Crm.Wipe(cipher);Crm.Wipe(raw);Crm.Wipe(seal);}
    }
    // Explicit, separate operator action for a FUTURE approved activation.
    // Preparation never calls this and never contacts the receiver.
    internal static void Authorize(Settings cfg,string code,string initialFrom)
    {
        PrivateStore.AssertAdmin();
        var p=ContextCatalog.Current.Profiles[code];using var legacy=CrmCredentials.OpenActive(cfg);ContextCredentials.Check(cfg,legacy,p);
        var from=Guard.Utc(initialFrom);Guard.Require(from<=DateTimeOffset.UtcNow,"CONTEXT_INITIAL_BOUNDARY");
        Guard.Require(!ContextCredentials.Active(p),"CONTEXT_ALREADY_ACTIVE");
        using var receiver=new ContextReceiver(p,()=>ContextCredentials.Read(cfg,p));
        Guard.Require(receiver.Status(CancellationToken.None).GetAwaiter().GetResult()==ContextHead.Empty,"CONTEXT_REMOTE_NOT_EMPTY");
        byte[] seal=ContextCredentials.Seal(cfg,p),raw=Array.Empty<byte>(),cipher=Array.Empty<byte>();
        try
        {
            raw=JsonSerializer.SerializeToUtf8Bytes(new Activation(Convert.ToHexString(seal).ToLowerInvariant(),Guard.UtcText(from)));
            cipher=Dpapi.Transform(raw,cfg.Binding,MarkerPurpose(p),true);PrivateStore.Publish(ContextCredentials.Marker(p),cipher,adminOwner:true);
            _=ReadActivation(cfg,p);Console.WriteLine("CONTEXT_DELIVERY=AUTHORIZED; PROFILE="+code+"; SERVICE_CHANGES=NONE; SQL=NONE");
        }finally{Crm.Wipe(seal);Crm.Wipe(raw);Crm.Wipe(cipher);}
    }
    private static void Status(ContextProfile p,string code,ContextHead? head)
    {
        try
        {
            string path=Path.Combine(PrivateStore.State,"crm-context-status-"+p.Stream+".json");
            if(File.Exists(path))_=PrivateStore.Read(path,8192,true);
            PrivateStore.Publish(path,JsonSerializer.SerializeToUtf8Bytes(new{entity_type=p.Entity,status=code,time_utc=Guard.UtcText(DateTimeOffset.UtcNow),local_sequence=head?.Sequence,acked_sequence=head?.Sequence,last_applied_sequence=head?.Applied}),replace:true);
        }catch{}
    }
    private static async Task Pause(CancellationToken ct){try{await Task.Delay(Timeout.Infinite,ct).ConfigureAwait(false);}catch(OperationCanceledException) when(ct.IsCancellationRequested){}}
    private static CrmInterest? Interests(Settings cfg,CrmCredentials legacy)
    {
        string dir=Path.Combine(PrivateStore.State,"crm-interests-"+legacy.Bindings["patient_details"].Stream);
        if(!Directory.Exists(dir))return null;
        // Re-use the exact complete Q2 cache; never write it or create a new subscription.
        try{return new CrmPrivateInterests(legacy.Bindings["patient_details"],cfg).Load();}
        catch(IOException){return null;}catch(Blocked){return null;}
    }
    private static List<ContextScope> Scopes(Settings cfg,ContextProfile p,ContextQueue queue,DateTimeOffset now,DateTimeOffset initial,CrmInterest? interests)
    {
        var catalog=ContextCatalog.Current;var scopes=new Dictionary<string,ContextScope>(StringComparer.Ordinal);
        void Add(ContextScope s)=>scopes.TryAdd(s.Key,s);
        foreach(string kind in p.Kinds)
        {
            var q=catalog.Queries[kind];
            if(!q.Dictionary&&!q.PatientOnly)
            {
                var provisional=ContextScope.Window(q,p,initial,initial.AddSeconds(1));var prior=queue.Poll(provisional.Key);
                var from=prior?.WindowTo is string end?Guard.Utc(end).AddMinutes(-5):initial;
                if(from<initial)from=initial;
                var to=now<from.AddDays(31)?now:from.AddDays(31);
                if(from<to){var window=ContextScope.Window(q,p,from,to);if(Guard.Utc(window.from!)<Guard.Utc(window.to!))Add(window);}
            }
            if(!q.Dictionary&&q.PatientMode&&interests is not null)
                foreach(string id in interests.Patients)Add(ContextScope.Patient(q,p,id,interests.Revision));
        }
        foreach(var known in queue.Known())
        {
            if(catalog.Queries.TryGetValue(known.Kind,out var q)&&p.Kinds.Contains(q.Kind)&&!q.PatientOnly&&!q.Dictionary)
                Add(ContextScope.Known(q,p,known.Pk));
        }
        if(p.Code=="Q9")
        {
            // Only IDs actually referenced in previously ACKed records, never a
            // full staff/dictionary scan. These files contain no raw texts.
            foreach(var other in catalog.Profiles.Values)
            {
                if(!Directory.Exists(ContextDisk.DirectoryFor(other)))continue;
                foreach(var k in new ContextQueue(new ContextDisk(cfg,other),other).Known())
                    foreach(var reference in k.References)
                        if(ContextQueue.RefKind(reference.Key,k.Kind) is string kind&&p.Kinds.Contains(kind))
                            Add(ContextScope.Known(catalog.Queries[kind],p,reference.Value));
            }
        }
        return scopes.Values.ToList();
    }
    private static async Task Worker(Settings cfg,ContextProfile p,CancellationToken ct)
    {
        ContextQueue? queue=null;
        try
        {
            using var legacy=CrmCredentials.OpenActive(cfg);ContextCredentials.Check(cfg,legacy,p);
            var activation=ReadActivation(cfg,p);var initial=Guard.Utc(activation.InitialFrom);
            string lockPath=Path.Combine(PrivateStore.State,"crm-context-lock-"+p.Stream+".bin");
            if(File.Exists(lockPath))PrivateStore.AssertAcl(new FileInfo(lockPath),true);
            using var file=PrivateStore.OpenLock(lockPath);
            queue=new ContextQueue(new ContextDisk(cfg,p),p);
            using var receiver=new ContextReceiver(p,()=>ContextCredentials.Read(cfg,p));
            int backoff=30;
            while(!ct.IsCancellationRequested)
            {
                try
                {
                    Guard.Require(ReadActivation(cfg,p)==activation,"CONTEXT_ACTIVATION_CHANGED");
                    await queue.Flush(receiver,ct).ConfigureAwait(false);
                    ContextQueue.VerifyRemote(queue.Head,await receiver.Status(ct).ConfigureAwait(false),null);
                    var now=DateTimeOffset.UtcNow;
                    var scopes=Scopes(cfg,p,queue,now,initial,Interests(cfg,legacy));
                    var due=scopes.Select(s=>(Scope:s,Poll:queue.Poll(s.Key))).Where(x=>x.Poll is null||now-Guard.Utc(x.Poll.Scanned)>=TimeSpan.FromSeconds(ContextCatalog.Period))
                        .OrderBy(x=>x.Scope.mode==0?0:1).ThenBy(x=>x.Poll is null?DateTimeOffset.MinValue:Guard.Utc(x.Poll.Scanned)).ThenBy(x=>x.Scope.Key,StringComparer.Ordinal).ToArray();
                    if(due.Length==0){Status(p,"IDLE",queue.Head);await Task.Delay(TimeSpan.FromSeconds(10),ct).ConfigureAwait(false);continue;}
                    // Re-plan after each scope/ACK; window work is never starved
                    // by historical or patient-specific scopes. A backlog does
                    // not pretend the full five-minute cycle was met.
                    var next=due[0];var scope=next.Scope;var q=ContextCatalog.Current.Queries[scope.record_kind];
                    var result=ContextSql.Read(cfg,p,q,scope,ct);
                    byte[] normalized=JsonSerializer.SerializeToUtf8Bytes(result.Rows);
                    string fingerprint;try{fingerprint=Guard.Hash(normalized);}finally{Crm.Wipe(normalized);}
                    if(next.Poll?.Fingerprint==fingerprint)queue.Observe(scope,result.AsOf,fingerprint);
                    else
                    {
                        var pages=ContextPackets.Build(p,q,scope,result.AsOf,queue.Head.Sequence+1,result.Rows);
                        try{queue.Stage(scope,result.AsOf,fingerprint,pages);}finally{foreach(var page in pages)Crm.Wipe(page);}
                        await queue.Flush(receiver,ct).ConfigureAwait(false);
                    }
                    Status(p,due.Length>1?"PROGRESS":"IDLE",queue.Head);backoff=30;
                }
                catch(Retry e){Status(p,e.Message,queue.Head);await Task.Delay(TimeSpan.FromSeconds(backoff),ct).ConfigureAwait(false);backoff=Math.Min(900,backoff*2);}
                catch(SqlException e) when(e.Number is not (18456 or 18452)){Status(p,"CONTEXT_SQL_CONNECTION_OR_QUERY",queue.Head);await Task.Delay(TimeSpan.FromSeconds(backoff),ct).ConfigureAwait(false);backoff=Math.Min(900,backoff*2);}
                catch(OperationCanceledException) when(ct.IsCancellationRequested){throw;}
                catch(ContextReject e){
                    try{
                        if(await queue.DeferUnaccepted(receiver,e.Message,ct).ConfigureAwait(false)){Status(p,"DEFERRED_CONTEXT_"+e.Message,queue.Head);continue;}
                    }catch(Retry){Status(p,"RETRY_CONTEXT_STATUS",queue.Head);await Pause(ct).ConfigureAwait(false);continue;}
                    Status(p,"BLOCKED_CONTEXT_"+e.Message,queue.Head);await Pause(ct).ConfigureAwait(false);
                }
            }
        }
        catch(OperationCanceledException) when(ct.IsCancellationRequested){}
        catch(Exception e)
        {
            string code=e is Blocked&&Regex.IsMatch(e.Message,@"\A[A-Z0-9_]{1,100}\z")?e.Message:"CONTEXT_LOCAL_RUNTIME_FAILURE";
            try{Status(p,"BLOCKED_"+code,queue?.Head);}catch{}
            await Pause(ct).ConfigureAwait(false);
        }
    }
    private static async Task Existing(Settings cfg,CancellationToken ct)
    {
        while(!ct.IsCancellationRequested)
        {
            int code=await AzReportHost.Run(cfg,ct).ConfigureAwait(false);
            if(!ct.IsCancellationRequested)await Task.Delay(TimeSpan.FromSeconds(code==0?1:30),ct).ConfigureAwait(false);
        }
    }
    private static async Task RunNew(Settings cfg,CancellationToken ct)
    {
        try
        {
            var profiles=ContextCatalog.Current.Profiles.Values.Where(ContextCredentials.Active).ToArray();
            if(profiles.Length==0){await Pause(ct).ConfigureAwait(false);return;}
            await Task.WhenAll(profiles.Select(p=>Task.Run(()=>Worker(cfg,p,ct),CancellationToken.None))).ConfigureAwait(false);
        }catch(OperationCanceledException) when(ct.IsCancellationRequested){}catch{await Pause(ct).ConfigureAwait(false);}
    }
    internal static async Task<int> Run(Settings cfg,CancellationToken ct)
    {
        if(!streams.Any(s=>File.Exists(Path.Combine(PrivateStore.Root,"ident007.context-"+s+".delivery.bin"))||
            Directory.Exists(Path.Combine(PrivateStore.Root,"ident007.context-"+s+".delivery.bin"))))
            return await AzReportHost.Run(cfg,ct).ConfigureAwait(false);
        await Task.WhenAll(Task.Run(()=>Existing(cfg,ct),CancellationToken.None),Task.Run(()=>RunNew(cfg,ct),CancellationToken.None)).ConfigureAwait(false);
        return 0;
    }
}
