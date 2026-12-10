// Closed v1.1 record schema and conservative normalization of exact Q1-Q6 SQL results.
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Net.Mail;

internal static class CrmRows
{
    internal static readonly string[] Required={
        "display_name birth_precision phones record_status source_status",
        "visit_summary_coverage",
        "display_name is_active branches",
        "practitioner_external_id work_date starts_at ends_at branch_external_id room_external_id",
        "practitioner_external_id room_external_id branch_external_id starts_at ends_at kind source_kind calendar_linked",
        "patient_external_id practitioner_external_id branch_external_id room_external_id starts_at ends_at status source_status actual_started_at actual_ended_at arrived_at cancelled_at source_cancel_reason_id"};
    internal static readonly string[] Optional={
        "last_name first_name patronymic birth_date birth_year external_card_number replacement_external_id",
        "email gender source_gender first_visit_date last_visit_date completed_visit_count related_practitioner_ids",
        "last_name first_name patronymic specialties rooms","","",
        "source_created_at completed_at source_visit_type rescheduled_from_external_id rescheduled_to_external_id previous_completed_appointment_external_id previous_completed_ended_at"};
    private static readonly string[] Nested={
        "phones.raw phones.relation phones.is_primary",
        "visit_summary_coverage.kind visit_summary_coverage.from visit_summary_coverage.to_exclusive",
        "specialties.external_id specialties.name branches.external_id branches.name rooms.external_id rooms.branch_external_id rooms.name",
        "","",""};
    private static void Nullable(JsonElement v,Action<JsonElement> check)
    {if(v.ValueKind!=JsonValueKind.Null)check(v);}
    private static void Text(JsonElement v,int n)=>_ = Crm.T(v,n);
    private static void Key(JsonElement v)=>_ = Crm.Id(v);
    private static void Chair(JsonElement v)
    {int i=Crm.IntId(Crm.Id(v));Guard.Require(i is >=0 and <=255,"CRM_CHAIR_ID");}
    private static void Branch(JsonElement v,CrmBinding b)=>Guard.Require(b.Registration.Branches.Contains(Crm.Id(v)),"CRM_BRANCH");
    private static void NameFields(Dictionary<string,JsonElement> d)
    {
        foreach(string k in new[]{"last_name","first_name","patronymic"})if(d.TryGetValue(k,out var v))Nullable(v,e=>Text(e,128));
        Nullable(d["display_name"],e=>Text(e,255));
    }
    private static void Items(JsonElement e,int max,Action<JsonElement> validate)
    {Guard.Require(e.ValueKind==JsonValueKind.Array&&e.GetArrayLength()<=max,"CRM_ARRAY");foreach(var x in e.EnumerateArray())validate(x);}
    internal static string Validate(CrmBinding b,JsonElement row,CrmSelection selection,DateTimeOffset asOf)
    {
        var r=Crm.Fields(row,"external_id operation source_updated_at source_version unavailable_fields data tombstone");
        string id=Crm.Id(r["external_id"]);Crm.Enum(r["operation"],"upsert");Crm.Null(r["tombstone"]);
        int i=Crm.EntityIndex(b.Entity);
        var allowed=(Required[i]+" "+Optional[i]+" "+Nested[i]+" source_updated_at source_version")
            .Split(' ',StringSplitOptions.RemoveEmptyEntries).ToHashSet(StringComparer.Ordinal);
        var missing=new HashSet<string>(StringComparer.Ordinal);
        Items(r["unavailable_fields"],allowed.Count,x=>{string s=Crm.T(x);Guard.Require(allowed.Contains(s)&&missing.Add(s),"CRM_UNAVAILABLE_FIELD");});
        if(i<2)
        {
            Crm.Null(r["source_updated_at"]);Crm.Null(r["source_version"]);
            Guard.Require(missing.Contains("source_updated_at")&&missing.Contains("source_version"),"CRM_COMPOSITE_VERSION");
        }
        else
        {
            Nullable(r["source_updated_at"],e=>_ = Crm.Time(e));
            if(r["source_version"].ValueKind==JsonValueKind.Null)Guard.Require(missing.Contains("source_version"),"CRM_VERSION");
            else Guard.Require(Regex.IsMatch(Crm.T(r["source_version"],16),@"\A[0-9a-f]{16}\z"),"CRM_VERSION");
        }
        var d=Crm.Fields(r["data"],Required[i],Optional[i]);
        if(i==0)
        {
            NameFields(d);Crm.Enum(d["birth_precision"],"exact","year","unknown");
            if(d.TryGetValue("birth_date",out var bd))Nullable(bd,e=>_ = Crm.Date(e));
            if(d.TryGetValue("birth_year",out var by))Nullable(by,e=>_ = Guard.Int(e,1,9999));
            if(Crm.T(d["birth_precision"])=="exact")Guard.Require(d.ContainsKey("birth_date")&&d["birth_date"].ValueKind!=JsonValueKind.Null,"CRM_BIRTH_EXACT");
            if(Crm.T(d["birth_precision"])=="year")Guard.Require(d.ContainsKey("birth_year")&&d["birth_year"].ValueKind!=JsonValueKind.Null,"CRM_BIRTH_YEAR");
            var phones=d["phones"];
            if(phones.ValueKind==JsonValueKind.Null)Guard.Require(missing.Contains("phones"),"CRM_PHONE_UNKNOWN");
            else
            {
                var seen=new HashSet<string>(StringComparer.Ordinal);
                Items(phones,20,x=>{
                    var ph=Crm.Fields(x,"raw relation is_primary");
                    string raw=Crm.T(ph["raw"],64);
                    Guard.Require(raw==raw.Trim()&&seen.Add(raw)&&CrmNormalize.ValidPhone(raw),"CRM_PHONE_RAW");
                    Crm.Enum(ph["relation"],"patient","representative","shared","unknown");
                    Nullable(ph["is_primary"],v=>_ = Crm.Bool(v));
                });
                Guard.Require(phones.GetArrayLength()>0||!missing.Contains("phones"),"CRM_PHONE_EMPTY_PARTIAL");
            }
            if(d.TryGetValue("external_card_number",out var card))Nullable(card,e=>Text(e,128));
            Crm.Enum(d["record_status"],"active","archived","merged","deceased","created_in_error","unknown");
            Nullable(d["source_status"],Key);
            if(d.TryGetValue("replacement_external_id",out var replacement))Nullable(replacement,Key);
        }
        else if(i==1)
        {
            if(d.TryGetValue("email",out var email))Nullable(email,e=>Text(e,320));
            if(d.TryGetValue("gender",out var gender))Crm.Enum(gender,"male","female","other","unknown");
            if(d.TryGetValue("source_gender",out var sg))Nullable(sg,Key);
            foreach(string k in new[]{"first_visit_date","last_visit_date"})if(d.TryGetValue(k,out var v))Nullable(v,e=>_ = Crm.Date(e));
            if(d.TryGetValue("completed_visit_count",out var count))Nullable(count,e=>_ = Guard.Int(e));
            var cover=Crm.Fields(d["visit_summary_coverage"],"kind from to_exclusive");
            Crm.Enum(cover["kind"],"all_available_history","window","unavailable");
            if(Crm.T(cover["kind"])=="window")Guard.Require(Crm.Date(cover["from"])<Crm.Date(cover["to_exclusive"]),"CRM_VISIT_WINDOW");
            else{Crm.Null(cover["from"]);Crm.Null(cover["to_exclusive"]);}
            if(d.TryGetValue("related_practitioner_ids",out var related))_ = Crm.Ids(related);
        }
        else if(i==2)
        {
            NameFields(d);Nullable(d["is_active"],e=>_ = Crm.Bool(e));
            if(d.TryGetValue("specialties",out var sp))
            {
                var ids=new HashSet<string>();Items(sp,50,x=>{var a=Crm.Fields(x,"external_id name");
                    Guard.Require(ids.Add(Crm.Id(a["external_id"])),"CRM_SPECIALTY_DUP");Text(a["name"],255);});
            }
            var bs=new HashSet<string>();
            if(d["branches"].ValueKind!=JsonValueKind.Null)Items(d["branches"],int.MaxValue,x=>{
                var a=Crm.Fields(x,"external_id name");Branch(a["external_id"],b);
                Guard.Require(bs.Add(Crm.Id(a["external_id"])),"CRM_BRANCH_DUP");Nullable(a["name"],e=>Text(e,255));});
            else Guard.Require(missing.Contains("branches"),"CRM_BRANCH_UNKNOWN");
            if(d.TryGetValue("rooms",out var rooms)&&rooms.ValueKind!=JsonValueKind.Null)
            {
                var ids=new HashSet<string>();Items(rooms,int.MaxValue,x=>{
                    var a=Crm.Fields(x,"external_id branch_external_id name");Chair(a["external_id"]);Branch(a["branch_external_id"],b);
                    Guard.Require(ids.Add(Crm.Id(a["external_id"]))&&bs.Contains(Crm.Id(a["branch_external_id"])),"CRM_ROOM_BINDING");
                    Nullable(a["name"],e=>Text(e,400));});
            }
        }
        else
        {
            Branch(d["branch_external_id"],b);Chair(d["room_external_id"]);
            if(i==4)Nullable(d["practitioner_external_id"],Key);else Key(d["practitioner_external_id"]);
            var start=Crm.Time(d["starts_at"]);var end=Crm.Time(d["ends_at"]);
            Guard.Require(start<end,"CRM_INTERVAL");
            if(i==3)
            {
                var day=Crm.Date(d["work_date"]);
                Guard.Require(day==Guard.LocalDay(start,b.Registration.Zone)&&day==Guard.LocalDay(end,b.Registration.Zone)&&
                    day>=Crm.Date(selection.Value.GetProperty("date_from"))&&day<Crm.Date(selection.Value.GetProperty("date_to_exclusive")),"CRM_WORK_DATE");
            }
            else
            {
                if(selection.Kind=="id_set")Guard.Require(Crm.Ids(selection.Value.GetProperty("external_ids"),500).Contains(id),"CRM_ID_SET_ROW");
                else if(selection.Kind=="time_window")
                    Guard.Require(start<Crm.Time(selection.Value.GetProperty("to_exclusive"))&&end>Crm.Time(selection.Value.GetProperty("from")),"CRM_TIME_ROW");
                else if(selection.Kind=="patient_set")
                    Guard.Require(end>Crm.Time(selection.Value.GetProperty("history_from")),"CRM_PATIENT_TIME_ROW");
                if(i==4)
                {
                    Crm.Enum(d["kind"],"reserve");Key(d["source_kind"]);_ = Crm.Bool(d["calendar_linked"]);
                }
                else
                {
                    Key(d["patient_external_id"]);Crm.Enum(d["status"],"unconfirmed","confirmed","arrived","in_progress","done","cancelled","noshow","unknown");
                    Nullable(d["source_status"],e=>Text(e,128));
                    foreach(string k in new[]{"actual_started_at","actual_ended_at","arrived_at","cancelled_at","source_created_at","completed_at"})
                        if(d.TryGetValue(k,out var v))Nullable(v,e=>_ = Crm.Time(e));
                    foreach(string k in new[]{"source_cancel_reason_id","rescheduled_from_external_id","rescheduled_to_external_id"})
                        if(d.TryGetValue(k,out var v))Nullable(v,Key);
                    if(d.TryGetValue("source_visit_type",out var type))Nullable(type,e=>Text(e,128));
                    if(Crm.T(d["status"])=="done")
                        Guard.Require(d.TryGetValue("completed_at",out var complete)&&complete.ValueKind!=JsonValueKind.Null&&
                            Crm.Time(complete)==Crm.Time(d["actual_ended_at"])&&Crm.Time(complete)<asOf,"CRM_DONE_EVIDENCE");
                }
            }
        }
        return id;
    }

