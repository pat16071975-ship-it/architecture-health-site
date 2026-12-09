// CRM v1.1 wire and registered scope, independent of financial v1.
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Globalization;
using System.Security.Cryptography;

internal static class Crm
{
    internal const string Dataset="md_crm_v1";
    internal const int Limit=512*1024, MaxRecords=500, PeriodMinutes=5;
    internal static readonly string[] Entities={"patient_index","patient_details","practitioner","work_interval","schedule_block","appointment"};
    internal static int EntityIndex(string name)
    {int i=Array.IndexOf(Entities,name);Guard.Require(i>=0,"CRM_ENTITY");return i;}
    internal static Dictionary<string,object?> Obj(params (string Key,object? Value)[] items)
        =>items.ToDictionary(x=>x.Key,x=>x.Value,StringComparer.Ordinal);
    internal static JsonElement Json(object value)=>JsonSerializer.SerializeToElement(value);
    internal static string T(JsonElement e,int max=128,bool empty=false)
    {
        Guard.Require(e.ValueKind==JsonValueKind.String,"CRM_STRING");
        string s=e.GetString()!;
        Guard.Require(s.Length<=max&&(empty||!string.IsNullOrWhiteSpace(s))&&!s.Any(char.IsControl),"CRM_STRING");
        return s;
    }
    internal static string Id(JsonElement e)
    {
        string s=T(e);Guard.Require(int.TryParse(s,NumberStyles.AllowLeadingSign,Guard.Inv,out int n)&&
            n.ToString(Guard.Inv)==s,"CRM_PK");return s;
    }
    internal static string Id(int n)=>n.ToString(Guard.Inv);
    internal static int IntId(string s)
    {Guard.Require(int.TryParse(s,NumberStyles.AllowLeadingSign,Guard.Inv,out int i)&&Id(i)==s,"CRM_PK");return i;}
    internal static bool Bool(JsonElement e)
    {Guard.Require(e.ValueKind is JsonValueKind.True or JsonValueKind.False,"CRM_BOOLEAN");return e.GetBoolean();}
    internal static string[] Ids(JsonElement e,int max=int.MaxValue,bool nonempty=false)
    {
        Guard.Require(e.ValueKind==JsonValueKind.Array&&e.GetArrayLength()<=max&&
            (!nonempty||e.GetArrayLength()>0),"CRM_ID_LIST");
        var ids=e.EnumerateArray().Select(Id).ToArray();
        Guard.Require(ids.Distinct(StringComparer.Ordinal).Count()==ids.Length,"CRM_DUPLICATE_ID");return ids;
    }
    internal static void Null(JsonElement e)=>Guard.Require(e.ValueKind==JsonValueKind.Null,"CRM_NULL");
    internal static void Enum(JsonElement e,params string[] values)
        =>Guard.Require(values.Contains(T(e),StringComparer.Ordinal),"CRM_ENUM");
    internal static void NoDuplicates(JsonElement e)
    {
        if(e.ValueKind==JsonValueKind.Object)
        {
            var set=new HashSet<string>(StringComparer.Ordinal);
            foreach(var p in e.EnumerateObject()){Guard.Require(set.Add(p.Name),"CRM_DUPLICATE_KEY");NoDuplicates(p.Value);}
        }
        else if(e.ValueKind==JsonValueKind.Array)foreach(var x in e.EnumerateArray())NoDuplicates(x);
    }
    internal static Dictionary<string,JsonElement> Fields(JsonElement e,string required,string optional="")
    {
        Guard.Require(e.ValueKind==JsonValueKind.Object,"CRM_OBJECT");
        var d=new Dictionary<string,JsonElement>(StringComparer.Ordinal);
        var req=required.Split(' ',StringSplitOptions.RemoveEmptyEntries);
        var allowed=req.Concat(optional.Split(' ',StringSplitOptions.RemoveEmptyEntries)).ToHashSet(StringComparer.Ordinal);
        foreach(var p in e.EnumerateObject())
            Guard.Require(allowed.Contains(p.Name)&&d.TryAdd(p.Name,p.Value),"CRM_FIELDS");
        Guard.Require(req.All(d.ContainsKey),"CRM_REQUIRED");return d;
    }
    internal static DateTimeOffset Time(JsonElement e)=>Guard.Utc(T(e,40));
    internal static DateOnly Date(JsonElement e)=>Guard.Date(T(e,10));
    internal static string Utc(DateTimeOffset t)=>Guard.UtcText(t);
    internal static string Day(DateOnly d)=>Guard.Day(d);
    internal static DateTimeOffset LocalToUtc(DateTime t,TimeZoneInfo zone)
    {
        t=DateTime.SpecifyKind(t,DateTimeKind.Unspecified);
        Guard.Require(!zone.IsInvalidTime(t)&&!zone.IsAmbiguousTime(t),"CRM_LOCAL_TIME");
        var utc=TimeZoneInfo.ConvertTimeToUtc(t,zone);
        return new DateTimeOffset(utc.AddTicks(-(utc.Ticks%10)),TimeSpan.Zero);
    }
    internal static string LocalMidnight(DateOnly d,TimeZoneInfo zone)=>Utc(LocalToUtc(d.ToDateTime(TimeOnly.MinValue),zone));
    internal static DateTime Local(DateTimeOffset t,TimeZoneInfo zone)=>TimeZoneInfo.ConvertTime(t,zone).DateTime;
    internal static string Hash(byte[] b)=>Guard.Hash(b);
    internal static string Uuid()=>Guid.NewGuid().ToString("D");
    internal static void Wipe(byte[] b)=>CryptographicOperations.ZeroMemory(b);
}

