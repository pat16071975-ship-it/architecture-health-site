// Separate append-only outbox. Committed snapshot marker is published only
// after every encrypted part is durable. Orphan staging bytes are never sent.
// No changes to the financial journal, seed or old DPAPI purposes.
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;

internal interface IAzV2Files
{
    string[] Names();
    byte[] Read(string name);
    void Publish(string name,byte[] bytes);
    void EnsureCapacity(long bytes);
}
internal sealed class AzV2PrivateFiles:IAzV2Files
{
    private readonly string directory,stream;
    private readonly byte[] binding;
    private readonly long maxBytes,minFreeBytes;
    internal AzV2PrivateFiles(string directoryPath,AzV2Binding registration,byte[] protectedRegistrationBinding,
        long maxHistoryBytes,long minFree)
    {
        registration.Validate();PrivateStore.AssertService();
        // This directory is provisioned separately, inside the existing
        // protected service state, not the original v1 journal.
        string expected=Path.Combine(PrivateStore.State,"az-v2-"+registration.Stream);
        Guard.Require(directoryPath==expected&&protectedRegistrationBinding.Length==32&&
            maxHistoryBytes>0&&minFree>=0,"V2_STORE_BINDING");
        directory=expected;stream=registration.Stream;binding=protectedRegistrationBinding.ToArray();
        maxBytes=maxHistoryBytes;minFreeBytes=minFree;
        Directory.CreateDirectory(directory);
        PrivateStore.AssertAcl(new DirectoryInfo(directory),true);
    }
    private string PathFor(string name)
    {
        Guard.Require(Regex.IsMatch(name,@"\A(?:commit-[0-9]{16}|ack-[0-9]{16}|part-[0-9a-f]{32}-[0-9]{16})\.bin\z"),
            "V2_STORE_NAME");
        PrivateStore.AssertAcl(new DirectoryInfo(directory),true);
        return Path.Combine(directory,name);
    }
    public string[] Names()
    {
        PrivateStore.AssertAcl(new DirectoryInfo(directory),true);
        return Directory.EnumerateFileSystemEntries(directory).Select(p=>{
            PrivateStore.AssertAcl(new FileInfo(p),true);return Path.GetFileName(p);}).ToArray();
    }
    public byte[] Read(string name)
    {
        byte[] cipher=PrivateStore.Read(PathFor(name),Dpapi.PrivateStoreLimit,true);
        try{return Dpapi.Transform(cipher,binding,"az-v2/"+stream+"/"+name,false);}
        finally{CryptographicOperations.ZeroMemory(cipher);}
    }
    public void Publish(string name,byte[] bytes)
    {
        string path=PathFor(name);
        byte[] cipher=Dpapi.Transform(bytes,binding,"az-v2/"+stream+"/"+name,true);
        try{PrivateStore.Publish(path,cipher);}
        finally{CryptographicOperations.ZeroMemory(cipher);}
    }
    public void EnsureCapacity(long bytes)
    {
        long occupied=Names().Sum(n=>new FileInfo(Path.Combine(directory,n)).Length);
        var drive=new DriveInfo(Path.GetPathRoot(directory)!);
        if(bytes<0||bytes>maxBytes||occupied>maxBytes-bytes||
            drive.AvailableFreeSpace<checked(minFreeBytes+bytes))throw new Retry("V2_QUEUE_CAPACITY");
    }
}
internal sealed class AzV2Outbox
{
    private readonly AzV2Binding binding;
    private readonly IAzV2Files files;
    private readonly Action<JsonElement> validateProfile;
    private readonly Action<IReadOnlyList<byte[]>> validateSnapshot;
    private readonly List<(AzV2Packet Packet,string File)> packets=new();
    private readonly HashSet<string> batchIds=new(StringComparer.Ordinal),snapshotIds=new(StringComparer.Ordinal);
    private long acked;
    internal long LastSequence=>packets.Count;
    internal long Acked=>acked;
    internal bool HasPending=>acked<LastSequence;
    internal AzV2Packet? Last=>packets.Count==0?null:packets[^1].Packet;
    internal AzV2Packet[] History()=>packets.Where(x=>x.Packet.PartIndex==x.Packet.PartCount&&x.Packet.Sequence<=acked).Select(x=>x.Packet).ToArray();
    private static string Seq(long n)=>n.ToString("D16",Guard.Inv);
    private static string Part(string stage,long seq)=>"part-"+stage+"-"+Seq(seq)+".bin";
    private static string Commit(long seq)=>"commit-"+Seq(seq)+".bin";
    private static string AckName(long seq)=>"ack-"+Seq(seq)+".bin";
    internal AzV2Outbox(AzV2Binding registration,IAzV2Files store,DateTimeOffset now,
        Action<JsonElement> profileValidator,Action<IReadOnlyList<byte[]>> snapshotValidator)
    {
        binding=registration;binding.Validate();files=store;validateProfile=profileValidator;validateSnapshot=snapshotValidator;
        var commits=new SortedDictionary<long,string>();var acks=new SortedDictionary<long,string>();
        foreach(string name in files.Names())
        {
            if(Regex.IsMatch(name,@"\A(?:part-[0-9a-f]{32}-[0-9]{16}\.bin|\.tmp-[0-9a-f]{32})\z"))
                continue; // Only referenced committed stages can be sent.
            var m=Regex.Match(name,@"\A(commit|ack)-([0-9]{16})\.bin\z");
            Guard.Require(m.Success,"V2_UNKNOWN_QUEUE_FILE");
            long seq=long.Parse(m.Groups[2].Value,Guard.Inv);
            Guard.Require(seq>0&&seq<=Guard.MaxSequence&&
                (m.Groups[1].Value=="commit"?commits:acks).TryAdd(seq,name),"V2_QUEUE_SEQUENCE");
        }
        foreach(var (seq,name) in commits)
        {
            Guard.Require(seq==LastSequence+1,"V2_COMMIT_GAP");
            byte[] marker=files.Read(name);
            try
            {
                using var doc=Guard.Parse(marker,8192);
                var m=Guard.Object(doc.RootElement,"stage","part_count");
                string stage=Guard.Text(m,"stage");
                Guard.Require(Regex.IsMatch(stage,@"\A[0-9a-f]{32}\z"),"V2_STAGE_ID");
                int n=(int)Guard.Int(m,"part_count",1,int.MaxValue);
                // Limit recovery to existing file count; a corrupt manifest
                // cannot request a huge allocation or unbounded file scan.
                Guard.Require(n<=files.Names().Length,"V2_STAGE_COUNT");
                var raw=new List<byte[]>(n);
                try
                {
                    for(int i=0;i<n;i++)raw.Add(files.Read(Part(stage,checked(seq+i))));
                    var parsed=AzV2Packet.ReadSnapshot(raw,binding,now,validateProfile,validateSnapshot);
                    CheckNew(parsed);Add(parsed,stage);
                }
                finally{foreach(var bytes in raw)CryptographicOperations.ZeroMemory(bytes);}
            }
            finally{CryptographicOperations.ZeroMemory(marker);}
        }
        foreach(var (seq,name) in acks)
        {
            Guard.Require(seq==acked+1&&seq<=LastSequence,"V2_ACK_GAP");
            byte[] raw=files.Read(name);
            try{packets[checked((int)seq-1)].Packet.VerifyAck(raw,binding,now);acked=seq;}
            finally{CryptographicOperations.ZeroMemory(raw);}
        }
        // Only the final committed snapshot may be pending. At most one part
        // is in flight; all parts already belong to a durable immutable image.
        if(HasPending)Guard.Require(packets[checked((int)acked)].Packet.SnapshotId==Last!.SnapshotId,"V2_MULTIPLE_PENDING");
    }
    private void CheckNew(AzV2Packet[] items)
    {
        Guard.Require(items[0].Sequence==LastSequence+1&&!snapshotIds.Contains(items[0].SnapshotId)&&
            items.All(p=>!batchIds.Contains(p.BatchId))&&
            (Last is null||items[0].Observed>=Last.Observed),"V2_SEQUENCE_OR_CLOCK_CONFLICT");
        // During recovery a prefix of old complete snapshots may precede r2.
        // Once the corrected profile has been committed, it cannot downgrade.
        if(binding.RevisionQueryHash is not null&&Last?.QueryHash==binding.ActiveQueryHash)
            Guard.Require(items[0].QueryHash==binding.ActiveQueryHash,"V2_QUERY_DOWNGRADE");
        if(binding.Dataset=="completed_visits_v1"&&binding.RevisionQueryHash==AzV2Binding.VisitKindsR3Query&&
            Last?.QueryHash==AzV2Binding.VisitKindsR2Query)
            Guard.Require(AzV2Binding.IsVisitKindsQuery(items[0].QueryHash),"V2_QUERY_DOWNGRADE");
        if(binding.Dataset=="cash_operations_v1"&&binding.RevisionQueryHash==AzV2Binding.CashLinksR3Query&&
            Last?.QueryHash==AzV2Binding.CashCoreR2Query)
            Guard.Require(AzV2Binding.IsCashCoreQuery(items[0].QueryHash),"V2_QUERY_DOWNGRADE");
    }
    private void Add(AzV2Packet[] items,string stage)
    {
        snapshotIds.Add(items[0].SnapshotId);
        foreach(var p in items)
        {batchIds.Add(p.BatchId);packets.Add((p,Part(stage,p.Sequence)));}
    }
    internal void Append(IReadOnlyList<byte[]> raw,DateTimeOffset now)
    {
        Guard.Require(!HasPending,"V2_PENDING_FIRST");
        var parsed=AzV2Packet.ReadSnapshot(raw,binding,now,validateProfile,validateSnapshot);CheckNew(parsed);
        Guard.Require(parsed[0].QueryHash==binding.ActiveQueryHash,"V2_NEW_QUERY_REVISION");
        // Space for ciphertext overhead, ACKs and durable commit marker.
        long reserve=checked(raw.Sum(x=>(long)x.Length+65536+8192+65536)+65536);
        files.EnsureCapacity(reserve);
        string stage=Guid.NewGuid().ToString("N");
        for(int i=0;i<parsed.Length;i++)files.Publish(Part(stage,parsed[i].Sequence),raw[i]);
        files.Publish(Commit(parsed[0].Sequence),JsonSerializer.SerializeToUtf8Bytes(new{stage,part_count=parsed.Length}));
        Add(parsed,stage);
    }
    internal byte[] PendingBytes(DateTimeOffset now)
    {
        Guard.Require(HasPending,"V2_NO_PENDING");
        var p=packets[checked((int)acked)];
        byte[] raw=files.Read(p.File);
        try
        {
            Guard.Require(AzV2Packet.Read(raw,binding,now,validateProfile).Digest==p.Packet.Digest,"V2_PENDING_CHANGED");
            return raw;
        }
        catch{CryptographicOperations.ZeroMemory(raw);throw;}
    }
    internal void VerifyRemote(long remote)
    {
        // The server may have committed the current part before ACK loss,
        // never a later unsent part.
        Guard.Require(remote>=acked&&remote<=acked+(HasPending?1:0),"V2_REMOTE_PREFIX_CONFLICT");
    }
    internal void Ack(byte[] raw,DateTimeOffset now)
    {
        Guard.Require(HasPending,"V2_NO_PENDING");
        var packet=packets[checked((int)acked)].Packet;packet.VerifyAck(raw,binding,now);
        files.Publish(AckName(packet.Sequence),raw);acked=packet.Sequence;
    }
}
