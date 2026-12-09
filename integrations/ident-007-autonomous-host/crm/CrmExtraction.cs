// Fixed SELECT resources from the single CRM v1.1 specification.
// No SQL from the receiver, no DML/DDL, no enabling snapshot isolation.
using System.Data;
using System.Data.SqlTypes;
using System.Text;
using System.Xml.Linq;
using Microsoft.Data.SqlClient;

internal sealed record CrmQuery(int Profile,int Mode=0,string[]? Patients=null,string[]? Staff=null,
    string[]? Receptions=null,string[]? Reserves=null,string[]? Known=null);
internal interface ICrmReadSession:IDisposable
{
    DateTimeOffset Started{get;}
    DateTimeOffset AsOf{get;}
    DateTime AsOfLocal{get;}
    DateOnly Day{get;}
    string? QueryRevision(string entity)=>null;
    IReadOnlyList<CrmRaw> Read(CrmQuery query,CancellationToken ct);
    DateTimeOffset Complete();
}
internal sealed class CrmSqlSession:ICrmReadSession
{
    private readonly CrmRegistration registration;
    private readonly SqlConnection conn;
    private readonly SqlTransaction tx;
    private bool finished;
    public DateTimeOffset Started{get;}
    public DateTimeOffset AsOf{get;}
    public DateTime AsOfLocal{get;}
    public DateOnly Day=>DateOnly.FromDateTime(AsOfLocal);
    public string? QueryRevision(string entity)=>entity=="appointment"?CrmProfiles.VisitEvidenceR2Hash:null;
    internal CrmSqlSession(Settings finance,CrmRegistration reg,CancellationToken ct)
    {
        PrivateStore.AssertService();registration=reg;Started=DateTimeOffset.UtcNow;
        Guard.Require(finance.Source==reg.Source&&finance.ZoneName==reg.ZoneName&&finance.Database=="PZ","CRM_SQL_BINDING");
        var input=new SqlReader.Config(finance.Host,finance.Port,finance.Database,finance.User,PrivateStore.Pin,finance.PinHash,
            "","",Guard.Query);
        var options=SqlReader.BuildConnectionOptions(input);
        // Same owner-approved encrypted SQL transport and existing login.
        using var password=Dpapi.ReadPassword(finance);
        conn=new SqlConnection(options.ConnectionString,new SqlCredential(finance.User,password));
        try
        {
            conn.OpenAsync(ct).GetAwaiter().GetResult();
            Guard.Require(conn.Database==finance.Database,"CRM_DATABASE_MISMATCH");
            CheckExistingReadonlyGuard(ct);
            tx=conn.BeginTransaction(IsolationLevel.Snapshot);
            var now=DateTimeOffset.UtcNow;
            // SQL datetime quantization is performed once; wire and parameter
            // use that exact local threshold. Never recompute at midnight.
            DateTime local=Crm.Local(now,reg.Zone);
            DateTime rounded=new SqlDateTime(local).Value;
            if(rounded>local)rounded=new SqlDateTime(local.AddMilliseconds(-4)).Value;
            AsOfLocal=rounded;AsOf=Crm.LocalToUtc(rounded,reg.Zone);
            Guard.Require(AsOf>=Started&&AsOf<=now,"CRM_ASOF_CLOCK");
        }
        catch{conn.Dispose();throw;}
    }
    private void CheckExistingReadonlyGuard(CancellationToken ct)
    {
        using var resource=typeof(SqlReader).Assembly.GetManifestResourceStream("ident.guard.sql")
            ??throw new Blocked("CRM_GUARD_RESOURCE");
        using var reader=new StreamReader(resource,new UTF8Encoding(false,true));
        using var cmd=conn.CreateCommand();cmd.CommandTimeout=30;cmd.CommandText=reader.ReadToEnd();
        using var registrationCancel=ct.Register(()=>{try{cmd.Cancel();}catch{}});
        var checks=new HashSet<string>(StringComparer.Ordinal){
            "identity","roles","server_effective","database_effective","server_grants","database_grants","ownership","payments_effective"};
        using var rows=cmd.ExecuteReader();
        while(rows.Read())Guard.Require(rows.FieldCount==2&&!rows.IsDBNull(0)&&!rows.IsDBNull(1)&&
            checks.Remove(rows.GetString(0))&&rows.GetInt32(1)==1,"CRM_SQL_READONLY_GUARD");
        Guard.Require(checks.Count==0&&!rows.NextResult(),"CRM_SQL_GUARD_INCOMPLETE");
    }
    internal static string XmlIds(string[]? ids)
    {
        ids??=Array.Empty<string>();Guard.Require(ids.Distinct(StringComparer.Ordinal).Count()==ids.Length,"CRM_XML_DUPLICATE");
        return new XElement("ids",ids.Select(id=>new XElement("i",Crm.IntId(id).ToString(Guard.Inv)))).ToString(SaveOptions.DisableFormatting);
    }
    public IReadOnlyList<CrmRaw> Read(CrmQuery query,CancellationToken ct)
    {
        Guard.Require(!finished&&query.Profile is >=0 and <6,"CRM_SQL_PROFILE");
        if(query.Profile==0)Guard.Require(registration.WholeRegistry&&query.Mode==0,"CRM_PATIENT_REGISTRY_NOT_AUTHORIZED");
        else Guard.Require(registration.Branches.Length>0,"CRM_BRANCH_SCOPE");
        foreach(var ids in new[]{query.Patients,query.Staff,query.Receptions,query.Reserves,query.Known})
            Guard.Require(ids is null||ids.Length<=500,"CRM_SQL_GROUP");
        Guard.Require(query.Mode==0||query.Mode==1&&query.Profile==5||query.Mode==2&&query.Profile is 4 or 5,"CRM_SQL_MODE");
        if(query.Mode==2)Guard.Require(query.Known is {Length:>0},"CRM_KNOWN_GROUP");
        using var cmd=conn.CreateCommand();cmd.Transaction=tx;cmd.CommandTimeout=60;cmd.CommandText=CrmProfiles.ReadExtraction(Crm.Entities[query.Profile]);
        void Xml(string n,string[]? v)=>cmd.Parameters.Add(n,SqlDbType.Xml).Value=XmlIds(v);
        void Date(string n,DateOnly d)=>cmd.Parameters.Add(n,SqlDbType.Date).Value=d.ToDateTime(TimeOnly.MinValue);
        void Local(string n,DateTime t)=>cmd.Parameters.Add(n,SqlDbType.DateTime).Value=t;
        if(query.Profile==0)cmd.Parameters.Add("@whole_patient_registry_authorized",SqlDbType.Bit).Value=registration.WholeRegistry;
        else Xml("@branch_ids",registration.Branches);
        if(query.Profile==1)
        {Xml("@patient_ids",query.Patients);Xml("@practitioner_ids",query.Staff);Local("@as_of_local",AsOfLocal);}
        if(query.Profile==2)
        {
            Xml("@practitioner_ids",query.Staff);Xml("@referenced_reception_ids",query.Receptions);Xml("@referenced_reserve_ids",query.Reserves);
            Date("@date_from",Day.AddDays(-7));Date("@date_to",Day.AddDays(181));
            Local("@from",Day.AddDays(-30).ToDateTime(TimeOnly.MinValue));Local("@to",Day.AddDays(181).ToDateTime(TimeOnly.MinValue));
        }
        if(query.Profile==3){Date("@date_from",Day.AddDays(-7));Date("@date_to",Day.AddDays(181));}
        if(query.Profile is 4 or 5)
        {
            Xml("@known_ids",query.Known);
            cmd.Parameters.Add("@mode",SqlDbType.TinyInt).Value=(byte)query.Mode;
            Local("@from",Day.AddDays(query.Profile==4?-7:-30).ToDateTime(TimeOnly.MinValue));
            Local("@to",Day.AddDays(181).ToDateTime(TimeOnly.MinValue));
            if(query.Profile==5){Xml("@patient_ids",query.Patients);Local("@history_from",Day.AddDays(-365).ToDateTime(TimeOnly.MinValue));Local("@as_of_local",AsOfLocal);}
        }
        ct.ThrowIfCancellationRequested();using var cancellation=ct.Register(()=>{try{cmd.Cancel();}catch{}});
        try
        {
            using var r=cmd.ExecuteReader();var names=Enumerable.Range(0,r.FieldCount).Select(r.GetName).ToArray();
            Guard.Require(names.Distinct(StringComparer.Ordinal).Count()==names.Length,"CRM_SQL_DUPLICATE_COLUMN");
            var result=new List<CrmRaw>();
            while(r.Read())
            {
                ct.ThrowIfCancellationRequested();var d=new Dictionary<string,object?>(StringComparer.Ordinal);
                for(int i=0;i<names.Length;i++)d.Add(names[i],r.IsDBNull(i)?null:r.GetValue(i));
                result.Add(new(d));
            }
            Guard.Require(!r.NextResult(),"CRM_SQL_EXTRA_RESULT");
            return result;
        }
        catch(SqlException e) when(e.Number is 18456 or 18452){throw new Blocked("CRM_SQL_AUTHENTICATION");}
        catch(SqlException){ct.ThrowIfCancellationRequested();throw new Retry("CRM_SQL_QUERY");}
    }
    public DateTimeOffset Complete()
    {
        Guard.Require(!finished,"CRM_SQL_FINISHED");
        // Read-only transaction completed before any upload.
        var observed=DateTimeOffset.UtcNow;
        Guard.Require(observed>=AsOf,"CRM_OBSERVED_CLOCK");
        tx.Commit();finished=true;return observed;
    }
    public void Dispose()
    {try{if(!finished)tx.Rollback();}catch{}finally{tx.Dispose();conn.Dispose();}}
}

