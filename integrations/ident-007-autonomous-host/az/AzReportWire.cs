// Exact v2 envelopes and dataset-specific closed schemas, with control totals
// checked on both the individual part and the assembled logical snapshot.
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Numerics;
using System.Security.Cryptography;

internal static class AzReportWire
{
    private static readonly Dictionary<string,string> DataKeys=new(StringComparer.Ordinal){
        ["providers_v1"]="display_name active specialty department_ids source_role",
        ["departments_v1"]="name parent_id branch_id active",
        ["cash_registers_v1"]="registration_number legal_entity_id name branch_id active",
        ["cash_operations_v1"]="operation_date occurred_at operation_kind source_kind amount due_amount payment_method kkm_id kkm_number legal_entity_id patient_key invoice_id provider_id department_id original_operation_id status",
        ["service_lines_v1"]="invoice_id report_date service_date patient_key visit_id provider_id department_id service_id service_name group_path quantity unit gross_amount discount_amount billed_amount line_kind status service_item_id group_id group_placement_id",
        ["service_payment_allocations_v1"]="payment_id invoice_id service_line_id patient_key provider_id group_id group_path payment_date recognition_date service_date allocation_kind amount source_kind status",
        ["completed_visits_v1"]="visit_date patient_key provider_id department_id visit_kind source_kind status starts_at ends_at actual_seconds appointment_id plan_starts_at plan_ends_at",
        [AzPaidPeriod.Dataset]="period_from period_to_exclusive level provider_id patient_key group_id opening billed paid closing evidence_complete"};
    private static bool IsMoney(string dataset)=>dataset is "service_lines_v1" or "cash_operations_v1" or "service_payment_allocations_v1" or AzPaidPeriod.Dataset;
    private static int? QtyScale(string dataset)=>dataset=="service_lines_v1"?0:dataset=="completed_visits_v1"?7:null;
    private static bool Null(JsonElement x)=>x.ValueKind==JsonValueKind.Null;
    private static void Nullable(JsonElement v,Action<JsonElement> check){if(!Null(v))check(v);}
    private static string Text(JsonElement v,int max=128)
    {
        Guard.Require(v.ValueKind==JsonValueKind.String,"AZ_WIRE_STRING");
        string s=v.GetString()!;
        Guard.Require(s.Length>0&&s.Length<=max&&!string.IsNullOrWhiteSpace(s)&&!s.Any(char.IsControl),"AZ_WIRE_TEXT");return s;
    }
    private static void Key(JsonElement v)=>_ = Text(v);
    private static void Prefixed(JsonElement v,string prefix)
    {
        string s=Text(v);Guard.Require(s.StartsWith(prefix,StringComparison.Ordinal),"AZ_WIRE_PREFIX");
        var tail=s[prefix.Length..];
        Guard.Require(int.TryParse(tail,System.Globalization.NumberStyles.AllowLeadingSign,Guard.Inv,out var n)&&AzNormalize.Id(n)==tail,"AZ_WIRE_PK");
    }
    private static void Code(JsonElement v,params string[] allowed)=>Guard.Require(allowed.Contains(Text(v),StringComparer.Ordinal),"AZ_WIRE_ENUM");
    private static void Date(JsonElement v)=>_ = Guard.Date(Text(v,10));
    private static void Time(JsonElement v)=>_ = AzV2Packet.Time(Text(v,40));
    private static void Bool(JsonElement v)=>Guard.Require(v.ValueKind is JsonValueKind.True or JsonValueKind.False,"AZ_WIRE_BOOLEAN");
    private static BigInteger Money(JsonElement v,int scale=10)=>Guard.Money(Text(v,80),scale);
    private static void Patient(JsonElement v)=>Guard.Require(Regex.IsMatch(Text(v),@"\Ap-[0-9a-f]{64}\z"),"AZ_WIRE_PATIENT");
    private static void Path(JsonElement v)
    {
        Guard.Require(v.ValueKind==JsonValueKind.Array&&v.GetArrayLength()>0,"AZ_WIRE_PATH");
        foreach(var x in v.EnumerateArray())_ = Text(x,32768);
    }
    private static void Unknown(JsonElement row,Dictionary<string,JsonElement> data,string dataset)
    {
        var allowed=DataKeys[dataset].Split(' ').Append("source_updated_at").Append("source_version").Append("source_status").ToHashSet(StringComparer.Ordinal);
        if(dataset=="service_payment_allocations_v1")allowed.Add("company_id");
        if(dataset=="cash_operations_v1")allowed.UnionWith(new[]{"cash_bill_match_count","cash_bill_id","cash_bill_provider_id"});
        foreach(var field in row.GetProperty("unavailable_fields").EnumerateArray())Guard.Require(allowed.Contains(Text(field)),"AZ_WIRE_UNAVAILABLE");
        if(row.GetProperty("source_version").ValueKind!=JsonValueKind.Null)
            Guard.Require(Regex.IsMatch(Text(row.GetProperty("source_version"),16),@"\A[0-9a-f]{16}\z"),"AZ_WIRE_VERSION");
        _=data;
    }
    private static void Row(JsonElement row,string dataset,AzWindow window,bool visitKindsR2=false,bool full=false)
    {
        var data=Crm.Fields(row.GetProperty("data"),DataKeys[dataset],
            dataset=="service_payment_allocations_v1"?"source_status company_id":
            dataset=="cash_operations_v1"?"source_status cash_bill_match_count cash_bill_id cash_bill_provider_id":"source_status");
        string id=Text(row.GetProperty("external_id"));
        Unknown(row,data,dataset);
        if(data.TryGetValue("source_status",out var sourceStatus))_ = Text(sourceStatus);
        void Required(string field,Action<JsonElement> validator)=>validator(data[field]);
        void Optional(string field,Action<JsonElement> validator)=>Nullable(data[field],validator);
        void Ref(string field,string prefix)=>Optional(field,v=>Prefixed(v,prefix));
        void RowDate(string field)
        {
            var date=Guard.Date(Text(data[field],10));Guard.Require(window.Contains(date),"AZ_WIRE_WINDOW");
        }
        if(dataset==AzPaidPeriod.Dataset)
        {
            Guard.Require(Guard.Date(Text(data["period_from"],10))==window.From&&
                Guard.Date(Text(data["period_to_exclusive"],10))==window.End,"Q08_WIRE_PERIOD");
            Bool(data["evidence_complete"]);
            Guard.Require(!full&&Null(data["group_id"]),"Q08_UNPROVEN_FULL");
            if(data.TryGetValue("source_status",out var statusValue))
            {
                var status=Text(statusValue);var level=Text(data["level"]);
                var missing=row.GetProperty("unavailable_fields").EnumerateArray().Select(TextField).ToHashSet(StringComparer.Ordinal);
                string TextField(JsonElement v)=>Text(v);
                if(AzPaidPeriod.InventoryStatus(status))
                    Guard.Require(id==AzPaidPeriod.InventoryMarker(status)&&
                        level=="residual"&&Null(data["provider_id"])&&Null(data["patient_key"]),"Q08_MEMBERSHIP_MARKER");
                else if(status==AzPaidPeriod.PositiveMembershipStatus)
                {
                    Guard.Require(level=="patient_provider","Q08_POSITIVE_MEMBERSHIP");
                    Required("provider_id",v=>Prefixed(v,""));Required("patient_key",Patient);
                    Guard.Require(id=="q08:member:"+Text(data["provider_id"])+":"+Text(data["patient_key"]),"Q08_MEMBER_ID");
                }
                else if(status==AzPaidPeriod.UnknownStatus)
                {
                    Required("patient_key",Patient);
                    if(level=="patient_provider")Required("provider_id",v=>Prefixed(v,""));
                    else Guard.Require(level=="residual"&&Null(data["provider_id"]),"Q08_UNKNOWN_PROVIDER");
                }
                else
                {
                    Guard.Require(status==AzPaidPeriod.KnownStatus&&level=="patient_provider"&&
                        data["evidence_complete"].GetBoolean()&&missing.All(k=>k is "source_updated_at" or "source_version"),"Q08_KNOWN_EVIDENCE");
                    Required("provider_id",v=>Prefixed(v,""));Required("patient_key",Patient);
                    Guard.Require(id=="q08:"+Text(data["provider_id"])+":"+Text(data["patient_key"]),"Q08_KNOWN_ID");
                    Guard.Require(Money(data["opening"])+Money(data["billed"])-Money(data["paid"])==Money(data["closing"]),"Q08_WIRE_BALANCE");
                    return;
                }
                Guard.Require(!data["evidence_complete"].GetBoolean()&&AzPaidPeriod.UnknownMoney.All(missing.Contains)&&
                    new[]{"opening","billed","paid","closing"}.All(k=>Null(data[k])),"Q08_UNKNOWN_MONEY");
                return;
            }
            // Existing queued packets are immutable and remain deliverable.
            Code(data["level"],"patient_provider");Required("provider_id",v=>Prefixed(v,""));
            Required("patient_key",Patient);
            Guard.Require(!data["evidence_complete"].GetBoolean(),"Q08_LEGACY_EVIDENCE");
            Guard.Require(Money(data["opening"])+Money(data["billed"])-Money(data["paid"])==Money(data["closing"]),"Q08_WIRE_BALANCE");
            return;
        }
        if(dataset=="providers_v1")
        {
            Prefixed(row.GetProperty("external_id"),"");Required("display_name",v=>_ = Text(v,32768));
            Optional("active",Bool);Optional("specialty",v=>_ = Text(v,32768));Optional("source_role",v=>_ = Text(v,32768));
            Optional("department_ids",v=>{Guard.Require(v.ValueKind==JsonValueKind.Array,"AZ_WIRE_DEPARTMENTS");foreach(var x in v.EnumerateArray())Prefixed(x,"branch:");});
            return;
        }
        if(dataset=="departments_v1")
        {
            Prefixed(row.GetProperty("external_id"),"branch:");Required("name",v=>_ = Text(v,32768));
            Required("branch_id",v=>Guard.Require(Text(v)==id,"AZ_WIRE_BRANCH"));
            Ref("parent_id","branch:");Optional("active",Bool);return;
        }
        if(dataset=="cash_registers_v1")
        {
            Prefixed(row.GetProperty("external_id"),"kkm:");Required("registration_number",Key);
            Optional("legal_entity_id",Key);Optional("name",v=>_ = Text(v,32768));Ref("branch_id","branch:");Optional("active",Bool);return;
        }
        Optional("patient_key",Patient);Optional("provider_id",v=>Prefixed(v,""));
        if(dataset!="service_payment_allocations_v1")Ref("department_id","branch:");
        if(dataset=="service_lines_v1")
        {
            Prefixed(row.GetProperty("external_id"),"osr:");Required("invoice_id",v=>Prefixed(v,"ord:"));
            RowDate("report_date");Optional("service_date",Date);Optional("visit_id",v=>Prefixed(v,""));
            Ref("service_id","sic:");Ref("group_id","sf:");Ref("group_placement_id","sfc:");Optional("service_item_id",v=>Prefixed(v,""));
            Required("service_name",v=>_ = Text(v,32768));Required("group_path",Path);
            Guard.Require(Money(data["quantity"],0)>0,"AZ_WIRE_QUANTITY");Optional("unit",Key);
            Optional("gross_amount",v=>_ = Money(v));Optional("discount_amount",v=>_ = Money(v));var billed=Money(data["billed_amount"]);
            if(!Null(data["gross_amount"])&&!Null(data["discount_amount"]))
                Guard.Require(Money(data["gross_amount"])-Money(data["discount_amount"])==billed,"AZ_WIRE_BILLED");
            Code(data["line_kind"],"clinical","lab","retail","other","unknown");
            Code(data["status"],"posted","void","corrected","unknown");
        }
        else if(dataset=="cash_operations_v1")
        {
            Prefixed(row.GetProperty("external_id"),"pi:");RowDate("operation_date");
            Optional("occurred_at",Time);Code(data["operation_kind"],"receipt","unknown");
            Code(data["source_kind"],"PaymentsIn");_ = Money(data["amount"]);
            Guard.Require(Null(data["due_amount"]),"AZ_WIRE_DUE_UNAVAILABLE");
            Optional("payment_method",v=>Code(v,"cash","card","bank","qr","other","unknown"));
            Ref("kkm_id","kkm:");Optional("kkm_number",Key);Optional("legal_entity_id",Key);
            Ref("invoice_id","ord:");Optional("original_operation_id",Key);
            Code(data["status"],"posted","unknown");
            Guard.Require(Null(data["kkm_id"])==Null(data["kkm_number"]),"AZ_WIRE_REGISTER_LINK");
            if(!Null(data["kkm_number"]))Guard.Require(Text(data["operation_kind"])=="receipt"&&Text(data["status"])=="posted"&&Money(data["amount"])>0,"AZ_WIRE_FISCAL");
        }
        else if(dataset=="service_payment_allocations_v1")
        {
            Prefixed(row.GetProperty("external_id"),"company:osr:");Optional("payment_id",Key);
            Ref("invoice_id","ord:");Ref("service_line_id","osr:");Ref("group_id","sf:");Optional("group_path",Path);
            Optional("payment_date",Date);RowDate("recognition_date");Optional("service_date",Date);
            Guard.Require(!Null(data["service_line_id"])&&id=="company:"+Text(data["service_line_id"]),"AZ_WIRE_COMPANY_LINE");
            if(data.TryGetValue("company_id",out var company))Nullable(company,v=>Prefixed(v,"company:"));
            Code(data["allocation_kind"],"direct","debt_payment");_ = Money(data["amount"]);
            Code(data["source_kind"],"OrderServiceRelation");Code(data["status"],"posted");
        }
        else if(dataset=="completed_visits_v1")
        {
            Prefixed(row.GetProperty("external_id"),"");RowDate("visit_date");
            if(visitKindsR2)
            {
                Code(data["visit_kind"],"unknown","primary","repeat","consulted");
                if(full)Guard.Require(Text(data["visit_kind"])!="unknown","AZ_VISIT_KIND_REQUIRED");
            }
            else Code(data["visit_kind"],"unknown");
            Code(data["source_kind"],"Receptions");Code(data["status"],"completed");
            var start=AzV2Packet.Time(Text(data["starts_at"],40));var end=AzV2Packet.Time(Text(data["ends_at"],40));
            Guard.Require(end>start&&Money(data["actual_seconds"],7)==new BigInteger((end-start).Ticks),"AZ_WIRE_DURATION");
            Optional("plan_starts_at",Time);Optional("plan_ends_at",Time);
            Guard.Require(Null(data["plan_starts_at"])==Null(data["plan_ends_at"]),"AZ_WIRE_PLAN");
            if(!Null(data["plan_starts_at"]))Guard.Require(AzV2Packet.Time(Text(data["plan_ends_at"],40))>AzV2Packet.Time(Text(data["plan_starts_at"],40)),"AZ_WIRE_PLAN");
            Guard.Require(Text(data["appointment_id"])==id,"AZ_WIRE_APPOINTMENT");
        }
        else throw new Blocked("AZ_WIRE_DATASET");
    }
    internal static Dictionary<string,object?> Totals(string dataset,IReadOnlyList<JsonElement> rows,string coverage)
    {
        var total=AzNormalize.Obj();
        string? Sum(string field,int scale)
        {
            BigInteger n=0;
            foreach(var r in rows)
            {
                var value=r.GetProperty("data").GetProperty(field);
                if(Null(value))return null;
                n+=Money(value,scale);
            }
            string formatted=AzMoney.Format(n,scale);_=Guard.Money(formatted,scale);return formatted;
        }
        if(coverage=="unavailable")return total;
        if(dataset==AzPaidPeriod.Dataset)
        {
            foreach(string k in new[]{"opening","billed","paid","closing"})total[k]=null;
            return total;
        }
        if(dataset=="service_lines_v1")
            foreach(string k in new[]{"billed_amount","gross_amount","discount_amount"})total[k]=coverage=="full_window"?Sum(k,10):null;
        else if(dataset=="cash_operations_v1"){total["amount"]=Sum("amount",10);total["due_amount"]=null;}
        else if(dataset=="service_payment_allocations_v1")total["amount"]=Sum("amount",10);
        else if(dataset=="completed_visits_v1")
        {
            total["completed_count"]=rows.Count;
            total["actual_seconds"]=Sum("actual_seconds",7);
        }
        return total;
    }
    private static void CompareTotals(JsonElement got,Dictionary<string,object?> expected)
    {
        var fields=Guard.Object(got,expected.Keys.ToArray());
        foreach(var (k,v) in expected)
        {
            var canonical=JsonSerializer.SerializeToElement(v);
            Guard.Require(fields[k].GetRawText()==canonical.GetRawText(),"AZ_CONTROL_TOTAL_MISMATCH");
        }
    }
    internal static void ValidatePart(JsonElement root,AzV2Binding binding)
    {
        string dataset=binding.Dataset,coverage=Text(root.GetProperty("coverage"));
        Guard.Require(DataKeys.ContainsKey(dataset)&&binding.Scope=="whole_source_database","AZ_PROFILE_BINDING");
        var currency=root.GetProperty("currency");
        Guard.Require(IsMoney(dataset)?Text(currency)=="RUB":Null(currency),"AZ_PROFILE_CURRENCY");
        var schema=root.GetProperty("schema");
        var money=schema.GetProperty("money_scale");var qty=schema.GetProperty("qty_scale");
        Guard.Require(IsMoney(dataset)?Guard.Int(money,10,10)==10:Null(money),"AZ_PROFILE_MONEY_SCALE");
        int? q=QtyScale(dataset);
        Guard.Require(q.HasValue?Guard.Int(qty,q.Value,q.Value)==q.Value:Null(qty),"AZ_PROFILE_QTY_SCALE");
        var from=root.GetProperty("date_from");var end=root.GetProperty("date_to_exclusive");
        AzWindow window;
        if(AzReportQueries.Dictionary(dataset)){Guard.Require(Null(from)&&Null(end),"AZ_DICTIONARY_WINDOW");window=AzWindow.Dictionary();}
        else
        {
            var a=Guard.Date(Text(from,10));var b=Guard.Date(Text(end,10));
            Guard.Require(b.DayNumber-a.DayNumber is >=1 and <=31&&b<=Guard.LocalDay(AzV2Packet.Time(Text(root.GetProperty("observed_at"),40)),Guard.Zone(binding.Zone)).AddDays(1),"AZ_FACT_WINDOW");
            window=new(a,b);
        }
        if(dataset==AzPaidPeriod.Dataset)
            Guard.Require(coverage!="full_window"&&window.From.HasValue&&window.End.HasValue&&
                window.From.Value.Day==1&&window.End.Value.AddDays(-1).Month==window.From.Value.Month&&
                window.End.Value.AddDays(-1).Year==window.From.Value.Year,"Q08_UNPROVEN_FULL");
        // Known incomplete report profiles cannot silently become full reports.
        bool visitKindsR2=dataset=="completed_visits_v1"&&
            AzV2Binding.IsVisitKindsQuery(Text(root.GetProperty("query_sha256")));
        bool cashCoreR2=dataset=="cash_operations_v1"&&
            AzV2Binding.IsCashCoreQuery(Text(root.GetProperty("query_sha256")));
        bool cashLinksR3=dataset=="cash_operations_v1"&&
            Text(root.GetProperty("query_sha256"))==AzV2Binding.CashLinksR3Query;
        if(dataset=="service_payment_allocations_v1"||(dataset=="cash_operations_v1"&&!cashCoreR2)||
           (dataset=="completed_visits_v1"&&!visitKindsR2))
            Guard.Require(coverage!="full_window","AZ_UNPROVEN_FULL_REPORT");
        var localDay=Guard.LocalDay(AzV2Packet.Time(Text(root.GetProperty("observed_at"),40)),Guard.Zone(binding.Zone));
        bool cashEvidence=false;
        if(root.GetProperty("control").TryGetProperty("cash_observed_complete",out var cashProof))
        {
            Bool(cashProof);cashEvidence=cashProof.GetBoolean();
            Guard.Require(cashCoreR2&&coverage!="unavailable"&&
                (coverage!="full_window"||cashEvidence),"AZ_CASH_OBSERVATION");
            if(cashEvidence&&coverage!="full_window")
                Guard.Require(window.From==localDay&&window.End==localDay.AddDays(1),"AZ_CASH_OBSERVATION_WINDOW");
        }
        if(cashCoreR2&&coverage=="full_window")
            Guard.Require(window.End.HasValue&&window.End.Value<=localDay,"AZ_CASH_CLOSED_WINDOW");
        if(visitKindsR2&&coverage=="full_window")
            Guard.Require(window.End.HasValue&&window.End.Value<=Guard.LocalDay(AzV2Packet.Time(Text(root.GetProperty("observed_at"),40)),Guard.Zone(binding.Zone)),"AZ_VISIT_CLOSED_WINDOW");
        var rows=root.GetProperty("rows").EnumerateArray().ToArray();
        foreach(var r in rows)
        {
            Row(r,dataset,window,visitKindsR2,coverage=="full_window");
            if(dataset=="cash_operations_v1")
            {
                var data=r.GetProperty("data");
                string[] linkFields={"cash_bill_match_count","cash_bill_id","cash_bill_provider_id"};
                Guard.Require(linkFields.All(k=>data.TryGetProperty(k,out _)==cashLinksR3),"AZ_CASH_LINK_REVISION");
                if(cashLinksR3)
                {
                    var n=data.GetProperty("cash_bill_match_count");
                    long count=0;
                    Guard.Require(n.ValueKind==JsonValueKind.Number&&n.TryGetInt64(out count)&&count>=0,"AZ_CASH_BILL_MATCH");
                    var bill=data.GetProperty("cash_bill_id");var staff=data.GetProperty("cash_bill_provider_id");
                    Guard.Require(count==1?!Null(bill):Null(bill)&&Null(staff),"AZ_CASH_BILL_MATCH");
                    Nullable(bill,x=>Prefixed(x,"ord:"));Nullable(staff,x=>Prefixed(x,""));
                    Guard.Require(Null(data.GetProperty("invoice_id")),"AZ_CASH_NOT_ALLOCATION");
                }
            }
            if(cashCoreR2&&(coverage=="full_window"||cashEvidence))
            {
                var d=r.GetProperty("data");
                bool excluded=cashEvidence&&d.TryGetProperty("source_status",out var st)&&Text(st)=="no_fiscal_check"&&
                    Text(d.GetProperty("operation_kind"))=="unknown"&&Text(d.GetProperty("status"))=="unknown"&&
                    Null(d.GetProperty("kkm_id"))&&Null(d.GetProperty("kkm_number"));
                if(Money(d.GetProperty("amount"))>0)
                    Guard.Require(!Null(d.GetProperty("occurred_at"))&&(excluded||
                        (Text(d.GetProperty("operation_kind"))=="receipt"&&Text(d.GetProperty("status"))=="posted"&&
                        !Null(d.GetProperty("kkm_id"))&&!Null(d.GetProperty("kkm_number")))),"AZ_FULL_CASH_CORE");
            }
        }
        CompareTotals(root.GetProperty("control").GetProperty("totals"),Totals(dataset,rows,coverage));
    }
    internal static void ValidateSnapshot(IReadOnlyList<byte[]> parts,AzV2Binding binding)
    {
        var rows=new List<JsonElement>();JsonElement? expected=null;string? coverage=null;var missing=new HashSet<string>(StringComparer.Ordinal);
        foreach(byte[] raw in parts)
        {
            using var doc=Guard.Parse(raw);var r=doc.RootElement;
            ValidatePart(r,binding);
            expected??=r.GetProperty("control").GetProperty("snapshot_totals").Clone();
            coverage??=Text(r.GetProperty("coverage"));
            foreach(var field in r.GetProperty("control").GetProperty("unavailable_fields").EnumerateArray())missing.Add(Text(field));
            rows.AddRange(r.GetProperty("rows").EnumerateArray().Select(x=>x.Clone()));
        }
        Guard.Require(expected.HasValue&&coverage is not null,"AZ_EMPTY_SNAPSHOT");
        foreach(var r in rows)foreach(var field in r.GetProperty("unavailable_fields").EnumerateArray())
            Guard.Require(missing.Contains(Text(field)),"AZ_UNAVAILABLE_CONTROL");
        if(binding.Dataset==AzPaidPeriod.Dataset&&rows.Any(r=>r.GetProperty("data").TryGetProperty("source_status",out _)))
        {
            Guard.Require(rows.All(r=>r.GetProperty("data").TryGetProperty("source_status",out _))&&
                rows.Count(r=>AzPaidPeriod.InventoryStatus(Text(r.GetProperty("data").GetProperty("source_status"))))==1&&
                AzPaidPeriod.InventoryStatus(Text(rows[^1].GetProperty("data").GetProperty("source_status")))&&
                (!rows.Any(r=>Text(r.GetProperty("data").GetProperty("source_status"))==AzPaidPeriod.PositiveMembershipStatus)||
                    (Text(rows[^1].GetProperty("external_id")) is AzPaidPeriod.MembershipMarker or AzPaidPeriod.V3MembershipMarker)),"Q08_MEMBERSHIP_INVENTORY");
        }
        CompareTotals(expected!.Value,Totals(binding.Dataset,rows,coverage!));
    }
    internal static IReadOnlyList<byte[]> Pack(AzV2Binding binding,AzReportData result,long first,DateTimeOffset now)
    {
        Guard.Require(result.ServiceControlsR2==(binding.RevisionQueryHash==AzV2Binding.ServiceControlsR2Query)&&
            result.VisitKindsR2==AzV2Binding.IsVisitKindsQuery(binding.RevisionQueryHash)&&
            result.CashCoreR2==AzV2Binding.IsCashCoreQuery(binding.RevisionQueryHash)&&
            result.CashReportLinksR3==(binding.RevisionQueryHash==AzV2Binding.CashLinksR3Query),"AZ_CONTROL_REVISION_WIRE");
        Guard.Require(binding.Dataset==result.Dataset&&first>=1,"AZ_PACK_BINDING");
        var rows=result.Rows.Select(r=>JsonSerializer.SerializeToElement(r)).ToArray();
        string snapshot=Guid.NewGuid().ToString("D");
        var total=Totals(result.Dataset,rows,result.Coverage);
        string? from=result.Window.From is DateOnly a?Guard.Day(a):null,end=result.Window.End is DateOnly b?Guard.Day(b):null;
        Dictionary<string,object?> Control(JsonElement[] part)
        {
            var c=AzNormalize.Obj(("row_count",part.Length),("totals",Totals(binding.Dataset,part,result.Coverage)),
                ("snapshot_row_count",rows.Length),("snapshot_totals",total),("unavailable_fields",result.Unavailable));
            if(result.CashObservationComplete is bool proof)c["cash_observed_complete"]=proof;
            return c;
        }
        byte[] Serialize(JsonElement[] part,int index,int count,long sequence)=>JsonSerializer.SerializeToUtf8Bytes(AzNormalize.Obj(
            ("contract_version",2),("dataset",binding.Dataset),("source_id",binding.Source),("stream_id",binding.Stream),
            ("batch_id",Guid.NewGuid().ToString("D")),("sequence",sequence),("source_timezone",binding.Zone),
            ("currency",IsMoney(binding.Dataset)?"RUB":null),("date_from",from),("date_to_exclusive",end),
            ("query_started_at",AzNormalize.Utc(result.Started)),("observed_at",AzNormalize.Utc(result.Observed)),("query_sha256",binding.ActiveQueryHash),
            ("scope",binding.Scope),("coverage",result.Coverage),("snapshot_id",snapshot),("part_index",index),("part_count",count),
            ("schema",new{version=1,money_scale=IsMoney(binding.Dataset)?(int?)10:null,qty_scale=QtyScale(binding.Dataset)}),("rows",part),
            ("control",Control(part))));
        var groups=new List<JsonElement[]>();
        void Split(JsonElement[] items)
        {
            // Reserve enough digits for final sequence/part numbers before
            // computing part_count. Never truncate a field to fit a packet.
            byte[] sample=Serialize(items,int.MaxValue,int.MaxValue,Guard.MaxSequence);
            bool fits=sample.Length<=Guard.MaxPayload;CryptographicOperations.ZeroMemory(sample);
            if(fits){groups.Add(items);return;}
            Guard.Require(items.Length>1,"AZ_SINGLE_ROW_TOO_LARGE");
            int half=items.Length/2;Split(items[..half]);Split(items[half..]);
        }
        if(rows.Length==0)Split(rows);else foreach(var chunk in rows.Chunk(500))Split(chunk);
        var resultBytes=new List<byte[]>(groups.Count);
        try
        {
            for(int i=0;i<groups.Count;i++)resultBytes.Add(Serialize(groups[i],i+1,groups.Count,checked(first+i)));
            _=AzV2Packet.ReadSnapshot(resultBytes,binding,now,r=>ValidatePart(r,binding),p=>ValidateSnapshot(p,binding));
            return resultBytes;
        }
        catch{foreach(var bytes in resultBytes)CryptographicOperations.ZeroMemory(bytes);throw;}
    }
}

