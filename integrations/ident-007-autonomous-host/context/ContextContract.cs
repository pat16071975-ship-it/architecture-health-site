// AZ-CRM-06-12-A/B. Independent closed context contract. Existing Q1-Q6 are not extended.
using System.Globalization;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

internal sealed record ContextQuery(string Profile,string Kind,string Hash,string[] Fields,string Sql)
{
    internal bool Dictionary=>Kind is "contact_group" or "contact_topic" or "job_type" or "cancel_reason" or "profession" or "direction" or "staff_ref";
    internal bool PatientOnly=>Kind is "patient_admin_context" or "treatment_plan_context" or "treatment_plan_stage" or "treatment_episode_link" or "treatment_service_link";
    internal bool AccountCall=>Kind=="call_ref";
    internal bool AccountChat=>Kind is "chat_ref" or "chat_message_ref" or "message_context";
    internal bool PatientMode=>!Dictionary&&!AccountCall&&Kind is not ("chat_ref" or "chat_message_ref");
}
internal sealed record ContextProfile(string Code,string Entity,string Stream,string Manifest,string[] Kinds,JsonElement Proposal)
{
    internal string Source=>Proposal.GetProperty("source_id").GetString()!;
    internal string Zone=>Proposal.GetProperty("source_timezone").GetString()!;
    internal string Branch=>Proposal.GetProperty("allowed_branch_ids")[0].GetString()!;
    internal string Text(string name)=>Proposal.GetProperty(name).GetString()!;
    internal object Receipt(string tokenHash)
    {
        Guard.Require(Guard.Hex(tokenHash),"CONTEXT_TOKEN_HASH");
        return Proposal.EnumerateObject().ToDictionary(x=>x.Name,x=>x.Name=="credential_sha256"?(object?)tokenHash:x.Value.Clone(),StringComparer.Ordinal);
    }
}
internal sealed class ContextCatalog
{
    internal const string Dataset="md_crm_context_v1";
    internal const string ArchiveHash="4a6988e3d7643ea8ea7184428b012da142fe220109dadac7c012a5a8c4514dda";
    internal const string Origin="https://az.md-mos.ru";
    internal const string Route="/api/ident-bridge/v1/crm/context/v1/";
    internal const int Period=300;
    private static readonly Lazy<ContextCatalog> instance=new(()=>new ContextCatalog());
    internal static ContextCatalog Current=>instance.Value;
    internal readonly Dictionary<string,ContextQuery> Queries=new(StringComparer.Ordinal);
    internal readonly Dictionary<string,ContextProfile> Profiles=new(StringComparer.Ordinal);
    internal readonly string ProbeScript;
    private static byte[] Resource(string name)
    {
        using var s=typeof(ContextCatalog).Assembly.GetManifestResourceStream("ident.context."+name)??throw new Blocked("CONTEXT_RESOURCE");
        using var m=new MemoryStream();s.CopyTo(m);return m.ToArray();
    }
    private ContextCatalog()
    {
        byte[] zip=Convert.FromBase64String(Encoding.ASCII.GetString(Resource("archive")));
        Guard.Require(Guard.Hash(zip)==ArchiveHash,"CONTEXT_ARCHIVE_HASH");
        using var z=new ZipArchive(new MemoryStream(zip,false),ZipArchiveMode.Read);
        Guard.Require(z.Entries.Select(e=>e.FullName).Distinct(StringComparer.Ordinal).Count()==z.Entries.Count,"CONTEXT_ARCHIVE_DUPLICATE");
        byte[] Entry(string name)
        {
            var e=z.GetEntry(name)??throw new Blocked("CONTEXT_ARCHIVE_ENTRY");
            Guard.Require(e.Length>0&&e.Length<=Guard.MaxPayload,"CONTEXT_ARCHIVE_SIZE");
            using var s=e.Open();using var m=new MemoryStream();s.CopyTo(m);return m.ToArray();
        }
        byte[] probe=Entry("Probe-AZ-CRM-06-12-A.ps1");
        Guard.Require(Guard.Hash(probe)=="496e57c81c8361bc7a505154152e34068000770a55f02eade20fdf45beba6c37","CONTEXT_PROBE_HASH");
        ProbeScript=new UTF8Encoding(false,true).GetString(probe).TrimStart('\ufeff');
        using var manifest=Guard.Parse(Resource("manifest"));
        using var map=Guard.Parse(Entry("mapping.json"));
        var mapping=map.RootElement.GetProperty("queries").EnumerateArray().ToDictionary(x=>x.GetProperty("record_kind").GetString()!,StringComparer.Ordinal);
        Crm.NoDuplicates(manifest.RootElement);
        foreach(var x in manifest.RootElement.EnumerateArray())
        {
            var f=Guard.Object(x,"profile","kind","sql_sha256","fields");
            string code=Guard.Text(f,"profile"),kind=Guard.Text(f,"kind"),hash=Guard.Text(f,"sql_sha256");
            Guard.Require(Regex.IsMatch(kind,@"\A[a-z_]+\z")&&(code is "Q7" or "Q8" or "Q9")&&Guard.Hex(hash),"CONTEXT_MANIFEST");
            var fields=f["fields"].EnumerateArray().Select(v=>v.GetString()!).ToArray();
            Guard.Require(fields.Length>0&&fields[0]=="external_pk"&&fields.Distinct(StringComparer.Ordinal).Count()==fields.Length,"CONTEXT_ALIASES");
            Guard.Require(mapping.TryGetValue(kind,out var a)&&a.GetProperty("query_sha256").GetString()==hash&&
                a.GetProperty("profile").GetString()==code&&a.GetProperty("fields").EnumerateObject().Select(v=>v.Name).SequenceEqual(fields)&&
                a.GetProperty("query").GetString()=="sql/"+kind+".sql","CONTEXT_MAPPING");
            byte[] raw=Entry("sql/"+kind+".sql");
            Guard.Require(Guard.Hash(raw)==hash,"CONTEXT_QUERY_HASH");
            string sql=new UTF8Encoding(false,true).GetString(raw);
            Guard.Require(sql.StartsWith("SELECT ",StringComparison.Ordinal)&&sql.EndsWith("\n",StringComparison.Ordinal),"CONTEXT_QUERY_SHAPE");
            Guard.Require(Queries.TryAdd(kind,new(code,kind,hash,fields,sql)),"CONTEXT_DUPLICATE_KIND");
        }
        using var proposal=Guard.Parse(Resource("proposal"));
        Crm.NoDuplicates(proposal.RootElement);
        var root=proposal.RootElement;
        Guard.Require(root.GetProperty("dataset").GetString()==Dataset&&root.GetProperty("archive_sha256").GetString()==ArchiveHash&&
            root.GetProperty("period_seconds").GetInt32()==Period&&root.GetProperty("batches").GetString()==Origin+Route+"batches"&&
            root.GetProperty("status_url").GetString()==Origin+Route+"status","CONTEXT_PROPOSAL");
        var regs=root.GetProperty("registrations").EnumerateArray().ToArray();
        Guard.Require(Queries.Count==26&&mapping.Count==26&&regs.Length==3,"CONTEXT_COUNT");
        for(int i=0;i<regs.Length;i++)
        {
            var r=regs[i];var fields=Guard.Object(r,"contract_version","environment","organization_id","clinic_id","source_id","stream_id","entity_type","source_unit_id","source_timezone","allowed_branch_ids","query_sha256","enabled","enabled_kinds","call_accounts","chat_accounts","whole_registry_context_authorized","credential_sha256");
            string code="Q"+(i+7).ToString(Guard.Inv),entity=Guard.Text(fields,"entity_type"),stream=Guard.Uuid(Guard.Text(fields,"stream_id"));
            string hash=Guard.Text(fields,"query_sha256");
            string actual=Guard.Hash(Encoding.UTF8.GetBytes("AZ-CRM-06-12-A/1\n"+code+"\n"+
                string.Concat(Queries.Values.Where(q=>q.Profile==code).OrderBy(q=>q.Kind,StringComparer.Ordinal).Select(q=>q.Kind+" "+q.Hash+"\n"))));
            string[] kinds=fields["enabled_kinds"].EnumerateArray().Select(x=>x.GetString()!).ToArray();
            Guard.Require(hash==actual&&Guard.Int(fields,"contract_version",1,1)==1&&
                fields["enabled"].ValueKind==JsonValueKind.False&&fields["credential_sha256"].ValueKind==JsonValueKind.Null&&
                fields["whole_registry_context_authorized"].ValueKind==JsonValueKind.False&&
                fields["call_accounts"].GetArrayLength()==0&&fields["chat_accounts"].GetArrayLength()==0&&
                fields["allowed_branch_ids"].GetArrayLength()==1&&Crm.Id(fields["allowed_branch_ids"][0])=="2"&&
                kinds.Distinct(StringComparer.Ordinal).Count()==kinds.Length&&kinds.All(k=>Queries.TryGetValue(k,out var q)&&q.Profile==code)&&
                kinds.All(k=>!Queries[k].AccountCall&&!Queries[k].AccountChat&&k!="patient_admin_context"),"CONTEXT_REGISTRATION");
            string expected=code switch{"Q7"=>"communication_context","Q8"=>"workflow_context",_=>"patient_treatment_context"};
            Guard.Require(entity==expected&&kinds.Length==(code=="Q7"?2:code=="Q8"?8:11),"CONTEXT_ENABLED_KINDS");
            Profiles.Add(code,new(code,entity,stream,hash,kinds,r.Clone()));
        }
        Guard.Require(Profiles.Values.Select(p=>p.Stream).Distinct(StringComparer.Ordinal).Count()==3,"CONTEXT_STREAM_COLLISION");
    }
}
internal sealed record ContextScope(string record_kind,string branch_id,int mode,string? from,string? to,
    string? external_pk,string? patient_id,string? interest_revision,string? provider_id=null,string? channel_uid=null,string? own_phone=null,int? phone_side=null)
{
    private static DateTimeOffset FloorSql(DateTimeOffset utc,TimeZoneInfo zone)
    {
        DateTime local=Crm.Local(utc,zone);
        DateTime rounded=new System.Data.SqlTypes.SqlDateTime(local).Value;
        if(rounded>local)rounded=new System.Data.SqlTypes.SqlDateTime(local.AddMilliseconds(-4)).Value;
        return Crm.LocalToUtc(rounded,zone);
    }
    internal static ContextScope Window(ContextQuery q,ContextProfile p,DateTimeOffset a,DateTimeOffset b)=>
        new(q.Kind,p.Branch,0,Guard.UtcText(FloorSql(a,Guard.Zone(p.Zone))),Guard.UtcText(FloorSql(b,Guard.Zone(p.Zone))),null,null,null);
    internal static ContextScope Known(ContextQuery q,ContextProfile p,string pk)=>new(q.Kind,p.Branch,1,null,null,pk,null,null);
    internal static ContextScope Patient(ContextQuery q,ContextProfile p,string pk,string revision)=>new(q.Kind,p.Branch,2,null,null,null,pk,revision);
    internal string Key=>record_kind+"/"+mode.ToString(Guard.Inv)+"/"+(external_pk??patient_id??"window");
    internal void Validate(ContextProfile p,ContextQuery q,DateTimeOffset asOf)
    {
        Guard.Require(p.Kinds.Contains(q.Kind,StringComparer.Ordinal)&&q.Kind==record_kind&&q.Profile==p.Code&&branch_id==p.Branch&&mode is >=0 and <=2,"CONTEXT_SCOPE");
        Guard.Require(provider_id is null&&channel_uid is null&&own_phone is null&&phone_side is null&&!q.AccountCall&&!q.AccountChat,"CONTEXT_ACCOUNT_NOT_PROVEN");
        Guard.Require((!q.Dictionary||mode==1)&&(!q.PatientOnly||mode==2),"CONTEXT_SCOPE_MODE");
        if(mode==0)
        {
            Guard.Require(from is not null&&to is not null&&external_pk is null&&patient_id is null&&interest_revision is null,"CONTEXT_WINDOW");
            var a=Guard.Utc(from!);var b=Guard.Utc(to!);
            Guard.Require(a<b&&b-a<=TimeSpan.FromDays(31)&&b<=asOf.AddDays(181),"CONTEXT_WINDOW");
        }
        else if(mode==1)
        {Guard.Require(from is null&&to is null&&external_pk is not null&&patient_id is null&&interest_revision is null,"CONTEXT_ID_SCOPE");_=Crm.IntId(external_pk!);}
        else
        {Guard.Require(q.PatientMode&&from is null&&to is null&&external_pk is null&&patient_id is not null&&interest_revision is {Length:>0 and <=128}&&!interest_revision.Any(char.IsControl),"CONTEXT_INTEREST");_=Crm.IntId(patient_id!);}
    }
}
internal sealed record ContextRow(string record_kind,string external_id,string? source_updated_at,string? source_version,
    Dictionary<string,string?> data,string[] unavailable_fields);