    // Only the pinned revision may carry the new pair. Both absent with
    // unavailable means ambiguous evidence; both null means no qualifying
    // previous completed visit in the same branch. Never a cycle ID.
    internal static void ValidateVisitEvidence(JsonElement row,string id,DateTimeOffset asOf,bool revised)
    {
        const string pk="previous_completed_appointment_external_id",at="previous_completed_ended_at";
        var d=row.GetProperty("data");
        var missing=row.GetProperty("unavailable_fields").EnumerateArray().Select(x=>Crm.T(x)).ToHashSet(StringComparer.Ordinal);
        bool hasId=d.TryGetProperty(pk,out var priorId),hasAt=d.TryGetProperty(at,out var priorAt);
        if(!revised)
        {
            Guard.Require(!hasId&&!hasAt&&!missing.Contains(pk)&&!missing.Contains(at),"CRM_VISIT_REVISION_REQUIRED");
            return;
        }
        Guard.Require(hasId==hasAt&&missing.Contains(pk)==missing.Contains(at)&&hasId!=missing.Contains(pk),"CRM_PRIOR_VISIT_PAIR");
        if(hasId)
        {
            bool empty=priorId.ValueKind==JsonValueKind.Null;
            Guard.Require(empty==(priorAt.ValueKind==JsonValueKind.Null),"CRM_PRIOR_VISIT_NULL");
            if(!empty)
            {
                var started=d.GetProperty("actual_started_at");
                var anchor=Crm.Time(started.ValueKind==JsonValueKind.Null?d.GetProperty("starts_at"):started);
                var ended=Crm.Time(priorAt);
                Guard.Require(Crm.IntId(Crm.Id(priorId))>0&&Crm.Id(priorId)!=id&&ended<anchor&&ended<asOf,"CRM_PRIOR_VISIT_EVIDENCE");
            }
        }
        if(d.TryGetProperty("source_visit_type",out var kind))
        {
            Crm.Enum(kind,"primary","repeat","consulted");
            Guard.Require(Crm.T(d.GetProperty("status"))=="done"&&!missing.Contains("source_visit_type"),"CRM_VISIT_KIND_EVIDENCE");
        }
        else Guard.Require(missing.Contains("source_visit_type"),"CRM_VISIT_KIND_UNAVAILABLE");
    }
}