// Optional, bound command on the existing authenticated AZ HTTPS channel.
// The server supplies only its request time and corresponding clinic day;
// all datasets, date windows, query resources and sequence rules remain local.
internal sealed record AzManualRefresh(DateTimeOffset Requested,DateOnly Day)
{
    internal static readonly TimeSpan Lifetime=TimeSpan.FromHours(2);
    internal static AzManualRefresh? Parse(byte[] raw,AzV2Binding b,DateTimeOffset now)
    {
        using var doc=Guard.Parse(raw,8192);
        var d=Guard.Object(doc.RootElement,"source_id","stream_id","dataset","requested_at","local_day");
        Guard.Require(Guard.Text(d,"source_id")==b.Source&&Guard.Text(d,"stream_id")==b.Stream&&
            Guard.Text(d,"dataset")==b.Dataset,"AZ_REFRESH_BINDING");
        if(d["requested_at"].ValueKind==JsonValueKind.Null)
        {
            Guard.Require(d["local_day"].ValueKind==JsonValueKind.Null,"AZ_REFRESH_EMPTY");
            return null;
        }
        var requested=AzV2Packet.Time(Guard.Text(d,"requested_at"));
        var day=Guard.LocalDay(requested,Guard.Zone(b.Zone));
        Guard.Require(requested<=now.AddMinutes(5)&&Guard.Text(d,"local_day")==Guard.Day(day),
            "AZ_REFRESH_TIME");
        return now>=requested+Lifetime?null:new(requested,day);
    }

