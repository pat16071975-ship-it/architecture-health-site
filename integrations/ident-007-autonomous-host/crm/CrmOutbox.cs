// An independently bound, encrypted outbox with a durable contiguous prefix.
// Exact bytes survive until ACK of every page in a round and a durable checkpoint.
// Completed originals/receipts are archived by the MD inbox; local checkpoint
// retains the last exact ACK, prefix and the metadata needed for id_set re-reads.
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Security.Cryptography;

internal interface ICrmFiles
{
    string[] Names();
    byte[] Read(string name);
    void Publish(string name,byte[] bytes,bool replace=false);
    void Remove(string name);
    void EnsureCapacity(long bytes);
}
internal sealed class CrmPrivateFiles:ICrmFiles
{
    private readonly string directory,stream;
    private readonly byte[] binding;
    private readonly Settings finance;
    internal CrmPrivateFiles(CrmBinding b,Settings cfg)
    {
        b.Validate();PrivateStore.AssertService();finance=cfg;stream=b.Stream;
        // Token rotation does not alter the local storage binding.
        binding=SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(new{
            source=b.Source,stream=b.Stream,entity=b.Entity,query=b.QueryHash,registration=b.Registration.Input()}));
        directory=Path.Combine(PrivateStore.State,"crm-"+stream);
        Directory.CreateDirectory(directory);
        PrivateStore.AssertAcl(new DirectoryInfo(directory),true);
    }
    private static bool ValidName(string name)=>Regex.IsMatch(name,
        @"\A(?:checkpoint|round|(?:part|ack)-[0-9a-f]{32}-[0-9]{16}|known-[0-9a-f]{32}-[0-9]{8})\.bin\z");
    private string PathFor(string name)
    {
        Guard.Require(ValidName(name),"CRM_STORE_NAME");
        PrivateStore.AssertAcl(new DirectoryInfo(directory),true);
        return Path.Combine(directory,name);
    }
    public string[] Names()
    {
        PrivateStore.AssertAcl(new DirectoryInfo(directory),true);
        return Directory.EnumerateFileSystemEntries(directory).Select(p=>{
            PrivateStore.AssertAcl(new FileInfo(p),true);string n=Path.GetFileName(p);
            Guard.Require(ValidName(n)||Regex.IsMatch(n,@"\A\.tmp-[0-9a-f]{32}\z"),"CRM_UNKNOWN_QUEUE_FILE");
            return n;
        }).ToArray();
    }
    public byte[] Read(string name)
    {
        byte[] cipher=PrivateStore.Read(PathFor(name),Dpapi.PrivateStoreLimit,true);
        try{return Dpapi.Transform(cipher,binding,"crm/"+stream+"/"+name,false);}
        finally{Crm.Wipe(cipher);}
    }
    public void Publish(string name,byte[] bytes,bool replace=false)
    {
        string path=PathFor(name);
        if(replace&&File.Exists(path)){byte[] old=PrivateStore.Read(path,Dpapi.PrivateStoreLimit,true);Crm.Wipe(old);}
        byte[] cipher=Dpapi.Transform(bytes,binding,"crm/"+stream+"/"+name,true);
        try{PrivateStore.Publish(path,cipher,replace:replace);}
        finally{Crm.Wipe(cipher);}
    }
    public void Remove(string name)
    {
        string path=PathFor(name);
        if(!File.Exists(path))return;
        byte[] verified=PrivateStore.Read(path,Dpapi.PrivateStoreLimit,true);Crm.Wipe(verified);
        File.Delete(path);
    }
    public void EnsureCapacity(long bytes)
    {
        long occupied=Names().Sum(n=>new FileInfo(Path.Combine(directory,n)).Length);
        var drive=new DriveInfo(Path.GetPathRoot(directory)!);
        if(bytes<0||bytes>finance.MaxBytes||occupied>finance.MaxBytes-bytes||
            drive.AvailableFreeSpace<checked(finance.Reserve+bytes))throw new Retry("CRM_QUEUE_CAPACITY");
    }
}
internal sealed class CrmOutbox
{
    private readonly CrmBinding b;
    private readonly ICrmFiles files;
    private readonly object gate=new();
    private const string Checkpoint="checkpoint.bin",Round="round.bin";
    private long prefix,acked;
    private string? lastBatch,lastHash;
    private DateTimeOffset? previousObserved;
    private string? knownStage,stage;
    private CrmPage[] pages=Array.Empty<CrmPage>();
    private readonly Dictionary<string,CrmKnown> known=new(StringComparer.Ordinal);
    private byte[]? lastAck;
    internal long LastSequence=>pages.Length==0?prefix:pages[^1].Sequence;
    internal long Acked=>acked;
    internal bool HasPending=>acked<LastSequence;
    internal DateTimeOffset? LastObserved=>pages.Length==0?previousObserved:pages[^1].Observed;
    internal CrmKnown[] Known(){lock(gate)return known.Values.ToArray();}
    private static string N(long n)=>n.ToString("D16",Guard.Inv);
    private static string Part(string s,long n)=>"part-"+s+"-"+N(n)+".bin";
    private static string AckFile(string s,long n)=>"ack-"+s+"-"+N(n)+".bin";
    private static string KnownFile(string s,int n)=>"known-"+s+"-"+n.ToString("D8",Guard.Inv)+".bin";
    private static string Stage(JsonElement e)
    {string s=Crm.T(e,32);Guard.Require(Regex.IsMatch(s,@"\A[0-9a-f]{32}\z"),"CRM_STAGE");return s;}
    internal CrmOutbox(CrmBinding binding,ICrmFiles store,DateTimeOffset now)
    {
        b=binding;b.Validate();files=store;var names=files.Names().ToHashSet(StringComparer.Ordinal);
        if(names.Contains(Checkpoint))LoadCheckpoint(now,names.Count);
        if(names.Contains(Round))LoadRound(now,names);
        // Only files in an atomically published marker can be sent. Old
        // ciphertext can be reclaimed after the checkpoint proves the prefix.
        // Unpublished staging files never had permission to leave this host.
        CleanupOrphans();
    }
    private void LoadCheckpoint(DateTimeOffset now,int fileCount)
    {
        byte[] raw=files.Read(Checkpoint);
        try
        {
            using var doc=Guard.Parse(raw);Crm.NoDuplicates(doc.RootElement);
            var d=Crm.Fields(doc.RootElement,"sequence last_batch_id last_payload_sha256 observed_at ack_b64 known_stage known_parts known_count");
            prefix=acked=Guard.Int(d,"sequence",1);lastBatch=Guard.Uuid(Crm.T(d["last_batch_id"]));
            lastHash=Crm.T(d["last_payload_sha256"]);Guard.Require(Guard.Hex(lastHash),"CRM_CHECKPOINT_HASH");
            previousObserved=Crm.Time(d["observed_at"]);Guard.Require(previousObserved<=now.AddMinutes(5),"CRM_CHECKPOINT_CLOCK");
            lastAck=Convert.FromBase64String(Crm.T(d["ack_b64"],12000));
            var proof=new CrmPage(lastBatch,prefix,Guid.Empty.ToString("D"),0,true,0,"",previousObserved.Value,lastHash,
                Array.Empty<string>(),Array.Empty<CrmKnown>());
            proof.VerifyAck(lastAck,b,now);
            knownStage=Stage(d["known_stage"]);int count=(int)Guard.Int(d,"known_parts",0,fileCount);
            long expected=Guard.Int(d,"known_count");
            for(int i=0;i<count;i++)
            {
                byte[] buf=files.Read(KnownFile(knownStage,i));
                try
                {
                    using var part=Guard.Parse(buf);
                    Guard.Require(part.RootElement.ValueKind==JsonValueKind.Array&&part.RootElement.GetArrayLength() is >0 and <=500,"CRM_KNOWN_PART");
                    foreach(var item in part.RootElement.EnumerateArray())
                    {
                        var k=Crm.Fields(item,"id branch patient start end");
                        string id=Crm.Id(k["id"]),branch=Crm.Id(k["branch"]);
                        var from=Crm.Time(k["start"]);var to=Crm.Time(k["end"]);
                        string? patient=k["patient"].ValueKind==JsonValueKind.Null?null:Crm.Id(k["patient"]);
                        Guard.Require(b.Registration.Branches.Contains(branch)&&from<to&&
                            (b.Entity=="appointment"?patient is not null:b.Entity=="schedule_block"&&patient is null)&&
                            known.TryAdd(id,new(id,branch,patient,from,to)),"CRM_KNOWN_BINDING");
                    }
                }
                finally{Crm.Wipe(buf);}
            }
            Guard.Require(known.Count==expected,"CRM_KNOWN_COUNT");
        }
        finally{Crm.Wipe(raw);}
    }
    private void LoadRound(DateTimeOffset now,HashSet<string> names)
    {
        byte[] marker=files.Read(Round);long first;int count;string s;
        try
        {
            using var doc=Guard.Parse(marker,8192);
            var m=Crm.Fields(doc.RootElement,"stage first_sequence page_count");
            s=Stage(m["stage"]);first=Guard.Int(m,"first_sequence",1);
            count=(int)Guard.Int(m,"page_count",1,int.MaxValue);
            Guard.Require(checked(first+count-1)<=Guard.MaxSequence,"CRM_ROUND_RANGE");
        }
        finally{Crm.Wipe(marker);}
        long end=checked(first+count-1);
        if(end<=prefix)
        {
            // Checkpoint was committed before interrupted reclamation.
            Guard.Require(end==prefix,"CRM_OLD_ROUND");
            foreach(string name in names.Where(n=>n.StartsWith("part-"+s+"-",StringComparison.Ordinal)||
                n.StartsWith("ack-"+s+"-",StringComparison.Ordinal)))files.Remove(name);
            files.Remove(Round);return;
        }
        Guard.Require(first==prefix+1&&count<=names.Count,"CRM_ROUND_GAP");
        var raw=new List<byte[]>(count);
        try
        {
            for(int i=0;i<count;i++)raw.Add(files.Read(Part(s,first+i)));
            pages=CrmPage.ReadRound(raw,b,now);Guard.Require(pages[0].Sequence==first,"CRM_ROUND_FIRST");
            CheckClock(pages);stage=s;
        }
        finally{foreach(var packet in raw)Crm.Wipe(packet);}
        foreach(var p in pages)
        {
            string ack=AckFile(s,p.Sequence);
            if(!names.Contains(ack))break;
            byte[] receipt=files.Read(ack);
            try{p.VerifyAck(receipt,b,now);ApplyAck(p,receipt);}
            finally{Crm.Wipe(receipt);}
        }
        foreach(string name in names.Where(n=>n.StartsWith("ack-"+s+"-",StringComparison.Ordinal)))
            Guard.Require(pages.Any(p=>p.Sequence<=acked&&AckFile(s,p.Sequence)==name),"CRM_ACK_GAP");
        if(!HasPending)FinishRound(now);
    }
    private void CheckClock(CrmPage[] ps)
    {
        var last=previousObserved;
        foreach(var p in ps)
        {Guard.Require(!last.HasValue||p.Observed>=last.Value,"CRM_OBSERVATION_REGRESSION");last=p.Observed;}
    }
    private void CleanupOrphans()
    {
        foreach(string n in files.Names())
        {
            if(n.StartsWith("known-",StringComparison.Ordinal)&&
                (knownStage is null||!n.StartsWith("known-"+knownStage+"-",StringComparison.Ordinal)))files.Remove(n);
            if(n.StartsWith("part-",StringComparison.Ordinal)&&
                (stage is null||!n.StartsWith("part-"+stage+"-",StringComparison.Ordinal)))files.Remove(n);
            if(n.StartsWith("ack-",StringComparison.Ordinal)&&
                (stage is null||!n.StartsWith("ack-"+stage+"-",StringComparison.Ordinal)))
            {
                // A receipt without the active marker is reclaimable only if
                // its sequence belongs to the durable acknowledged prefix.
                string seq=n.Substring(n.Length-20,16);
                Guard.Require(long.TryParse(seq,out long number)&&number<=prefix,"CRM_ORPHAN_ACK");
                files.Remove(n);
            }
        }
    }
    internal void Append(IReadOnlyList<byte[]> raw,DateTimeOffset now)
    {
        Guard.Require(stage is null&&!HasPending,"CRM_PENDING_FIRST");
        var parsed=CrmPage.ReadRound(raw,b,now);
        Guard.Require(parsed[0].Sequence==prefix+1,"CRM_ROUND_FIRST");CheckClock(parsed);
        int knownCount;lock(gate)knownCount=known.Count;
        long reserve=checked(raw.Sum(x=>(long)x.Length+65536+8192+65536)+65536+
            (knownCount+(long)parsed.Sum(x=>x.Known.Length))*384+65536*((knownCount+(long)parsed.Sum(x=>x.Known.Length))/500+2));
        files.EnsureCapacity(reserve);
        string s=Guid.NewGuid().ToString("N");
        for(int i=0;i<parsed.Length;i++)files.Publish(Part(s,parsed[i].Sequence),raw[i]);
        files.Publish(Round,JsonSerializer.SerializeToUtf8Bytes(new{stage=s,first_sequence=parsed[0].Sequence,page_count=parsed.Length}));
        stage=s;pages=parsed;
    }
    internal byte[] PendingBytes(DateTimeOffset now)
    {
        Guard.Require(HasPending&&stage is not null,"CRM_NO_PENDING");
        var p=pages[checked((int)(acked-prefix))];
        byte[] raw=files.Read(Part(stage!,p.Sequence));
        try{Guard.Require(CrmPage.Read(raw,b,now).Digest==p.Digest,"CRM_PENDING_CHANGED");return raw;}
        catch{Crm.Wipe(raw);throw;}
    }
    internal void VerifyRemote(CrmRemoteStatus status)
    {
        Guard.Require(status.Sequence>=acked&&status.Sequence<=acked+(HasPending?1:0),"CRM_REMOTE_PREFIX_CONFLICT");
        if(status.Sequence>0)
        {
            string? batch=lastBatch,hash=lastHash;
            if(status.Sequence>prefix)
            {
                var p=pages[checked((int)(status.Sequence-prefix-1))];batch=p.Batch;hash=p.Digest;
            }
            Guard.Require(status.LastBatch==batch&&status.LastHash==hash,"CRM_REMOTE_HASH_CONFLICT");
        }
        if(status.Paused)throw new Retry("CRM_RECEIVER_PAUSED");
    }
    private void ApplyAck(CrmPage page,byte[] ack)
    {
        Guard.Require(page.Sequence==acked+1,"CRM_ACK_GAP");acked=page.Sequence;
        lastBatch=page.Batch;lastHash=page.Digest;
        if(lastAck is not null)Crm.Wipe(lastAck);lastAck=ack.ToArray();
        lock(gate)foreach(var k in page.Known)known[k.Id]=k;
    }
    internal void Ack(byte[] raw,DateTimeOffset now)
    {
        Guard.Require(HasPending&&stage is not null,"CRM_NO_PENDING");var p=pages[checked((int)(acked-prefix))];
        p.VerifyAck(raw,b,now);files.Publish(AckFile(stage!,p.Sequence),raw);ApplyAck(p,raw);
        if(!HasPending)FinishRound(now);
    }
    private void FinishRound(DateTimeOffset now)
    {
        Guard.Require(stage is not null&&pages.Length>0&&acked==LastSequence&&lastAck is not null,"CRM_CHECKPOINT_STATE");
        var last=pages[^1];last.VerifyAck(lastAck!,b,now);
        string s=Guid.NewGuid().ToString("N");
        var records=Known().OrderBy(x=>x.Id,StringComparer.Ordinal).ToArray();
        int n=0;
        foreach(var chunk in records.Chunk(500))
        {
            var raw=JsonSerializer.SerializeToUtf8Bytes(chunk.Select(k=>new{id=k.Id,branch=k.Branch,patient=k.Patient,
                start=Crm.Utc(k.Start),end=Crm.Utc(k.End)}).ToArray());
            try
            {
                string name=KnownFile(s,n++);files.Publish(name,raw);
                byte[] back=files.Read(name);
                try{Guard.Require(back.SequenceEqual(raw),"CRM_KNOWN_READBACK");}finally{Crm.Wipe(back);}
            }
            finally{Crm.Wipe(raw);}
        }
        var marker=JsonSerializer.SerializeToUtf8Bytes(new{sequence=acked,last_batch_id=last.Batch,last_payload_sha256=last.Digest,
            observed_at=Crm.Utc(last.Observed),ack_b64=Convert.ToBase64String(lastAck!),known_stage=s,known_parts=n,known_count=records.Length});
        try
        {
            files.Publish(Checkpoint,marker,replace:true);
            byte[] back=files.Read(Checkpoint);
            try{Guard.Require(back.SequenceEqual(marker),"CRM_CHECKPOINT_READBACK");}finally{Crm.Wipe(back);}
        }
        finally{Crm.Wipe(marker);}
        // Never reclaim pending bytes. This marker is durable before deleting
        // any acknowledged packet; interruption at any subsequent deletion
        // is recovered by the checkpoint prefix.
        prefix=acked;previousObserved=last.Observed;knownStage=s;
        string completed=stage!;var done=pages;
        foreach(var p in done){files.Remove(Part(completed,p.Sequence));files.Remove(AckFile(completed,p.Sequence));}
        files.Remove(Round);stage=null;pages=Array.Empty<CrmPage>();CleanupOrphans();
    }
}
