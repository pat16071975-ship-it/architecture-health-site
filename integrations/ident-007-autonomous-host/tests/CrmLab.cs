// All identities, patients, schedules, credentials and HTTP responses in
// this test assembly are synthetic. It never opens a SQL connection.
using System.Net;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

internal static class CrmLab
{
    private static readonly DateTimeOffset At=new(2026,12,3,7,30,0,TimeSpan.Zero);
    private static readonly DateTimeOffset Now=At.AddSeconds(3);
    private static readonly CrmRegistration Reg=new("synthetic","11111111-1111-4111-8111-111111111111",
        "22222222-2222-4222-8222-222222222222","33333333-3333-4333-8333-333333333333",
        "synthetic-pz","Asia/Novosibirsk",new Uri("https://synthetic.invalid/"),true,new[]{"3"},new[]{"42"});
    private static readonly string[] Interests=Enumerable.Range(1001,1200).Select(Crm.Id).ToArray();
    private static readonly CrmInterest Revision=new("synthetic-revision",Interests.Order(StringComparer.Ordinal).ToArray(),Crm.Utc(At.AddMinutes(-1)));
    private static byte[] Token(string entity)=>Encoding.ASCII.GetBytes(Guard.Hash(Encoding.UTF8.GetBytes("SYNTHETIC_ONLY_"+entity)));
    private static CrmBinding Bind(string entity)=>new(Reg,entity,Crm.Uuid(),CrmProfiles.Hash(entity),Guard.Hash(Token(entity)));
    private static void Check(bool ok,string code)=>Guard.Require(ok,"LAB_CRM_"+code);
    private static void Reject(Action action,string code)
    {try{action();}catch(Blocked){return;}throw new Blocked("LAB_CRM_EXPECTED_REJECTION_"+code);}
    private static async Task RetryExpected(Func<Task> action,string code)
    {try{await action();}catch(Retry){return;}throw new Blocked("LAB_CRM_EXPECTED_RETRY_"+code);}
    private static CrmRaw Row(params (string,object?)[] p)=>new(Crm.Obj(p));
    private static readonly byte[] Version={0,0,0,0,0,0,0,1};
    private static DateTime Day(int offset,int hour=0,int minute=0)=>new DateTime(2026,12,3).AddDays(offset).AddHours(hour).AddMinutes(minute);
    private static CrmRaw Patient(int id,string phone,string mobile,string birthday="2000-01-02")=>Row(
        ("patient_id",id),("Surname","Synthetic"),("Name","Patient"),("Patronymic",""),("Birthday",birthday),
        ("Phone",phone),("MobilePhone",mobile),("CardNumber","TEST-"+id),("Status",0));
    private static CrmRaw Detail(int id,int? staff)=>Row(("patient_id",id),("Email",""),
        ("Sex",(byte)0),("first_started",Day(-100,9)),("last_started",Day(-1,9)),("completed_count",3L),("related_staff_id",staff));
    private static CrmRaw Staff(int id,int chair)=>Row(("staff_id",id),("Surname","Synthetic"),("Name","Doctor"),("Patronymic",""),
        ("Archive",false),("specialty_id",8),("specialty_name","Synthetic specialty"),("DateTimeChanged",Day(0,9)),("RowVersion",Version),
        ("branch_id",3),("BranchName","Synthetic branch"),("company_name","Synthetic company"),("chair_id",(byte)chair),("NameArmchair","Synthetic chair"));
    private static CrmRaw Cell(int id,int start,int end,int? visit,int? reserve)=>Row(("ID",id),("ID_Staffs",42),
        ("DateOfWork",Day(1)),("ID_Armchairs",(byte)5),("branch_id",3),("TimeStartValue",TimeSpan.FromHours(10)+TimeSpan.FromMinutes(start)),
        ("TimeEndValue",TimeSpan.FromHours(10)+TimeSpan.FromMinutes(end)),("IsWorkingTime",true),
        ("ID_Receptions",visit),("ID_TimeReserves",reserve),("DateTimeChanged",Day(0,9)),("RowVersion",Version));
    private static CrmRaw Reserve(int id,int day,int hour,int minute,int? staff,int chair,bool linked)=>Row(("ID",id),("ID_Staffs",staff),
        ("ID_Armchairs",(byte)chair),("branch_id",3),("PlanStart",Day(day,hour,minute)),("PlanEnd",Day(day,hour,minute).AddMinutes(15)),
        ("ID_TimeReserveTypes",2),("calendar_linked",linked),("DateTimeChanged",Day(0,9)),("RowVersion",Version));
    private static CrmRaw Visit(int id,int day,int hour,int minute,int staff,int chair,int patient=1001)=>Row(("ID",id),("ID_Patients",patient),
        ("ID_Staffs",staff),("ID_Armchairs",(byte)chair),("branch_id",3),("PlanStart",Day(day,hour,minute)),("PlanEnd",Day(day,hour,minute).AddMinutes(15)),
        ("ReceptionAdded",Day(-5,9)),("PatientAppeared",null),("ReceptionStarted",null),("ReceptionEnded",null),("ReceptionCanceled",null),
        ("ID_ReceptionCancelReasons",null),("transfer_from_in_scope",null),("has_transfer_from",0),("successor_count",0L),("successor_id",null),
        ("DateTimeChanged",Day(0,9)),("RowVersion",Version));
    private sealed class Session(bool broken=false):ICrmReadSession
    {
        public DateTimeOffset Started=>At.AddSeconds(-2);
        public DateTimeOffset AsOf=>At;
        public DateTime AsOfLocal=>Crm.Local(At,Reg.Zone);
        public DateOnly Day=>DateOnly.FromDateTime(AsOfLocal);
        internal readonly List<CrmQuery> Requests=new();
        internal bool Finished;
        public IReadOnlyList<CrmRaw> Read(CrmQuery q,CancellationToken ct)
        {
            ct.ThrowIfCancellationRequested();Check(!Finished,"SQL_AFTER_COMPLETE");Requests.Add(q);
            foreach(var group in new[]{q.Patients,q.Staff,q.Known,q.Receptions,q.Reserves})Check(group is null||group.Length<=500,"SQL_GROUP");
            return q.Profile switch{
                0=>Enumerable.Range(1001,501).Select(i=>Patient(i,i switch{1001=>"",1002=>"unparseable",1003=>"+7 (999) 123-45-67; extension 4",_=>"89991234567"},
                    i==1002?"unparseable":"",i==1001?"1985":i==1002?"unknown":"2000-01-02")).ToArray(),
                1=>q.Patients!.SelectMany(id=>{
                    var ids=q.Staff??Array.Empty<string>();
                    return ids.Length==0?new[]{Detail(Crm.IntId(id),null)}:ids.Select(st=>Detail(Crm.IntId(id),Crm.IntId(st))).ToArray();
                }).ToArray(),
                2=>q.Staff!.Select(st=>{int id=Crm.IntId(st);return Staff(id,id==42?5:6);}).ToArray(),
                3=>new[]{Cell(501,0,15,901,null),Cell(502,15,30,null,802)},
                4=>q.Mode==2?q.Known!.Where(x=>x=="803").Select(_=>Reserve(803,300,10,0,78,6,false)).ToArray():
                    new[]{Reserve(802,1,10,15,null,5,!broken)},
                5=>q.Mode==2?q.Known!.Where(x=>x=="903").Select(_=>Visit(903,300,11,0,79,6)).ToArray():
                    q.Mode==1?q.Patients!.Contains("1001")?new[]{Visit(901,1,10,0,42,5),Visit(902,300,10,0,77,6),Visit(903,300,11,0,79,6)}:Array.Empty<CrmRaw>():
                    new[]{Visit(901,1,10,0,42,5)},
                _=>throw new Blocked("LAB_CRM_SQL_PROFILE")};
        }
        public DateTimeOffset Complete(){Check(!Finished,"SQL_COMPLETE_ONCE");Finished=true;return At.AddSeconds(1);}
        public void Dispose(){}
    }
    private static CrmKnown Old(string id,string? patient)=>new(id,"3",patient,Crm.LocalToUtc(Day(1,11),Reg.Zone),Crm.LocalToUtc(Day(1,11,15),Reg.Zone));
    private sealed class Files:ICrmFiles
    {
        internal readonly Dictionary<string,byte[]> Values=new(StringComparer.Ordinal);
        internal string? Interrupt;
        public string[] Names()=>Values.Keys.ToArray();
        public byte[] Read(string name)=>Values[name].ToArray();
        public void Publish(string name,byte[] raw,bool replace=false)
        {
            if(Interrupt==name)throw new Blocked("LAB_CRM_INTERRUPTED");
            if(replace)Values[name]=raw.ToArray();else Check(Values.TryAdd(name,raw.ToArray()),"FILE_OVERWRITE");
        }
        public void Remove(string name)
        {if(Interrupt=="REMOVE")throw new Blocked("LAB_CRM_INTERRUPTED");Values.Remove(name);}
        public void EnsureCapacity(long n)=>Check(n>0,"CAPACITY");
    }
    private sealed class InterestStore:ICrmInterestStore
    {
        private CrmInterest? current;
        public CrmInterest? Load()=>current;
        public void Save(CrmInterest value)=>current=value;
    }
    private static byte[] Ack(CrmBinding b,CrmPage p,string status="accepted")=>JsonSerializer.SerializeToUtf8Bytes(new{
        contract_version=1,dataset=Crm.Dataset,entity_type=b.Entity,source_id=b.Source,stream_id=b.Stream,
        batch_id=p.Batch,sequence=p.Sequence,payload_sha256=p.Digest,accepted_at=Crm.Utc(Now),status});
    private sealed class SyntheticHttp(CrmBinding b):HttpMessageHandler
    {
        internal readonly SortedDictionary<long,byte[]> Accepted=new();
        private readonly List<byte[]> snapshot=new();
        internal long Applied;
        internal bool LoseNextAck,Paused,ExpireOnce,InterestFailure;
        internal int InitialRequests,RetryCount;
        private static HttpResponseMessage Reply(int code,byte[] raw)
        {
            var response=new HttpResponseMessage((HttpStatusCode)code){Content=new ByteArrayContent(raw)};
            response.Content.Headers.ContentType=new MediaTypeHeaderValue("application/json");return response;
        }
        private static HttpResponseMessage Json(int code,object value)=>Reply(code,JsonSerializer.SerializeToUtf8Bytes(value));
        private static HttpResponseMessage Error(int code,string name,bool retry)=>Json(code,new{code=name,request_id=Crm.Uuid(),retryable=retry});
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage req,CancellationToken ct)
        {
            var auth=req.Headers.Authorization;
            Check(req.RequestUri!.Scheme=="https"&&req.RequestUri.Host=="synthetic.invalid"&&
                auth is not null&&auth.Scheme=="Bearer"&&auth.Parameter==Encoding.ASCII.GetString(Token(b.Entity))&&
                req.Headers.Accept.Any(x=>x.MediaType=="application/json"),"HTTP_BINDING");
            string route=req.RequestUri.AbsolutePath,query=req.RequestUri.Query;
            if(route=="/api/ident-bridge/v1/crm/status")
            {
                Check(req.Method==HttpMethod.Get&&query==""&&req.Content is null,"STATUS_REQUEST");
                CrmPage? last=Accepted.Count==0?null:CrmPage.Read(Accepted.Values.Last(),b,Now);
                return Json(200,new{contract_version=1,dataset=Crm.Dataset,entity_type=b.Entity,source_id=b.Source,stream_id=b.Stream,
                    status=Paused?"paused":"ready",accepted_batches=Accepted.Count,max_sequence=Accepted.Count,
                    last_batch_id=last?.Batch,last_payload_sha256=last?.Digest,last_accepted_at=last is null?null:Crm.Utc(Now),
                    last_applied_sequence=Applied,projection_state=last is null?"not_started":Applied==Accepted.Count?"current":"pending",last_error_code=(string?)null});
            }
            if(route=="/api/ident-bridge/v1/crm/interests")
            {
                Check(b.Entity=="patient_details"&&req.Method==HttpMethod.Get&&req.Content is null,"INTEREST_REQUEST");
                if(InterestFailure)return Error(503,"RECEIVER_TEMPORARY_FAILURE",true);
                int page=0;
                if(query=="")InitialRequests++;
                else
                {
                    Check(query.StartsWith("?cursor=",StringComparison.Ordinal),"INTEREST_QUERY");
                    string cursor=Uri.UnescapeDataString(query[8..]);
                    page=cursor=="page 1/+?"?1:cursor=="page 2/+?"?2:throw new Blocked("LAB_CRM_CURSOR");
                    if(ExpireOnce){ExpireOnce=false;return Error(409,"INTEREST_REVISION_EXPIRED",true);}
                }
                return Json(200,new{contract_version=1,dataset=Crm.Dataset,source_id=b.Source,revision=Revision.Revision,
                    patient_external_ids=Revision.Patients.Skip(page*500).Take(500).ToArray(),
                    next_cursor=page==2?null:"page "+(page+1)+"/+?",complete=page==2,generated_at=Revision.GeneratedAt});
            }
            Check(route=="/api/ident-bridge/v1/crm/batches"&&query==""&&req.Method==HttpMethod.Post&&req.Content is not null,"BATCH_REQUEST");
            byte[] raw=await req.Content!.ReadAsByteArrayAsync(ct);
            Check(req.Content.Headers.ContentType?.MediaType=="application/json"&&req.Content.Headers.ContentLength==raw.Length&&
                req.Content.Headers.ContentEncoding.Count==0,"BATCH_FRAMING");
            var p=CrmPage.Read(raw,b,Now);
            if(Accepted.TryGetValue(p.Sequence,out var old))
            {
                if(!raw.SequenceEqual(old))return Error(409,"SEQUENCE_CONFLICT",false);
                RetryCount++;return Reply(200,Ack(b,p,"already_accepted"));
            }
            if(p.Sequence!=Accepted.Count+1)return Error(409,"SEQUENCE_CONFLICT",false);
            if(Paused)return Error(503,"RECEIVER_TEMPORARY_FAILURE",true);
            snapshot.Add(raw.ToArray());
            if(p.Last){_ = CrmPage.ReadRound(snapshot,b,Now);snapshot.Clear();Applied=p.Sequence;}
            Accepted.Add(p.Sequence,raw.ToArray());
            if(LoseNextAck){LoseNextAck=false;throw new HttpRequestException("SYNTHETIC_ACK_LOST");}
            return Reply(200,Ack(b,p));
        }
    }
    private static JsonElement Data(Dictionary<string,object?> row)=>Crm.Json(row).GetProperty("data");
    private static bool Missing(Dictionary<string,object?> row,string field)=>((string[])row["unavailable_fields"]!).Contains(field);
    private static IReadOnlyList<CrmSnapshot> Single(CrmBinding b)
    {
        var row=CrmNormalize.Patient(Patient(1001,"89991234567",""),b.Registration.Zone);
        return new[]{new CrmSnapshot("patient_index",CrmSelection.All(),Crm.Utc(At.AddSeconds(-2)),Crm.Utc(At),Crm.Utc(At.AddSeconds(1)),true,new[]{row})};
    }
    internal static async Task Run()
    {
        var bindings=Crm.Entities.ToDictionary(e=>e,Bind,StringComparer.Ordinal);
        foreach(var b in bindings.Values){Check(CrmProfiles.Read(b.Entity).Length>0,"SQL_RESOURCE");Check(CrmProfiles.Hash(b.Entity)==b.QueryHash,"SQL_HASH");}
        Console.WriteLine("CRM_SQL_PROFILE_HASHES=6/6 PASS");
        var indexSession=new Session();var index=CrmExtract.Index(indexSession,bindings["patient_index"],CancellationToken.None);
        var r=index.Snapshots["patient_index"][0].Records;
        Check(indexSession.Finished&&r.Count==501&&index.Snapshots["patient_index"][0].Complete,"INDEX");
        Check(Data(r[0]).GetProperty("phones").GetArrayLength()==0&&!Missing(r[0],"phones"),"PHONE_EMPTY");
        Check(Data(r[1]).GetProperty("phones").ValueKind==JsonValueKind.Null&&Missing(r[1],"phones"),"PHONE_UNAVAILABLE");
        Check(Data(r[2]).GetProperty("phones").GetArrayLength()==1&&Missing(r[2],"phones"),"PHONE_PARTIAL");
        Check(Data(r[3]).GetProperty("phones").GetArrayLength()==1&&!Missing(r[3],"phones"),"PHONE_COMPLETE");
        Check(Data(r[0]).GetProperty("birth_precision").GetString()=="year"&&Data(r[1]).GetProperty("birth_precision").GetString()=="unknown","BIRTH");
        Check(Data(r[0]).GetProperty("record_status").GetString()=="unknown","PATIENT_STATUS");
        Reject(()=>CrmExtract.Index(new Session(),bindings["patient_index"] with{Registration=Reg with{WholeRegistry=false}},CancellationToken.None),"WHOLE_REGISTRY");
        var session=new Session();var round=CrmExtract.Calendar(session,bindings,Revision,new[]{Old("803",null)},new[]{Old("903","1001")},CancellationToken.None);
        Check(session.Finished&&round.Snapshots.Count==5,"CALENDAR_PROFILES");
        var details=round.Snapshots["patient_details"].Single();
        Check(details.Complete&&details.Records.Count==1200&&Data(details.Records[0]).GetProperty("completed_visit_count").GetInt64()==3,"DETAILS_GROUPS");
        Check(session.Requests.Count(x=>x.Profile==1)==3&&session.Requests.Any(x=>x.Profile==5&&x.Mode==2&&x.Known!.Contains("903"))&&
            session.Requests.Any(x=>x.Profile==4&&x.Mode==2&&x.Known!.Contains("803")),"REREAD");
        Check(session.Requests.Any(x=>x.Profile==2&&x.Receptions!.Contains("902")&&x.Receptions.Contains("903")&&x.Reserves!.Contains("803")),
            "CLOSURE_OUTSIDE_WINDOW");
        Check(round.Snapshots["appointment"].Any(x=>x.Selection.Kind=="patient_set"&&x.Records.Any(y=>(string)y["external_id"]! == "902")),"FUTURE");
        Check(round.Snapshots["practitioner"].Single().Records.Any(y=>(string)y["external_id"]! == "77"),"FUTURE_DOCTOR");
        var broken=CrmExtract.Calendar(new Session(true),bindings,Revision,Array.Empty<CrmKnown>(),Array.Empty<CrmKnown>(),CancellationToken.None);
        Check(!broken.Snapshots["work_interval"].Single().Complete&&!broken.Snapshots["schedule_block"][0].Complete,"PARTIAL_OCCUPANCY");
        Check(CrmNormalize.AppointmentStatus(null,null,null,null,null,Day(0,15))=="unknown"&&
            CrmNormalize.AppointmentStatus(null,Day(-1,9),Day(-1,10),null,null,Day(0,15))=="done"&&
            CrmNormalize.AppointmentStatus(null,Day(-1,9),Day(-1,10),Day(-1,11),null,Day(0,15))=="unknown"&&
            CrmNormalize.AppointmentStatus(null,null,null,Day(-1,9),2,Day(0,15))=="cancelled"&&
            CrmNormalize.AppointmentStatus(null,null,null,null,2,Day(0,15))=="unknown"&&
            CrmNormalize.AppointmentStatus(Day(0,16),null,null,null,null,Day(0,15))=="unknown","STATUS_EVIDENCE");
        // Q6 enrichment uses the same completed-visit classifier as AZ,
        // and a distinct same-patient/same-branch chronological predecessor.
        var q6b=bindings["appointment"];
        Check(Guard.Hash(Encoding.UTF8.GetBytes(CrmProfiles.ReadExtraction("appointment")))==CrmProfiles.VisitEvidenceR2Hash,"Q6_R2_HASH");
        Check(CrmProfiles.Hash("appointment")==q6b.QueryHash&&q6b.QueryHash!=CrmProfiles.VisitEvidenceR2Hash,"Q6_ORIGINAL_BINDING");
        foreach(var b in bindings.Values.Where(x=>x.Entity!="appointment"))
            Check(!CrmProfiles.Accepts(b,CrmProfiles.VisitEvidenceR2Hash),"Q6_REVISION_SCOPE");
        Check(!CrmProfiles.Accepts(q6b,new string('0',64)),"Q6_UNKNOWN_HASH");
        CrmRaw Evidence(int id,DateTime? actualStart,DateTime? actualEnd,DateTime? consult,DateTime? treat,
            long count,int? previous,DateTime? previousEnd)
            =>Row(("ID",id),("ID_Patients",1001),("ID_Staffs",42),("ID_Armchairs",(byte)5),("branch_id",3),
                ("PlanStart",Day(-1,9)),("PlanEnd",Day(-1,10)),("ReceptionAdded",Day(-5,9)),
                ("PatientAppeared",null),("ReceptionStarted",actualStart),("ReceptionEnded",actualEnd),
                ("ReceptionCanceled",null),("ID_ReceptionCancelReasons",null),("transfer_from_in_scope",null),
                ("has_transfer_from",0),("successor_count",0L),("successor_id",null),
                ("DateTimeChanged",Day(0,9)),("RowVersion",Version),
                ("FirstConsultation",consult),("FirstTreat",treat),("prior_count",count),
                ("prior_id",previous),("prior_ended_at",previousEnd));
        var st=Day(-1,9);var en=Day(-1,10);var before=Day(-2,10);
        var primary=CrmNormalize.Appointment(Evidence(910,st,en,st,null,0,null,null),Reg.Zone,Crm.Local(At,Reg.Zone),true);
        var repeat=CrmNormalize.Appointment(Evidence(911,st,en,Day(-5,9),Day(-4,9),1,909,before),Reg.Zone,Crm.Local(At,Reg.Zone),true);
        var consulted=CrmNormalize.Appointment(Evidence(912,st,en,Day(-5,9),null,1,909,before),Reg.Zone,Crm.Local(At,Reg.Zone),true);
        var pending=CrmNormalize.Appointment(Evidence(913,null,null,Day(-5,9),Day(-4,9),1,909,before),Reg.Zone,Crm.Local(At,Reg.Zone),true);
        var tie=CrmNormalize.Appointment(Evidence(914,st,en,null,null,2,909,before),Reg.Zone,Crm.Local(At,Reg.Zone),true);
        var bad=CrmNormalize.Appointment(Evidence(915,st,en,st.AddDays(1),null,1,915,before),Reg.Zone,Crm.Local(At,Reg.Zone),true);
        Check(Data(primary).GetProperty("source_visit_type").GetString()=="primary","Q6_PRIMARY");
        Check(Data(repeat).GetProperty("source_visit_type").GetString()=="repeat","Q6_REPEAT");
        Check(Data(consulted).GetProperty("source_visit_type").GetString()=="consulted","Q6_CONSULTED");
        Check(Data(repeat).GetProperty("previous_completed_appointment_external_id").GetString()=="909"&&
            Data(repeat).GetProperty("rescheduled_from_external_id").ValueKind==JsonValueKind.Null,"Q6_PREVIOUS_NOT_TRANSFER");
        Check(Missing(pending,"source_visit_type")&&Data(pending).GetProperty("previous_completed_appointment_external_id").GetString()=="909","Q6_PENDING_NOT_CLASSIFIED");
        Check(Missing(tie,"source_visit_type")&&Missing(tie,"previous_completed_appointment_external_id")&&Missing(tie,"previous_completed_ended_at"),"Q6_TIE");
        Check(Missing(bad,"source_visit_type")&&Missing(bad,"previous_completed_appointment_external_id"),"Q6_BAD_EVIDENCE");
        Check(Data(primary).GetProperty("previous_completed_appointment_external_id").ValueKind==JsonValueKind.Null&&
            !Missing(primary,"previous_completed_appointment_external_id"),"Q6_NO_PREVIOUS");
        foreach(var row in new[]{primary,repeat,consulted,pending,tie,bad})
            CrmRows.ValidateVisitEvidence(Crm.Json(row),(string)row["external_id"]!,At,true);
        Reject(()=>CrmRows.ValidateVisitEvidence(Crm.Json(repeat),"911",At,false),"Q6_OLD_HASH_NEW_FIELDS");
        var oldSnapshot=round.Snapshots["appointment"].First();
        var revisedSnapshot=oldSnapshot with {Records=new[]{primary,repeat,consulted,pending,tie,bad},QueryRevision=CrmProfiles.VisitEvidenceR2Hash};
        var oldPackets=CrmPacketizer.Build(q6b,new[]{oldSnapshot},1,Now);
        var newPackets=CrmPacketizer.Build(q6b,new[]{revisedSnapshot},oldPackets.Count+1,Now);
        var replay=CrmPage.ReadRound(oldPackets.Concat(newPackets).ToArray(),q6b,Now);
        Check(replay.Length==oldPackets.Count+newPackets.Count,"Q6_OLD_NEW_SEQUENCE");
        Check(JsonDocument.Parse(newPackets[0]).RootElement.GetProperty("query_sha256").GetString()==CrmProfiles.VisitEvidenceR2Hash,"Q6_WIRE_REVISION");
        var damaged=JsonNode.Parse(newPackets[0])!.AsObject();damaged["query_sha256"]=q6b.QueryHash;
        Reject(()=>CrmPage.Read(Encoding.UTF8.GetBytes(damaged.ToJsonString()),q6b,Now),"Q6_NO_RELABEL");
        Console.WriteLine("CRM_Q6_VISIT_EVIDENCE_R2=PASS; PRIMARY_REPEAT_CONSULTED=PASS; UNKNOWN_PRESERVED=PASS; PRIOR_SCOPE_AND_PAIR=PASS; OLD_HASH_REPLAY=PASS; SAME_REGISTRATION=PASS");
        Console.WriteLine("CRM_Q1_Q6_NORMALIZATION=PASS; INTEREST_GROUPS=1200; Q3_CLOSURE=PASS; OCCUPANCY_PARTIAL=PASS");
        var detailB=bindings["patient_details"];var interestHttp=new SyntheticHttp(detailB){ExpireOnce=true};
        using(var rec=CrmReceiver.Synthetic(detailB,()=>Token(detailB.Entity),interestHttp))
        {
            var store=new InterestStore();var cache=new CrmInterestCache(store);
            await cache.Refresh(rec,CancellationToken.None);
            Check(cache.Current!.Patients.Length==1200&&interestHttp.InitialRequests==2&&!cache.Stale,"INTEREST_ATOMIC");
            interestHttp.InterestFailure=true;
            await RetryExpected(()=>cache.Refresh(rec,CancellationToken.None),"INTEREST_OUTAGE");
            Check(cache.Stale&&cache.Current!.Revision==Revision.Revision&&store.Load()!.Patients.Length==1200,"INTEREST_RETAINED");
        }
        foreach(string entity in Crm.Entities)
        {
            var b=bindings[entity];var snapshots=entity=="patient_index"?index.Snapshots[entity]:round.Snapshots[entity];
            var store=new Files();var box=new CrmOutbox(b,store,Now);
            var remote=new SyntheticHttp(b){LoseNextAck=true};
            using var receiver=CrmReceiver.Synthetic(b,()=>Token(entity),remote);
            int reads=0;
            Task<IReadOnlyList<CrmSnapshot>> Extract(DateTimeOffset? previous,CancellationToken ct){reads++;return Task.FromResult(snapshots);}
            var delivery=new CrmDelivery(b,box,receiver,Extract,()=>Now);
            Check(await delivery.Tick(CancellationToken.None)=="SNAPSHOT_PERSISTED","LOCAL_COMMIT");
            long count=box.LastSequence;byte[] first=box.PendingBytes(Now);
            if(entity=="patient_index")Check(count>=2,"PAGE_LIMIT");
            await RetryExpected(async()=>{_ = await delivery.Tick(CancellationToken.None);},"ACK_LOST");
            Check(box.Acked==0&&remote.Accepted.Count==1,"ACK_NOT_INFERRED");
            box=new CrmOutbox(b,store,Now);Check(box.PendingBytes(Now).SequenceEqual(first),"EXACT_PENDING_RESTART");
            delivery=new CrmDelivery(b,box,receiver,Extract,()=>Now);
            while(box.HasPending)Check(await delivery.Tick(CancellationToken.None)=="ACK_PERSISTED","DELIVERY");
            Check(box.Acked==count&&remote.Applied==count&&remote.RetryCount==1&&remote.Accepted[1].SequenceEqual(first)&&reads==1,"ACK_RETRY");
            box=new CrmOutbox(b,store,Now);Check(box.Acked==count&&!box.HasPending&&!store.Names().Any(n=>n.StartsWith("part-",StringComparison.Ordinal)),"CHECKPOINT");
            delivery=new CrmDelivery(b,box,receiver,Extract,()=>Now);
            Check(await delivery.Tick(CancellationToken.None)=="IDLE"&&reads==1,"FIVE_MINUTES");
            remote.Paused=true;
            var paused=new CrmDelivery(b,box,receiver,Extract,()=>Now.AddMinutes(6));
            await RetryExpected(async()=>{_ = await paused.Tick(CancellationToken.None);},"PAUSED");
            Check(box.Acked==count&&reads==1,"PAUSED_NO_NEW_SEQUENCE");
        }
        var bind=bindings["patient_index"];var f=new Files();var b0=new CrmOutbox(bind,f,Now);
        var packets=CrmPacketizer.Build(bind,Single(bind),1,Now);
        f.Interrupt="round.bin";Reject(()=>b0.Append(packets,Now),"UNPUBLISHED");
        f.Interrupt=null;b0=new CrmOutbox(bind,f,Now);
        Check(b0.LastSequence==0&&!b0.HasPending&&f.Names().Length==0,"ORPHANS");
        b0.Append(packets,Now);var p0=CrmPage.Read(packets[0],bind,Now);
        var wrong=JsonNode.Parse(Ack(bind,p0))!.AsObject();wrong["payload_sha256"]=new string('a',64);
        Reject(()=>b0.Ack(JsonSerializer.SerializeToUtf8Bytes(wrong),Now),"ACK_HASH");
        Reject(()=>b0.VerifyRemote(new(1,p0.Batch,new string('b',64),false,0,"pending",null)),"REMOTE_HASH");
        f.Interrupt="checkpoint.bin";Reject(()=>b0.Ack(Ack(bind,p0),Now),"CHECKPOINT_INTERRUPT");
        f.Interrupt=null;b0=new CrmOutbox(bind,f,Now);Check(b0.Acked==1&&!b0.HasPending,"CHECKPOINT_RECOVERED");
        var f2=new Files();var b2=new CrmOutbox(bind,f2,Now);b2.Append(packets,Now);
        f2.Interrupt="REMOVE";Reject(()=>b2.Ack(Ack(bind,p0),Now),"CLEANUP_INTERRUPT");
        f2.Interrupt=null;b2=new CrmOutbox(bind,f2,Now);Check(b2.Acked==1&&!b2.HasPending,"CLEANUP_RECOVERED");
        var invalid=JsonNode.Parse(packets[0])!.AsObject();invalid["scope"]!.AsObject()["selection"]!.AsObject()["unexpected"]=null;
        Reject(()=>CrmPage.Read(JsonSerializer.SerializeToUtf8Bytes(invalid),bind,Now),"CLOSED_SCOPE");
        invalid=JsonNode.Parse(packets[0])!.AsObject();invalid["records"]!.AsArray()[0]!["data"]!.AsObject()["diagnosis"]="SYNTHETIC";
        Reject(()=>CrmPage.Read(JsonSerializer.SerializeToUtf8Bytes(invalid),bind,Now),"CLOSED_ROW");
        Console.WriteLine("CRM_SYNTHETIC_RECEIVER=6/6 PASS; INTERESTS_EXPIRED_RESTART=PASS; LOST_ACK_EXACT_BYTES=PASS; CHECKPOINT_RECOVERY=PASS; STREAM_ISOLATION=PASS; SQL=NONE; HTTP_EXTERNAL=NONE");
    }
    // Same disposable SCM/DPAPI lab as the established financial sender.
    // The LAB service never dispatches the real CRM HTTP/SQL code.
    internal static void Protected(Settings cfg)
    {
        PrivateStore.AssertService();AutonomousLab.RequireSynthetic(cfg);
        using var c=CrmCredentials.OpenActive(cfg);
        Check(c.Registration.Origin.Host=="crm.synthetic.invalid"&&c.Bindings.Count==6&&c.Bindings.Values.Select(b=>b.Stream).Distinct().Count()==6,"PROTECTED_REGISTRATION");
        var b=c.Bindings["patient_index"];var files=new CrmPrivateFiles(b,cfg);var box=new CrmOutbox(b,files,DateTimeOffset.UtcNow);
        if(box.LastSequence==0)
        {
            var raw=CrmPacketizer.Build(b,Single(b),1,DateTimeOffset.UtcNow);box.Append(raw,DateTimeOffset.UtcNow);
            box=new CrmOutbox(b,files,DateTimeOffset.UtcNow);Check(box.PendingBytes(DateTimeOffset.UtcNow).SequenceEqual(raw[0]),"DPAPI_PENDING");
            string name=files.Names().Single(n=>n.StartsWith("part-",StringComparison.Ordinal));
            byte[] cipher=PrivateStore.Read(Path.Combine(PrivateStore.State,"crm-"+b.Stream,name),Dpapi.PrivateStoreLimit,true);
            Check(!cipher.SequenceEqual(raw[0]),"DPAPI_CIPHERTEXT");
            var p=CrmPage.Read(raw[0],b,DateTimeOffset.UtcNow);box.Ack(Ack(b,p),DateTimeOffset.UtcNow);
        }
        box=new CrmOutbox(b,files,DateTimeOffset.UtcNow);
        Check(box.Acked==1&&!box.HasPending,"DPAPI_CHECKPOINT");
        var interests=new CrmPrivateInterests(c.Bindings["patient_details"],cfg);
        if(interests.Load() is null)interests.Save(Revision);
        Check(interests.Load()!.Patients.Length==1200&&interests.Load()!.Revision==Revision.Revision,"DPAPI_INTERESTS");
    }
}