    private IEnumerable<AzWindow> Windows(string dataset)
    {
        var start=new DateOnly(Day.Year,Day.Month,1);
        var end=Day.AddDays(1);
        if(AzReportQueries.Dictionary(dataset))
        {yield return AzWindow.Dictionary();yield break;}
        if(dataset==AzPaidPeriod.Dataset)
        {
            yield return new(start,end);
            var yesterday=Day.AddDays(-1);
            if(yesterday>=AzReportSchedule.PriorityStart)
                yield return new(new DateOnly(yesterday.Year,yesterday.Month,1),Day);
            yield break;
        }
        if(dataset is "cash_operations_v1" or "completed_visits_v1")
        {
            if(start<Day)yield return new(start,Day);
            yield return new(Day,end);
            yield break;
        }
        Guard.Require(AzReportQueries.Datasets.Contains(dataset,StringComparer.Ordinal),"AZ_REFRESH_DATASET");
        yield return new(start,end);
    }

    // Only durable ACKed snapshots are supplied by the existing outbox.
    // In-flight batches are always drained first; retry/restart cannot cause
    // a second extraction of an already acknowledged requested window.
    internal AzWindow? Plan(string dataset,AzV2Packet[] history,DateTimeOffset now,TimeZoneInfo zone)
    {
        if(now<Requested||now>=Requested+Lifetime||Day<AzReportSchedule.PriorityStart||
            Day!=Guard.LocalDay(Requested,zone))return null;
        return Windows(dataset).FirstOrDefault(w=>!history.Any(p=>
            p.From==w.From&&p.End==w.End&&p.Observed>=Requested));
    }
}