internal sealed record CrmRegistration(string Environment,string Organization,string Clinic,string Source,
    string Unit,string ZoneName,Uri Origin,bool WholeRegistry,string[] Branches,string[] Staff)
{
    internal TimeZoneInfo Zone=>Guard.Zone(ZoneName);
    internal static CrmRegistration Read(JsonElement e,Settings finance)
    {
        var d=Crm.Fields(e,"environment organization_id clinic_id source_id source_unit_id source_timezone https_origin whole_patient_registry_authorized allowed_branch_ids allowed_practitioner_ids");
        string T(string k)=>Crm.T(d[k],255);
        var org=Guard.Uuid(T("organization_id"));var clinic=Guard.Uuid(T("clinic_id"));var source=Guard.Uuid(T("source_id"));
        Guard.Require(source==finance.Source&&T("source_timezone")==finance.ZoneName,"CRM_SOURCE_BINDING");
        var env=Crm.T(d["environment"]);var unit=Crm.T(d["source_unit_id"]);
        var origin=new Uri(T("https_origin"),UriKind.Absolute);
        Guard.Require(origin.Scheme=="https"&&origin.Port==443&&origin.UserInfo==""&&origin.AbsolutePath=="/"&&
            origin.Query==""&&origin.Fragment==""&&origin.HostNameType==UriHostNameType.Dns&&origin.IdnHost.Contains('.')&&
            origin.GetLeftPart(UriPartial.Authority)==T("https_origin")&&origin!=finance.Origin,"CRM_ORIGIN");
        // Scope is a server registration input, never a guess from an encounter.
        var branches=Crm.Ids(d["allowed_branch_ids"],int.MaxValue,true).Order(StringComparer.Ordinal).ToArray();
        var staff=Crm.Ids(d["allowed_practitioner_ids"]).Order(StringComparer.Ordinal).ToArray();
        return new(env,org,clinic,source,unit,finance.ZoneName,origin,Crm.Bool(d["whole_patient_registry_authorized"]),branches,staff);
    }
    internal object Input()=>Crm.Obj(("environment",Environment),("organization_id",Organization),("clinic_id",Clinic),
        ("source_id",Source),("source_unit_id",Unit),("source_timezone",ZoneName),
        ("https_origin",Origin.GetLeftPart(UriPartial.Authority)),("whole_patient_registry_authorized",WholeRegistry),
        ("allowed_branch_ids",Branches),("allowed_practitioner_ids",Staff));
}

