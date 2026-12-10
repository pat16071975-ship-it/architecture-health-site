// Synthetic result rows only: no clinical patient names, actual source IDs,
// report exports, real credentials or database connections are used here.
using System.Net;
using System.Net.Http.Headers;
using System.Numerics;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Data.SqlTypes;

internal static class AzReportLab
{
    private static readonly DateTimeOffset At=new(2026,12,3,7,30,0,TimeSpan.Zero);
    private static readonly DateTimeOffset Now=At.AddSeconds(3);
    private static readonly DateOnly Day=new(2026,12,2);
    private static readonly AzWindow Window=new(Day,Day.AddDays(1));
    private static readonly TimeZoneInfo Zone=Guard.Zone("Asia/Novosibirsk");
    private const string Org="11111111-1111-4111-8111-111111111111",Source="22222222-2222-4222-8222-222222222222";
    private static void Check(bool ok,string code)=>Guard.Require(ok,"LAB_AZ_"+code);
    private static void Reject(Action a,string code)
    {try{a();}catch(Blocked){return;}throw new Blocked("LAB_AZ_EXPECTED_REJECTION_"+code);}
    private static AzRaw Raw(params (string,object?)[] fields)=>new(AzNormalize.Obj(fields));
    private static BigInteger Money(string s)=>Guard.Money(s,10);
    private static DateTime Local(int day=0,int hour=10,int minute=0)=>Day.AddDays(day).ToDateTime(new TimeOnly(hour,minute));
    private static byte[] Token(string dataset)=>Encoding.ASCII.GetBytes(Guard.Hash(Encoding.UTF8.GetBytes("SYNTHETIC_AZ_"+dataset)));
    private static AzV2Binding Bind(string dataset)=>new(Source,Guid.NewGuid().ToString("D"),dataset,"Asia/Novosibirsk",
        "whole_source_database",AzReportQueries.Hash(dataset),new Uri("https://az.synthetic.invalid/"),Guard.Hash(Token(dataset)));
    private static AzRaw Placement(int id,int folder,int? parent,string name,DateTime? from=null,DateTime? to=null)=>Raw(
        ("ID",id),("ID_ServiceFolders",folder),("ID_ServiceFoldersParent",parent),("Name",name),
        ("DateTimeFrom",from??new DateTime(2020,1,1)),("DateTimeTo",to));
    private static readonly AzRaw[] Groups={Placement(1,1,null,"Основной"),Placement(2,2,1,"Synthetic clinical"),
        Placement(10,10,null,"Зуботехническая лаборатория"),Placement(11,11,10,"Synthetic lab")};
    private static AzRaw Line(int id,int order,int patient,int staff,string price,int count,string discount="0",
        int placement=2,bool company=false,int? companyState=3,int? returns=null,string? deferred=null)
        =>Raw(("line_id",id),("order_id",order),("DateTimeOrder",Local(company?-60:0,9)),("DateTimeBill",Local(company?-60:0,10)),
            ("IsBillFormed",true),("ID_Patients",patient),("ID_Receptions",company?null:800),("ID_Staffs",staff),("ID_OwnCompanies",1),
            ("ID_ServiceCodes",placement+500),("ID_ServiceItems",placement+300),("ID_ServiceGroups",placement),("ID_ServiceGroupCodes",placement),
            ("service_name","Synthetic item "+placement),("CountService",count),("Price",Money(price)),("DiscountSum",Money(discount)),
            ("DeferredDiscountSum",deferred is null?null:Money(deferred)),("IsWarranty",false),("ID_Returns",returns),
            ("ID_Companies",company?61:null),("CompanyPaymentState",company?companyState:null),("DateTimeCompanyPaid",company?Local():null));
    private static AzRaw Control(int order,string gross,string billed)=>Raw(("ID_Orders",order),("Amount",Money(gross)),("AmountWithDiscount",Money(billed)));
    private static AzRaw Payment(int id,int patient,string amount,string checkAmount,int checkId,int? device=9,
        long billMatches=0,int? billId=null,int? billStaff=null)
        =>Raw(("ID",id),("DatePayment",Local(0,0)),("DateTimePayment",Local()),("ID_Patients",patient),("ID_OwnCompanies",1),("ID_Staffs",null),
            ("Payment",Money(amount)),("DateTimeChanged",Local()),("ID_CashDescs",1),("payment_type","Наличная"),("check_id",checkId),
            ("CheckType",1),("reverse_check_id",null),("serial_number","SYNTHETIC-SERIAL"),("registration_number","SYNTHETIC-REGISTRATION"),
            ("register_id",device),("payment_rows",1L),("check_amount",Money(checkAmount)),
            ("bill_match_count",billMatches),("bill_id",billId),("bill_provider_id",billStaff));
    private static AzRaw Visit(int id,int patient)=>Raw(("ID",id),("ID_Patients",patient),("ID_Staffs",71),("ID_OwnCompanies",1),
        ("PlanStart",Local(0,9)),("PlanEnd",Local(0,11)),("PatientAppeared",Local(0,9,55)),
        ("ReceptionStarted",Local().AddMilliseconds(123)),("ReceptionEnded",Local(0,10,30).AddMilliseconds(456)),
        ("ReceptionCanceled",null),("ID_ReceptionCancelReasons",null),("DateTimeChanged",Local(0,11)),("RowVersion",new byte[]{0,0,0,0,0,0,0,1}));
    private static AzReportData Build(string dataset,AzPatientKeys keys,params IReadOnlyList<AzRaw>[] sets)
        =>AzNormalize.Build(dataset,AzReportQueries.Dictionary(dataset)?AzWindow.Dictionary():Window,At.AddSeconds(-1),At,sets,keys,Zone,Local(1,14));
    private static JsonElement Data(Dictionary<string,object?> row)=>JsonSerializer.SerializeToElement(row).GetProperty("data");
    private static string? Field(Dictionary<string,object?> row,string field)=>Data(row).GetProperty(field).GetString();
    private static AzReportData Services(AzPatientKeys keys)
    {
        AzRaw[] lines={Line(1,101,201,71,"100.25",2,"20.50"),Line(2,101,201,71,"100.25",1),Line(3,102,202,72,"300",1,placement:11)};
        AzRaw[] a={Control(101,"300.75","280.25"),Control(102,"300","300")};
        AzRaw[] b={Control(101,"200.50","180"),Control(101,"100.25","100.25"),Control(102,"300","300")};
        var result=Build("service_lines_v1",keys,lines,Groups,a,b);
        Check(result.Coverage=="full_window"&&result.Rows.Count==3,"SERVICE_FULL");
        var diag=result.ServiceDiagnostics??throw new Blocked("LAB_AZ_DIAG_MISSING");
        Check(diag.source_rows==3&&diag.emitted_rows==3&&diag.rejected_rows==0&&diag.rejection_counts.Count==0&&
            diag.rendered.Matches&&diag.payments.Matches&&diag.rendered.emitted_billed=="580.2500000000","FULL_DIAGNOSIS");
        Check(Field(result.Rows[0],"billed_amount")=="180.0000000000"&&
            Data(result.Rows[0]).GetProperty("group_path").GetArrayLength()==1&&Field(result.Rows[2],"line_kind")=="lab","SERVICE_DETAIL");
        var bad=Build("service_lines_v1",keys,lines,Groups,a,new[]{Control(101,"300","300"),Control(102,"300.75","280.25")});
        Check(bad.Coverage=="partial_window","SAME_TOTAL_WRONG_PROVIDER_OR_BILL");
        diag=bad.ServiceDiagnostics??throw new Blocked("LAB_AZ_DIAG_MISSING");
        Check(diag.rendered.Matches&&diag.payments.mismatched_invoices==2&&
            diag.payments.control_billed==diag.payments.emitted_billed,"SAME_TOTAL_DIAGNOSIS");
        bad=Build("service_lines_v1",keys,lines,Groups,new[]{Control(101,"300.75","280.25"),Control(999,"300","300")},
            new[]{Control(101,"300.75","279.25"),Control(102,"300","300")});
        diag=bad.ServiceDiagnostics??throw new Blocked("LAB_AZ_DIAG_MISSING");
        Check(bad.Coverage=="partial_window"&&diag.rendered.missing_invoices==1&&diag.rendered.extra_invoices==1&&
            diag.payments.mismatched_invoices==1&&!diag.rendered.Matches&&!diag.payments.Matches,"BOTH_CONTROLS_DIAGNOSED");
        bad=Build("service_lines_v1",keys,lines,Groups,new[]{Raw(("ID_Orders",101),("Amount",null),("AmountWithDiscount",Money("280.25")))},b);
        diag=bad.ServiceDiagnostics??throw new Blocked("LAB_AZ_DIAG_MISSING");
        Check(bad.Coverage=="partial_window"&&!diag.rendered.valid&&diag.rendered.error=="AZ_SQL_NULL_MONEY"&&
            diag.payments.Matches,"MALFORMED_CONTROL_DIAGNOSIS");
        bad=Build("service_lines_v1",keys,new[]{lines[0],Line(2,101,201,71,"100",1,returns:11),Line(3,102,202,72,"300",1,deferred:"1")},Groups,a,b);
        Check(bad.Coverage=="partial_window"&&bad.Rows.Count==1,"CORRECTION_UNPROVEN");
        diag=bad.ServiceDiagnostics??throw new Blocked("LAB_AZ_DIAG_MISSING");
        Check(diag.rejected_rows==2&&diag.rejection_counts["AZ_SERVICE_RETURN"]==1&&
            diag.rejection_counts["AZ_SERVICE_DEFERRED_DISCOUNT"]==1,"CORRECTION_REASON_COUNTS");
        var ambiguous=Groups.Append(Placement(12,10,null,"Another lab parent")).ToArray();
        bad=Build("service_lines_v1",keys,lines,ambiguous,a,b);
        Check(bad.Coverage=="partial_window"&&bad.Rows.Count==2,"HISTORICAL_PATH_AMBIGUITY");
        diag=bad.ServiceDiagnostics??throw new Blocked("LAB_AZ_DIAG_MISSING");
        Check(diag.rejected_rows==1&&diag.rejection_counts["AZ_GROUP_PARENT_AMBIGUOUS"]==1,"GROUP_REASON_COUNTS");
        // Diagnostics do not add fields to existing transmitted data.
        var wire=AzReportWire.Pack(Bind(result.Dataset),result,1,Now).Single();
        using(var doc=Guard.Parse(wire))
            Check(!doc.RootElement.TryGetProperty("diagnosis",out _)&&!doc.RootElement.GetProperty("control").TryGetProperty("diagnosis",out _),"NO_WIRE_CHANGE");
        Console.WriteLine("AZ_SERVICE_DIAGNOSTICS=PASS; BOTH_CONTROLS=INDEPENDENT; REJECTION_COUNTS=PASS; COVERAGE_GATE=UNCHANGED; WIRE=UNCHANGED");
        return result;
    }
    private static AzRaw R2Line(int id,int order,int patient,int staff,string price,int count,string discount="0",
        bool company=false,int? companyState=1)
        =>Raw(("line_id",id),("order_id",order),("DateTimeOrder",Local(-1,23)),("DateTimeBill",Local(0,10)),
            ("IsBillFormed",true),("ID_Patients",patient),("ID_Receptions",800),("ID_Staffs",staff),("ID_OwnCompanies",1),
            ("ID_ServiceCodes",502),("ID_ServiceItems",302),("ID_ServiceGroups",2),("ID_ServiceGroupCodes",2),
            ("service_name","Synthetic item 2"),("CountService",count),("Price",Money(price)),("DiscountSum",Money(discount)),
            ("DeferredDiscountSum",null),("IsWarranty",false),("ID_Returns",null),("ID_Companies",company?61:null),
            ("CompanyPaymentState",company?companyState:null),("DateTimeCompanyPaid",null));
    private static AzRaw R2Rendered(int id,string gross,string billed,int staff=71,DateTime? date=null)
        =>Raw(("ID_Orders",id),("Amount",Money(gross)),("AmountWithDiscount",Money(billed)),
            ("ID_Staffs",staff),("journal_date",date??Local()));
    private static AzRaw R2Payment(int id,string gross,string ordinary,string company,bool hasCompany,
        string confirmed="0",bool formed=true,int staff=71,DateTime? date=null)
        =>Raw(("ID_Orders",id),("Amount",Money(gross)),("AmountWithDiscount",Money(ordinary)),("InsuranceAmount",Money(company)),
            ("ID_Staffs",staff),("journal_date",date??Local()),("IsBillFormed",formed),("HasInsurance",hasCompany),
            ("HasWarranty",false),("HasCoupon",false),("HasNotWarranty",true),("InsuranceRejectedAmount",Money("0")),
            ("InsuranceConfirmedAmount",Money(confirmed)),("WarrantyAmount",Money("0")),("CouponAmount",Money("0")),
            ("CouponRejectedAmount",Money("0")),("CouponConfirmedAmount",Money("0")),("PaymentDeferredDiscount",Money("0")));
    private static AzReportData ServiceR2(AzPatientKeys keys)
    {
        AzRaw[] source={R2Line(1,101,201,71,"100.25",2,"20.50"),R2Line(2,101,201,71,"100.25",1,company:true),
            R2Line(3,102,202,71,"0",1,company:true)};
        AzRaw[] rendered={R2Rendered(101,"200.50","180"),R2Rendered(101,"100.25","100.25"),R2Rendered(102,"0","0")};
        AzRaw[] payments={R2Payment(101,"300.75","180","100.25",true),R2Payment(102,"0","0","0",true)};
        AzReportData BuildR2(AzRaw[] a,AzRaw[] r,AzRaw[] p)=>AzNormalize.Build("service_lines_v1",Window,At.AddSeconds(-1),At,
            new IReadOnlyList<AzRaw>[]{a,Groups,r,p},keys,Zone,Local(1,14),correctedServiceControls:true);
        var good=BuildR2(source,rendered,payments);
        Check(good.Coverage=="full_window"&&good.Rows.Count==3&&Field(good.Rows[0],"billed_amount")=="180.0000000000"&&
            Field(good.Rows[1],"billed_amount")=="100.2500000000"&&Field(good.Rows[2],"billed_amount")=="0.0000000000","R2_COMPANY_SPLIT");
        var legacy=Build("service_lines_v1",keys,source,Groups,rendered,payments);
        Check(legacy.Coverage=="partial_window"&&JsonSerializer.SerializeToUtf8Bytes(legacy.Rows).SequenceEqual(
            JsonSerializer.SerializeToUtf8Bytes(good.Rows)),"R2_ROWS_IDENTICAL");
        void Partial(AzRaw[] a,AzRaw[] r,AzRaw[] p,string why)
            =>Check(BuildR2(a,r,p).Coverage=="partial_window",why);
        Partial(source,rendered.Append(R2Rendered(999,"1","1")).ToArray(),payments,"R2_EXTRA_INVOICE");
        Partial(source,rendered[..2],payments,"R2_MISSING_ZERO_INVOICE");
        Partial(source,rendered,payments[..1],"R2_MISSING_PAYMENT");
        Partial(source,rendered,payments.Append(payments[0]).ToArray(),"R2_DUPLICATE_PAYMENT");
        Partial(source,rendered,new[]{R2Payment(101,"300.75","181","99.25",true),payments[1]},"R2_SAME_TOTAL_WRONG_SPLIT");
        Partial(source,rendered,new[]{R2Payment(101,"300.75","180","100.25",true,confirmed:"1"),payments[1]},"R2_UNPROVEN_CONFIRMATION");
        Partial(source,rendered,new[]{R2Payment(101,"300.75","180","100.25",true,formed:false),payments[1]},"R2_UNFORMED_PAYMENT");
        Partial(source,new[]{R2Rendered(101,"200.50","180",date:Local(-1)),rendered[1],rendered[2]},payments,"R2_CONTROL_DATE");
        Partial(source,rendered,new[]{R2Payment(101,"300.75","180","100.25",true,staff:72),payments[1]},"R2_CONTROL_PROVIDER");
        Partial(source,rendered,new[]{payments[0],R2Payment(102,"0","0","0",false)},"R2_ZERO_COMPANY_FLAG");
        Partial(new[]{source[0],R2Line(2,101,201,71,"100.25",1,company:true,companyState:3),source[2]},rendered,payments,"R2_UNKNOWN_COMPANY_STATE");
        return good;
    }
    private static void TestServiceRevision(AzPatientKeys keys)
    {
        var corrected=ServiceR2(keys);
        var legacy=corrected with{ServiceControlsR2=false,Coverage="partial_window"};
        var old=Bind("service_lines_v1");
        var revised=old with{RevisionQueryHash=AzV2Binding.ServiceControlsR2Query};
        Check(Guard.Hash(Encoding.UTF8.GetBytes(AzReportQueries.ReadActive(revised)))==revised.ActiveQueryHash&&
            old.QueryHash==AzV2Binding.ServiceLegacyQuery&&old.QueryHash!=revised.ActiveQueryHash,"R2_EXACT_HASH");
        var store=new Files();
        var box=Open(old,store,Now);
        var prior=AzReportWire.Pack(old,legacy,1,Now);
        box.Append(prior,Now);
        // Existing pending bytes and ACK recover under the original DPAPI
        // anchor. Neither the old packet nor its sequence is rewritten.
        box=Open(revised,store,Now);
        Check(box.PendingBytes(Now).SequenceEqual(prior[0])&&box.Last?.QueryHash==old.QueryHash,"R2_OLD_PENDING");
        box.Ack(Ack(old,prior[0]),Now);
        var next=AzReportWire.Pack(revised,corrected,2,Now);
        Reject(()=>box.Append(AzReportWire.Pack(old,legacy,2,Now),Now),"R2_NEW_LEGACY_FORBIDDEN");
        Reject(()=>AzReportWire.Pack(revised,legacy,2,Now),"R2_WRONG_RESULT_REVISION");
        box.Append(next,Now);
        box.Ack(Ack(revised,next[0]),Now);
        box=Open(revised,store,Now);
        Check(box.Acked==2&&box.History().Select(p=>p.QueryHash).SequenceEqual(new[]{old.QueryHash,revised.ActiveQueryHash}),"R2_MIXED_HISTORY");
        Reject(()=>Read(old,next[0]),"R2_OLD_BINDING_REJECTS_NEW");
        var tampered=JsonNode.Parse(next[0])!.AsObject();tampered["query_sha256"]=new string('a',64);
        Reject(()=>Read(revised,JsonSerializer.SerializeToUtf8Bytes(tampered)),"R2_UNKNOWN_HASH");
        Reject(()=>box.Append(AzReportWire.Pack(old,legacy,3,Now),Now),"R2_DOWNGRADE");
        Console.WriteLine("AZ_SERVICE_CONTROLS_R2=PASS; IDENTICAL_ROWS=PASS; COHORT_DATE_PROVIDER=PASS; COMPANY_SPLIT=PASS; STRICT_NEGATIVE_CASES=11; LEGACY_PENDING_ACK=PASS; MIXED_HISTORY=PASS; DOWNGRADE=REJECTED; QUERY_SHA256="+revised.ActiveQueryHash);
    }
    private sealed class Files:IAzV2Files
    {
        internal readonly Dictionary<string,byte[]> Bytes=new(StringComparer.Ordinal);
        internal bool Interrupt;
        public string[] Names()=>Bytes.Keys.ToArray();
        public byte[] Read(string name)=>Bytes[name].ToArray();
        public void Publish(string name,byte[] raw)
        {
            if(Interrupt&&name.StartsWith("commit-",StringComparison.Ordinal))throw new Blocked("LAB_AZ_INTERRUPTED");
            Check(Bytes.TryAdd(name,raw.ToArray()),"NO_OVERWRITE");
        }
        public void EnsureCapacity(long n)=>Check(n>0,"CAPACITY");
    }
    private static AzV2Outbox Open(AzV2Binding b,IAzV2Files f,DateTimeOffset now)
        =>new(b,f,now,r=>AzReportWire.ValidatePart(r,b),p=>AzReportWire.ValidateSnapshot(p,b));
    private static AzV2Packet Read(AzV2Binding b,byte[] raw)=>AzV2Packet.Read(raw,b,Now,r=>AzReportWire.ValidatePart(r,b));
    private static byte[] Ack(AzV2Binding b,byte[] raw,string status="accepted")
    {
        var p=Read(b,raw);
        return JsonSerializer.SerializeToUtf8Bytes(new{contract_version=2,dataset=b.Dataset,source_id=b.Source,
            stream_id=b.Stream,batch_id=p.BatchId,sequence=p.Sequence,payload_sha256=p.Digest,accepted_at=AzNormalize.Utc(Now),status});
    }
    private sealed class SyntheticHttp(AzV2Binding b):HttpMessageHandler
    {
        internal readonly SortedDictionary<long,byte[]> Accepted=new();
        private readonly List<byte[]> parts=new();
        private string? applied;
        internal bool LoseAck=true;
        internal int Retries;
        private static HttpResponseMessage Reply(byte[] raw)
        {
            var response=new HttpResponseMessage(HttpStatusCode.OK){Content=new ByteArrayContent(raw)};
            response.Content.Headers.ContentType=new MediaTypeHeaderValue("application/json");return response;
        }
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage req,CancellationToken ct)
        {
            var auth=req.Headers.Authorization;var uri=req.RequestUri??throw new Blocked("LAB_AZ_URI");
            Check(uri.Scheme=="https"&&uri.Host=="az.synthetic.invalid"&&auth is not null&&auth.Scheme=="Bearer"&&
                auth.Parameter==Encoding.ASCII.GetString(Token(b.Dataset))&&req.Headers.Accept.Any(x=>x.MediaType=="application/json"),"HTTP_BINDING");
            if(req.Method==HttpMethod.Get)
            {
                Check(uri.AbsolutePath=="/api/ident-bridge/v2/status"&&uri.Query=="?stream_id="+b.Stream&&req.Content is null,"STATUS_REQUEST");
                return Reply(JsonSerializer.SerializeToUtf8Bytes(new{status="ready",dataset=b.Dataset,source_id=b.Source,stream_id=b.Stream,
                    accepted_batches=Accepted.Count,max_sequence=Accepted.Count==0?(long?)null:Accepted.Count,last_accepted_at=Accepted.Count==0?null:AzNormalize.Utc(Now),
                    mode="ingest_v2",last_applied_snapshot_id=applied,last_applied_at=applied is null?null:AzNormalize.Utc(Now),
                    last_applied_coverage=applied is null?null:"full_window",last_error_code=(string?)null}));
            }
            Check(req.Method==HttpMethod.Post&&uri.AbsolutePath=="/api/ident-bridge/v2/batches"&&uri.Query==""&&req.Content is not null,"POST_REQUEST");
            byte[] raw=await req.Content!.ReadAsByteArrayAsync(ct);
            Check(req.Content.Headers.ContentType?.MediaType=="application/json"&&req.Content.Headers.ContentLength==raw.Length&&
                req.Content.Headers.ContentEncoding.Count==0,"POST_FRAMING");
            var p=Read(b,raw);
            if(Accepted.TryGetValue(p.Sequence,out var old))
            {Check(old.SequenceEqual(raw),"EXACT_RETRY");Retries++;return Reply(Ack(b,raw,"already_accepted"));}
            Check(p.Sequence==Accepted.Count+1,"REMOTE_ORDER");
            Accepted.Add(p.Sequence,raw.ToArray());parts.Add(raw.ToArray());
            if(p.PartIndex==p.PartCount)
            {
                _=AzV2Packet.ReadSnapshot(parts,b,Now,r=>AzReportWire.ValidatePart(r,b),v=>AzReportWire.ValidateSnapshot(v,b));
                if(p.Coverage=="full_window")applied=p.SnapshotId;parts.Clear();
            }
            if(LoseAck){LoseAck=false;throw new HttpRequestException("SYNTHETIC_ACK_LOST");}
            return Reply(Ack(b,raw));
        }
    }
    private static async Task Transfer(AzV2Binding b,AzReportData result)
    {
        var f=new Files();var box=Open(b,f,Now);
        var remote=new SyntheticHttp(b);
        using var receiver=AzV2Receiver.Synthetic(b,()=>Token(b.Dataset),remote);
        int reads=0;
        AzV2Cycle Cycle(AzV2Outbox q)=>new(q,receiver,(last,_)=>last is null,(seq,_,_)=>{
            reads++;return Task.FromResult(AzReportWire.Pack(b,result,seq,Now));
        },()=>Now);
        var cycle=Cycle(box);
        Check(await cycle.Tick(CancellationToken.None)==FlowStep.Progress,"SNAPSHOT_PERSISTED");
        byte[] first=box.PendingBytes(Now);
        try{await cycle.Tick(CancellationToken.None);throw new Blocked("LAB_AZ_EXPECTED_RETRY");}catch(Retry){}
        Check(box.Acked==0&&remote.Accepted.Count==1,"ACK_NOT_INFERRED");
        box=Open(b,f,Now);cycle=Cycle(box);Check(box.PendingBytes(Now).SequenceEqual(first),"RESTART_BYTES");
        Reject(()=>box.VerifyRemote(box.LastSequence+1),"UNSENT_PREFIX");
        while(box.HasPending)await cycle.Tick(CancellationToken.None);
        box=Open(b,f,Now);Check(box.Acked==box.LastSequence&&remote.Retries==1&&reads==1,"DURABLE_EXACT_ACK");
        Check(box.History().Length==1&&box.History()[0].Coverage==result.Coverage,"HISTORY");
        Check(await Cycle(box).Tick(CancellationToken.None)==FlowStep.Idle,"NO_DUPLICATE_SNAPSHOT");
    }

    private static void TestInvoiceHistoryChanges(AzPatientKeys keys)
    {
        var start=AzReportSchedule.PriorityStart;var end=Guard.LocalDay(Now,Zone).AddDays(1);
        var a=start.AddDays(1);var b=start.AddDays(2);var c=start.AddDays(7);var d=start.AddDays(8);
        var e=start.AddDays(12);var unchanged=start.AddDays(20);
        SortedDictionary<DateOnly,string> Index(params (DateOnly day,object?[] row)[] input)
        {
            using var index=new AzInvoiceDayIndex();
            foreach(var x in input.OrderBy(x=>x.day))index.Add(x.day,x.row);
            return index.Complete();
        }
        // Every mutation changes just one relevant business fact. Keep the
        // synthetic timestamp identical, so this also detects silent edits.
        object?[] Row(int id,string price,string discount)=>new object?[]{id,price,discount,Local()};
        var first=Index((a,Row(11,"100","0")),(b,Row(12,"100","0")),(c,Row(13,"100","0")),
            (e,Row(14,"100","0")),(unchanged,Row(15,"100","0")));
        var original=AzInvoiceChangeState.Refresh(null,first,Array.Empty<AzV2Packet>(),0,start,end,Now);
        Check(original.Pending.Count==0&&original.Next(Array.Empty<AzV2Packet>()) is null,"INVOICE_BOOTSTRAP_NO_HISTORY");
        var second=Index((a,Row(11,"90","0")),(b,Row(12,"100","10")),
            (d,Row(13,"100","0")),(unchanged,Row(15,"100","0")));
        var changed=AzInvoiceChangeState.Refresh(original,second,Array.Empty<AzV2Packet>(),0,start,end,Now.AddSeconds(1));
        Check(changed.Pending.Keys.SequenceEqual(new[]{a,b,c,d,e}),"INVOICE_PRICE_DISCOUNT_MOVE_DELETE");
        Check(changed.Next(Array.Empty<AzV2Packet>())==new AzWindow(a,b.AddDays(1)),"INVOICE_CONTIGUOUS_HISTORICAL_WINDOW");
        var roundTrip=AzInvoiceChangeState.Decode(changed.Encode(start),start,end,0,Now.AddSeconds(1));
        Check(roundTrip.Pending.SequenceEqual(changed.Pending)&&roundTrip.Days.SequenceEqual(changed.Days),"INVOICE_RESTART_STATE");
        var stable=AzInvoiceChangeState.Refresh(original,first,Array.Empty<AzV2Packet>(),0,start,end,Now.AddSeconds(1));
        Check(stable.Pending.Count==0,"INVOICE_UNCHANGED_NOT_QUEUED");
        Reject(()=>AzInvoiceChangeState.Decode(changed.Encode(start),start.AddDays(1),end,0,Now),"INVOICE_WRONG_SCOPE");

        var binding=Bind("service_lines_v1") with{RevisionQueryHash=AzV2Binding.ServiceControlsR2Query};
        var initial=ServiceR2(keys);
        var f=new Files();var box=Open(binding,f,Now);
        var oldBytes=AzReportWire.Pack(binding,initial,1,Now).Single();
        box.Append(new[]{oldBytes},Now);box.Ack(Ack(binding,oldBytes),Now);
        var prior=Read(binding,oldBytes) with{From=a,End=b.AddDays(1)};
        var bootstrap=AzInvoiceChangeState.Refresh(null,first,new[]{prior},1,start,end,Now);
        Check(bootstrap.Pending.Keys.SequenceEqual(new[]{a,b}),"INVOICE_BOOTSTRAP_RECONCILES_DELIVERED");
        var recent=new AzWindow(end.AddDays(-31),end);
        Check(AzReportSchedule.PreferInvoiceChange(recent,changed.Next(Array.Empty<AzV2Packet>()),start,end)==recent,
            "INVOICE_REGULAR_RECENT_PRIORITY");
        Check(AzReportSchedule.PreferInvoiceChange(new AzWindow(start,start.AddDays(31)),changed.Next(Array.Empty<AzV2Packet>()),start,end)==
            new AzWindow(a,b.AddDays(1)),"INVOICE_CORRECTION_BEFORE_OLD_SWEEP");
        var partial=prior with{Sequence=2,Coverage="partial_window"};
        Check(bootstrap.Next(new[]{prior,partial}) is null,"INVOICE_PARTIAL_DEFERRED");
        var retry=AzInvoiceChangeState.Refresh(bootstrap,first,new[]{prior,partial},2,start,end,Now.AddSeconds(1));
        Check(retry.Pending.Count==2&&retry.Next(new[]{prior,partial})==new AzWindow(a,b.AddDays(1)),
            "INVOICE_PARTIAL_RETRY_NEXT_SCAN");

        // Exercise the real packet/outbox path. First packet remains immutable;
        // the correction has a different total and two removed service lines.
        var index0=Index((Day,Row(1,"100.25","20.50")),(Day,Row(2,"100.25","0")),(Day,Row(3,"0","0")));
        var index1=Index((Day,Row(1,"90","10")));
        var planned=AzInvoiceChangeState.Refresh(null,index0,box.History(),box.Acked,start,end,Now);
        planned=AzInvoiceChangeState.Refresh(planned,index1,box.History(),box.Acked,start,end,Now);
        Check(planned.Next(box.History())==Window,"INVOICE_REAL_QUEUE_PLAN");
        var correction=AzNormalize.Build("service_lines_v1",Window,At.AddSeconds(-1),At,
            new IReadOnlyList<AzRaw>[]{new[]{R2Line(1,101,201,71,"90",1,"10")},Groups,
                new[]{R2Rendered(101,"90","80")},new[]{R2Payment(101,"90","80","0",false)}},
            keys,Zone,Local(1,14),correctedServiceControls:true);
        Check(correction.Coverage=="full_window"&&correction.Rows.Count==1&&
            Field(correction.Rows[0],"billed_amount")=="80.0000000000","INVOICE_CORRECTED_TOTAL_AND_DELETE");
        var newBytes=AzReportWire.Pack(binding,correction,2,Now).Single();
        Check(!oldBytes.SequenceEqual(newBytes),"INVOICE_DISTINCT_VERSION");
        f.Interrupt=true;Reject(()=>box.Append(new[]{newBytes},Now),"INVOICE_INTERRUPT_COMMIT");
        f.Interrupt=false;box=Open(binding,f,Now);
        planned=AzInvoiceChangeState.Decode(planned.Encode(start),start,end,box.Acked,Now);
        Check(box.Acked==1&&!box.HasPending&&planned.Next(box.History())==Window,"INVOICE_RESTART_UNCOMMITTED");
        box.Append(new[]{newBytes},Now);box=Open(binding,f,Now);
        Check(box.PendingBytes(Now).SequenceEqual(newBytes)&&planned.Next(box.History())==Window,"INVOICE_LOST_ACK_RETAINED");
        box.Ack(Ack(binding,newBytes),Now);box=Open(binding,f,Now);
        Check(box.Acked==2&&!box.HasPending&&planned.Next(box.History()) is null&&box.History().Length==2,
            "INVOICE_ACK_RESOLVES");
        Check(f.Bytes.Values.Any(x=>x.SequenceEqual(oldBytes))&&f.Bytes.Values.Any(x=>x.SequenceEqual(newBytes)),
            "INVOICE_OLD_AND_NEW_IMMUTABLE");
        var done=AzInvoiceChangeState.Refresh(planned,index1,box.History(),box.Acked,start,end,Now.AddSeconds(1));
        Check(done.Pending.Count==0&&done.Next(box.History()) is null,"INVOICE_NO_DUPLICATE_AFTER_ACK");
        Reject(()=>AzInvoiceChangeState.Decode(done.Encode(start),start,end,1,Now.AddSeconds(1)),"INVOICE_ACK_ROLLBACK");
        Console.WriteLine("AZ_INVOICE_HISTORY_REFRESH=PASS; PRICE=PASS; DISCOUNT=PASS; OLD_NEW_DAY=PASS; DELETE=PASS; PARTIAL_RETRY=PASS; DURABLE_ACK=PASS; RESTART=PASS; REGULAR_PRIORITY=PASS; NO_DUPLICATE=PASS; SQL=NONE");
    }

    private static void TestPaidPeriod(AzPatientKeys keys)
    {
        var from=Day.ToDateTime(TimeOnly.MinValue);var to=from.AddDays(1);
        // Synthetic signed movements, staff-bound balance, and old/new debt.
        var orders=new[]{
            new AzPaidPeriod.Order(1,1,71,2,Local(-3,9),Local(-3,10),Money("5000")),
            new AzPaidPeriod.Order(2,1,72,2,Local(-2,9),Local(-2,10),Money("7000")),
            new AzPaidPeriod.Order(3,1,71,2,Local(0,9),Local(0,10),Money("15000"))};
        var movements=new[]{
            new AzPaidPeriod.Payment(1,1,2,Local(-3,10),null,null,Money("5000")),
            new AzPaidPeriod.Payment(2,1,2,Local(-3,11),null,null,Money("-500")),
            new AzPaidPeriod.Payment(3,1,2,Local(-3,12),null,null,Money("500")),
            new AzPaidPeriod.Payment(4,1,2,Local(-2,11),71,null,Money("15000")),
            new AzPaidPeriod.Payment(5,1,2,Local(0,11),null,null,Money("3500"))};
        var values=AzPaidPeriod.Calculate(orders,movements,from,to);
        Check(values[71].Paid==Money("15000")&&values[72].Opening==Money("7000")&&
            values[72].Paid==Money("3500")&&values[72].Closing==Money("3500"),"Q08_SIGNED_TARGET");
        Reject(()=>AzPaidPeriod.Calculate(orders,movements.Select(p=>p with{Direction=4}).ToArray(),from,to),
            "Q08_DIRECTION_SOURCE");
        // Preserve actual native targeting, including exact proportional
        // direction shares, and never spend a staff-bound advance elsewhere.
        var directed=new[]{
            new AzPaidPeriod.Order(10,1,71,2,Local(0,9),Local(0,10),Money("1000"),
                new Dictionary<int,BigInteger>{{4,Money("600")},{5,Money("400")}})};
        var directPay=new[]{
            new AzPaidPeriod.Payment(11,1,2,Local(0,8),null,null,Money("500")),
            new AzPaidPeriod.Payment(12,1,2,Local(0,11),71,4,Money("300"))};
        Check(AzPaidPeriod.Calculate(directed,directPay,from,to)[71].Paid==Money("800"),"Q08_DIRECTION_RATIO");
        var priority=new[]{
            new AzPaidPeriod.Payment(21,1,2,Local(0,7),71,4,Money("100")),
            new AzPaidPeriod.Payment(22,1,2,Local(0,8),71,null,Money("400")),
            new AzPaidPeriod.Payment(23,1,2,Local(0,11),null,4,Money("500"))};
        Check(AzPaidPeriod.Calculate(directed,priority,from,to)[71].Paid==Money("1000"),"Q08_DIRECTION_PRIORITY");
        var twoStaff=new[]{
            new AzPaidPeriod.Order(31,1,71,2,Local(0,9),Local(0,10),Money("100"),
                new Dictionary<int,BigInteger>{{4,Money("100")}}),
            new AzPaidPeriod.Order(32,1,72,2,Local(0,10),Local(0,11),Money("100"),
                new Dictionary<int,BigInteger>{{4,Money("100")}})};
        var staffOnly=AzPaidPeriod.Calculate(twoStaff,new[]{
            new AzPaidPeriod.Payment(33,1,2,Local(0,8),72,4,Money("100"))},from,to);
        Check(staffOnly[71].Paid==0&&staffOnly[72].Paid==Money("100"),"Q08_DIRECTION_STAFF");
        var rounding=directed.Select(o=>o with{Amount=Money("2"),
            Directions=new Dictionary<int,BigInteger>{{4,Money("1")},{5,Money("1")}}}).ToArray();
        Reject(()=>AzPaidPeriod.Calculate(rounding,new[]{
            new AzPaidPeriod.Payment(34,1,2,Local(0,8),null,null,Money("0.01")),
            new AzPaidPeriod.Payment(35,1,2,Local(0,11),71,4,Money("1"))},from,to),
            "Q08_DIRECTION_ROUNDING_UNPROVEN");
        // Native fractional rounding is admitted only when the direction
        // result is independent of the original direction enumeration.
        var fractions=directed.Select(o=>o with{Amount=Money("10"),
            Directions=new Dictionary<int,BigInteger>{{4,Money("7")},{5,Money("3")}}}).ToArray();
        var rounded=AzPaidPeriod.Calculate(fractions,new[]{
            new AzPaidPeriod.Payment(41,1,2,Local(0,8),null,null,Money("0.01")),
            new AzPaidPeriod.Payment(42,1,2,Local(0,11),71,4,Money("1"))},from,to);
        Check(rounded[71].Paid==Money("1.01"),"Q08_NATIVE_ROUNDING");
        var oldDebt=new[]{new AzPaidPeriod.Order(51,1,71,2,Local(-3,9),Local(-3,10),Money("500"))};
        Check(AzPaidPeriod.Calculate(oldDebt,Array.Empty<AzPaidPeriod.Payment>(),from,to,Money("500"))[71].Opening==0,
            "Q08_INITIAL_ADVANCE");
        var signed=AzPaidPeriod.Calculate(oldDebt,new[]{
            new AzPaidPeriod.Payment(52,1,0,Local(0,8),null,null,Money("200"),2)},from,to);
        Check(signed[71].Opening==Money("500")&&signed[71].Paid==Money("200")&&signed[71].Closing==Money("300"),
            "Q08_TRANSFER_IN");
        var outgoing=AzPaidPeriod.Calculate(new[]{new AzPaidPeriod.Order(53,1,71,2,Local(0,9),Local(0,10),Money("500"))},
            new[]{new AzPaidPeriod.Payment(52,1,0,Local(0,8),null,null,Money("-200"),1)},from,to,Money("500"));
        Check(outgoing[71].Paid==Money("300")&&outgoing[71].Closing==Money("200"),"Q08_TRANSFER_OUT");
        // Whole-source balances are not duplicated by clinic branch.
        // These are synthetic patients/amounts, not exported patient records.
        var crossBranch=new[]{
            new AzPaidPeriod.Order(81,1,71,1,Local(-3,9),Local(-3,10),Money("80")),
            new AzPaidPeriod.Order(82,1,72,2,Local(0,9),Local(0,10),Money("90"))};
        var crossPayments=new[]{
            new AzPaidPeriod.Payment(83,1,1,Local(-3,11),null,null,Money("100")),
            new AzPaidPeriod.Payment(84,1,0,Local(-1,11),null,null,Money("20"),2),
            new AzPaidPeriod.Payment(85,1,0,Local(-1,12),null,null,Money("-10"),1),
            new AzPaidPeriod.Payment(86,1,2,Local(0,12),null,null,Money("60"))};
        var cross=AzPaidPeriod.Calculate(crossBranch,crossPayments,from,to);
        Check(cross[71].Paid==Money("0")&&cross[72].Paid==Money("90")&&
            cross[72].Closing==Money("0"),"Q08_WHOLE_SOURCE_TRANSFERS");
        var oldZero=new AzPaidPeriod.Order(87,1,71,1,Local(-6,9),Local(-5,10),Money("0"));
        var withZero=AzPaidPeriod.Calculate(crossBranch.Append(oldZero).ToArray(),crossPayments,from,to);
        Check(cross.All(kv=>withZero[kv.Key]==kv.Value),"Q08_ZERO_HISTORICAL_ORDER_NO_EFFECT");
        Reject(()=>AzPaidPeriod.Calculate(crossBranch.Append(oldZero with{Amount=Money("1")}).ToArray(),
            crossPayments,from,to),"Q08_NONZERO_CROSS_DAY_UNSUPPORTED");
        var window=new AzWindow(new DateOnly(Day.Year,Day.Month,1),Day.AddDays(1));
        var fact=Raw(("patient_id",1),("initial_balance",Money("0")));
        AzRaw LineQ(int id,int staff,DateTime at,DateTime bill,string amount,int? returnId=null,
            string deferredAmount="0",int? sanation=null,int? lineId=null)=>Raw(
            ("patient_id",1),("order_id",id),("line_id",lineId??id),("provider_id",staff),("branch_id",2),
            ("order_time",at),("bill_time",bill),("direction_id",4),("quantity",1),("price",Money(amount)),("discount",Money("0")),
            ("deferred",Money(deferredAmount)),("sanation_type",sanation),("warranty",false),("return_id",returnId),("company_id",null),
            ("company_state",null),("company_paid_at",null));
        var history=orders.Select(o=>LineQ(o.Id,o.Provider,o.At,o.Bill,AzMoney.Format(o.Amount))).ToArray();
        var pay=movements.Select(p=>Raw(("patient_id",1),("payment_id",p.Id),("branch_id",p.Branch),
            ("payment_time",p.At),("target_staff",p.Staff),("target_direction",p.Direction),("amount",p.Amount))).ToArray();
        var result=AzNormalize.Build(AzPaidPeriod.Dataset,window,At,Now,
            new IReadOnlyList<AzRaw>[] {new[]{fact},history,pay,Array.Empty<AzRaw>(),Array.Empty<AzRaw>(),Array.Empty<AzRaw>()},keys,Zone,Local(1,12));
        var knownRows=result.Rows.Where(r=>Field(r,"source_status")==AzPaidPeriod.KnownStatus).ToArray();
        Check(result.Coverage=="partial_window"&&knownRows.Length==2&&result.Rows.Count==3,"Q08_CANDIDATE");
        Check(knownRows.All(r=>Field(r,"patient_key")==keys.Get(1)),"Q08_HMAC");
        var sameProviderTies=new[]{orders[2],orders[2] with{Id=100,Amount=Money("1000")}};
        var positiveTies=new[]{new AzPaidPeriod.Payment(90,1,2,Local(0,11),null,null,Money("500")),
            new AzPaidPeriod.Payment(91,1,2,Local(0,11),null,null,Money("600"))};
        Check(AzPaidPeriod.Calculate(sameProviderTies,positiveTies,from,to)[71].Paid==Money("1100"),
            "Q08_COMMUTING_TIES");
        Reject(()=>AzPaidPeriod.Calculate(sameProviderTies.Select((o,i)=>o with{Provider=71+i}).ToArray(),
            positiveTies,from,to),"Q08_CROSS_PROVIDER_TIE");
        Check(Field(result.Rows.Last(),"source_status")==AzPaidPeriod.MembershipStatus,"Q08_MEMBERSHIP_MARKER");

        // Raw return 3 uses the original movement ID/date. An effective
        // deferred record is identified, but its unproven PaymentValue
        // cannot enter a partial or full payment result.
        // Two returned lines share one return ID: amount is applied once.
        // The native return waste (100 - 80) must not be another movement.
        var correctionLines=new[]{
            LineQ(61,71,Local(-3,9),Local(-3,10),"60",returnId:901,lineId:601),
            LineQ(61,71,Local(-3,9),Local(-3,10),"40",returnId:901,lineId:602),
            LineQ(62,72,Local(-2,9),Local(-2,10),"200",deferredAmount:"35",sanation:7,lineId:603),
            LineQ(62,72,Local(-2,9),Local(-2,10),"100",deferredAmount:"15",sanation:7,lineId:604),
            LineQ(63,72,Local(0,9),Local(0,10),"100"),
            LineQ(64,72,Local(-2,11),Local(-2,12),"50",deferredAmount:"20",sanation:8)};
        AzRaw PaymentQ(int id,DateTime time,string amount)=>Raw(("patient_id",1),("payment_id",id),
            ("branch_id",2),("payment_time",time),("target_staff",null),("target_direction",null),("amount",Money(amount)));
        AzRaw ReturnQ(int id,DateTime time)=>Raw(("patient_id",1),("return_id",id),("order_id",61),
            ("branch_id",2),("return_time",time),("amount",Money("80")));
        AzRaw DiscountQ(int id,int order,int kind,bool canceled,bool formed,DateTime time)=>Raw(
            ("patient_id",1),("deferred_id",id),("order_id",order),("branch_id",2),("payment_time",time),
            ("sanation_type",kind),("canceled",canceled),("sanation_order_id",63),
            ("sanation_patient_id",1),("sanation_branch_id",2),("sanation_bill_time",Local(0,10)),
            ("sanation_bill_formed",formed));
        var correctedWindow=new AzWindow(new DateOnly(Day.Year,Day.Month,1),Day.AddDays(1));
        var correctionPayments=new[]{PaymentQ(901,Local(-3,11),"100")}; // same numeric ID, different kind
        var returnRows=new[]{ReturnQ(901,Local(0,11))};
        var discountRows=new[]{
            DiscountQ(902,62,7,false,true,Local(0,12)),
            DiscountQ(903,64,8,true,true,Local(0,13)),
            DiscountQ(904,64,8,false,false,Local(0,14))};
        AzReportData Corrected(AzRaw[] rr,AzRaw[] dd)=>AzNormalize.Build(AzPaidPeriod.Dataset,correctedWindow,At,Now,
            new IReadOnlyList<AzRaw>[] {new[]{fact},correctionLines,correctionPayments,rr,Array.Empty<AzRaw>(),dd},
            keys,Zone,Local(1,12));
        // The active discount's group total is not established as
        // PaymentValue. Omit the affected patient, never emit 50 or zero
        // as a known settlement for that effective discount.
        var unresolved=Corrected(returnRows,discountRows);
        Check(unresolved.Rows.Count(r=>Field(r,"source_status")==AzPaidPeriod.UnknownStatus)==2&&
            unresolved.Rows.All(r=>Field(r,"source_status")!=AzPaidPeriod.KnownStatus),"Q08_UNKNOWN_PAYMENT_VALUE_EXCLUDED");
        var inactiveDiscounts=discountRows.Skip(1).ToArray();
        var correction=Corrected(returnRows,inactiveDiscounts);
        var byProvider=correction.Rows.Where(r=>Field(r,"source_status")==AzPaidPeriod.KnownStatus)
            .ToDictionary(r=>Field(r,"provider_id")??throw new Blocked("LAB_Q08_PROVIDER_MISSING"));
        Check(correction.Coverage=="partial_window"&&Field(byProvider["72"],"paid")==AzMoney.Format(Money("80"))&&
            !byProvider.ContainsKey("71")&&correction.Rows.Count==2&&
            Field(byProvider["72"],"opening")==AzMoney.Format(Money("350"))&&
            Field(byProvider["72"],"closing")==AzMoney.Format(Money("370")),"Q08_RETURN_WITH_INACTIVE_DEFERRED");
        // Later return is linked but does not affect the earlier endpoint.
        var future=Corrected(new[]{ReturnQ(901,Local(1,11))},inactiveDiscounts);
        Check(Field(future.Rows.Single(r=>Field(r,"provider_id")=="72"),"paid")==AzMoney.Format(Money("0")),
            "Q08_RETURN_PERIOD");
        Check(Corrected(Array.Empty<AzRaw>(),inactiveDiscounts).Rows.All(r=>Field(r,"source_status")!=AzPaidPeriod.KnownStatus),"Q08_MISSING_RETURN_LINK");
        Check(Corrected(returnRows,discountRows.Append(DiscountQ(905,62,7,false,true,Local(0,15))).ToArray()).Rows.All(r=>Field(r,"source_status")!=AzPaidPeriod.KnownStatus),
            "Q08_AMBIGUOUS_DEFERRED_DUPLICATE");
        Check(Corrected(returnRows,inactiveDiscounts.Append(DiscountQ(906,64,9,false,true,Local(0,15))).ToArray()).Rows.All(r=>Field(r,"source_status")!=AzPaidPeriod.KnownStatus),
            "Q08_UNPROVEN_DEFERRED_GROUP");
        var b=Bind(AzPaidPeriod.Dataset);
        var parts=AzReportWire.Pack(b,result,1,Now);
        Check(parts.Count>0&&Guard.Hex(b.QueryHash),"Q08_WIRE");
        Reject(()=>AzReportWire.Pack(b,result with{Coverage="full_window"},1,Now),"Q08_UNPROVEN_FULL");
        Console.WriteLine("AZ_Q08_SOURCE=PASS; SIGNED_MOVEMENTS=PASS; STAFF_ADVANCE=PASS; DIRECTION_PRIORITY=PASS; EXACT_RATIO=PASS; NATIVE_ROUNDING=PASS; AMBIGUOUS_ROUNDING_REJECTED=PASS; INITIAL_ADVANCE=PASS; TRANSFERS=PASS; RETURN_MOVEMENT=PASS; RETURN_ONCE=PASS; DEFERRED_PAYMENT_VALUE_UNAVAILABLE=PASS; CANCELED_PENDING=PASS; CORRECTION_PERIOD=PASS; AMBIGUOUS_CORRECTIONS_REJECTED=PASS; OLD_NEW_PERIOD=PASS; HMAC=PASS; PARTIAL_ONLY=YES; QUERY_SHA256="+b.QueryHash);
    }
    private static void ManualRefresh()
    {
        var b=Bind("cash_operations_v1");
        var day=Guard.LocalDay(Now,Zone);
        byte[] request=JsonSerializer.SerializeToUtf8Bytes(new{source_id=b.Source,stream_id=b.Stream,
            dataset=b.Dataset,requested_at=AzNormalize.Utc(Now),local_day=Guard.Day(day)});
        var cmd=AzManualRefresh.Parse(request,b,Now)??throw new Blocked("LAB_AZ_REFRESH_PARSE");
        var month=new DateOnly(day.Year,day.Month,1);
        var closed=cmd.Plan(b.Dataset,Array.Empty<AzV2Packet>(),Now,Zone);
        Check(closed==new AzWindow(month,day),"REFRESH_CLOSED_MTD");
        AzV2Packet Acked(AzWindow x,DateTimeOffset observed)=>new("batch",1,"snapshot",1,1,0,0,
            observed,"","", "full_window",Array.Empty<string>()){From=x.From,End=x.End};
        var today=new AzWindow(day,day.AddDays(1));
        var old=Acked(closed!,Now.AddSeconds(-1));
        Check(cmd.Plan(b.Dataset,new[]{old},Now,Zone)==closed,"REFRESH_OLD_ACK_NOT_ENOUGH");
        var fresh=Acked(closed!,Now);
        Check(cmd.Plan(b.Dataset,new[]{fresh},Now,Zone)==today,"REFRESH_CASH_OPEN_DAY");
        Check(cmd.Plan(b.Dataset,new[]{fresh,Acked(today,Now)},Now,Zone) is null,"REFRESH_RESTART_NO_DUPLICATE");
        Check(cmd.Plan(b.Dataset,Array.Empty<AzV2Packet>(),Now+AzManualRefresh.Lifetime,Zone) is null,"REFRESH_EXPIRED");
        Check(cmd.Plan("providers_v1",Array.Empty<AzV2Packet>(),Now,Zone)==AzWindow.Dictionary(),"REFRESH_DICTIONARY");
        Check(cmd.Plan("service_lines_v1",Array.Empty<AzV2Packet>(),Now,Zone)==new AzWindow(month,day.AddDays(1)),"REFRESH_SERVICES");
        var q08=cmd.Plan(AzPaidPeriod.Dataset,Array.Empty<AzV2Packet>(),Now,Zone);
        Check(q08==new AzWindow(month,day.AddDays(1)),"REFRESH_Q08_CURRENT");
        Check(cmd.Plan(AzPaidPeriod.Dataset,new[]{Acked(q08!,Now)},Now,Zone)==new AzWindow(month,day),"REFRESH_Q08_CLOSED");
        var nextMonth=new DateTimeOffset(2026,12,1,4,0,0,TimeSpan.Zero);
        var firstDay=new DateOnly(2026,12,1);
        var first=new AzManualRefresh(nextMonth,firstDay);
        Check(first.Plan(b.Dataset,Array.Empty<AzV2Packet>(),nextMonth,Zone)==new AzWindow(firstDay,firstDay.AddDays(1)),"REFRESH_FIRST_DAY");
        var bad=JsonSerializer.SerializeToUtf8Bytes(new{source_id=b.Source,stream_id=Guid.NewGuid().ToString("D"),
            dataset=b.Dataset,requested_at=AzNormalize.Utc(Now),local_day=Guard.Day(day)});
        Reject(()=>AzManualRefresh.Parse(bad,b,Now),"REFRESH_WRONG_STREAM");
        Console.WriteLine("AZ_MANUAL_REFRESH=PASS; BOUND_REQUEST=PASS; ACK_DEDUP=PASS; FIXED_WINDOWS=PASS; EXPIRY=PASS");
    }

    internal static async Task Run()
    {
        ManualRefresh();
        using var keys=new AzPatientKeys(Org,Source,Enumerable.Repeat((byte)7,32).ToArray());
        TestPaidPeriod(keys);
        // Month boundary, exact MTD endpoints and closed-day cadence.
        var q08Plan=AzReportSchedule.Plan(AzPaidPeriod.Dataset,new DateOnly(2026,12,1),
            Array.Empty<AzV2Packet>(),Now,Zone);
        Check(q08Plan?.From==new DateOnly(2026,12,1)&&q08Plan.End==new DateOnly(2026,12,4),"Q08_MTD_PLAN");
        var firstOfMonth=new DateTimeOffset(2026,11,30,20,0,0,TimeSpan.Zero);
        var previous=AzReportSchedule.Plan(AzPaidPeriod.Dataset,new DateOnly(2026,11,1),
            Array.Empty<AzV2Packet>(),firstOfMonth,Zone);
        Check(previous?.From==new DateOnly(2026,12,1)&&previous.End==new DateOnly(2026,12,2),"Q08_MONTH_BOUNDARY");
        var s=Services(keys);
        TestServiceRevision(keys);
        TestInvoiceHistoryChanges(keys);
        var company=Build("service_payment_allocations_v1",keys,new[]{Line(1,101,201,71,"1000",2,placement:11,company:true),
            Line(2,102,202,72,"200",1,company:true),Line(3,103,203,72,"500",1,company:true,companyState:2)},Groups);
        Check(company.Coverage=="partial_window"&&company.Rows.Count==2&&Field(company.Rows[0],"recognition_date")==Guard.Day(Day)&&
            Field(company.Rows[0],"allocation_kind")=="debt_payment"&&Field(company.Rows[0],"amount")=="2000.0000000000"&&
            Field(company.Rows[0],"company_id")=="company:61"&&Field(company.Rows[0],"payment_id") is null,"COMPANY_SETTLEMENT");
        var companyBinding=Bind(company.Dataset);
        byte[] companyBytes=AzReportWire.Pack(companyBinding,company,1,Now).Single();
        byte[] AlterCompany(JsonNode? value,bool remove=false,bool unavailable=false)
        {
            var obj=JsonNode.Parse(companyBytes)!.AsObject();
            var row=obj["rows"]!.AsArray()[0]!.AsObject();
            var data=row["data"]!.AsObject();
            if(remove)data.Remove("company_id");else data["company_id"]=value;
            if(unavailable)
            {
                row["unavailable_fields"]!.AsArray().Add("company_id");
                obj["control"]!["unavailable_fields"]!.AsArray().Add("company_id");
            }
            return JsonSerializer.SerializeToUtf8Bytes(obj);
        }
        void VerifyCompany(byte[] bytes)=>_ = AzV2Packet.ReadSnapshot(new[]{bytes},companyBinding,Now,
            r=>AzReportWire.ValidatePart(r,companyBinding),p=>AzReportWire.ValidateSnapshot(p,companyBinding));
        VerifyCompany(companyBytes);VerifyCompany(AlterCompany(null,remove:true));VerifyCompany(AlterCompany(null,unavailable:true));
        VerifyCompany(AlterCompany(null,remove:true,unavailable:true));VerifyCompany(AlterCompany(JsonValue.Create("company:2147483647")));
        foreach(string invalid in new[]{"61","ord:61","company:061","company:+61","company:2147483648","company:","company:61 ","company:1.0"})
            Reject(()=>VerifyCompany(AlterCompany(JsonValue.Create(invalid))),"INVALID_COMPANY_ID");
        Reject(()=>VerifyCompany(AlterCompany(JsonValue.Create(61))),"NUMERIC_COMPANY_ID");
        // company_id is permitted only on the allocations profile, not services.
        var svcBinding=Bind(s.Dataset);
        var misplaced=JsonNode.Parse(AzReportWire.Pack(svcBinding,s,1,Now).Single())!.AsObject();
        misplaced["rows"]![0]!["data"]!["company_id"]="company:61";
        Reject(()=>Read(svcBinding,JsonSerializer.SerializeToUtf8Bytes(misplaced)),"COMPANY_ID_WRONG_DATASET");
        Console.WriteLine("AZ_COMPANY_ID=PASS; SOURCE_PK=PASS; OPTIONAL_NULL_OMITTED=PASS; LEGACY_BYTES=PASS; INVALID_REJECTED=10/10; COVERAGE_UNCHANGED=YES");
        var cash=Build("cash_operations_v1",keys,new[]{Payment(1,201,"200","200",31),Payment(2,202,"50","49",32),
            Payment(3,203,"30","30",33),Payment(3,203,"30","30",34)});
        Check(cash.Coverage=="partial_window"&&cash.Rows.Count==3&&Field(cash.Rows[0],"kkm_number")=="SYNTHETIC-SERIAL"&&
            Field(cash.Rows[0],"invoice_id") is null&&Field(cash.Rows[0],"provider_id") is null&&Field(cash.Rows[1],"kkm_number") is null&&
            Field(cash.Rows[2],"kkm_number") is null,"FISCAL_EXACT_NO_DUPLICATION");
        // Recreate the agreed 29-payment reference without patient identities.
        var cashRows=Enumerable.Range(0,29).Select(i=>{
            string amount=i==20?"166640":i==28?"360350":"1000";
            return Payment(100+i,1000+i,amount,amount,200+i,i<21?9:10);
        }).ToArray();
        AzRaw cashControl(long count,string total,string positive)=>Raw(("control_day",Local(0,0)),
            ("payment_count",count),("net_amount",Money(total)),("positive_amount",Money(positive)));
        AzReportData CashR2(AzRaw[] source,AzRaw[] control,DateTime asOf)=>AzNormalize.Build("cash_operations_v1",Window,
            At.AddSeconds(-1),At,new IReadOnlyList<AzRaw>[]{source,control},keys,Zone,asOf,cashCoreR2:true);
        var cashFull=CashR2(cashRows,new[]{cashControl(29,"553990","553990")},Local(1,14));
        Check(cashFull.Coverage=="full_window"&&cashFull.Rows.Count==29,"CASH_CORE_REFERENCE");
        Check(CashR2(cashRows[..28],new[]{cashControl(29,"553990","553990")},Local(1,14)).Coverage=="partial_window","CASH_CORE_MISSING_ROW");
        Check(CashR2(cashRows,new[]{cashControl(29,"553991","553991")},Local(1,14)).Coverage=="partial_window","CASH_CORE_TOTAL_MISMATCH");
        var openCash=CashR2(cashRows,new[]{cashControl(29,"553990","553990")},Local(0,14));
        Check(openCash.Coverage=="partial_window"&&openCash.CashObservationComplete==true,"CASH_CORE_OPEN_DAY");
        Check(CashR2(cashRows[..28],new[]{cashControl(29,"553990","553990")},Local(0,14)).CashObservationComplete==false,
            "CASH_OPEN_DAY_MISSING_ROW");
        Check(CashR2(new[]{Payment(1,201,"200","199",31)},new[]{cashControl(1,"200","200")},Local(1,14)).Coverage=="partial_window","CASH_CORE_UNPROVEN_CHECK");
        var cashOld=Bind("cash_operations_v1");
        var cashNew=cashOld with{RevisionQueryHash=AzV2Binding.CashCoreR2Query};
        Check(Guard.Hash(Encoding.UTF8.GetBytes(AzReportQueries.ReadActive(cashNew)))==cashNew.ActiveQueryHash,"CASH_R2_HASH");
        var oldCashBytes=AzReportWire.Pack(cashOld,cash,1,Now);
        var cashFiles=new Files();var cashBox=Open(cashOld,cashFiles,Now);
        cashBox.Append(oldCashBytes,Now);cashBox=Open(cashNew,cashFiles,Now);
        Check(cashBox.PendingBytes(Now).SequenceEqual(oldCashBytes[0]),"CASH_LEGACY_PENDING");
        cashBox.Ack(Ack(cashOld,oldCashBytes[0]),Now);
        var newCashBytes=AzReportWire.Pack(cashNew,cashFull,2,Now);
        cashBox.Append(newCashBytes,Now);cashBox.Ack(Ack(cashNew,newCashBytes[0]),Now);
        Reject(()=>cashBox.Append(AzReportWire.Pack(cashOld,cash,3,Now),Now),"CASH_R2_DOWNGRADE");
        await Transfer(cashNew,cashFull);
        var cashLinks=cashNew with{RevisionQueryHash=AzV2Binding.CashLinksR3Query};
        Check(Guard.Hash(Encoding.UTF8.GetBytes(AzReportQueries.ReadActive(cashLinks)))==cashLinks.ActiveQueryHash,
            "CASH_R3_HASH");
        var linkedCash=AzNormalize.Build("cash_operations_v1",Window,At.AddSeconds(-1),At,
            new IReadOnlyList<AzRaw>[] {
                new[]{Payment(91,201,"200","200",31,billMatches:1,billId:80,billStaff:71),
                      Payment(92,202,"300","300",32),
                      Payment(93,203,"400","400",33,billMatches:2)},
                new[]{cashControl(3,"900","900")}},keys,Zone,Local(1,14),cashCoreR2:true,cashReportLinksR3:true);
        Check(linkedCash.Coverage=="full_window"&&linkedCash.Rows.Count==3&&
            Field(linkedCash.Rows[0],"cash_bill_id")=="ord:80"&&Field(linkedCash.Rows[0],"cash_bill_provider_id")=="71"&&
            Field(linkedCash.Rows[0],"provider_id") is null&&Field(linkedCash.Rows[0],"invoice_id") is null&&
            Data(linkedCash.Rows[1]).GetProperty("cash_bill_match_count").GetInt64()==0&&
            Data(linkedCash.Rows[2]).GetProperty("cash_bill_match_count").GetInt64()==2&&
            Field(linkedCash.Rows[2],"cash_bill_id") is null,"CASH_R3_EXACT_BILL_REFERENCE");
        cashBox=Open(cashLinks,cashFiles,Now);
        var linkedBytes=AzReportWire.Pack(cashLinks,linkedCash,3,Now);
        cashBox.Append(linkedBytes,Now);cashBox.Ack(Ack(cashLinks,linkedBytes[0]),Now);
        Reject(()=>cashBox.Append(AzReportWire.Pack(cashNew,cashFull,4,Now),Now),"CASH_R3_DOWNGRADE");
        await Transfer(cashLinks,linkedCash);
        Console.WriteLine("AZ_CASH_CORE_R2=PASS; RECEIPTS=29; TOTAL=553990; LEGACY_RETRY=PASS; MISSING_ROW=PARTIAL; UNKNOWN_CHECK=PARTIAL; PAID_ALLOCATIONS=UNCHANGED");
        var visits=Build("completed_visits_v1",keys,new[]{Visit(401,201)});
        Check(visits.Coverage=="partial_window"&&visits.Rows.Count==1&&Field(visits.Rows[0],"visit_kind")=="unknown"&&
            Field(visits.Rows[0],"actual_seconds")=="1800.3330000","VISIT_DURATION");
        // Synthetic reconstruction of the previously verified 2+4+31 reference.
        AzRaw VisitR2(int i)
        {
            var start=Local().AddMilliseconds(123);
            var end=Local(0,10,30).AddMilliseconds(456);
            return Raw(("ID",500+i),("ID_Patients",201+i),("ID_Staffs",71),("ID_OwnCompanies",1),
                ("PlanStart",Local(0,9)),("PlanEnd",Local(0,11)),("PatientAppeared",Local(0,9,55)),
                ("ReceptionStarted",start),("ReceptionEnded",end),("ReceptionCanceled",null),
                ("ID_ReceptionCancelReasons",null),("DateTimeChanged",Local(0,11)),("RowVersion",null),
                ("FirstConsultation",i<2?start:start.AddDays(-10)),
                ("FirstTreat",i<6?null:start.AddDays(-5)));
        }
        var classified=AzNormalize.Build("completed_visits_v1",Window,At.AddSeconds(-1),At,
            new IReadOnlyList<AzRaw>[]{Enumerable.Range(0,37).Select(VisitR2).ToArray()},keys,Zone,Local(1,14),visitKindsR2:true);
        Check(classified.Coverage=="full_window"&&classified.Rows.Count==37&&
            classified.Rows.Count(r=>Field(r,"visit_kind")=="primary")==2&&
            classified.Rows.Count(r=>Field(r,"visit_kind")=="consulted")==4&&
            classified.Rows.Count(r=>Field(r,"visit_kind")=="repeat")==31,"VISIT_KINDS_REFERENCE");
        var revisedVisits=Bind("completed_visits_v1") with{RevisionQueryHash=AzV2Binding.VisitKindsR2Query};
        Check(Guard.Hash(Encoding.UTF8.GetBytes(AzReportQueries.ReadActive(revisedVisits)))==revisedVisits.ActiveQueryHash,"VISIT_R2_HASH");
        Check(AzNormalize.VisitKind(Local(),Local(1,10),Local(0,9),Local(),null)=="unknown"&&
            AzNormalize.VisitKind(Local(),Local(0,11),Local(0,9),null,null)=="unknown"&&
            AzNormalize.VisitKind(Local(),Local(0,11),Local(0,9),Local(),Local(-1))=="unknown","VISIT_UNKNOWN_BOUNDARIES");
        var current=AzNormalize.Build("completed_visits_v1",Window,At.AddSeconds(-1),At,
            new IReadOnlyList<AzRaw>[]{new[]{VisitR2(0)}},keys,Zone,Local(0,14),visitKindsR2:true);
        Check(current.Coverage=="partial_window","VISIT_OPEN_DAY");
        var visitOld=Bind("completed_visits_v1");
        var visitNew=visitOld with{RevisionQueryHash=AzV2Binding.VisitKindsR2Query};
        var legacyVisitBytes=AzReportWire.Pack(visitOld,visits,1,Now);
        var visitBoxFiles=new Files();var visitBox=Open(visitOld,visitBoxFiles,Now);
        visitBox.Append(legacyVisitBytes,Now);
        visitBox=Open(visitNew,visitBoxFiles,Now);
        Check(visitBox.PendingBytes(Now).SequenceEqual(legacyVisitBytes[0]),"VISIT_R2_LEGACY_PENDING");
        visitBox.Ack(Ack(visitOld,legacyVisitBytes[0]),Now);
        var newVisitBytes=AzReportWire.Pack(visitNew,classified,2,Now);
        visitBox.Append(newVisitBytes,Now);visitBox.Ack(Ack(visitNew,newVisitBytes[0]),Now);
        Reject(()=>visitBox.Append(AzReportWire.Pack(visitOld,visits,3,Now),Now),"VISIT_R2_DOWNGRADE");
        Reject(()=>Read(visitOld,newVisitBytes[0]),"VISIT_R2_OLD_REJECTS_NEW");
        var visitPlan=AzReportSchedule.Plan("completed_visits_v1",AzReportSchedule.PriorityStart,
            Array.Empty<AzV2Packet>(),Now,Zone);
        Check(visitPlan?.End==Guard.LocalDay(Now,Zone)&&visitPlan.From==visitPlan.End.Value.AddDays(-31),"VISIT_CLOSED_RECENT_PLAN");
        var recentVisit=Read(visitNew,newVisitBytes[0]) with{From=visitPlan!.From,End=visitPlan.End,Observed=Now};
        var currentVisitPlan=AzReportSchedule.Plan("completed_visits_v1",AzReportSchedule.PriorityStart,
            new[]{recentVisit},Now,Zone);
        Check(currentVisitPlan?.From==Guard.LocalDay(Now,Zone)&&currentVisitPlan.End==Guard.LocalDay(Now,Zone).AddDays(1),
            "VISIT_PROVISIONAL_CURRENT_DAY_PRESERVED");
        var visitR3=visitOld with{RevisionQueryHash=AzV2Binding.VisitKindsR3Query};
        var r2Sql=AzReportQueries.ReadActive(visitNew);
        var r3Sql=AzReportQueries.ReadActive(visitR3);
        Check(r2Sql.Contains("LEFT JOIN dbo.Patients p ON p.ID=r.ID_Patients",StringComparison.Ordinal)&&
            r3Sql==r2Sql.Replace("p.ID=r.ID_Patients","p.ID_Persons=r.ID_Patients",StringComparison.Ordinal)&&
            r3Sql.Contains("LEFT JOIN dbo.Patients p ON p.ID_Persons=r.ID_Patients",StringComparison.Ordinal)&&
            Guard.Hash(Encoding.UTF8.GetBytes(r3Sql))==AzV2Binding.VisitKindsR3Query,"VISIT_R3_ONLY_PK_AND_HASH");
        // R2 was pinned but unexecutable on the live source. Preserve any
        // earlier exact packets, and never downgrade from the corrected query.
        var r3Files=new Files();var r3Box=Open(visitOld,r3Files,Now);
        r3Box.Append(legacyVisitBytes,Now);r3Box.Ack(Ack(visitOld,legacyVisitBytes[0]),Now);
        r3Box=Open(visitNew,r3Files,Now);
        r3Box.Append(newVisitBytes,Now);
        r3Box=Open(visitR3,r3Files,Now);
        Check(r3Box.PendingBytes(Now).SequenceEqual(newVisitBytes[0]),"VISIT_R3_R2_PENDING_EXACT");
        r3Box.Ack(Ack(visitNew,newVisitBytes[0]),Now);
        Reject(()=>r3Box.Append(AzReportWire.Pack(visitOld,visits,3,Now),Now),"VISIT_R3_NO_LEGACY_DOWNGRADE");
        var r3Bytes=AzReportWire.Pack(visitR3,classified,3,Now);
        r3Box.Append(r3Bytes,Now);r3Box.Ack(Ack(visitR3,r3Bytes[0]),Now);
        r3Box=Open(visitR3,r3Files,Now);
        Check(r3Box.History().Select(p=>p.QueryHash).SequenceEqual(new[]{
            visitOld.QueryHash,AzV2Binding.VisitKindsR2Query,AzV2Binding.VisitKindsR3Query}),"VISIT_R3_HISTORY");
        Reject(()=>r3Box.Append(AzReportWire.Pack(visitNew,classified,4,Now),Now),"VISIT_R3_NO_R2_DOWNGRADE");
        Reject(()=>Read(visitNew,r3Bytes[0]),"VISIT_R2_REJECTS_R3");
        await Transfer(visitR3,classified);
        Console.WriteLine("AZ_VISIT_PATIENT_KEY_R3=PASS; ONLY_JOIN=PASS; QUERY_HASH=PASS; EXACT_R2_RETRY=PASS; HISTORY=PASS; DOWNGRADE=REJECTED; PRIMARY=2; CONSULTED=4; REPEAT=31; SQL=NONE");
        await Transfer(revisedVisits,classified);
        Console.WriteLine("AZ_VISIT_KINDS_R2=PASS; PRIMARY=2; CONSULTED=4; REPEAT=31; LEGACY_RETRY=PASS; DOWNGRADE=REJECTED; OPEN_DAY=PARTIAL");
        string? patient=Field(s.Rows[0],"patient_key");
        Check(patient==Field(company.Rows[0],"patient_key")&&patient==Field(cash.Rows[0],"patient_key")&&patient==Field(visits.Rows[0],"patient_key")&&
            patient is not null&&patient.Length==66,"STABLE_PSEUDONYM");
        var exact=AzMoney.FromSql(SqlDecimal.Parse("1234567890123456789012345678.1234567890"));
        Check(AzMoney.Format(exact)=="1234567890123456789012345678.1234567890","DECIMAL38");
        var providers=Build("providers_v1",keys,new[]{Raw(("provider_id",71),("Surname","Synthetic"),("Name","Provider"),("Patronymic",""),("Archive",false))});
        var branches=Build("departments_v1",keys,new[]{Raw(("ID",1),("Name","Synthetic"),("BranchName","Synthetic branch"))});
        var registers=Build("cash_registers_v1",keys,new[]{Raw(("ID",9),("Label","Synthetic"),("SerialNumber","SYNTHETIC-SERIAL"),
            ("MachineNumber","SYNTHETIC-REGISTRATION"),("fiscal_pair_observed",1))});
        Check(Field(registers.Rows[0],"registration_number")=="SYNTHETIC-REGISTRATION","REGISTRATION_NOT_SERIAL");
        var facts=new[]{s,company,cash,visits,providers,branches,registers};
        foreach(var result in facts)
        {
            var b=Bind(result.Dataset);
            Check(Guard.Hex(b.QueryHash)&&AzReportQueries.Read(b.Dataset).Length>0,"QUERY_RESOURCE");
            Console.WriteLine("AZ_PROFILE_HASH="+b.Dataset+"; SHA256="+b.QueryHash);
            await Transfer(b,result);
        }
        // Force a real multipart snapshot: same source day, distinct stable
        // line IDs and independent invoice controls, not synthetic aggregate rows.
        var many=Enumerable.Range(1,501).Select(i=>Line(i,1000+i,201,71,"100.01",1)).ToArray();
        var controls=Enumerable.Range(1,501).Select(i=>Control(1000+i,"100.01","100.01")).ToArray();
        var multi=Build("service_lines_v1",keys,many,Groups,controls,controls);
        var binding=Bind(multi.Dataset);var parts=AzReportWire.Pack(binding,multi,1,Now);
        Check(parts.Count>1&&parts.All(p=>p.Length<=Guard.MaxPayload),"MULTIPART");
        var f=new Files();var q=Open(binding,f,Now);f.Interrupt=true;
        Reject(()=>q.Append(parts,Now),"INTERRUPTED_COMMIT");f.Interrupt=false;q=Open(binding,f,Now);
        Check(q.LastSequence==0&&!q.HasPending,"ORPHANS_NOT_DELIVERED");q.Append(parts,Now);
        var wrong=JsonNode.Parse(Ack(binding,parts[0]))!.AsObject();wrong["payload_sha256"]=new string('a',64);
        Reject(()=>q.Ack(JsonSerializer.SerializeToUtf8Bytes(wrong),Now),"ACK_HASH");
        Reject(()=>AzV2Packet.ReadSnapshot(new[]{parts[0]},binding,Now,r=>AzReportWire.ValidatePart(r,binding),p=>AzReportWire.ValidateSnapshot(p,binding)),"PART_MISSING");
        var changed=JsonNode.Parse(parts[0])!.AsObject();
        changed["control"]!.AsObject()["totals"]!.AsObject()["billed_amount"]="0";
        Reject(()=>Read(binding,JsonSerializer.SerializeToUtf8Bytes(changed)),"TOTAL_TAMPER");
        await Transfer(binding,multi);
        var plan=AzReportSchedule.Plan(s.Dataset,AzReportSchedule.PriorityStart,Array.Empty<AzV2Packet>(),Now,Zone)??throw new Blocked("LAB_AZ_PLAN");
        Check(plan.End==Guard.LocalDay(Now,Zone).AddDays(1),"RECENT_FIRST");
        var recent=Read(binding,parts[0]) with{From=plan.From,End=plan.End,Observed=Now};
        var old=AzReportSchedule.Plan(s.Dataset,AzReportSchedule.PriorityStart,new[]{recent},Now.AddMinutes(1),Zone);
        Check(old is not null&&old.From==AzReportSchedule.PriorityStart,"HISTORY_IMMEDIATE");
        var at15=Now.AddMinutes(29).AddSeconds(57); // 15:00 Novosibirsk, exactly
        Check(!IndependentStreams.DueAtAzSlot(at15.AddTicks(-1),recent.Observed,Zone),"BEFORE_15");
        Check(IndependentStreams.DueAtAzSlot(at15,recent.Observed,Zone),"AT_15");
        Check(!IndependentStreams.DueAtAzSlot(at15.AddMinutes(1),at15,Zone),"NO_DUPLICATE_SLOT");
        Check(AzReportSchedule.Plan(s.Dataset,AzReportSchedule.PriorityStart,new[]{recent},at15,Zone)!.End==
            Guard.LocalDay(at15,Zone).AddDays(1),"FIXED_15");
        var at2130=at15.AddHours(6).AddMinutes(30);
        Check(!IndependentStreams.DueAtAzSlot(at2130.AddTicks(-1),at15,Zone),"BEFORE_2130");
        Check(IndependentStreams.DueAtAzSlot(at2130,at15,Zone),"AT_2130");
        Check(!IndependentStreams.DueAtAzSlot(at2130.AddMinutes(1),at2130,Zone),"NO_DUPLICATE_2130");
        Check(AzReportSchedule.Plan(s.Dataset,AzReportSchedule.PriorityStart,new[]{recent},at2130,Zone)!.End==
            Guard.LocalDay(at2130,Zone).AddDays(1),"FIXED_2130");
        var next03=at15.AddHours(12);
        Check(!IndependentStreams.DueAtAzSlot(next03.AddTicks(-1),at2130,Zone),"BEFORE_NEXT_03");
        Check(IndependentStreams.DueAtAzSlot(next03,at2130,Zone),"AT_NEXT_03");
        Check(!IndependentStreams.Due(Now,Now.AddMinutes(-4),IndependentStreams.CrmPeriod,false),"CRM_4M_NOT_DUE");
        Check(IndependentStreams.Due(Now,Now.AddMinutes(-5),IndependentStreams.CrmPeriod,false),"CRM_5M_DUE");
        Console.WriteLine("AZ_REPORTS=PASS; FACT_PROFILES=4/4; SUPPORT_DICTIONARIES=3/3; QUERY_RESOURCES=7/7; EXACT_MONEY=PASS; GROUP_PATH=PASS; INVOICE_CONTROLS=PASS; COMPANY_ALLOCATION=PASS; VISITS_FACTS=PASS; FISCAL_LINKS=PASS; HMAC=PASS; SYNTHETIC_HTTP=7/7; MULTIPART=PASS; LOST_ACK=PASS; HISTORY_FIXED_03_15_2130=PASS; CRM_5M=PASS; SQL=NONE; HTTP_EXTERNAL=NONE");
    }
    internal static void Protected(Settings cfg)
    {
        PrivateStore.AssertService();AutonomousLab.RequireSynthetic(cfg);
        using var creds=AzReportCredentials.Open(cfg);
        Check(creds.Bindings.Count==7&&creds.Bindings.Values.Select(b=>b.Stream).Distinct().Count()==7,"PROTECTED_REGISTRATION");
        var b=creds.Bindings["service_lines_v1"];creds.VerifyActivation(b.Dataset);
        using var keys=creds.PatientKeys();var result=ServiceR2(keys);
        if(AzReportCredentials.IsActive(AzPaidPeriod.Dataset))
        {
            using var q08=AzReportCredentials.OpenQ08(cfg);
            var qb=q08.Bindings[AzPaidPeriod.Dataset];q08.VerifyActivation(qb.Dataset);
            using var qkeys=q08.PatientKeys();
            Check(qkeys.Get(201)==keys.Get(201)&&qb.Stream!=b.Stream&&qb.TokenHash!=b.TokenHash,
                "Q08_SEPARATE_CREDENTIALS_SAME_HMAC");
            var qwindow=new AzWindow(new DateOnly(Day.Year,Day.Month,1),Day.AddDays(1));
            // Synthetic empty partial is not an authoritative zero.
            var qresult=new AzReportData(AzPaidPeriod.Dataset,qwindow,At,Now,"partial_window",
                new List<Dictionary<string,object?>>(),new[]{"evidence_complete"});
            var qstore=new AzV2PrivateFiles(Path.Combine(PrivateStore.State,"az-v2-"+qb.Stream),
                qb,q08.StoreBinding(qb),cfg.MaxBytes,cfg.Reserve);
            var qbox=Open(qb,qstore,DateTimeOffset.UtcNow);
            if(qbox.LastSequence==0)
            {
                var parts=AzReportWire.Pack(qb,qresult,1,DateTimeOffset.UtcNow);
                qbox.Append(parts,DateTimeOffset.UtcNow);
                qbox=Open(qb,qstore,DateTimeOffset.UtcNow);
                Check(qbox.PendingBytes(DateTimeOffset.UtcNow).SequenceEqual(parts[0]),"Q08_EXACT_RETRY");
                qbox.Ack(Ack(qb,parts[0]),DateTimeOffset.UtcNow);
            }
            qbox=Open(qb,qstore,DateTimeOffset.UtcNow);
            Check(qbox.Acked==1&&!qbox.HasPending&&qbox.History().Length==1,"Q08_PROTECTED_ACK_RESTART");
            Console.WriteLine("AZ_Q08_PROTECTED=PASS; SEPARATE_REGISTRATION=PASS; SAME_HMAC=PASS; EXACT_ACK=PASS; SQL=NONE");
        }
        var store=new AzV2PrivateFiles(Path.Combine(PrivateStore.State,"az-v2-"+b.Stream),b,creds.StoreBinding(b),cfg.MaxBytes,cfg.Reserve);
        var box=Open(b,store,DateTimeOffset.UtcNow);
        if(box.LastSequence==0)
        {
            var raw=AzReportWire.Pack(b,result,1,DateTimeOffset.UtcNow);box.Append(raw,DateTimeOffset.UtcNow);
            box=Open(b,store,DateTimeOffset.UtcNow);
            Check(box.PendingBytes(DateTimeOffset.UtcNow).SequenceEqual(raw[0]),"DPAPI_PENDING");
            var part=store.Names().Single(x=>x.StartsWith("part-",StringComparison.Ordinal));
            var cipher=PrivateStore.Read(Path.Combine(PrivateStore.State,"az-v2-"+b.Stream,part),Dpapi.PrivateStoreLimit,true);
            Check(!cipher.SequenceEqual(raw[0]),"DPAPI_CIPHERTEXT");
            box.Ack(Ack(b,raw[0]),DateTimeOffset.UtcNow);
        }
        box=Open(b,store,DateTimeOffset.UtcNow);
        Check(box.Acked==1&&!box.HasPending&&box.History().Length==1,"DPAPI_ACK_RESTART");
        // Actual Windows protected state, not just serialization in memory.
        // The lab-only delegate cannot reach the SQL inventory in production.
        byte[] changeBinding=creds.StoreBinding(b);
        string indexPath=Path.Combine(PrivateStore.State,"az-v2-invoice-index-"+b.Stream+"-"+b.ActiveQueryHash+".bin");
        string indexPurpose="az-v2-invoice-index-v1/"+b.Stream+"/"+b.ActiveQueryHash;
        bool existingIndex=File.Exists(indexPath);int scans=0;
        SortedDictionary<DateOnly,string> Scan(DateOnly from,DateOnly to)
        {
            scans++;Check(from==AzReportSchedule.PriorityStart&&from<=Day&&to>Day,"DPAPI_INVOICE_SCOPE");
            using var index=new AzInvoiceDayIndex();index.Add(Day,new object?[]{101,1,"100.25","20.50"});
            return index.Complete();
        }
        var tracker=new AzInvoiceChangeTracker(cfg,b,changeBinding);
        Check(tracker.PlanSynthetic(null,box.History(),box.Acked,Now,Scan)==Window&&
            scans==(existingIndex?0:1),"DPAPI_INVOICE_INDEX_PLAN");
        byte[] indexCipher=PrivateStore.Read(indexPath,Dpapi.PrivateStoreLimit,true);
        byte[] indexPlain=Dpapi.Transform(indexCipher,changeBinding,indexPurpose,false);
        try
        {
            var loaded=AzInvoiceChangeState.Decode(indexPlain,AzReportSchedule.PriorityStart,
                Guard.LocalDay(Now,cfg.Zone).AddDays(1),box.Acked,Now);
            Check(!indexCipher.SequenceEqual(indexPlain)&&loaded.Pending.Count==1&&loaded.Pending[Day]==1,
                "DPAPI_INVOICE_INDEX_CIPHERTEXT");
            var restarted=new AzInvoiceChangeTracker(cfg,b,changeBinding);
            int before=scans;
            Check(restarted.PlanSynthetic(null,box.History(),box.Acked,Now,Scan)==Window&&scans==before,
                "DPAPI_INVOICE_INDEX_RESTART");
            var regular=new AzWindow(Day,Day.AddDays(1));
            Check(restarted.PlanSynthetic(regular,box.History(),box.Acked,Now.AddHours(12),
                (_,_)=>throw new Retry("LAB_INVOICE_SCAN_FAILURE"))==regular,"DPAPI_INVOICE_INDEX_FAILSAFE");
            byte[] after=PrivateStore.Read(indexPath,Dpapi.PrivateStoreLimit,true);
            try{Check(after.SequenceEqual(indexCipher),"DPAPI_INVOICE_FAILED_SCAN_NO_ADVANCE");}
            finally{System.Security.Cryptography.CryptographicOperations.ZeroMemory(after);}
        }
        finally
        {
            System.Security.Cryptography.CryptographicOperations.ZeroMemory(indexCipher);
            System.Security.Cryptography.CryptographicOperations.ZeroMemory(indexPlain);
            System.Security.Cryptography.CryptographicOperations.ZeroMemory(changeBinding);
        }
        Console.WriteLine("AZ_INVOICE_INDEX_PROTECTED=PASS; DPAPI=PASS; RESTART=PASS; FAILED_SCAN_NO_ADVANCE=PASS; SQL=NONE");

        // Verify the stable protected key against the already committed
        // plaintext only inside service memory, never expose either in logs.
        byte[] bytes=store.Read(store.Names().Single(x=>x.StartsWith("part-",StringComparison.Ordinal)));
        try
        {
            using var doc=Guard.Parse(bytes);string expected=keys.Get(201);
            Check(doc.RootElement.GetProperty("rows")[0].GetProperty("data").GetProperty("patient_key").GetString()==expected,"HMAC_RESTART");
        }
        finally{System.Security.Cryptography.CryptographicOperations.ZeroMemory(bytes);}
    }
}