internal static class AzReportSchedule
{
    // The existing finance v1 interval remains independent. Each new stream
    // refreshes the recent 31-day window every 720 minutes and immediately
    // catches up older priority history. Coverage is never inferred from an
    // attempted (partial) snapshot.
    internal static readonly DateOnly PriorityStart=new(2026,1,1);
    // Preserve the regular recent-window slot even if older corrections
    // are pending. Historical correction work uses the same normal outbox.
    internal static AzWindow? PreferInvoiceChange(AzWindow? normal,AzWindow? correction,DateOnly start,DateOnly todayEnd)
    {
        var recentStart=todayEnd.AddDays(-31);if(recentStart<start)recentStart=start;
        if(normal is not null&&normal.From==recentStart&&normal.End==todayEnd)return normal;
        return correction??normal;
    }

    // Q08 windows are exact month-to-date aggregates, never rolling
    // 31-day sums. Keep the existing finance slots, refresh the current
    // closed endpoint first, then catch up missing historical endpoints.
    private static AzWindow? PlanPaidPeriod(DateOnly start,AzV2Packet[] history,DateTimeOffset now,TimeZoneInfo zone)
    {
        var today=Guard.LocalDay(now,zone);
        Guard.Require(start.Day==1,"Q08_HISTORY_START");
        if(today<start)return null;
        static DateOnly MonthStart(DateOnly end)
        {var last=end.AddDays(-1);return new(last.Year,last.Month,1);}
        var inventory=history.Where(p=>p.From.HasValue&&p.End.HasValue&&
            p.RowIds.Contains(AzPaidPeriod.MembershipMarker,StringComparer.Ordinal)).ToArray();
        // Today is a point-in-time read, not a closed day. Preserve the
        // existing AZ slots; once a day ends it requires a closed refresh.
        var current=(MonthStart(today.AddDays(1)),today.AddDays(1));
        var seen=inventory.LastOrDefault(p=>p.From==current.Item1&&p.End==current.Item2)?.Observed;
        if(IndependentStreams.DueAtAzSlot(now,seen,zone))return new(current.Item1,current.Item2);
        var known=inventory.Where(p=>p.End!.Value<=Guard.LocalDay(p.Observed,zone))
            .GroupBy(p=>(p.From!.Value,p.End!.Value)).ToDictionary(g=>g.Key,g=>g.Last().Observed);
        if(today>start)
        {
            var yesterday=(MonthStart(today),today);
            if(!known.ContainsKey(yesterday))return new(yesterday.Item1,yesterday.Item2);
        }
        // The existing date comparison uses the selected day number in
        // every month (or each month end). Fill those precise historical
        // endpoints before the rest of the chronological backfill.
        bool monthEnd=today.AddDays(1).Day==1;
        for(var month=start;month<current.Item1;month=month.AddMonths(1))
        {
            var length=DateTime.DaysInMonth(month.Year,month.Month);
            var end=month.AddDays(monthEnd?length:Math.Min(today.Day,length));
            var key=(month,end);
            if(end<=today&&!known.ContainsKey(key))return new(key.Item1,key.Item2);
        }
        for(var end=start.AddDays(1);end<=today;end=end.AddDays(1))
        {
            var key=(MonthStart(end),end);
            if(!known.ContainsKey(key))return new(key.Item1,key.Item2);
        }
        for(var end=start.AddDays(1);end<=today;end=end.AddDays(1))
        {
            var key=(MonthStart(end),end);
            if(now-known[key]>=TimeSpan.FromDays(30))return new(key.Item1,key.Item2);
        }
        return null;
    }
    internal static AzWindow? Plan(string dataset,DateOnly start,AzV2Packet[] history,DateTimeOffset now,TimeZoneInfo zone)
    {
        if(dataset==AzPaidPeriod.Dataset)return PlanPaidPeriod(start,history,now,zone);
        // Refresh prior cash snapshots with the explicit observation proof.
        // Queued legacy packets remain deliverable; this only changes planning.
        if(dataset=="cash_operations_v1")history=history.Where(p=>p.CashObservationComplete.HasValue).ToArray();
        if(AzReportQueries.Dictionary(dataset))
            return IndependentStreams.DueAtAzSlot(now,history.LastOrDefault()?.Observed,zone)?AzWindow.Dictionary():null;
        // The classified visit profile covers only closed local calendar days.
        // Other existing profiles retain their original recent window.
        bool closedVisits=dataset is "completed_visits_v1" or "cash_operations_v1";
        DateOnly todayEnd=Guard.LocalDay(now,zone).AddDays(closedVisits?0:1);
        if(closedVisits&&start>=todayEnd)
        {
            var todayAttempt=history.LastOrDefault(p=>p.From==todayEnd&&p.End==todayEnd.AddDays(1));
            return start==todayEnd&&IndependentStreams.DueAtAzSlot(now,todayAttempt?.Observed,zone)
                ?new(todayEnd,todayEnd.AddDays(1)):null;
        }
        Guard.Require(start<todayEnd,"AZ_HISTORY_START");
        DateOnly recentStart=todayEnd.AddDays(-31);if(recentStart<start)recentStart=start;
        var recent=history.LastOrDefault(p=>p.From is DateOnly f&&p.End is DateOnly e&&
            e==Guard.LocalDay(p.Observed,zone).AddDays(closedVisits?0:1)&&f==(e.AddDays(-31)<start?start:e.AddDays(-31)));
        if(IndependentStreams.DueAtAzSlot(now,recent?.Observed,zone))return new(recentStart,todayEnd);
        if(closedVisits)
        {
            // Keep the existing intra-day feed, but do not let its provisional
            // coverage invalidate the separately delivered closed-day window.
            var todayAttempt=history.LastOrDefault(p=>p.From==todayEnd&&p.End==todayEnd.AddDays(1));
            if(IndependentStreams.DueAtAzSlot(now,todayAttempt?.Observed,zone))
                return new(todayEnd,todayEnd.AddDays(1));
        }
        // Initial catch-up includes incomplete attempts as attempts, not as
        // full coverage. The receiver records gaps; a partial range must not
        // block unrelated ranges or streams indefinitely.
        DateOnly cursor=start;
        foreach(var p in history.Where(p=>p.From.HasValue&&p.End.HasValue).OrderBy(p=>p.From))
        {
            if(p.End!.Value<=cursor)continue;
            if(p.From!.Value>cursor)break;
            cursor=p.End.Value;if(cursor>=recentStart)break;
        }
        if(cursor<recentStart)return new(cursor,cursor.AddDays(31)<recentStart?cursor.AddDays(31):recentStart);
        // Revisit old windows after 30 days to pick up known historical
        // corrections without calling every day on every regular cycle.
        for(var from=start;from<recentStart;)
        {
            var to=from.AddDays(31)<recentStart?from.AddDays(31):recentStart;
            var last=history.LastOrDefault(p=>p.From.HasValue&&p.End.HasValue&&p.From.Value<=from&&p.End.Value>=to);
            if(last is null||now-last.Observed>=TimeSpan.FromDays(30))return new(from,to);
            from=to;
        }
        return null;
    }
}