internal static class ContextRows
{
    private static readonly HashSet<string> times=new(StringComparer.Ordinal){"requested_start","requested_end","plan_start","plan_end","deadline","valid_from","valid_to"};
    private static readonly HashSet<string> bools=new(StringComparer.Ordinal){"need_call","is_trash","need_reminder","is_active","archived"};
    private static readonly HashSet<string> ids=new(StringComparer.Ordinal){"interaction_staff","communication_staff","created_by","changed_by","inserted_by","booked_by","notified_by","cancelled_by","completed_by","record_added_by","chat_external_pk"};
    private static readonly HashSet<string> uids=new(StringComparer.Ordinal){"provider_event_uid","channel_uid","chat_uid","message_uid"};
    internal static string? Value(string name,object? raw,TimeZoneInfo zone)
    {
        if(raw is null||raw==DBNull.Value)return null;
        if(name.EndsWith("_at",StringComparison.Ordinal)||times.Contains(name))
        {Guard.Require(raw is DateTime,"CONTEXT_TIME_TYPE");return Guard.UtcText(Crm.LocalToUtc((DateTime)raw,zone));}
        if(bools.Contains(name))
        {Guard.Require(raw is bool,"CONTEXT_BOOL_TYPE");return (bool)raw?"1":"0";}
        if(name=="source_version")
        {Guard.Require(raw is byte[] bytes&&bytes.Length==8,"CONTEXT_ROW_VERSION");return Convert.ToHexString((byte[])raw).ToLowerInvariant();}
        Guard.Require(raw is string or byte or short or int or long or decimal or bool,"CONTEXT_SQL_TYPE");
        string s=raw is bool flag?(flag?"1":"0"):Convert.ToString(raw,Guard.Inv)!;
        Guard.Require(!s.Contains('\0')&&s.Length<=Guard.MaxPayload,"CONTEXT_TEXT");
        _=new UTF8Encoding(false,true).GetByteCount(s);
        if(name=="external_pk"||(name.EndsWith("_id",StringComparison.Ordinal)&&name!="messenger_id")||ids.Contains(name))_=Crm.IntId(s);
        if(uids.Contains(name)&&(s.Length==0||s.Length>512||s.Any(char.IsControl)))return null;
        return s;
    }
    internal static ContextRow Normalize(ContextQuery q,ContextScope s,Dictionary<string,object?> raw,TimeZoneInfo zone)
    {
        Guard.Require(raw.Count==q.Fields.Length&&q.Fields.All(raw.ContainsKey),"CONTEXT_RESULT_FIELDS");
        string pk=Value("external_pk",raw["external_pk"],zone)??throw new Blocked("CONTEXT_PK_NULL");
        Guard.Require(s.mode!=1||pk==s.external_pk,"CONTEXT_ROW_SCOPE");
        var d=new Dictionary<string,string?>(StringComparer.Ordinal);var unavailable=new List<string>();
        string? version=null;
        foreach(string f in q.Fields)
        {
            if(f=="external_pk")continue;
            string? v=Value(f,raw[f],zone);
            if(f=="source_version"){version=v;continue;}
            if(q.Kind=="chat_comment"&&f=="chat_external_pk")v=null; // no approved account mapping
            d.Add(f,v);if(v is null)unavailable.Add(f);
        }
        string? changed=d.GetValueOrDefault("changed_at");
        if(changed is null)unavailable.Add("source_updated_at");
        if(version is null)unavailable.Add("source_version");
        if(s.mode==2&&d.TryGetValue("patient_id",out string? patient))Guard.Require(patient==s.patient_id,"CONTEXT_PATIENT_SCOPE");
        return new(q.Kind,q.Kind+":"+pk,changed,version,d,unavailable.Order(StringComparer.Ordinal).ToArray());
    }
}
internal static class ContextPackets
{
    internal static byte[] Encode(ContextProfile p,ContextScope s,DateTimeOffset asOf,long seq,string batch,string snapshot,int index,bool last,long? total,string coverage,IReadOnlyList<ContextRow> rows)=>
        JsonSerializer.SerializeToUtf8Bytes(new{contract_version=1,dataset=ContextCatalog.Dataset,
            environment=p.Text("environment"),organization_id=p.Text("organization_id"),clinic_id=p.Text("clinic_id"),
            source_id=p.Source,stream_id=p.Stream,entity_type=p.Entity,source_unit_id=p.Text("source_unit_id"),
            source_timezone=p.Zone,query_sha256=p.Manifest,sequence=seq,batch_id=batch,as_of_at=Guard.UtcText(asOf),
            snapshot=new{id=snapshot,page_index=index,is_last=last,expected_total_records=total,coverage},scope=s,records=rows});
    internal static List<byte[]> Build(ContextProfile p,ContextQuery q,ContextScope s,DateTimeOffset asOf,long first,IReadOnlyList<ContextRow> rows)
    {
        s.Validate(p,q,asOf);
        Guard.Require(first>=1&&first<=Guard.MaxSequence&&rows.Select(x=>x.external_id).Distinct(StringComparer.Ordinal).Count()==rows.Count&&
            rows.All(x=>x.record_kind==q.Kind)&&(s.mode!=1||rows.Count<=1),"CONTEXT_PACKET_ROWS");
        string snap=Crm.Uuid();var result=new List<byte[]>();int offset=0;
        do
        {
            string batch=Crm.Uuid();long seq=checked(first+result.Count);
            Guard.Require(seq<=Guard.MaxSequence,"CONTEXT_SEQUENCE_LIMIT");
            int count=Math.Min(500,rows.Count-offset);
            byte[] bytes;
            for(;;)
            {
                bool last=offset+count==rows.Count;
                bytes=Encode(p,s,asOf,seq,batch,snap,result.Count,last,last?rows.Count:null,"complete_scope",rows.Skip(offset).Take(count).ToArray());
                if(bytes.Length<=Guard.MaxPayload)break;
                Crm.Wipe(bytes);
                Guard.Require(count>1,"CONTEXT_ROW_TOO_LARGE");count=Math.Max(1,count/2);
            }
            result.Add(bytes);offset+=count;
        }while(offset<rows.Count);
        return result;
    }
}
internal static class ContextCredentials
{
    private static string PathFor(ContextProfile p)=>Path.Combine(PrivateStore.Root,"ident007.context-"+p.Stream+".registration.bin");
    internal static string Marker(ContextProfile p)=>Path.Combine(PrivateStore.Root,"ident007.context-"+p.Stream+".delivery.bin");
    private static string Purpose(ContextProfile p)=>"context-registration/"+p.Stream+"/"+p.Manifest;
    internal static bool Active(ContextProfile p)=>File.Exists(Marker(p))||Directory.Exists(Marker(p));
    internal static void Check(Settings cfg,CrmCredentials legacy,ContextProfile p)
        =>CheckBinding(cfg,legacy.Registration,legacy.Bindings.Values.Select(x=>x.Stream),p);
    internal static void CheckBinding(Settings cfg,CrmRegistration r,IEnumerable<string> legacyStreams,ContextProfile p)
    {
        // Finance and MD CRM are independent tenant namespaces. The original
        // Q1-Q6 contract binds source/epoch and zone to the financial identity,
        // not the finance organization ID to the CRM organization ID.
        // Authenticate the CRM tenant strictly against its own sealed binding.
        Guard.Require(p.Source==cfg.Source,"CONTEXT_FINANCE_SOURCE");
        Guard.Require(p.Source==r.Source,"CONTEXT_CRM_SOURCE");
        Guard.Require(p.Zone==cfg.ZoneName,"CONTEXT_FINANCE_ZONE");
        Guard.Require(p.Zone==r.ZoneName,"CONTEXT_CRM_ZONE");
        Guard.Require(p.Text("organization_id")==r.Organization,"CONTEXT_CRM_ORGANIZATION");
        Guard.Require(p.Text("clinic_id")==r.Clinic,"CONTEXT_CRM_CLINIC");
        Guard.Require(p.Text("environment")==r.Environment,"CONTEXT_CRM_ENVIRONMENT");
        Guard.Require(p.Text("source_unit_id")==r.Unit,"CONTEXT_CRM_UNIT");
        Guard.Require(r.Origin.GetLeftPart(UriPartial.Authority)==ContextCatalog.Origin,"CONTEXT_CRM_ORIGIN");
        Guard.Require(r.Branches.SequenceEqual(new[]{p.Branch}),"CONTEXT_CRM_BRANCH");
        Guard.Require(cfg.Database=="PZ","CONTEXT_SQL_DATABASE");
        Guard.Require(p.Stream!=cfg.Stream&&!legacyStreams.Contains(p.Stream,StringComparer.Ordinal),"CONTEXT_STREAM_COLLISION");
    }
    internal static byte[] Read(Settings cfg,ContextProfile p)
    {
        byte[] cipher=PrivateStore.Read(PathFor(p),Dpapi.PrivateStoreLimit,false),raw=Array.Empty<byte>();
        try
        {
            raw=Dpapi.Transform(cipher,cfg.Binding,Purpose(p),false);
            Guard.Require(raw.Length==64&&Guard.Hex(Encoding.ASCII.GetString(raw))&&raw.All(x=>x is >=(byte)'0' and <=(byte)'9' or >=(byte)'a' and <=(byte)'f'),"CONTEXT_CREDENTIAL");
            var result=raw;raw=Array.Empty<byte>();return result;
        }
        finally{Crm.Wipe(cipher);Crm.Wipe(raw);}
    }
    internal static byte[] Seal(Settings cfg,ContextProfile p)
    {byte[] cipher=PrivateStore.Read(PathFor(p),Dpapi.PrivateStoreLimit,false);try{return SHA256.HashData(cipher);}finally{Crm.Wipe(cipher);}}
    internal static void Prepare(Settings cfg)
    {
        PrivateStore.AssertAdmin();
        using var legacy=CrmCredentials.OpenActive(cfg);
        var profiles=ContextCatalog.Current.Profiles.Values.OrderBy(p=>p.Code,StringComparer.Ordinal).ToArray();
        var hashes=legacy.Bindings.Values.Select(b=>b.TokenHash).Append(cfg.TokenHash).ToHashSet(StringComparer.Ordinal);
        foreach(var p in profiles){Check(cfg,legacy,p);Guard.Require(!Active(p),"CONTEXT_ALREADY_ACTIVE");}
        var receipts=new List<object>();
        foreach(var p in profiles)
        {
            if(!File.Exists(PathFor(p)))
            {
                Guard.Require(!Directory.Exists(PathFor(p)),"CONTEXT_REGISTRATION_PATH");
                byte[] secret=RandomNumberGenerator.GetBytes(32),raw=Array.Empty<byte>(),cipher=Array.Empty<byte>();
                try
                {
                    raw=Encoding.ASCII.GetBytes(Convert.ToHexString(secret).ToLowerInvariant());
                    cipher=Dpapi.Transform(raw,cfg.Binding,Purpose(p),true);
                    PrivateStore.Publish(PathFor(p),cipher,adminOwner:true);
                }
                finally{Crm.Wipe(secret);Crm.Wipe(raw);Crm.Wipe(cipher);}
            }
            byte[] token=Read(cfg,p);
            try{string hash=Guard.Hash(token);Guard.Require(hashes.Add(hash),"CONTEXT_TOKEN_COLLISION");receipts.Add(p.Receipt(hash));}
            finally{Crm.Wipe(token);}
        }
        Console.WriteLine(JsonSerializer.Serialize(new{dataset=ContextCatalog.Dataset,registrations=receipts}));
        Console.WriteLine("CONTEXT_REGISTRATION=READY; STREAMS=3; ENABLED=FALSE; TOKEN_PLAINTEXT=NONE; SQL=NONE; HTTP=NONE; LEGACY_REGISTRATION=UNCHANGED; SERVICE_CHANGES=NONE");
    }
}