internal sealed record CrmDraft(int Profile,CrmSelection Selection,bool Complete,List<Dictionary<string,object?>> Rows);
internal sealed record CrmRound(DateTimeOffset Observed,Dictionary<string,IReadOnlyList<CrmSnapshot>> Snapshots);

// Calendar-dependent profiles share one materialized read cycle. Individual
// SQL failures do not produce empty snapshots; successful independent
// profile reads may still be delivered when the SNAPSHOT transaction commits.
internal static class CrmExtract
{
    private static IReadOnlyList<CrmRaw>? TryRead(ICrmReadSession session,CrmQuery q,CancellationToken ct)
    {
        try{return session.Read(q,ct);}
        catch(Retry){ct.ThrowIfCancellationRequested();return null;}
        catch(Blocked){ct.ThrowIfCancellationRequested();return null;}
    }
    private static string[][] Groups(IEnumerable<string> ids)
    {
        var sorted=ids.Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).Chunk(500).ToArray();
        return sorted.Length==0?new[]{Array.Empty<string>()}:sorted;
    }
    private static IReadOnlyList<CrmRaw>? Many(ICrmReadSession s,IEnumerable<CrmQuery> requests,CancellationToken ct)
    {
        var result=new List<CrmRaw>();
        foreach(var q in requests)
        {
            var rows=TryRead(s,q,ct);if(rows is null)return null;result.AddRange(rows);
        }
        return result;
    }
    private static List<Dictionary<string,object?>> Normalize(CrmBinding b,CrmSelection selection,DateTimeOffset asOf,
        IEnumerable<IReadOnlyList<CrmRaw>> groups,Func<IReadOnlyList<CrmRaw>,Dictionary<string,object?>> convert,ref bool complete)
    {
        var rows=new List<Dictionary<string,object?>>();var ids=new HashSet<string>(StringComparer.Ordinal);
        foreach(var group in groups)
        {
            try
            {
                var row=convert(group);
                string id=CrmRows.Validate(b,Crm.Json(row),selection,asOf);
                Guard.Require(ids.Add(id),"CRM_DUPLICATE_SQL_PK");rows.Add(row);
            }
            catch(Blocked){complete=false;}
            catch(ArgumentException){complete=false;}
            catch(OverflowException){complete=false;}
        }
        return rows.OrderBy(x=>(string)x["external_id"]!,StringComparer.Ordinal).ToList();
    }
    private static IEnumerable<IReadOnlyList<CrmRaw>> Singles(IEnumerable<CrmRaw> rows)=>rows.Select(x=>(IReadOnlyList<CrmRaw>)new[]{x});
    private static IEnumerable<IReadOnlyList<CrmRaw>> By(IEnumerable<CrmRaw> rows,string key)
        =>rows.GroupBy(x=>x.Key(key),StringComparer.Ordinal).Select(x=>(IReadOnlyList<CrmRaw>)x.ToArray());
    private static CrmDraft? Draft(CrmBinding b,int profile,CrmSelection sel,IReadOnlyList<CrmRaw>? raw,ICrmReadSession s,
        bool complete,Func<IReadOnlyList<CrmRaw>,Dictionary<string,object?>> f,string? key=null)
    {
        if(raw is null)return null;
        try
        {
            var rows=Normalize(b,sel,s.AsOf,key is null?Singles(raw):By(raw,key),f,ref complete);
            return new(profile,sel,complete,rows);
        }
        catch(Blocked){return null;} // Failed grouping key cannot prove a snapshot.
    }
    private static bool ContainsAll(CrmDraft? draft,IEnumerable<string> expected)
    {
        if(draft is null)return false;
        var ids=draft.Rows.Select(r=>(string)r["external_id"]!).ToHashSet(StringComparer.Ordinal);
        return expected.All(ids.Contains);
    }
    private static CrmRound Finish(ICrmReadSession session,IEnumerable<CrmDraft?> drafts)
    {
        var observed=session.Complete();var start=Crm.Utc(session.Started);var asOf=Crm.Utc(session.AsOf);var end=Crm.Utc(observed);
        var data=new Dictionary<string,IReadOnlyList<CrmSnapshot>>(StringComparer.Ordinal);
        foreach(var group in drafts.OfType<CrmDraft>().GroupBy(x=>x.Profile))
            data.Add(Crm.Entities[group.Key],group.Select(x=>new CrmSnapshot(Crm.Entities[x.Profile],x.Selection,start,asOf,end,x.Complete,x.Rows,session.QueryRevision(Crm.Entities[x.Profile]))).ToArray());
        return new(observed,data);
    }
    internal static CrmRound Index(ICrmReadSession s,CrmBinding b,CancellationToken ct)
    {
        Guard.Require(b.Registration.WholeRegistry,"CRM_PATIENT_REGISTRY_NOT_AUTHORIZED");
        var draft=Draft(b,0,CrmSelection.All(),TryRead(s,new(0),ct),s,true,g=>CrmNormalize.Patient(g[0],b.Registration.Zone));
        return Finish(s,new[]{draft});
    }
    private static string[] Missing(IReadOnlyList<CrmRaw>? raw,IEnumerable<CrmKnown> expected)
    {
        if(raw is null)return Array.Empty<string>();
        var ids=raw.Select(r=>r.Key("ID")).ToHashSet(StringComparer.Ordinal);
        return expected.Where(k=>!ids.Contains(k.Id)).Select(k=>k.Id).Distinct().Order(StringComparer.Ordinal).ToArray();
    }
    private static IEnumerable<string> Keys(IEnumerable<CrmRaw> rows,string key)=>rows.Select(r=>r.MaybeKey(key)).OfType<string>();
    private static bool CellMatches(CrmRaw cell,CrmRaw obj)
    {
        var t=CrmNormalize.CellTimes(cell);
        return cell.NeedInt("ID_Armchairs")==obj.NeedInt("ID_Armchairs")&&cell.NeedInt("branch_id")==obj.NeedInt("branch_id")&&
            (obj.Int("ID_Staffs") is null||cell.Int("ID_Staffs")==obj.Int("ID_Staffs"))&&
            t.Start>=obj.NeedDate("PlanStart")&&t.End<=obj.NeedDate("PlanEnd");
    }
    private static bool Covers(CrmRaw item,IReadOnlyList<CrmRaw> cells,DateTime from,DateTime to,string link)
    {
        DateTime a=item.NeedDate("PlanStart"),b=item.NeedDate("PlanEnd");
        if(b<=a)return false;
        var lo=a>from?a:from;var hi=b<to?b:to;if(hi<=lo)return true;
        var linked=cells.Where(c=>c.Int(link)==item.NeedInt("ID")).ToArray();
        if(linked.Length==0||linked.Any(c=>!CellMatches(c,item)))return false;
        var intervals=linked.Select(CrmNormalize.CellTimes).OrderBy(x=>x.Start);
        var covered=lo;
        foreach(var t in intervals){if(t.End<=covered)continue;if(t.Start>covered)return false;covered=t.End;if(covered>=hi)return true;}
        return false;
    }
    private static bool Occupancy(IReadOnlyList<CrmRaw>? cells,IReadOnlyList<CrmRaw>? reserves,IReadOnlyList<CrmRaw>? visits,
        DateTime from,DateTime to,DateTime asOf)
    {
        if(cells is null||reserves is null||visits is null)return false;
        try
        {
            var z=reserves.ToDictionary(r=>r.NeedInt("ID"));var v=visits.ToDictionary(r=>r.NeedInt("ID"));
            foreach(var c in cells)
            {
                if(c.Bit("IsWorkingTime")&&c.Int("ID_Staffs") is null)return false;
                _=CrmNormalize.CellTimes(c);
                if(c.Int("ID_TimeReserves") is int rid&&(!z.TryGetValue(rid,out var reserve)||!CellMatches(c,reserve)))return false;
                if(c.Int("ID_Receptions") is int aid&&(!v.TryGetValue(aid,out var visit)||!CellMatches(c,visit)))return false;
            }
            if(reserves.Any(x=>!x.Bit("calendar_linked")||!Covers(x,cells,from,to,"ID_TimeReserves")))return false;
            foreach(var r in visits)
            {
                string status=CrmNormalize.AppointmentStatus(r.Date("PatientAppeared"),r.Date("ReceptionStarted"),r.Date("ReceptionEnded"),
                    r.Date("ReceptionCanceled"),r.Int("ID_ReceptionCancelReasons"),asOf);
                if(status!="cancelled"&&!Covers(r,cells,from,to,"ID_Receptions"))return false;
            }
            return true;
        }
        catch(Blocked){return false;}catch(ArgumentException){return false;}
    }
    internal static CrmRound Calendar(ICrmReadSession s,IReadOnlyDictionary<string,CrmBinding> bindings,CrmInterest? interest,
        CrmKnown[] knownReserves,CrmKnown[] knownVisits,CancellationToken ct)
    {
        var z=bindings["practitioner"].Registration.Zone;var reg=bindings["practitioner"].Registration;
        DateOnly day=s.Day;
        string M(int n)=>Crm.LocalMidnight(day.AddDays(n),z);
        var reserveFrom=Guard.Utc(M(-7));var visitFrom=Guard.Utc(M(-30));var to=Guard.Utc(M(181));var history=Guard.Utc(M(-365));
        var reserveScope=CrmSelection.TimeWindow(M(-7),M(181));var visitScope=CrmSelection.TimeWindow(M(-30),M(181));
        var workScope=CrmSelection.DateWindow(day.AddDays(-7),day.AddDays(181));
        var drafts=new List<CrmDraft?>();
        var cells=TryRead(s,new(3),ct);var reserves=TryRead(s,new(4),ct);var calendar=TryRead(s,new(5),ct);
        IReadOnlyList<CrmRaw>? selected=null;
        if(interest is not null)
        {
            if(interest.Patients.Length==0)selected=Array.Empty<CrmRaw>();
            else selected=Many(s,Groups(interest.Patients).Select(g=>new CrmQuery(5,1,Patients:g)),ct);
        }
        // Only previously accepted/known IDs from the local registered flow
        // are used for id_set. No arbitrary server-supplied ID or SQL.
        string[] absentReserves=Missing(reserves,knownReserves.Where(k=>k.Start<to&&k.End>reserveFrom));
        string[] absentVisits=Missing(calendar,knownVisits.Where(k=>k.Start<to&&k.End>visitFrom));
        if(interest is not null&&selected is not null)
        {
            var patients=interest.Patients.ToHashSet(StringComparer.Ordinal);
            absentVisits=absentVisits.Concat(Missing(selected,knownVisits.Where(k=>k.Patient is not null&&patients.Contains(k.Patient)&&k.End>history)))
                .Distinct().Order(StringComparer.Ordinal).ToArray();
        }
        var rereadR=absentReserves.Chunk(500).Select(g=>(Ids:g,Rows:TryRead(s,new(4,2,Known:g),ct))).ToArray();
        var rereadV=absentVisits.Chunk(500).Select(g=>(Ids:g,Rows:TryRead(s,new(5,2,Known:g),ct))).ToArray();
        var allReserves=(reserves??Array.Empty<CrmRaw>()).Concat(rereadR.SelectMany(g=>g.Rows??Array.Empty<CrmRaw>())).ToArray();
        var allVisits=(calendar??Array.Empty<CrmRaw>()).Concat(selected??Array.Empty<CrmRaw>()).Concat(rereadV.SelectMany(g=>g.Rows??Array.Empty<CrmRaw>())).ToArray();
        bool unresolved=rereadR.Any(g=>g.Rows is null||!g.Ids.All(Keys(g.Rows,"ID").ToHashSet(StringComparer.Ordinal).Contains))||
            rereadV.Any(g=>g.Rows is null||!g.Ids.All(Keys(g.Rows,"ID").ToHashSet(StringComparer.Ordinal).Contains));
        bool occupancy=!unresolved&&Occupancy(cells,reserves,calendar,day.AddDays(-7).ToDateTime(TimeOnly.MinValue),
            day.AddDays(181).ToDateTime(TimeOnly.MinValue),s.AsOfLocal);
        var work=Draft(bindings["work_interval"],3,workScope,cells?.Where(r=>r.Bit("IsWorkingTime")).ToArray(),s,
            occupancy,g=>CrmNormalize.Work(g[0],z));
        drafts.Add(work);
        var reserveDraft=Draft(bindings["schedule_block"],4,reserveScope,reserves,s,occupancy,g=>CrmNormalize.Reserve(g[0],z));
        drafts.Add(reserveDraft);
        var appointmentDraft=Draft(bindings["appointment"],5,visitScope,calendar,s,occupancy,g=>CrmNormalize.Appointment(g[0],z,s.AsOfLocal,true));
        drafts.Add(appointmentDraft);
        foreach(var r in rereadR)
            drafts.Add(Draft(bindings["schedule_block"],4,CrmSelection.Known(r.Ids),r.Rows,s,
                r.Rows is not null&&r.Rows.All(x=>x.Bit("calendar_linked")&&cells is not null&&
                    x.NeedDate("PlanStart")>=day.AddDays(-7).ToDateTime(TimeOnly.MinValue)&&
                    x.NeedDate("PlanEnd")<=day.AddDays(181).ToDateTime(TimeOnly.MinValue)&&
                    Covers(x,cells,day.AddDays(-7).ToDateTime(TimeOnly.MinValue),day.AddDays(181).ToDateTime(TimeOnly.MinValue),"ID_TimeReserves")),
                g=>CrmNormalize.Reserve(g[0],z)));
        foreach(var r in rereadV)
            drafts.Add(Draft(bindings["appointment"],5,CrmSelection.Known(r.Ids),r.Rows,s,true,g=>CrmNormalize.Appointment(g[0],z,s.AsOfLocal,true)));
        if(interest is not null)
        {
            var wanted=interest.Patients.ToHashSet(StringComparer.Ordinal);
            var selectedDraft=Draft(bindings["appointment"],5,CrmSelection.Patients(interest,M(-365),Crm.Utc(s.AsOf),true),selected,s,true,g=>{
                Guard.Require(wanted.Contains(g[0].Key("ID_Patients")),"CRM_INTEREST_PATIENT");
                return CrmNormalize.Appointment(g[0],z,s.AsOfLocal,true);
            });
            drafts.Add(selectedDraft);
        }
        // Q3 includes all relevant references outside the common window.
        var staff=reg.Staff.Concat(Keys(cells??Array.Empty<CrmRaw>(),"ID_Staffs"))
            .Concat(Keys(allReserves,"ID_Staffs")).Concat(Keys(allVisits,"ID_Staffs")).Distinct().Order(StringComparer.Ordinal).ToArray();
        if(interest is not null)
        {
            IReadOnlyList<CrmRaw>? details=interest.Patients.Length==0?Array.Empty<CrmRaw>():
                Many(s,Groups(interest.Patients).SelectMany(p=>Groups(staff).Select(st=>new CrmQuery(1,Patients:p,Staff:st))),ct);
            var wanted=interest.Patients.ToHashSet(StringComparer.Ordinal);
            bool detailsComplete=details is not null;
            var detailDraft=Draft(bindings["patient_details"],1,CrmSelection.Patients(interest,null,Crm.Utc(s.AsOf),false),details,s,detailsComplete,g=>{
                Guard.Require(wanted.Contains(g[0].Key("patient_id")),"CRM_INTEREST_PATIENT");
                var row=CrmNormalize.Details(g,z);
                if(cells is null||reserves is null||calendar is null||selected is null||
                    rereadR.Any(r=>r.Rows is null)||rereadV.Any(r=>r.Rows is null))
                {
                    ((Dictionary<string,object?>)row["data"]!).Remove("related_practitioner_ids");
                    row["unavailable_fields"]=((string[])row["unavailable_fields"]!).Append("related_practitioner_ids").Distinct().Order(StringComparer.Ordinal).ToArray();
                }
                return row;
            },"patient_id");
            if(detailDraft is not null)
            {
                detailDraft=detailDraft with{Complete=detailDraft.Complete&&ContainsAll(detailDraft,interest.Patients)};
                drafts.Add(detailDraft);
            }
            var related=Keys(details??Array.Empty<CrmRaw>(),"related_staff_id");
            staff=staff.Concat(related).Distinct().Order(StringComparer.Ordinal).ToArray();
            var staffGroups=Groups(staff);var receptionGroups=Groups(Keys(allVisits,"ID"));var reserveGroups=Groups(Keys(allReserves,"ID"));
            int groups=Math.Max(staffGroups.Length,Math.Max(receptionGroups.Length,reserveGroups.Length));
            var queries=Enumerable.Range(0,groups).Select(i=>new CrmQuery(2,Staff:i<staffGroups.Length?staffGroups[i]:Array.Empty<string>(),
                Receptions:i<receptionGroups.Length?receptionGroups[i]:Array.Empty<string>(),
                Reserves:i<reserveGroups.Length?reserveGroups[i]:Array.Empty<string>()));
            var practitioners=Many(s,queries,ct);
            bool closureComplete=calendar is not null&&reserves is not null&&cells is not null&&selected is not null&&details is not null&&
                rereadR.All(r=>r.Rows is not null)&&rereadV.All(r=>r.Rows is not null);
            var practitionerDraft=Draft(bindings["practitioner"],2,CrmSelection.Practitioners(interest,day,z),practitioners,s,closureComplete,
                g=>CrmNormalize.Practitioner(g,z),"staff_id");
            if(practitionerDraft is not null)
                drafts.Add(practitionerDraft with{Complete=practitionerDraft.Complete&&ContainsAll(practitionerDraft,staff)});
        }
        // If a normalized reference disappeared because a required value was
        // invalid, the affected calendar coverage must not be announced full.
        if(work is null||reserveDraft is null||appointmentDraft is null||
            !work.Complete||!reserveDraft.Complete||!appointmentDraft.Complete)
        {
            for(int i=0;i<drafts.Count;i++)
                if(drafts[i] is CrmDraft d&&d.Profile is >=3 and <=5&&d.Selection.Kind is "date_window" or "time_window")
                    drafts[i]=d with{Complete=false};
        }
        return Finish(s,drafts);
    }
}