/* Local invoice change index. No new wire fields or registered query revision.
 * A digest is an observation of a whole source day, NOT an IDENT RowVersion.
 * A changed/missing day is re-extracted using the existing report SQL.
 */
internal sealed class AzInvoiceDayIndex:IDisposable
{
    private readonly IncrementalHash hash=IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
    private readonly SortedDictionary<DateOnly,string> days=new();
    private DateOnly? current;
    private bool finished;
    private void Flush()
    {
        if(current is DateOnly day)
            Guard.Require(days.TryAdd(day,Convert.ToHexString(hash.GetHashAndReset()).ToLowerInvariant()),"AZ_INVOICE_DAY_DUPLICATE");
    }
    internal void Add(DateOnly day,object?[] values)
    {
        Guard.Require(!finished&&(!current.HasValue||day>=current.Value),"AZ_INVOICE_INDEX_ORDER");
        if(current!=day){Flush();current=day;}
        // JSON arrays delimit individual column values; a raw newline cannot
        // appear in a serialized JSON string. Preserve the deterministic SQL order.
        byte[] raw=JsonSerializer.SerializeToUtf8Bytes(values);
        try{hash.AppendData(raw);hash.AppendData(new byte[]{10});}
        finally{CryptographicOperations.ZeroMemory(raw);}
    }
    internal SortedDictionary<DateOnly,string> Complete()
    {
        Guard.Require(!finished,"AZ_INVOICE_INDEX_FINISHED");Flush();finished=true;return days;
    }
    public void Dispose()=>hash.Dispose();
}