internal sealed record CrmBinding(CrmRegistration Registration,string Entity,string Stream,string QueryHash,string TokenHash)
{
    internal string Source=>Registration.Source;
    internal string Zone=>Registration.ZoneName;
    internal void Validate()
    {
        Crm.EntityIndex(Entity);Guard.Uuid(Source);Guard.Uuid(Stream);Guard.Zone(Zone);
        Guard.Require(Guard.Hex(QueryHash)&&Guard.Hex(TokenHash),"CRM_BINDING");
    }
}
internal sealed record CrmInterest(string Revision,string[] Patients,string GeneratedAt);
internal sealed record CrmInterestPage(string Revision,string[] Patients,string? Next,bool Complete,string GeneratedAt)
{
    internal static CrmInterestPage Parse(byte[] raw,CrmBinding b,DateTimeOffset now)
    {
        using var doc=Guard.Parse(raw);Crm.NoDuplicates(doc.RootElement);
        var d=Crm.Fields(doc.RootElement,"contract_version dataset source_id revision patient_external_ids next_cursor complete generated_at");
        Guard.Require(b.Entity=="patient_details"&&Guard.Int(d,"contract_version",1,1)==1&&Crm.T(d["dataset"])==Crm.Dataset&&
            Crm.T(d["source_id"])==b.Source,"CRM_INTEREST_BINDING");
        string rev=Crm.T(d["revision"]);var ids=Crm.Ids(d["patient_external_ids"],500);
        string? cursor=d["next_cursor"].ValueKind==JsonValueKind.Null?null:Crm.T(d["next_cursor"],512);
        bool complete=Crm.Bool(d["complete"]);Guard.Require(complete==(cursor is null),"CRM_INTEREST_CURSOR");
        string at=Crm.T(d["generated_at"],40);Guard.Require(Guard.Utc(at)<=now.AddMinutes(5),"CRM_INTEREST_TIME");
        return new(rev,ids,cursor,complete,at);
    }
}
internal sealed record CrmSelection(JsonElement Value)
{
    internal string Kind=>Value.GetProperty("kind").GetString()!;
    internal static CrmSelection Make(params (string,object?)[] fields)=>new(Crm.Json(Crm.Obj(fields)));
    internal static CrmSelection All()=>Make(("kind","all"));
    internal static CrmSelection DateWindow(DateOnly from,DateOnly to)=>Make(("kind","date_window"),
        ("date_from",Crm.Day(from)),("date_to_exclusive",Crm.Day(to)));
    internal static CrmSelection TimeWindow(string from,string to)=>Make(("kind","time_window"),("from",from),("to_exclusive",to));
    internal static CrmSelection Patients(CrmInterest i,string? from,string asOf,bool future)=>Make(("kind","patient_set"),
        ("interest_revision",i.Revision),("history_from",from),("history_to_exclusive",asOf),("include_all_future",future));
    internal static CrmSelection Known(string[] ids)=>Make(("kind","id_set"),("external_ids",ids));
    internal static CrmSelection Practitioners(CrmInterest i,DateOnly day,TimeZoneInfo z)=>Make(("kind","practitioner_scope"),
        ("work_date_from",Crm.Day(day.AddDays(-7))),("work_date_to_exclusive",Crm.Day(day.AddDays(181))),
        ("observed_from",Crm.LocalMidnight(day.AddDays(-30),z)),("observed_to_exclusive",Crm.LocalMidnight(day.AddDays(181),z)),
        ("interest_revision",i.Revision));
    internal void Validate(CrmBinding b,DateTimeOffset asOf)
    {
        var kind=Kind;string entity=b.Entity;
        DateOnly day=Guard.LocalDay(asOf,b.Registration.Zone);
        string Midnight(int n)=>Crm.LocalMidnight(day.AddDays(n),b.Registration.Zone);
        Dictionary<string,JsonElement> d;
        switch(kind)
        {
            case "all":
                Crm.Fields(Value,"kind");
                Guard.Require(entity=="patient_index"&&b.Registration.WholeRegistry,"CRM_ALL_SCOPE");break;
            case "date_window":
                d=Crm.Fields(Value,"kind date_from date_to_exclusive");
                Guard.Require(entity=="work_interval"&&Crm.Date(d["date_from"])==day.AddDays(-7)&&
                    Crm.Date(d["date_to_exclusive"])==day.AddDays(181),"CRM_DATE_WINDOW");break;
            case "time_window":
                d=Crm.Fields(Value,"kind from to_exclusive");
                Guard.Require(entity is "schedule_block" or "appointment","CRM_TIME_SCOPE");
                Guard.Require(Crm.Time(d["from"])==Guard.Utc(Midnight(entity=="schedule_block"?-7:-30))&&
                    Crm.Time(d["to_exclusive"])==Guard.Utc(Midnight(181)),"CRM_TIME_WINDOW");break;
            case "patient_set":
                d=Crm.Fields(Value,"kind interest_revision history_from history_to_exclusive include_all_future");
                _=Crm.T(d["interest_revision"]);
                Guard.Require(Crm.Time(d["history_to_exclusive"])==asOf,"CRM_INTEREST_ASOF");
                if(entity=="patient_details"){Crm.Null(d["history_from"]);Guard.Require(!Crm.Bool(d["include_all_future"]),"CRM_PATIENT_SCOPE");}
                else Guard.Require(entity=="appointment"&&Crm.Bool(d["include_all_future"])&&
                    Crm.Time(d["history_from"])==Guard.Utc(Midnight(-365)),"CRM_PATIENT_SCOPE");
                break;
            case "id_set":
                d=Crm.Fields(Value,"kind external_ids");
                Guard.Require(entity is "schedule_block" or "appointment","CRM_ID_SCOPE");Crm.Ids(d["external_ids"],500,true);break;
            case "practitioner_scope":
                d=Crm.Fields(Value,"kind work_date_from work_date_to_exclusive observed_from observed_to_exclusive interest_revision");
                Guard.Require(entity=="practitioner"&&Crm.Date(d["work_date_from"])==day.AddDays(-7)&&
                    Crm.Date(d["work_date_to_exclusive"])==day.AddDays(181)&&Crm.Time(d["observed_from"])==Guard.Utc(Midnight(-30))&&
                    Crm.Time(d["observed_to_exclusive"])==Guard.Utc(Midnight(181)),"CRM_PRACTITIONER_SCOPE");
                _=Crm.T(d["interest_revision"]);break;
            default:throw new Blocked("CRM_SELECTION");
        }
    }
}

