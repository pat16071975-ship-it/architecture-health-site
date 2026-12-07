#if IDENT007_AUTONOMOUS_LAB
using System.Text;
using System.Text.Json;
using System.Security.Cryptography;

internal static class ContextLab
{
    private static void Check(bool value,string name){if(!value)throw new Blocked("LAB_CONTEXT_"+name);}
    private static void Reject(Action action,string name){try{action();}catch(Blocked){return;}throw new Blocked("LAB_CONTEXT_ACCEPTED_"+name);}
    private sealed class Files:IContextDisk
    {
        private readonly Dictionary<string,byte[]> files=new(StringComparer.Ordinal);
        public string[] Names()=>files.Keys.ToArray();
        public byte[]? Read(string name)=>files.TryGetValue(name,out var x)?x.ToArray():null;
        public void Write(string name,byte[] raw,bool replace=false){Check(replace||!files.ContainsKey(name),"FILE_OVERWRITE");files[name]=raw.ToArray();}
        public void Remove(string name)=>files.Remove(name);
    }
    private sealed class Receiver:IContextReceiver
    {
        private ContextHead head=ContextHead.Empty;
        private readonly Dictionary<long,byte[]> accepted=new();
        internal bool LoseFirst=true;
        internal int Retries;
        internal int Count=>accepted.Count;
        public Task<ContextHead> Status(CancellationToken ct)=>Task.FromResult(head);
        public Task<ContextHead> Send(byte[] raw,ContextPage page,ContextHead previous,CancellationToken ct)
        {
            if(accepted.TryGetValue(page.Sequence,out byte[]? old)){Check(old.SequenceEqual(raw),"RETRY_BYTES");Retries++;return Task.FromResult(head);}
            Check(page.Sequence==head.Sequence+1,"REMOTE_SEQUENCE");accepted.Add(page.Sequence,raw.ToArray());
            head=new(page.Sequence,page.Batch,page.Digest,page.Last?page.Sequence:head.Applied);
            if(LoseFirst){LoseFirst=false;throw new Retry("LAB_LOST_ACK");}
            return Task.FromResult(head);
        }
    }
    internal static async Task Run(string path)
    {
        Check(ContextEvidence.Sections().Count==11,"EXACT_PROBE_SECTIONS");
        var c=ContextCatalog.Current;Check(c.Queries.Count==26&&c.Profiles.Values.Sum(p=>p.Kinds.Length)==21,"MANIFEST");
        // Actual Q1-Q6 contract binds source/epoch and zone, not tenant
        // equality between AZ finance and MD CRM. All CRM scope checks stay strict.
        var bp=c.Profiles["Q7"];
        var financial=new Settings("11111111-1111-4111-8111-111111111111",bp.Source,
            "22222222-2222-4222-8222-222222222222",bp.Zone,"synthetic.invalid",15000,
            "PZ","synthetic",new string('a',64),new Uri("https://synthetic.invalid"),720,31,
            64L*1024*1024,16L*1024*1024,new string('b',64),new string('c',64),new byte[32]);
        var old=new CrmRegistration(bp.Text("environment"),bp.Text("organization_id"),bp.Text("clinic_id"),
            bp.Source,bp.Text("source_unit_id"),bp.Zone,new Uri(ContextCatalog.Origin),true,new[]{bp.Branch},Array.Empty<string>());
        string[] oldStreams={"33333333-3333-4333-8333-333333333333"};
        Check(financial.Organization!=old.Organization,"SEPARATE_TENANTS_FIXTURE");
        ContextCredentials.CheckBinding(financial,old,oldStreams,bp);
        Reject(()=>ContextCredentials.CheckBinding(financial,old with{Organization=financial.Organization},oldStreams,bp),"WRONG_CRM_TENANT");
        Reject(()=>ContextCredentials.CheckBinding(financial with{Source=oldStreams[0]},old,oldStreams,bp),"WRONG_FINANCE_SOURCE");
        Reject(()=>ContextCredentials.CheckBinding(financial,old with{Source=oldStreams[0]},oldStreams,bp),"WRONG_CRM_SOURCE");
        Reject(()=>ContextCredentials.CheckBinding(financial,old with{Clinic=oldStreams[0]},oldStreams,bp),"WRONG_CRM_CLINIC");
        Reject(()=>ContextCredentials.CheckBinding(financial,old with{Branches=new[]{"1"}},oldStreams,bp),"WRONG_CRM_BRANCH");
        Reject(()=>ContextCredentials.CheckBinding(financial,old,new[]{bp.Stream},bp),"STREAM_COLLISION");
        Console.WriteLine("CONTEXT_TENANT_NAMESPACES=PASS; CROSS_TENANT_CRM=REJECTED; SOURCE_CLINIC_BRANCH_STREAM_GUARDS=PASS");
        var now=Guard.Utc("2026-12-07T04:00:00Z");
        var zone=Guard.Zone("Asia/Novosibirsk");
        Directory.CreateDirectory(path);
        foreach(var p in c.Profiles.Values)
        {
            var token=Enumerable.Repeat((byte)('a'+(p.Code[1]-'7')),64).ToArray();
            string hash=Guard.Hash(token);byte[] seal=Dpapi.Transform(token,new byte[32],"context-lab/"+p.Stream,true);
            byte[] raw=Dpapi.Transform(seal,new byte[32],"context-lab/"+p.Stream,false);
            Check(raw.SequenceEqual(token),"DPAPI");Crm.Wipe(raw);Crm.Wipe(seal);Crm.Wipe(token);
            File.WriteAllBytes(Path.Combine(path,p.Code+"-registration.json"),JsonSerializer.SerializeToUtf8Bytes(p.Receipt(hash)));
            long seq=1;
            foreach(string k in p.Kinds)
            {
                var q=c.Queries[k];var s=q.Dictionary?ContextScope.Known(q,p,"17"):q.PatientOnly?ContextScope.Patient(q,p,"17","synthetic-revision"):ContextScope.Window(q,p,now.AddMinutes(-5),now);
                var data=q.Fields.ToDictionary(x=>x,x=>(object?)null,StringComparer.Ordinal);
                data["external_pk"]=17;
                if(data.ContainsKey("patient_id"))data["patient_id"]=17;
                if(data.ContainsKey("created_at"))data["created_at"]=new DateTime(2026,12,7,10,30,0);
                if(data.ContainsKey("created_by"))data["created_by"]=71;
                if(data.ContainsKey("comment_text"))data["comment_text"]="Синтетический комментарий\nСтрока 2";
                if(data.ContainsKey("source_version"))data["source_version"]=new byte[]{0,0,0,0,0,0,0,1};
                var row=ContextRows.Normalize(q,s,data,zone);
                Check(row.external_id==k+":17"&&row.source_version==(data.ContainsKey("source_version")?"0000000000000001":null),"NORMALIZE");
                if(data.ContainsKey("created_at"))Check(row.data["created_at"]=="2026-12-07T03:30:00.000000Z","TIMEZONE");
                var pages=ContextPackets.Build(p,q,s,now,seq,new[]{row});
                Check(pages.Count==1,"FIXTURE_PAGES");
                File.WriteAllBytes(Path.Combine(path,p.Code+"-"+k+".json"),pages[0]);Crm.Wipe(pages[0]);seq++;
            }
        }
        var p7=c.Profiles["Q7"];var query=c.Queries["communication_comment"];
        var scope=ContextScope.Window(query,p7,now.AddMinutes(-5),now);
        var fields=query.Fields.ToDictionary(x=>x,x=>(object?)null,StringComparer.Ordinal);
        fields["external_pk"]=1;fields["patient_id"]=17;fields["created_by"]=71;fields["comment_text"]="synthetic";
        var first=ContextRows.Normalize(query,scope,fields,zone);
        var rows=Enumerable.Range(1,501).Select(i=>first with{external_id=query.Kind+":"+i.ToString(Guard.Inv)}).ToArray();
        var pages2=ContextPackets.Build(p7,query,scope,now,1,rows);
        Check(pages2.Count==2&&pages2.All(b=>b.Length<=Guard.MaxPayload),"PAGING");
        Reject(()=>ContextPackets.Build(p7,query,scope with{branch_id="1"},now,1,rows),"CROSS_BRANCH");
        Reject(()=>ContextPackets.Build(p7,query,scope with{provider_id="17"},now,1,rows),"UNVERIFIED_PROVIDER");
        Reject(()=>ContextPackets.Build(p7,query,scope,now,1,new[]{first,first}),"DUPLICATE");
        Check(!c.Profiles["Q9"].Kinds.Contains("patient_admin_context"),"PRIVATE_CONTEXT");
        var disk=new Files();var queue=new ContextQueue(disk,p7);var receiver=new Receiver();
        queue.Stage(scope,now,Guard.Hash(Encoding.UTF8.GetBytes("synthetic")),pages2);
        try{await queue.Flush(receiver,CancellationToken.None);throw new Exception("ACK_LOSS_NOT_SIMULATED");}catch(Retry){}
        Check(queue.Head.Sequence==0&&queue.Pending&&receiver.Count==1,"LOST_ACK_STATE");
        queue=new ContextQueue(disk,p7);
        await queue.Flush(receiver,CancellationToken.None);
        Check(queue.Head.Sequence==2&&queue.Head.Applied==2&&!queue.Pending&&receiver.Count==2&&receiver.Retries==1&&queue.Known().Count()==501&&queue.Poll(scope.Key) is not null,"RESTART_ACK");
        Reject(()=>ContextQueue.VerifyRemote(queue.Head,ContextHead.Empty,null),"REMOTE_REGRESSION");
        foreach(var bytes in pages2)Crm.Wipe(bytes);
        Console.WriteLine("CONTEXT_Q7_Q9=PASS; MANIFEST=26/26; ENABLED_KINDS=21/26; CLOSED_SCOPE=PASS; UTC=PASS; DPAPI=PASS; MULTIPART=PASS; EXACT_RETRY=PASS; RESTART=PASS; REFERENCE_LEDGER=PASS; REAL_SQL=NONE; HTTP_EXTERNAL=NONE; ACTIVATION=NONE");
    }
}
#endif