internal sealed record AzInvoiceChangeState(DateTimeOffset Scanned,long Acked,
    SortedDictionary<DateOnly,string> Days,SortedDictionary<DateOnly,long> Pending)
{
    internal byte[] Encode(DateOnly start)=>JsonSerializer.SerializeToUtf8Bytes(new{
        version=1,range_start=Guard.Day(start),scanned_at=AzNormalize.Utc(Scanned),acked_sequence=Acked,
        days=Days.ToDictionary(x=>Guard.Day(x.Key),x=>x.Value),
        pending=Pending.ToDictionary(x=>Guard.Day(x.Key),x=>x.Value)});

    internal static AzInvoiceChangeState Decode(byte[] raw,DateOnly start,DateOnly end,long acked,DateTimeOffset now)
    {
        using var doc=Guard.Parse(raw);var f=Guard.Object(doc.RootElement,"version","range_start","scanned_at","acked_sequence","days","pending");
        Guard.Require(Guard.Int(f,"version",1,1)==1&&Guard.Text(f,"range_start")==Guard.Day(start),"AZ_INVOICE_STATE_VERSION");
        var scanned=AzV2Packet.Time(Guard.Text(f,"scanned_at"));
        long sequence=Guard.Int(f,"acked_sequence",0,acked);
        Guard.Require(scanned<=now.AddMinutes(5),"AZ_INVOICE_STATE_CLOCK");
        var days=new SortedDictionary<DateOnly,string>();var pending=new SortedDictionary<DateOnly,long>();
        Guard.Require(f["days"].ValueKind==JsonValueKind.Object&&f["pending"].ValueKind==JsonValueKind.Object,"AZ_INVOICE_STATE_SHAPE");
        DateOnly Day(string name)
        {
            var day=Guard.Date(name);
            Guard.Require(day>=start&&day<end&&name==Guard.Day(day),"AZ_INVOICE_STATE_RANGE");return day;
        }
        foreach(var x in f["days"].EnumerateObject())
        {
            string digest=x.Value.ValueKind==JsonValueKind.String?x.Value.GetString()!:"";
            Guard.Require(Guard.Hex(digest)&&days.TryAdd(Day(x.Name),digest),"AZ_INVOICE_STATE_DIGEST");
        }
        foreach(var x in f["pending"].EnumerateObject())
            Guard.Require(pending.TryAdd(Day(x.Name),Guard.Int(x.Value,0,sequence)),"AZ_INVOICE_STATE_PENDING");
        return new(scanned,sequence,days,pending);
    }

    private static bool Covers(AzV2Packet packet,DateOnly day)
        =>packet.From.HasValue&&packet.End.HasValue&&packet.From.Value<=day&&packet.End.Value>day;

    internal static AzInvoiceChangeState Refresh(AzInvoiceChangeState? previous,
        SortedDictionary<DateOnly,string> fresh,AzV2Packet[] history,long acked,
        DateOnly start,DateOnly end,DateTimeOffset now)
    {
        Guard.Require(start<end&&acked>=0&&history.All(p=>p.Sequence<=acked)&&
            fresh.All(x=>x.Key>=start&&x.Key<end&&Guard.Hex(x.Value)),"AZ_INVOICE_INDEX_RANGE");
        var pending=new SortedDictionary<DateOnly,long>();
        if(previous is null)
        {
            // Bootstrap cannot know which delivered invoices changed before
            // this index existed. Reconcile all previously acknowledged days once.
            foreach(var p in history)
            {
                if(p.From is not DateOnly f||p.End is not DateOnly e)continue;
                for(var day=f<start?start:f;day<e&&day<end;day=day.AddDays(1))
                    pending[day]=acked;
            }
        }
        else
        {
            Guard.Require(previous.Acked<=acked&&previous.Scanned<=now,"AZ_INVOICE_INDEX_REGRESSION");
            // Full ACK resolves a dirty day. Partial ACK only defers it until
            // the next successful scan, preventing tight retries/starvation.
            foreach(var x in previous.Pending)
            {
                Guard.Require(x.Key>=start&&x.Key<end&&x.Value<=previous.Acked,"AZ_INVOICE_PENDING_RANGE");
                if(!history.Any(p=>p.Sequence>x.Value&&p.Coverage=="full_window"&&Covers(p,x.Key)))
                    pending[x.Key]=acked;
            }
            foreach(var day in previous.Days.Keys.Union(fresh.Keys))
            {
                Guard.Require(day>=start&&day<end,"AZ_INVOICE_PREVIOUS_RANGE");
                if(!previous.Days.TryGetValue(day,out var old)||!fresh.TryGetValue(day,out var next)||old!=next)
                    pending[day]=acked;
            }
        }
        return new(now,acked,new(fresh),pending);
    }

    internal AzWindow? Next(AzV2Packet[] history)
    {
        // History() contains only final parts of completely ACKed snapshots.
        // Uncommitted parts, a pending snapshot and lost ACKs cannot clear a day.
        var candidates=Pending.Where(x=>!history.Any(p=>p.Sequence>x.Value&&Covers(p,x.Key)))
            .Select(x=>x.Key).ToArray();
        if(candidates.Length==0)return null;
        var from=candidates[0];var to=from.AddDays(1);
        for(int i=1;i<candidates.Length&&candidates[i]==to&&to.DayNumber-from.DayNumber<31;i++)to=to.AddDays(1);
        return new(from,to);
    }
}
