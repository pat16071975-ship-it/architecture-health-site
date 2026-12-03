// Synthetic SOURCE-ONLY regression; never reads real SQL, credentials or HTTPS.
using System.Text.Json;
using System.Text.Json.Nodes;

internal static class MultistreamLab
{
    private static readonly DateTimeOffset Now=new(2026,12,3,7,30,0,TimeSpan.Zero);
    private static readonly string Source="11111111-1111-4111-8111-111111111111",Stream="22222222-2222-4222-8222-222222222222",
        Other="33333333-3333-4333-8333-333333333333";
    private static AzV2Binding Binding(string stream)=>new(Source,stream,"providers_v1","Asia/Novosibirsk",
        "whole_source_database",new string('a',64),new Uri("https://synthetic.invalid/"),new string('b',64));
    private static void Require(bool ok,string code)=>Guard.Require(ok,"LAB_"+code);
    private static void Reject(Action a,string code)
    {
        try{a();}catch(Blocked){return;}throw new Blocked("LAB_EXPECTED_REJECTION_"+code);
    }
    // A real approved extractor supplies its own exact row/control validators.
    // These are synthetic provider-only validators used for transport tests.
    private static void Profile(JsonElement root)
    {
        foreach(var row in root.GetProperty("rows").EnumerateArray())
        {
            var d=Guard.Object(row.GetProperty("data"),"display_name","active","specialty","department_ids","source_role");
            Guard.Require(Guard.Text(d,"display_name")=="Synthetic","LAB_PROFILE");
        }
    }
    private static void Snapshot(IReadOnlyList<byte[]> parts)
    {
        foreach(var part in parts)
        {
            using var doc=Guard.Parse(part);
            var c=doc.RootElement.GetProperty("control");
            Guard.Require(!c.GetProperty("totals").EnumerateObject().Any()&&
                !c.GetProperty("snapshot_totals").EnumerateObject().Any(),"LAB_TOTALS");
        }
    }
    private static byte[] Packet(AzV2Binding b,string snapshot,int part,int count,long seq,string id)
        =>JsonSerializer.SerializeToUtf8Bytes(new{
            contract_version=2,dataset=b.Dataset,source_id=b.Source,stream_id=b.Stream,
            batch_id=Guid.NewGuid().ToString("D"),sequence=seq,source_timezone=b.Zone,currency=(string?)null,
            date_from=(string?)null,date_to_exclusive=(string?)null,query_started_at="2026-12-03T07:29:59.1234567Z",
            observed_at="2026-12-03T07:30:00Z",query_sha256=b.QueryHash,scope=b.Scope,coverage="full_window",
            snapshot_id=snapshot,part_index=part,part_count=count,
            schema=new{version=1,money_scale=(int?)null,qty_scale=(int?)null},
            rows=new[]{new{external_id=id,operation="upsert",source_updated_at=(string?)null,
                source_version=(string?)null,unavailable_fields=Array.Empty<string>(),
                data=new{display_name="Synthetic",active=(bool?)null,specialty=(string?)null,
                    department_ids=(string[]?)null,source_role=(string?)null},tombstone=(object?)null}},
            control=new{row_count=1,totals=new Dictionary<string,object>(),snapshot_row_count=count,
                snapshot_totals=new Dictionary<string,object>(),unavailable_fields=Array.Empty<string>()}
        });
    private static byte[] Ack(AzV2Binding b,byte[] raw,string status="accepted")
    {
        var p=AzV2Packet.Read(raw,b,Now,Profile);
        return JsonSerializer.SerializeToUtf8Bytes(new{contract_version=2,dataset=b.Dataset,source_id=b.Source,
            stream_id=b.Stream,batch_id=p.BatchId,sequence=p.Sequence,payload_sha256=p.Digest,
            accepted_at="2026-12-03T07:30:00Z",status});
    }
    private sealed class Files:IAzV2Files
    {
        internal readonly Dictionary<string,byte[]> Store=new(StringComparer.Ordinal);
        internal bool InterruptCommit;
        public string[] Names()=>Store.Keys.ToArray();
        public byte[] Read(string n)=>Store[n].ToArray();
        public void Publish(string n,byte[] raw)
        {
            if(InterruptCommit&&n.StartsWith("commit-",StringComparison.Ordinal))throw new Blocked("LAB_INTERRUPTED");
            Guard.Require(Store.TryAdd(n,raw.ToArray()),"LAB_OVERWRITE");
        }
        public void EnsureCapacity(long n)=>Require(n>0,"CAPACITY");
    }
    private sealed class Remote(AzV2Binding b):IAzV2Receiver
    {
        internal long Accepted;
        internal bool LoseAck=true;
        internal byte[]? First;
        public Task<long> Status(CancellationToken ct)=>Task.FromResult(Accepted);
        public Task<byte[]> Send(byte[] raw,CancellationToken ct)
        {
            var p=AzV2Packet.Read(raw,b,Now,Profile);
            if(p.Sequence==Accepted)
            {
                Require(First is not null&&raw.SequenceEqual(First),"EXACT_RETRY");
                return Task.FromResult(Ack(b,raw,"already_accepted"));
            }
            Require(p.Sequence==Accepted+1,"REMOTE_ORDER");Accepted++;
            if(LoseAck){LoseAck=false;First=raw.ToArray();throw new Retry("LAB_LOST_ACK");}
            return Task.FromResult(Ack(b,raw));
        }
    }
    private static AzV2Outbox Open(AzV2Binding b,IAzV2Files f)=>new(b,f,Now,Profile,Snapshot);
    // Executed ONLY by the existing disposable Windows LAB service, before
    // its original financial delivery. Reopening exercises actual protected
    // file persistence under the original service identity.
    internal static void RunProtected()
    {
        PrivateStore.AssertService();
        var b=Binding(Stream);
        string directory=Path.Combine(PrivateStore.State,"az-v2-"+b.Stream);
        Directory.CreateDirectory(directory);
        var entropy=System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.ASCII.GetBytes("SYNTHETIC_MULTISTREAM_LAB"));
        var files=new AzV2PrivateFiles(directory,b,entropy,16*1024*1024,0);
        var q=Open(b,files);
        if(q.LastSequence==0)
        {
            string snapshot=Guid.NewGuid().ToString("D");
            var a=Packet(b,snapshot,1,2,1,"1");var c=Packet(b,snapshot,2,2,2,"2");
            q.Append(new[]{a,c},Now);
            q=Open(b,files);Require(q.PendingBytes(Now).SequenceEqual(a),"PROTECTED_REOPEN");
            string part=files.Names().Single(x=>x.StartsWith("part-",StringComparison.Ordinal)&&x.EndsWith("-0000000000000001.bin",StringComparison.Ordinal));
            var cipher=PrivateStore.Read(Path.Combine(directory,part),Dpapi.PrivateStoreLimit,true);
            Require(!cipher.SequenceEqual(a),"PROTECTED_CIPHERTEXT");
            q.Ack(Ack(b,a),Now);q=Open(b,files);
            Require(q.Acked==1&&q.PendingBytes(Now).SequenceEqual(c),"PROTECTED_REOPEN_ACK");
            q.Ack(Ack(b,c),Now);
        }
        q=Open(b,files);Require(q.LastSequence==2&&q.Acked==2&&!q.HasPending,"PROTECTED_RESTART");
    }

    internal static async Task Run()
    {
        var b=Binding(Stream);var f=new Files();var q=Open(b,f);string snap=Guid.NewGuid().ToString("D");
        byte[] a=Packet(b,snap,1,2,1,"1"),c=Packet(b,snap,2,2,2,"2");
        Reject(()=>q.Append(new[]{a},Now),"PART_MISSING");
        Reject(()=>q.Append(new[]{a,Packet(b,snap,2,2,2,"1")},Now),"DUP_ID");
        Reject(()=>AzV2Packet.Read(a,Binding(Other),Now,Profile),"BINDING");
        f.InterruptCommit=true;Reject(()=>q.Append(new[]{a,c},Now),"COMMIT_INTERRUPTED");
        q=Open(b,f);Require(q.LastSequence==0&&!q.HasPending,"ORPHANS_NOT_SENT");
        f.InterruptCommit=false;q.Append(new[]{a,c},Now);q=Open(b,f);
        Require(q.LastSequence==2&&q.Acked==0&&q.PendingBytes(Now).SequenceEqual(a),"DURABLE_SNAPSHOT");
        Reject(()=>q.VerifyRemote(2),"UNSENT_PREFIX");Reject(()=>q.Ack(Ack(b,c),Now),"ACK_WRONG_PART");
        var remote=new Remote(b);
        var cycle=new AzV2Cycle(q,remote,(_,_)=>false,(_,_,_)=>throw new Blocked("LAB_NO_EXTRACT"),()=>Now);
        try{await cycle.Tick(CancellationToken.None);throw new Blocked("LAB_EXPECTED_RETRY");}catch(Retry){}
        q=Open(b,f);cycle=new AzV2Cycle(q,remote,(_,_)=>false,(_,_,_)=>throw new Blocked("LAB_NO_EXTRACT"),()=>Now);
        await cycle.Tick(CancellationToken.None);await cycle.Tick(CancellationToken.None);
        q=Open(b,f);Require(q.Acked==2&&!q.HasPending,"DURABLE_ACKS");
        var other=Open(Binding(Other),new Files());Require(other.LastSequence==0,"SEPARATE_JOURNALS");
        Require(IndependentStreams.Due(Now,Now.AddHours(-12),IndependentStreams.AzPeriod,false)&&
            !IndependentStreams.Due(Now,Now.AddMinutes(-5),IndependentStreams.AzPeriod,false)&&
            IndependentStreams.Due(Now,Now.AddMinutes(-5),IndependentStreams.CrmPeriod,false)&&
            IndependentStreams.Due(Now,Now,IndependentStreams.AzPeriod,true),"CADENCE");
        using var cancel=new CancellationTokenSource(TimeSpan.FromSeconds(10));
        var blocked=new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var sibling=new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var run=IndependentStreams.Run(new[]{
            new IndependentStreams.Worker(Stream,_=>throw new Blocked("SYNTHETIC"),s=>{if(s=="BLOCKED")blocked.TrySetResult();}),
            new IndependentStreams.Worker(Other,async ct=>{await blocked.Task.WaitAsync(ct);sibling.TrySetResult();return FlowStep.Idle;},_=>{})
        },cancel.Token);
        try{await sibling.Task.WaitAsync(cancel.Token);}finally{cancel.Cancel();await run;}
        // Preserve the original v1 parser and fixture; no real service or
        // SQL/HTTP is started by this test entry point.
        Console.WriteLine("IDENT007_MULTISTREAM_CORE=PASS; MULTIPART=PASS; LOST_ACK=PASS; INDEPENDENCE=PASS; SQL=NONE; HTTP=NONE");
    }
}
