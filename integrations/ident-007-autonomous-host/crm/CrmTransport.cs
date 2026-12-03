using System.Net;
using System.Net.Http.Headers;
using System.Security.Authentication;
using System.Text;
using System.Text.Json;
using System.Security.Cryptography;
using System.Text.RegularExpressions;

internal interface ICrmReceiver
{
    Task<CrmRemoteStatus> Status(CancellationToken ct);
    Task<byte[]> Send(byte[] raw,CancellationToken ct);
    Task<CrmInterestPage> Interests(string? cursor,CancellationToken ct);
}
internal sealed class CrmExpired:Exception { }
internal sealed class CrmReceiver:ICrmReceiver,IDisposable
{
    private const string Prefix="/api/ident-bridge/v1/crm/";
    private readonly CrmBinding b;
    private readonly Func<byte[]> readToken;
    private readonly HttpClient client;
    internal CrmReceiver(CrmBinding binding,Func<byte[]> token):this(binding,token,Handler()){}
    private static SocketsHttpHandler Handler()
    {
        var h=new SocketsHttpHandler{UseProxy=false,AllowAutoRedirect=false,UseCookies=false,
            AutomaticDecompression=DecompressionMethods.None,ConnectTimeout=TimeSpan.FromSeconds(10),
            MaxResponseHeadersLength=16,MaxConnectionsPerServer=1,PooledConnectionLifetime=TimeSpan.FromMinutes(5)};
        h.SslOptions.EnabledSslProtocols=SslProtocols.Tls12|SslProtocols.Tls13;return h;
    }
#if IDENT007_AUTONOMOUS_LAB
    internal static CrmReceiver Synthetic(CrmBinding b,Func<byte[]> token,HttpMessageHandler handler)
    {
        Guard.Require(b.Registration.Origin.Host=="synthetic.invalid","CRM_LAB_ORIGIN");return new(b,token,handler);
    }
#endif
    private CrmReceiver(CrmBinding binding,Func<byte[]> token,HttpMessageHandler handler)
    {b=binding;b.Validate();readToken=token;client=new HttpClient(handler){Timeout=Timeout.InfiniteTimeSpan};}
    private static async Task<byte[]> Body(HttpResponseMessage response,int max,CancellationToken ct)
    {
        var type=response.Content.Headers.ContentType;
        Guard.Require(type is not null&&type.MediaType=="application/json"&&
            response.Content.Headers.ContentEncoding.Count==0&&
            (type.CharSet is null||type.CharSet.Equals("utf-8",StringComparison.OrdinalIgnoreCase))&&
            (!response.Content.Headers.ContentLength.HasValue||response.Content.Headers.ContentLength.Value<=max),"CRM_RESPONSE_FRAMING");
        using var s=await response.Content.ReadAsStreamAsync(ct).ConfigureAwait(false);
        byte[] buf=new byte[max+1];int n=0;
        try
        {
            while(n<buf.Length)
            {int read=await s.ReadAsync(buf.AsMemory(n),ct).ConfigureAwait(false);if(read==0)break;n+=read;}
            Guard.Require(n>0&&n<=max,"CRM_RESPONSE_SIZE");return buf.AsSpan(0,n).ToArray();
        }
        finally{Crm.Wipe(buf);}
    }
    private static readonly Dictionary<int,string[]> Codes=new(){
        [400]=new[]{"CONTRACT_INVALID"},[401]=new[]{"AUTH_INVALID"},[403]=new[]{"SOURCE_BINDING_MISMATCH","OPERATION_FORBIDDEN"},
        [404]=new[]{"NOT_FOUND"},[405]=new[]{"METHOD_NOT_ALLOWED"},[409]=new[]{"SEQUENCE_CONFLICT","SNAPSHOT_CONFLICT","INTEREST_REVISION_EXPIRED"},
        [413]=new[]{"PAYLOAD_TOO_LARGE"},[415]=new[]{"CONTENT_TYPE_UNSUPPORTED"},
        [422]=new[]{"ENTITY_UNSUPPORTED","QUERY_PROFILE_UNKNOWN","ROW_INVALID"},[429]=new[]{"RATE_LIMITED"},[503]=new[]{"RECEIVER_TEMPORARY_FAILURE"}};
    private static async Task Error(HttpResponseMessage response,bool interests,CancellationToken ct)
    {
        int status=(int)response.StatusCode;
        if(status==429||status>=500)
        {
            // Contract error codes, if present and valid, never expose bodies.
            throw new Retry(status==429?"CRM_RATE_LIMITED":"CRM_RECEIVER_TEMPORARY_FAILURE");
        }
        byte[] raw=await Body(response,8192,ct).ConfigureAwait(false);
        try
        {
            using var doc=Guard.Parse(raw,8192);var d=Crm.Fields(doc.RootElement,"code request_id retryable");
            string code=Crm.T(d["code"]);Guard.Uuid(Crm.T(d["request_id"]));bool retry=Crm.Bool(d["retryable"]);
            Guard.Require(Codes.TryGetValue(status,out var list)&&list.Contains(code),"CRM_ERROR_CONTRACT");
            if(code=="INTEREST_REVISION_EXPIRED")
            {Guard.Require(interests&&retry,"CRM_ERROR_CONTRACT");throw new CrmExpired();}
            Guard.Require(!retry,"CRM_ERROR_CONTRACT");throw new Blocked("CRM_"+code);
        }
        finally{Crm.Wipe(raw);}
    }
    private async Task<byte[]> Request(HttpMethod method,string route,byte[]? payload,int limit,CancellationToken ct)
    {
        using var timeout=CancellationTokenSource.CreateLinkedTokenSource(ct);timeout.CancelAfter(TimeSpan.FromSeconds(60));
        byte[] token=readToken();
        try
        {
            Guard.Require(token.Length==64&&Guard.Hex(Encoding.ASCII.GetString(token))&&
                CryptographicOperations.FixedTimeEquals(SHA256.HashData(token),Convert.FromHexString(b.TokenHash)),"CRM_TOKEN_BINDING");
            using var req=new HttpRequestMessage(method,new Uri(b.Registration.Origin,Prefix+route)){
                Version=HttpVersion.Version11,VersionPolicy=HttpVersionPolicy.RequestVersionExact};
            req.Headers.Authorization=new AuthenticationHeaderValue("Bearer",Encoding.ASCII.GetString(token));
            req.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));
            if(payload is not null)
            {
                Guard.Require(payload.Length>0&&payload.Length<=Crm.Limit,"CRM_PAYLOAD_SIZE");
                req.Content=new ByteArrayContent(payload);req.Content.Headers.ContentType=new MediaTypeHeaderValue("application/json");
                req.Content.Headers.ContentLength=payload.Length;
            }
            using var res=await client.SendAsync(req,HttpCompletionOption.ResponseHeadersRead,timeout.Token).ConfigureAwait(false);
            if(res.StatusCode!=HttpStatusCode.OK)await Error(res,route.StartsWith("interests",StringComparison.Ordinal),timeout.Token).ConfigureAwait(false);
            return await Body(res,limit,timeout.Token).ConfigureAwait(false);
        }
        catch(OperationCanceledException) when(!ct.IsCancellationRequested){throw new Retry("CRM_HTTP_TIMEOUT");}
        catch(HttpRequestException){throw new Retry("CRM_NETWORK_OR_TLS");}
        catch(IOException){throw new Retry("CRM_NETWORK_OR_TLS");}
        finally{Crm.Wipe(token);}
    }
    public async Task<CrmRemoteStatus> Status(CancellationToken ct)
    {
        byte[] raw=await Request(HttpMethod.Get,"status",null,8192,ct).ConfigureAwait(false);
        try{return CrmRemoteStatus.Parse(raw,b,DateTimeOffset.UtcNow);}finally{Crm.Wipe(raw);}
    }
    public Task<byte[]> Send(byte[] raw,CancellationToken ct)=>Request(HttpMethod.Post,"batches",raw,8192,ct);
    public async Task<CrmInterestPage> Interests(string? cursor,CancellationToken ct)
    {
        Guard.Require(b.Entity=="patient_details","CRM_INTEREST_FORBIDDEN");
        string path="interests";
        if(cursor is not null){Guard.Require(cursor.Length is >0 and <=512&&!cursor.Any(char.IsControl),"CRM_CURSOR");path+="?cursor="+Uri.EscapeDataString(cursor);}
        byte[] raw=await Request(HttpMethod.Get,path,null,Crm.Limit,ct).ConfigureAwait(false);
        try{return CrmInterestPage.Parse(raw,b,DateTimeOffset.UtcNow);}finally{Crm.Wipe(raw);}
    }
    public void Dispose()=>client.Dispose();
}
internal interface ICrmInterestStore
{
    CrmInterest? Load();
    void Save(CrmInterest value);
}
internal sealed class CrmInterestCache(ICrmInterestStore store)
{
    private CrmInterest? current=store.Load();
    private readonly SemaphoreSlim mutex=new(1,1);
    private int stale=1;
    internal bool Stale=>Volatile.Read(ref stale)!=0;
    internal void MarkStale()=>Volatile.Write(ref stale,1);
    internal CrmInterest? Current=>Volatile.Read(ref current);
    internal async Task Refresh(ICrmReceiver receiver,CancellationToken ct)
    {
        await mutex.WaitAsync(ct).ConfigureAwait(false);
        try
        {
            // Expired pagination is restarted once in this attempt; the old
            // complete revision remains usable throughout every failure.
            for(int attempt=0;attempt<2;attempt++)
            {
                try
                {
                    string? cursor=null,rev=null,generated=null;var ids=new HashSet<string>(StringComparer.Ordinal);
                    var cursors=new HashSet<string>(StringComparer.Ordinal);
                    do
                    {
                        ct.ThrowIfCancellationRequested();var page=await receiver.Interests(cursor,ct).ConfigureAwait(false);
                        rev??=page.Revision;generated??=page.GeneratedAt;
                        Guard.Require(page.Revision==rev&&page.GeneratedAt==generated&&page.Patients.All(ids.Add),"CRM_INTEREST_REVISION_CONFLICT");
                        cursor=page.Next;
                        if(cursor is not null)Guard.Require(cursors.Add(cursor),"CRM_INTEREST_CURSOR_LOOP");
                        else Guard.Require(page.Complete,"CRM_INTEREST_INCOMPLETE");
                    }while(cursor is not null);
                    var value=new CrmInterest(rev!,ids.Order(StringComparer.Ordinal).ToArray(),generated!);
                    var old=Current;
                    if(old is not null)
                    {
                        Guard.Require(Guard.Utc(value.GeneratedAt)>=Guard.Utc(old.GeneratedAt),"CRM_INTEREST_REGRESSION");
                        if(old.Revision==value.Revision)Guard.Require(old.GeneratedAt==value.GeneratedAt&&old.Patients.SequenceEqual(value.Patients),"CRM_INTEREST_REVISION_REUSE");
                    }
                    store.Save(value);Volatile.Write(ref current,value);Volatile.Write(ref stale,0);return;
                }
                catch(CrmExpired){if(attempt==1)throw new Retry("CRM_INTEREST_REVISION_EXPIRED");}
            }
        }
        catch{MarkStale();throw;}
        finally{mutex.Release();}
    }
}
// The cache is a complete immutable revision, not a series of independent
// page replacements. Split large subscriptions into encrypted groups and
// publish one small durable marker only after every group is stored.
internal sealed class CrmPrivateInterests:ICrmInterestStore
{
    private readonly string dir,stream;
    private readonly byte[] binding;
    private readonly Settings finance;
    internal CrmPrivateInterests(CrmBinding b,Settings f)
    {
        Guard.Require(b.Entity=="patient_details","CRM_INTEREST_BINDING");PrivateStore.AssertService();finance=f;stream=b.Stream;
        binding=SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(new{registration=b.Registration.Input(),stream}));
        dir=Path.Combine(PrivateStore.State,"crm-interests-"+stream);Directory.CreateDirectory(dir);
        PrivateStore.AssertAcl(new DirectoryInfo(dir),true);
    }
    private string PathFor(string name)
    {
        Guard.Require(Regex.IsMatch(name,@"\A(?:revision|ids-[0-9a-f]{32}-[0-9]{8})\.bin\z"),"CRM_INTEREST_FILE");
        PrivateStore.AssertAcl(new DirectoryInfo(dir),true);return Path.Combine(dir,name);
    }
    private byte[] Read(string name)
    {
        var cipher=PrivateStore.Read(PathFor(name),Dpapi.PrivateStoreLimit,true);
        try{return Dpapi.Transform(cipher,binding,"crm-interests/"+stream+"/"+name,false);}finally{Crm.Wipe(cipher);}
    }
    private void Write(string name,byte[] raw,bool replace=false)
    {
        string path=PathFor(name);
        if(replace&&File.Exists(path)){var previous=PrivateStore.Read(path,Dpapi.PrivateStoreLimit,true);Crm.Wipe(previous);}
        var cipher=Dpapi.Transform(raw,binding,"crm-interests/"+stream+"/"+name,true);
        try{PrivateStore.Publish(path,cipher,replace:replace);}finally{Crm.Wipe(cipher);}
    }
    private static string Part(string stage,int i)=>"ids-"+stage+"-"+i.ToString("D8",Guard.Inv)+".bin";
    public CrmInterest? Load()
    {
        if(!File.Exists(PathFor("revision.bin")))return null;
        byte[] raw=Read("revision.bin");
        try
        {
            using var doc=Guard.Parse(raw,8192);var d=Crm.Fields(doc.RootElement,"revision generated_at stage parts count");
            string stage=Crm.T(d["stage"],32);Guard.Require(Regex.IsMatch(stage,@"\A[0-9a-f]{32}\z"),"CRM_INTEREST_STAGE");
            int parts=(int)Guard.Int(d,"parts",0,Directory.EnumerateFiles(dir).Count());long count=Guard.Int(d,"count");
            var ids=new HashSet<string>(StringComparer.Ordinal);
            for(int i=0;i<parts;i++)
            {
                byte[] bytes=Read(Part(stage,i));
                try{using var p=Guard.Parse(bytes);Guard.Require(Crm.Ids(p.RootElement,500,true).All(ids.Add),"CRM_INTEREST_DUPLICATE");}
                finally{Crm.Wipe(bytes);}
            }
            Guard.Require(ids.Count==count&&Crm.Time(d["generated_at"])<=DateTimeOffset.UtcNow.AddMinutes(5),"CRM_INTEREST_COUNT");
            return new(Crm.T(d["revision"]),ids.Order(StringComparer.Ordinal).ToArray(),Crm.T(d["generated_at"],40));
        }
        finally{Crm.Wipe(raw);}
    }
    public void Save(CrmInterest value)
    {
        // Unchanged revision has already been saved; do not rewrite it.
        var old=Load();
        if(old is not null&&old.Revision==value.Revision)
        {Guard.Require(old.GeneratedAt==value.GeneratedAt&&old.Patients.SequenceEqual(value.Patients),"CRM_INTEREST_REVISION_REUSE");return;}
        string stage=Guid.NewGuid().ToString("N");int n=0;
        long occupied=Directory.EnumerateFiles(dir).Sum(x=>new FileInfo(x).Length);
        long reserve=checked(value.Patients.Length*32L+65536L*(value.Patients.Length/500+2));
        if(reserve>finance.MaxBytes||occupied>finance.MaxBytes-reserve||
            new DriveInfo(Path.GetPathRoot(dir)!).AvailableFreeSpace<finance.Reserve+reserve)throw new Retry("CRM_INTEREST_CAPACITY");
        foreach(var group in value.Patients.Chunk(500))
        {
            var raw=JsonSerializer.SerializeToUtf8Bytes(group);
            try{Write(Part(stage,n++),raw);}finally{Crm.Wipe(raw);}
        }
        var marker=JsonSerializer.SerializeToUtf8Bytes(new{revision=value.Revision,generated_at=value.GeneratedAt,stage,parts=n,count=value.Patients.Length});
        try{Write("revision.bin",marker,true);}finally{Crm.Wipe(marker);}
        var saved=Load();Guard.Require(saved is not null&&saved.Revision==value.Revision&&saved.GeneratedAt==value.GeneratedAt&&saved.Patients.SequenceEqual(value.Patients),"CRM_INTEREST_READBACK");
        foreach(var p in Directory.EnumerateFiles(dir))
        {
            string name=Path.GetFileName(p);
            if(Regex.IsMatch(name,@"\Aids-[0-9a-f]{32}-[0-9]{8}\.bin\z")&&!name.StartsWith("ids-"+stage+"-",StringComparison.Ordinal))
            {var cipher=PrivateStore.Read(PathFor(name),Dpapi.PrivateStoreLimit,true);Crm.Wipe(cipher);File.Delete(p);}
        }
    }
}