internal sealed record CrmSnapshot(string Entity,CrmSelection Selection,string Started,string AsOf,string Observed,
    bool Complete,IReadOnlyList<Dictionary<string,object?>> Records,string? QueryRevision=null);
internal sealed record CrmKnown(string Id,string Branch,string? Patient,DateTimeOffset Start,DateTimeOffset End);
internal sealed record CrmPage(string Batch,long Sequence,string Snapshot,int Index,bool Last,long? Total,
    string Shared,DateTimeOffset Observed,string Digest,string[] Ids,CrmKnown[] Known)
{
    internal static CrmPage Read(byte[] raw,CrmBinding b,DateTimeOffset now)
    {
        b.Validate();using var doc=Guard.Parse(raw);Crm.NoDuplicates(doc.RootElement);
        var d=Crm.Fields(doc.RootElement,"contract_version dataset entity_type source_id stream_id batch_id sequence source_timezone query_started_at as_of_at observed_at query_sha256 scope extraction snapshot records");
        string T(string k)=>Crm.T(d[k]);
        Guard.Require(Guard.Int(d,"contract_version",1,1)==1&&T("dataset")==Crm.Dataset&&T("entity_type")==b.Entity&&
            T("source_id")==b.Source&&T("stream_id")==b.Stream&&T("source_timezone")==b.Zone&&CrmProfiles.Accepts(b,T("query_sha256")),"CRM_PACKET_BINDING");
        var start=Crm.Time(d["query_started_at"]);var asOf=Crm.Time(d["as_of_at"]);var observed=Crm.Time(d["observed_at"]);
        Guard.Require(start<=asOf&&asOf<=observed&&observed<=now.AddMinutes(5),"CRM_OBSERVATION");
        var scope=Crm.Fields(d["scope"],"source_unit_id branch_external_ids selection");
        Guard.Require(Crm.T(scope["source_unit_id"])==b.Registration.Unit,"CRM_UNIT");
        var branches=Crm.Ids(scope["branch_external_ids"]);
        Guard.Require(branches.SequenceEqual(b.Registration.Branches),"CRM_BRANCH_BINDING");
        var selection=new CrmSelection(scope["selection"]);selection.Validate(b,asOf);
        var ex=Crm.Fields(d["extraction"],"mode cursor_from cursor_to");
        Crm.Enum(ex["mode"],"snapshot");Crm.Null(ex["cursor_from"]);Crm.Null(ex["cursor_to"]);
        var snap=Crm.Fields(d["snapshot"],"id page_index is_last expected_total_records coverage");
        int idx=(int)Guard.Int(snap,"page_index",0,int.MaxValue);bool last=Crm.Bool(snap["is_last"]);
        long? total=last?Guard.Int(snap,"expected_total_records"):null;
        if(!last)Crm.Null(snap["expected_total_records"]);
        Crm.Enum(snap["coverage"],"complete_scope","partial_scope");
        var records=d["records"];
        Guard.Require(records.ValueKind==JsonValueKind.Array&&records.GetArrayLength()<=Crm.MaxRecords&&
            (records.GetArrayLength()>0||(last&&idx==0&&total==0)),"CRM_PAGE_RECORDS");
        var ids=new HashSet<string>(StringComparer.Ordinal);var known=new List<CrmKnown>();
        foreach(var row in records.EnumerateArray())
        {
            string id=CrmRows.Validate(b,row,selection,asOf);
            if(b.Entity=="appointment")CrmRows.ValidateVisitEvidence(row,id,asOf,T("query_sha256")==CrmProfiles.VisitEvidenceR2Hash);
            Guard.Require(ids.Add(id),"CRM_DUPLICATE_RECORD");
            if(b.Entity is "schedule_block" or "appointment")
            {
                var data=row.GetProperty("data");
                known.Add(new(id,Crm.Id(data.GetProperty("branch_external_id")),
                    b.Entity=="appointment"?Crm.Id(data.GetProperty("patient_external_id")):null,
                    Crm.Time(data.GetProperty("starts_at")),Crm.Time(data.GetProperty("ends_at"))));
            }
        }
        string shared=string.Join("\n",new[]{"dataset","entity_type","source_id","stream_id","source_timezone","query_started_at",
            "as_of_at","observed_at","query_sha256","scope","extraction"}.Select(k=>d[k].GetRawText())
            .Concat(new[]{snap["id"].GetRawText(),snap["coverage"].GetRawText()}));
        return new(Guard.Uuid(T("batch_id")),Guard.Int(d,"sequence",1),Guard.Uuid(Crm.T(snap["id"])),idx,last,total,shared,
            observed,Crm.Hash(raw),ids.ToArray(),known.ToArray());
    }
    internal static CrmPage[] ReadRound(IReadOnlyList<byte[]> raw,CrmBinding b,DateTimeOffset now)
    {
        Guard.Require(raw.Count>0,"CRM_EMPTY_ROUND");var pages=raw.Select(x=>Read(x,b,now)).ToArray();
        var batches=new HashSet<string>();var snapshots=new HashSet<string>();
        var ids=new HashSet<string>();CrmPage? first=null;long count=0;int index=0;
        for(int i=0;i<pages.Length;i++)
        {
            var p=pages[i];
            Guard.Require(p.Sequence==checked(pages[0].Sequence+i)&&batches.Add(p.Batch),"CRM_ROUND_SEQUENCE");
            if(first is null)
            {first=p;Guard.Require(snapshots.Add(p.Snapshot),"CRM_SNAPSHOT_REUSE");ids.Clear();count=0;index=0;}
            Guard.Require(p.Shared==first.Shared&&p.Index==index++&&p.Ids.All(ids.Add),"CRM_SNAPSHOT_CONFLICT");
            count=checked(count+p.Ids.Length);
            if(p.Last){Guard.Require(p.Total==count,"CRM_SNAPSHOT_TOTAL");first=null;}
        }
        Guard.Require(first is null,"CRM_SNAPSHOT_INCOMPLETE");return pages;
    }
    internal void VerifyAck(byte[] raw,CrmBinding b,DateTimeOffset now)
    {
        using var doc=Guard.Parse(raw,8192);
        var a=Crm.Fields(doc.RootElement,"contract_version dataset entity_type source_id stream_id batch_id sequence payload_sha256 accepted_at status");
        string T(string k)=>Crm.T(a[k]);
        Guard.Require(Guard.Int(a,"contract_version",1,1)==1&&T("dataset")==Crm.Dataset&&T("entity_type")==b.Entity&&
            T("source_id")==b.Source&&T("stream_id")==b.Stream&&T("batch_id")==Batch&&Guard.Int(a,"sequence",1)==Sequence&&
            T("payload_sha256")==Digest&&T("status") is "accepted" or "already_accepted","CRM_ACK_MISMATCH");
        Guard.Require(Crm.Time(a["accepted_at"])<=now.AddMinutes(5),"CRM_ACK_TIME");
    }
}
internal sealed record CrmRemoteStatus(long Sequence,string? LastBatch,string? LastHash,bool Paused,
    long Applied,string Projection,string? Error)
{
    internal static CrmRemoteStatus Parse(byte[] raw,CrmBinding b,DateTimeOffset now)
    {
        using var doc=Guard.Parse(raw,8192);
        var d=Crm.Fields(doc.RootElement,"contract_version dataset entity_type source_id stream_id status accepted_batches max_sequence last_batch_id last_payload_sha256 last_accepted_at last_applied_sequence projection_state last_error_code");
        string T(string k)=>Crm.T(d[k]);
        Guard.Require(Guard.Int(d,"contract_version",1,1)==1&&T("dataset")==Crm.Dataset&&T("entity_type")==b.Entity&&
            T("source_id")==b.Source&&T("stream_id")==b.Stream,"CRM_STATUS_BINDING");
        Crm.Enum(d["status"],"ready","paused");
        long count=Guard.Int(d,"accepted_batches");Guard.Require(Guard.Int(d,"max_sequence")==count,"CRM_STATUS_SEQUENCE");
        long applied=Guard.Int(d,"last_applied_sequence",0,count);
        Crm.Enum(d["projection_state"],"not_started","current","pending","error");
        string? batch=null,hash=null;
        if(count==0)
        {
            Crm.Null(d["last_batch_id"]);Crm.Null(d["last_payload_sha256"]);Crm.Null(d["last_accepted_at"]);
            Guard.Require(applied==0&&T("projection_state")=="not_started","CRM_STATUS_EMPTY");
        }
        else
        {
            batch=Guard.Uuid(T("last_batch_id"));hash=T("last_payload_sha256");
            Guard.Require(Guard.Hex(hash)&&Crm.Time(d["last_accepted_at"])<=now.AddMinutes(5),"CRM_STATUS_LAST");
        }
        if(T("projection_state")=="current")Guard.Require(applied==count,"CRM_PROJECTION");
        string? err=d["last_error_code"].ValueKind==JsonValueKind.Null?null:T("last_error_code");
        if(err!=null)Guard.Require(Regex.IsMatch(err,@"\A[A-Z0-9_]{1,128}\z"),"CRM_ERROR_CODE");
        return new(count,batch,hash,T("status")=="paused",applied,T("projection_state"),err);
    }
}
internal static class CrmPacketizer
{
    internal static IReadOnlyList<byte[]> Build(CrmBinding b,IReadOnlyList<CrmSnapshot> snapshots,long first,DateTimeOffset now)
    {
        var result=new List<byte[]>();long sequence=first;
        try
        {
            foreach(var s in snapshots)
            {
                Guard.Require(s.Entity==b.Entity,"CRM_SNAPSHOT_ENTITY");
                string id=Crm.Uuid();int page=0,offset=0;
                do
                {
                    int take=Math.Min(Crm.MaxRecords,s.Records.Count-offset);
                    string batch=Crm.Uuid();byte[] raw;
                    while(true)
                    {
                        bool last=offset+take==s.Records.Count;
                        var rows=s.Records.Skip(offset).Take(take).ToArray();
                        var packet=Crm.Obj(("contract_version",1),("dataset",Crm.Dataset),("entity_type",b.Entity),
                            ("source_id",b.Source),("stream_id",b.Stream),("batch_id",batch),("sequence",sequence),
                            ("source_timezone",b.Zone),("query_started_at",s.Started),("as_of_at",s.AsOf),("observed_at",s.Observed),
                            ("query_sha256",s.QueryRevision??b.QueryHash),("scope",Crm.Obj(("source_unit_id",b.Registration.Unit),
                                ("branch_external_ids",b.Registration.Branches),("selection",s.Selection.Value))),
                            ("extraction",Crm.Obj(("mode","snapshot"),("cursor_from",null),("cursor_to",null))),
                            ("snapshot",Crm.Obj(("id",id),("page_index",page),("is_last",last),
                                ("expected_total_records",last?(long?)s.Records.Count:null),("coverage",s.Complete?"complete_scope":"partial_scope"))),
                            ("records",rows));
                        raw=JsonSerializer.SerializeToUtf8Bytes(packet);
                        if(raw.Length<=Crm.Limit)break;
                        Crm.Wipe(raw);Guard.Require(take>1,"CRM_SINGLE_RECORD_TOO_LARGE");take=Math.Max(1,take/2);
                    }
                    result.Add(raw);offset+=take;page++;sequence=checked(sequence+1);
                }while(offset<s.Records.Count);
            }
            _=CrmPage.ReadRound(result,b,now);return result;
        }
        catch{foreach(var p in result)Crm.Wipe(p);throw;}
    }
}