internal sealed class CrmRaw(Dictionary<string,object?> columns)
{
    internal bool Has(string name)=>columns.ContainsKey(name);
    internal object? Get(string name)=>columns.TryGetValue(name,out var v)?v:throw new Blocked("CRM_SQL_COLUMN");
    internal string? Str(string name)=>Get(name) switch{null=>null,string s=>s,_=>throw new Blocked("CRM_SQL_TYPE")};
    internal int? Int(string name)=>Get(name) switch{null=>null,int n=>n,byte n=>n,_=>throw new Blocked("CRM_SQL_TYPE")};
    internal int NeedInt(string name)=>Int(name)??throw new Blocked("CRM_SQL_NULL");
    internal string Key(string name)=>Crm.Id(NeedInt(name));
    internal string? MaybeKey(string name)=>Int(name) is int v?Crm.Id(v):null;
    internal bool Bit(string name)=>Get(name) is bool v?v:throw new Blocked("CRM_SQL_TYPE");
    internal long Long(string name)=>Get(name) is long v?v:throw new Blocked("CRM_SQL_TYPE");
    internal DateTime? Date(string name)=>Get(name) switch{null=>null,DateTime d=>d,_=>throw new Blocked("CRM_SQL_TYPE")};
    internal DateTime NeedDate(string name)=>Date(name)??throw new Blocked("CRM_SQL_NULL");
    internal TimeSpan Time(string name)=>Get(name) is TimeSpan t?t:throw new Blocked("CRM_SQL_TYPE");
    internal byte[]? Bytes(string name)=>Get(name) switch{null=>null,byte[] b=>b,_=>throw new Blocked("CRM_SQL_TYPE")};
}
internal sealed class CrmRowBuilder(string id)
{
    internal readonly Dictionary<string,object?> Data=new(StringComparer.Ordinal);
    internal readonly HashSet<string> Missing=new(StringComparer.Ordinal);
    internal void Put(string k,object? v)=>Data[k]=v;
    internal void Unavailable(string k)=>Missing.Add(k);
    internal void Unknown(string k,object? fallback){Unavailable(k);Put(k,fallback);}
    internal string? Clean(string? value,int max,string k)
    {
        if(value is null)return null;
        string s=value.Trim();
        if(s.Length==0)return null;
        if(s.Length>max||s.Any(char.IsControl)){Unavailable(k);return null;}
        return s;
    }
    internal void Text(string k,string? s,int max)=>Put(k,Clean(s,max,k));
    internal void Names(CrmRaw r)
    {
        Text("last_name",r.Str("Surname"),128);Text("first_name",r.Str("Name"),128);Text("patronymic",r.Str("Patronymic"),128);
        string display=string.Join(" ",new[]{r.Str("Surname"),r.Str("Name"),r.Str("Patronymic")}.Where(x=>!string.IsNullOrWhiteSpace(x)).Select(x=>x!.Trim()));
        Text("display_name",display,255);
    }
    internal string? TimeValue(DateTime? t,string field,TimeZoneInfo z)
    {
        if(t is null)return null;
        try{return Crm.Utc(Crm.LocalToUtc(t.Value,z));}
        catch(Blocked){Unavailable(field);return null;}
    }
    internal Dictionary<string,object?> Finish(CrmRaw? main,TimeZoneInfo z)
    {
        string? at=null,version=null;
        if(main is null){Unavailable("source_updated_at");Unavailable("source_version");}
        else
        {
            at=TimeValue(main.Date("DateTimeChanged"),"source_updated_at",z);
            byte[]? bytes=main.Bytes("RowVersion");
            if(bytes?.Length==8)version=Convert.ToHexString(bytes).ToLowerInvariant();
            else Unavailable("source_version");
        }
        return Crm.Obj(("external_id",id),("operation","upsert"),("source_updated_at",at),("source_version",version),
            ("unavailable_fields",Missing.Order(StringComparer.Ordinal).ToArray()),("data",Data),("tombstone",null));
    }
}
internal static class CrmNormalize
{
    // Conservative initial grammar. Never concatenate a column containing
    // several numbers, extension text or ambiguous digits into a match key.
    internal static bool ValidPhone(string s)
    {
        if(s.Length>64)return false;
        return Regex.IsMatch(s,@"\A\+?[0-9]{10,15}\z")||
            Regex.IsMatch(s,@"\A(?:\+?[78][ -]?)?\([0-9]{3}\)[ -]?[0-9]{3}[ -]?[0-9]{2}[ -]?[0-9]{2}\z")||
            Regex.IsMatch(s,@"\A(?:\+?[78][ -])?[0-9]{3}[ -][0-9]{3}[ -][0-9]{2}[ -][0-9]{2}\z");
    }
    internal static Dictionary<string,object?> Patient(CrmRaw r,TimeZoneInfo z)
    {
        var b=new CrmRowBuilder(r.Key("patient_id"));b.Names(r);
        string birthday=(r.Str("Birthday")??"").Trim();
        if(DateOnly.TryParseExact(birthday,"yyyy-MM-dd",Guard.Inv,System.Globalization.DateTimeStyles.None,out var date)&&Crm.Day(date)==birthday)
        {b.Put("birth_precision","exact");b.Put("birth_date",birthday);}
        else if(Regex.IsMatch(birthday,@"\A[0-9]{4}\z")&&int.TryParse(birthday,out int y)&&y>0)
        {b.Put("birth_precision","year");b.Put("birth_year",y);}
        else
        {
            b.Put("birth_precision","unknown");
            if(birthday.Length>0){b.Unavailable("birth_date");b.Unavailable("birth_year");}
            else{b.Put("birth_date",null);b.Put("birth_year",null);}
        }
        var phoneRows=new List<object>();var seen=new HashSet<string>(StringComparer.Ordinal);bool partial=false;
        foreach(string? input in new[]{r.Str("Phone"),r.Str("MobilePhone")})
        {
            if(string.IsNullOrWhiteSpace(input))continue;
            foreach(string part in input.Split(new[]{';',',','\r','\n'},StringSplitOptions.RemoveEmptyEntries))
            {
                string phone=part.Trim();if(phone.Length==0)continue;
                if(!ValidPhone(phone)){partial=true;continue;}
                if(!seen.Add(phone))continue;
                if(phoneRows.Count==20){partial=true;continue;}
                phoneRows.Add(Crm.Obj(("raw",phone),("relation","unknown"),("is_primary",null)));
            }
            if(!input.Any(char.IsAsciiDigit))partial=true;
        }
        if(partial)b.Unavailable("phones");
        b.Put("phones",partial&&phoneRows.Count==0?null:phoneRows.ToArray());
        if(phoneRows.Count>0){b.Unavailable("phones.relation");b.Unavailable("phones.is_primary");}
        b.Text("external_card_number",r.Str("CardNumber"),128);
        b.Unknown("record_status","unknown");b.Put("source_status",r.Key("Status"));b.Unavailable("replacement_external_id");
        return b.Finish(null,z);
    }
    internal static Dictionary<string,object?> Details(IReadOnlyList<CrmRaw> group,TimeZoneInfo z)
    {
        var r=group[0];var b=new CrmRowBuilder(r.Key("patient_id"));
        string? email=b.Clean(r.Str("Email"),320,"email");
        if(email is not null&&(!MailAddress.TryCreate(email,out var parsed)||parsed.Address!=email||parsed.DisplayName.Length>0))
        {b.Unavailable("email");email=null;}
        b.Put("email",email);b.Unknown("gender","unknown");b.Put("source_gender",r.Key("Sex"));
        var first=r.Date("first_started");var last=r.Date("last_started");long count=r.Long("completed_count");
        Guard.Require(count>=0&&count<=Guard.MaxSequence&&((count==0)==(first is null&&last is null))&&
            (count==0||(first is not null&&last is not null&&first<=last)),"CRM_VISIT_SUMMARY");
        Guard.Require(group.All(x=>x.Long("completed_count")==count&&x.Date("first_started")==first&&x.Date("last_started")==last&&
            x.Str("Email")==r.Str("Email")&&x.Int("Sex")==r.Int("Sex")),"CRM_JOIN_CONFLICT");
        b.Put("first_visit_date",first is null?null:Crm.Day(DateOnly.FromDateTime(first.Value)));
        b.Put("last_visit_date",last is null?null:Crm.Day(DateOnly.FromDateTime(last.Value)));b.Put("completed_visit_count",count);
        b.Put("visit_summary_coverage",Crm.Obj(("kind","all_available_history"),("from",null),("to_exclusive",null)));
        b.Put("related_practitioner_ids",group.Select(x=>x.MaybeKey("related_staff_id")).OfType<string>().Distinct().Order(StringComparer.Ordinal).ToArray());
        return b.Finish(null,z);
    }
    internal static Dictionary<string,object?> Practitioner(IReadOnlyList<CrmRaw> group,TimeZoneInfo z)
    {
        var r=group[0];var b=new CrmRowBuilder(r.Key("staff_id"));b.Names(r);b.Put("is_active",!r.Bit("Archive"));
        var specialty=r.MaybeKey("specialty_id");string? specialtyName=b.Clean(r.Str("specialty_name"),255,"specialties");
        if(specialty is null||specialtyName is null)b.Unavailable("specialties");
        else b.Put("specialties",new[]{Crm.Obj(("external_id",specialty),("name",specialtyName))});
        var branches=new Dictionary<string,Dictionary<string,object?>>(StringComparer.Ordinal);
        var rooms=new Dictionary<string,Dictionary<string,object?>>(StringComparer.Ordinal);
        foreach(var x in group)
        {
            var branch=x.MaybeKey("branch_id");var room=x.MaybeKey("chair_id");
            if(branch is null||room is null)continue;
            string? name=b.Clean(string.IsNullOrWhiteSpace(x.Str("BranchName"))?x.Str("company_name"):x.Str("BranchName"),255,"branches.name");
            string? roomName=b.Clean(x.Str("NameArmchair"),400,"rooms.name");
            var bd=Crm.Obj(("external_id",branch),("name",name));
            var rd=Crm.Obj(("external_id",room),("branch_external_id",branch),("name",roomName));
            if(branches.TryGetValue(branch,out var oldB))Guard.Require(Equals(oldB["name"],name),"CRM_JOIN_CONFLICT");else branches.Add(branch,bd);
            if(rooms.TryGetValue(room,out var oldR))Guard.Require(Equals(oldR["branch_external_id"],branch)&&Equals(oldR["name"],roomName),"CRM_JOIN_CONFLICT");else rooms.Add(room,rd);
        }
        if(branches.Count==0){b.Unknown("branches",null);b.Unknown("rooms",null);}
        else
        {b.Put("branches",branches.OrderBy(x=>x.Key,StringComparer.Ordinal).Select(x=>x.Value).ToArray());b.Put("rooms",rooms.OrderBy(x=>x.Key,StringComparer.Ordinal).Select(x=>x.Value).ToArray());}
        return b.Finish(r,z);
    }
    internal static (DateTime Start,DateTime End) CellTimes(CrmRaw r)
    {
        var day=r.NeedDate("DateOfWork").Date;var start=r.Time("TimeStartValue");var end=r.Time("TimeEndValue");
        Guard.Require(start>=TimeSpan.Zero&&end<TimeSpan.FromDays(1)&&start<end,"CRM_CELL_INTERVAL");
        return (day+start,day+end);
    }
    private static void Interval(CrmRowBuilder b,DateTime start,DateTime end,TimeZoneInfo z)
    {
        Guard.Require(end>start,"CRM_INTERVAL");
        string a=Crm.Utc(Crm.LocalToUtc(start,z)),c=Crm.Utc(Crm.LocalToUtc(end,z));
        Guard.Require(Guard.Utc(a)<Guard.Utc(c),"CRM_INTERVAL_MICROSECONDS");b.Put("starts_at",a);b.Put("ends_at",c);
    }
    private static void Resource(CrmRowBuilder b,CrmRaw r)
    {b.Put("branch_external_id",r.Key("branch_id"));b.Put("room_external_id",r.Key("ID_Armchairs"));}
    internal static Dictionary<string,object?> Work(CrmRaw r,TimeZoneInfo z)
    {
        var b=new CrmRowBuilder(r.Key("ID"));b.Put("practitioner_external_id",r.Key("ID_Staffs"));Resource(b,r);
        b.Put("work_date",Crm.Day(DateOnly.FromDateTime(r.NeedDate("DateOfWork"))));
        var t=CellTimes(r);Interval(b,t.Start,t.End,z);return b.Finish(r,z);
    }
    internal static Dictionary<string,object?> Reserve(CrmRaw r,TimeZoneInfo z)
    {
        var b=new CrmRowBuilder(r.Key("ID"));b.Put("practitioner_external_id",r.MaybeKey("ID_Staffs"));Resource(b,r);
        Interval(b,r.NeedDate("PlanStart"),r.NeedDate("PlanEnd"),z);
        b.Put("kind","reserve");b.Put("source_kind",r.Key("ID_TimeReserveTypes"));b.Put("calendar_linked",r.Bit("calendar_linked"));
        return b.Finish(r,z);
    }
    internal static string AppointmentStatus(DateTime? arrived,DateTime? start,DateTime? end,DateTime? cancelled,int? reason,DateTime asOf)
    {
        if(new[]{arrived,start,end,cancelled}.Any(x=>x.HasValue&&x.Value>=asOf)||
            (end.HasValue&&(!start.HasValue||end.Value<=start.Value))||
            ((cancelled.HasValue||reason.HasValue)&&(start.HasValue||end.HasValue)))return "unknown";
        if(cancelled.HasValue)return "cancelled";
        if(reason.HasValue)return "unknown";
        if(start.HasValue&&end.HasValue)return "done";
        if(start.HasValue)return "in_progress";
        if(arrived.HasValue)return "arrived";
        return "unknown";
    }
    internal static Dictionary<string,object?> Appointment(CrmRaw r,TimeZoneInfo z,DateTime asOf,bool reverseComplete)
    {
        var b=new CrmRowBuilder(r.Key("ID"));b.Put("patient_external_id",r.Key("ID_Patients"));b.Put("practitioner_external_id",r.Key("ID_Staffs"));Resource(b,r);
        Interval(b,r.NeedDate("PlanStart"),r.NeedDate("PlanEnd"),z);
        var arrived=r.Date("PatientAppeared");var start=r.Date("ReceptionStarted");var end=r.Date("ReceptionEnded");var cancelled=r.Date("ReceptionCanceled");var reason=r.Int("ID_ReceptionCancelReasons");
        foreach(var (k,t) in new[]{("arrived_at",arrived),("actual_started_at",start),("actual_ended_at",end),("cancelled_at",cancelled)})
            b.Put(k,b.TimeValue(t,k,z));
        string status=AppointmentStatus(arrived,start,end,cancelled,reason,asOf);
        if(new[]{"arrived_at","actual_started_at","actual_ended_at","cancelled_at"}.Any(b.Missing.Contains))status="unknown";
        b.Put("status",status);b.Unknown("source_status",null);
        // Same previously compared IDENT classification used by completed
        // visits in AZ BAZE, with no modification to its financial pipeline.
        string kind="unknown";
        if(status=="done"&&r.Has("FirstConsultation")&&r.Has("FirstTreat"))
            kind=AzNormalize.VisitKind(start!.Value,end!.Value,r.Date("PlanStart"),
                r.Date("FirstConsultation"),r.Date("FirstTreat"));
        if(kind=="unknown")b.Unavailable("source_visit_type");
        else b.Put("source_visit_type",kind);

        // A chronology link is independent of transfers and treatment plans.
        // Tied latest end timestamps or invalid evidence stay unavailable.
        if(r.Has("prior_count"))
        {
            const string pk="previous_completed_appointment_external_id",at="previous_completed_ended_at";
            long n=r.Long("prior_count");string? priorId=r.MaybeKey("prior_id");
            DateTime? priorEnd=r.Date("prior_ended_at");
            if(n==0&&priorId is null&&priorEnd is null){b.Put(pk,null);b.Put(at,null);}
            else if(n==1&&priorId is not null&&Crm.IntId(priorId)>0&&priorId!=r.Key("ID")&&
                priorEnd.HasValue&&priorEnd.Value<asOf&&priorEnd.Value<(start??r.NeedDate("PlanStart"))&&
                b.TimeValue(priorEnd,at,z) is string previousAt)
            {b.Put(pk,priorId);b.Put(at,previousAt);}
            else{b.Unavailable(pk);b.Unavailable(at);}
        }
        b.Put("source_cancel_reason_id",reason.HasValue?Crm.Id(reason.Value):null);
        b.Put("source_created_at",b.TimeValue(r.Date("ReceptionAdded"),"source_created_at",z));
        if(status=="done")b.Put("completed_at",b.Data["actual_ended_at"]);
        else if(status=="unknown")b.Unknown("completed_at",null);
        else b.Put("completed_at",null);
        var pred=r.MaybeKey("transfer_from_in_scope");
        if(r.NeedInt("has_transfer_from")==0)b.Put("rescheduled_from_external_id",null);
        else if(pred is not null)b.Put("rescheduled_from_external_id",pred);
        else b.Unavailable("rescheduled_from_external_id");
        long count=r.Long("successor_count");
        if(count==1&&r.MaybeKey("successor_id") is string successor)b.Put("rescheduled_to_external_id",successor);
        else if(count==0&&reverseComplete)b.Put("rescheduled_to_external_id",null);
        else b.Unavailable("rescheduled_to_external_id");
        return b.Finish(r,z);
    }
}
