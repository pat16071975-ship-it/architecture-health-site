// Four factual report profiles and the dictionaries required to identify their
// providers/branches/registers. All money is exact scaled integer arithmetic.
using System.Data.SqlTypes;
using System.Numerics;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

internal static class AzMoney
{
    internal const int Scale=10;
    internal static BigInteger FromSql(SqlDecimal value)
    {
        BigInteger n=0;
        var words=value.Data;
        for(int i=words.Length-1;i>=0;i--)n=(n<<32)+(uint)words[i];
        if(!value.IsPositive)n=-n;
        if(value.Scale>Scale)
        {
            n=BigInteger.DivRem(n,BigInteger.Pow(10,value.Scale-Scale),out var remainder);
            Guard.Require(remainder.IsZero,"AZ_MONEY_PRECISION_LOSS");
        }
        else n*=BigInteger.Pow(10,Scale-value.Scale);
        _=Guard.Money(Format(n,Scale),Scale);return n;
    }
    internal static string Format(BigInteger n,int scale=Scale)
    {
        string sign=n.Sign<0?"-":"";
        string digits=BigInteger.Abs(n).ToString(Guard.Inv);
        if(scale==0)return sign+digits;
        digits=digits.PadLeft(scale+1,'0');
        return sign+digits[..^scale]+"."+digits[^scale..];
    }
}
internal sealed class AzRaw(Dictionary<string,object?> columns)
{
    internal object? Get(string name)=>columns.TryGetValue(name,out var v)?v:throw new Blocked("AZ_SQL_COLUMN");
    internal int? Int(string k)=>Get(k) switch{null=>null,int i=>i,byte i=>i,short i=>i,_=>throw new Blocked("AZ_SQL_TYPE")};
    internal int NeedInt(string k)=>Int(k)??throw new Blocked("AZ_SQL_NULL");
    internal long Long(string k)=>Get(k) is long n?n:throw new Blocked("AZ_SQL_TYPE");
    internal string? Str(string k)=>Get(k) switch{null=>null,string s=>s,_=>throw new Blocked("AZ_SQL_TYPE")};
    internal string NeedText(string k)=>AzNormalize.Text(Str(k))??throw new Blocked("AZ_REQUIRED_TEXT");
    internal DateTime? Date(string k)=>Get(k) switch{null=>null,DateTime t=>t,_=>throw new Blocked("AZ_SQL_TYPE")};
    internal DateTime NeedDate(string k)=>Date(k)??throw new Blocked("AZ_SQL_NULL");
    internal bool Bit(string k)=>Get(k) is bool b?b:throw new Blocked("AZ_SQL_TYPE");
    internal BigInteger? Money(string k)=>Get(k) switch{null=>null,BigInteger n=>n,SqlDecimal d=>AzMoney.FromSql(d),_=>throw new Blocked("AZ_SQL_MONEY_TYPE")};
    internal BigInteger NeedMoney(string k)=>Money(k)??throw new Blocked("AZ_SQL_NULL_MONEY");
    internal byte[]? Bytes(string k)=>Get(k) switch{null=>null,byte[] b=>b,_=>throw new Blocked("AZ_SQL_TYPE")};
}
internal sealed class AzPatientKeys(string organization,string source,byte[] secret):IDisposable
{
    private readonly byte[] key=secret.Length==32?secret.ToArray():throw new Blocked("AZ_PATIENT_KEY");
    internal string Get(int patient)
    {
        // IDs remain stable across every AZ dataset and credential rotation;
        // never hash patient names or export the raw SQL ID.
        string input="ident-az-patient-v1\n"+Guard.Uuid(organization)+"\n"+Guard.Uuid(source)+"\n"+patient.ToString(Guard.Inv);
        return "p-"+Convert.ToHexString(HMACSHA256.HashData(key,Encoding.UTF8.GetBytes(input))).ToLowerInvariant();
    }
    public void Dispose()=>CryptographicOperations.ZeroMemory(key);
}
internal sealed record AzWindow(DateOnly? From,DateOnly? End)
{
    internal bool Contains(DateOnly date)=>From.HasValue&&End.HasValue&&date>=From.Value&&date<End.Value;
    internal static AzWindow Dictionary()=>new(null,null);
}
internal sealed record AzReportData(string Dataset,AzWindow Window,DateTimeOffset Started,DateTimeOffset Observed,
    string Coverage,List<Dictionary<string,object?>> Rows,string[] Unavailable)
{
    internal AzServiceDiagnostics? ServiceDiagnostics{get;init;}
    internal bool ServiceControlsR2{get;init;}
    internal bool VisitKindsR2{get;init;}
    internal bool CashCoreR2{get;init;}
    internal bool CashReportLinksR3{get;init;}
    // For R2 cash only: whether the existing receipt and source controls
    // cover the exact observation. An open day is still partial_window.
    internal bool? CashObservationComplete{get;init;}
}
// Local aggregate evidence only; never included in the v2 envelope. Amounts
// are the existing emitted/control totals, NOT inferred payments or amounts
// of omitted corrections. Null means a malformed control could not be summed.
internal sealed record AzInvoiceControlDiagnostic(bool valid,int? expected_invoices,int? control_invoices,
    int? missing_invoices,int? extra_invoices,int? mismatched_invoices,
    string? emitted_gross,string? emitted_billed,string? control_gross,string? control_billed,string? error)
{
    internal bool Matches=>valid&&missing_invoices==0&&extra_invoices==0&&mismatched_invoices==0;
}
internal sealed record AzServiceDiagnostics(int source_rows,int emitted_rows,int rejected_rows,
    IReadOnlyDictionary<string,int> rejection_counts,AzInvoiceControlDiagnostic rendered,AzInvoiceControlDiagnostic payments);
internal sealed record AzPlacement(int Id,int Folder,int? Parent,DateTime From,DateTime? To,string Name)
{
    internal bool At(DateTime when)=>From<=when&&(!To.HasValue||when<To.Value);
}
internal sealed class AzGroups
{
    private readonly Dictionary<int,AzPlacement> placements;
    private readonly Dictionary<int,AzPlacement[]> byFolder;
    internal AzGroups(IReadOnlyList<AzRaw> raw)
    {
        placements=new();
        foreach(var r in raw)
        {
            var p=new AzPlacement(r.NeedInt("ID"),r.NeedInt("ID_ServiceFolders"),r.Int("ID_ServiceFoldersParent"),
                r.NeedDate("DateTimeFrom"),r.Date("DateTimeTo"),r.NeedText("Name"));
            Guard.Require(placements.TryAdd(p.Id,p)&&(!p.To.HasValue||p.To.Value>=p.From),"AZ_GROUP_PLACEMENT");
        }
        byFolder=placements.Values.GroupBy(p=>p.Folder).ToDictionary(g=>g.Key,g=>g.ToArray());
    }
    internal (string[] Path,int Group,int Placement) Path(AzRaw r)
    {
        int leaf=r.NeedInt("ID_ServiceGroupCodes");
        Guard.Require(placements.TryGetValue(leaf,out var found),"AZ_GROUP_MISSING");
        var p=found??throw new Blocked("AZ_GROUP_MISSING");
        var when=r.NeedDate("DateTimeOrder");
        Guard.Require(p.Folder==r.NeedInt("ID_ServiceGroups")&&p.At(when),"AZ_GROUP_CONTEXT");
        int folder=p.Folder;var names=new List<string>();var seen=new HashSet<int>();
        while(true)
        {
            Guard.Require(seen.Add(p.Folder),"AZ_GROUP_CYCLE");
            // IDENT's ordinary price-list root is omitted by the original
            // report; other roots (DMS, functional, lab, structure) are retained.
            if(!(p.Parent is null&&p.Folder==1&&p.Name=="Основной"&&names.Count>0))names.Add(p.Name);
            if(p.Parent is null)break;
            Guard.Require(byFolder.TryGetValue(p.Parent.Value,out var choices),"AZ_GROUP_PARENT");
            var valid=(choices??Array.Empty<AzPlacement>()).Where(x=>x.At(when)).ToArray();
            Guard.Require(valid.Length==1,"AZ_GROUP_PARENT_AMBIGUOUS");p=valid[0];
        }
        names.Reverse();Guard.Require(names.Count>0,"AZ_GROUP_PATH");return(names.ToArray(),folder,leaf);
    }
}
internal static class AzNormalize
{
    internal static Dictionary<string,object?> Obj(params (string,object?)[] fields)
        =>fields.ToDictionary(x=>x.Item1,x=>x.Item2,StringComparer.Ordinal);
    internal static string Id(int n)=>n.ToString(Guard.Inv);
    internal static string? Id(int? n,string prefix="")=>n.HasValue?prefix+Id(n.Value):null;
    internal static string? Text(string? text)
    {
        string? s=text?.Trim();
        if(string.IsNullOrEmpty(s))return null;
        Guard.Require(s.Length<=32768&&!s.Any(char.IsControl),"AZ_TEXT");
        return s;
    }
    internal static DateTimeOffset ToUtc(DateTime local,TimeZoneInfo zone)
    {
        local=DateTime.SpecifyKind(local,DateTimeKind.Unspecified);
        Guard.Require(!zone.IsInvalidTime(local)&&!zone.IsAmbiguousTime(local),"AZ_LOCAL_TIME");
        return new DateTimeOffset(TimeZoneInfo.ConvertTimeToUtc(local,zone),TimeSpan.Zero);
    }
    internal static string Utc(DateTimeOffset t)=>t.UtcDateTime.ToString("yyyy-MM-ddTHH:mm:ss.fffffff'Z'",Guard.Inv);
    internal static string Day(DateTime d)=>Guard.Day(DateOnly.FromDateTime(d));
    internal static string? Timestamp(DateTime? t,TimeZoneInfo z)=>t.HasValue?Utc(ToUtc(t.Value,z)):null;
    private static readonly Regex Lab=new(@"\Aзуботехническая лаборатория(?:\s*\([^()]+\))?\z",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    internal static string LineKind(string[] path,string service)
    {
        if(path.Any(x=>Lab.IsMatch(x.Trim())))return "lab";
        if((string.Join(" ",path)+" "+service).Contains("сопутствующие товары",StringComparison.OrdinalIgnoreCase))return "retail";
        return "clinical";
    }
    internal static Dictionary<string,object?> Row(string id,Dictionary<string,object?> data,IEnumerable<string> unavailable,
        string? updated=null,string? version=null)
    {
        var missing=unavailable.ToHashSet(StringComparer.Ordinal);
        // Composite facts have no single proven source version. Do not use
        // content hashes in lieu of RowVersion.
        if(updated is null)missing.Add("source_updated_at");
        if(version is null)missing.Add("source_version");
        return Obj(("external_id",id),("operation","upsert"),("source_updated_at",updated),
            ("source_version",version),("unavailable_fields",missing.Order(StringComparer.Ordinal).ToArray()),
            ("data",data),("tombstone",null));
    }
    private static (BigInteger Gross,BigInteger Discount,BigInteger Billed) InvoiceMoney(AzRaw r,bool detailed=false)
    {
        // This formula reconciled every bill in the 02.12 evidence. Returns,
        // warranty and deferred discounts are not guessed by this profile:
        // their unsupported rows make the affected window partial.
        // Preserve the original short-circuit rejection and money formula.
        // More specific reasons are exposed for the service profile only.
        Guard.Require(r.Bit("IsBillFormed"),detailed?"AZ_SERVICE_UNFORMED":"AZ_UNPROVEN_CORRECTION");
        Guard.Require(!r.Bit("IsWarranty"),detailed?"AZ_SERVICE_WARRANTY":"AZ_UNPROVEN_CORRECTION");
        Guard.Require(r.Int("ID_Returns") is null,detailed?"AZ_SERVICE_RETURN":"AZ_UNPROVEN_CORRECTION");
        Guard.Require((r.Money("DeferredDiscountSum")??BigInteger.Zero).IsZero,detailed?"AZ_SERVICE_DEFERRED_DISCOUNT":"AZ_UNPROVEN_CORRECTION");
        int quantity=r.NeedInt("CountService");
        Guard.Require(quantity>0,"AZ_QUANTITY");
        var price=r.NeedMoney("Price");var gross=price*quantity;
        var discount=r.Money("DiscountSum")??BigInteger.Zero;
        Guard.Require(price>=0&&discount>=0&&discount<=gross,"AZ_DISCOUNT");
        return(gross,discount,gross-discount);
    }
    internal static Dictionary<string,object?> Service(AzRaw r,AzGroups groups,AzPatientKeys keys,AzWindow w)
    {
        var date=DateOnly.FromDateTime(r.NeedDate("DateTimeBill"));
        Guard.Require(w.Contains(date),"AZ_SERVICE_WINDOW");
        var (gross,discount,billed)=InvoiceMoney(r,detailed:true);var (path,group,placement)=groups.Path(r);
        string name=r.NeedText("service_name");
        var data=Obj(("invoice_id","ord:"+Id(r.NeedInt("order_id"))),("report_date",Guard.Day(date)),
            ("service_date",null),("patient_key",keys.Get(r.NeedInt("ID_Patients"))),("visit_id",Id(r.Int("ID_Receptions"))),
            ("provider_id",Id(r.NeedInt("ID_Staffs"))),("department_id","branch:"+Id(r.NeedInt("ID_OwnCompanies"))),
            ("service_id","sic:"+Id(r.NeedInt("ID_ServiceCodes"))),("service_item_id",Id(r.NeedInt("ID_ServiceItems"))),
            ("group_id","sf:"+Id(group)),("group_placement_id","sfc:"+Id(placement)),
            ("service_name",name),("group_path",path),("quantity",Id(r.NeedInt("CountService"))),("unit",null),
            ("gross_amount",AzMoney.Format(gross)),("discount_amount",AzMoney.Format(discount)),("billed_amount",AzMoney.Format(billed)),
            ("line_kind",LineKind(path,name)),("status","posted"));
        return Row("osr:"+Id(r.NeedInt("line_id")),data,new[]{"service_date","unit"});
    }
    internal static Dictionary<string,object?> Company(AzRaw r,AzGroups groups,AzPatientKeys keys,AzWindow w)
    {
        // State 3 plus DateTimeCompanyPaid is the source evidence observed for
        // the 87 company-paid service lines. It is not a bank transaction ID.
        Guard.Require(r.NeedInt("CompanyPaymentState")==3&&r.Int("ID_Companies").HasValue,"AZ_COMPANY_STATE_UNPROVEN");
        var paid=DateOnly.FromDateTime(r.NeedDate("DateTimeCompanyPaid"));
        var bill=DateOnly.FromDateTime(r.NeedDate("DateTimeBill"));
        Guard.Require(w.Contains(paid)&&paid>=bill,"AZ_COMPANY_DATE");
        var (_,_,amount)=InvoiceMoney(r);var(path,group,_)=groups.Path(r);
        string line="osr:"+Id(r.NeedInt("line_id"));
        var data=Obj(("payment_id",null),("invoice_id","ord:"+Id(r.NeedInt("order_id"))),("service_line_id",line),
            ("patient_key",keys.Get(r.NeedInt("ID_Patients"))),("provider_id",Id(r.NeedInt("ID_Staffs"))),
            ("group_id","sf:"+Id(group)),("group_path",path),("payment_date",null),
            ("recognition_date",Guard.Day(paid)),("service_date",null),("allocation_kind",bill<paid?"debt_payment":"direct"),
            ("amount",AzMoney.Format(amount)),("source_kind","OrderServiceRelation"),("status","posted"),("source_status","3"),
            ("company_id","company:"+Id(r.NeedInt("ID_Companies"))));
        // Agreed optional company identity, distinct from payment_id and the
        // stable allocation ID. The existing query already reads this FK.
        return Row("company:"+line,data,new[]{"payment_id","payment_date","service_date"});
    }
    internal static Dictionary<string,object?> Payment(IReadOnlyList<AzRaw> candidates,AzPatientKeys keys,AzWindow w,TimeZoneInfo z,bool cashCoreR2=false,bool cashReportLinksR3=false)
    {
        var r=candidates[0];var date=DateOnly.FromDateTime(r.NeedDate("DatePayment"));var happened=r.NeedDate("DateTimePayment");
        Guard.Require(w.Contains(date)&&DateOnly.FromDateTime(happened)==date,"AZ_CASH_WINDOW");
        var amount=r.NeedMoney("Payment");
        var missing=new List<string>{"due_amount","invoice_id","legal_entity_id","original_operation_id"};
        // Only an exact check->payment FK and matching payment sum identify
        // the fiscal receipt. Never join a check to a patient by name/time.
        bool fiscal=candidates.Count==1&&r.Int("check_id").HasValue&&r.Int("CheckType")==1&&
            r.Int("reverse_check_id") is null&&r.Long("payment_rows")>0&&r.Money("check_amount")==amount&&amount>0;
        string? serial=fiscal?Text(r.Str("serial_number")):null,registration=fiscal?Text(r.Str("registration_number")):null;
        string? register=fiscal&&serial is not null&&registration is not null?Id(r.Int("register_id"),"kkm:"):null;
        // Legacy XLSX "ККМ" is the device serial; "РН ККТ" is its fiscal
        // registration number. Approved LEGAL_BY_KKM uses the former.
        if(register is null){serial=null;missing.Add("kkm_id");missing.Add("kkm_number");}
        string method=r.Str("payment_type")=="Наличная"?"cash":"unknown";
        if(method=="unknown")missing.Add("payment_method");
        string? provider=Id(r.Int("ID_Staffs"));
        if(provider is null)missing.Add("provider_id");
        if(!fiscal){missing.Add("operation_kind");missing.Add("status");}
        var data=Obj(("operation_date",Guard.Day(date)),("occurred_at",Timestamp(happened,z)),
            ("operation_kind",fiscal?"receipt":"unknown"),("source_kind","PaymentsIn"),("amount",AzMoney.Format(amount)),
            ("due_amount",null),("payment_method",method),("kkm_id",register),("kkm_number",serial),
            ("legal_entity_id",null),("patient_key",keys.Get(r.NeedInt("ID_Patients"))),("invoice_id",null),
            ("provider_id",provider),("department_id","branch:"+Id(r.NeedInt("ID_OwnCompanies"))),
            ("original_operation_id",null),("status",fiscal?"posted":"unknown"));
        if(r.Int("CheckType") is int state)data["source_status"]=Id(state);
        // An explicitly absent linked fiscal check is not an unknown
        // register assignment. The established cash report excludes
        // movements with empty KKM. Ambiguous or malformed existing checks
        // remain unresolved, not non-fiscal.
        if(cashCoreR2&&candidates.Count==1&&r.Int("check_id") is null&&r.Int("CheckType") is null&&
            r.Int("reverse_check_id") is null&&r.Str("serial_number") is null&&
            r.Str("registration_number") is null&&r.Int("register_id") is null&&
            r.Long("payment_rows")==0&&r.Money("check_amount") is null)
            data["source_status"]="no_fiscal_check";
        // All 50 invoice-bearing receipts in the 06–08 December control
        // matched patient, branch and exact source bill time. Three had no
        // matching bill. Report-row reference only, never service allocation.
        if(cashReportLinksR3)
        {
            long count=r.Long("bill_match_count");
            int? bill=r.Int("bill_id"),staff=r.Int("bill_provider_id");
            Guard.Require(count>=0&&
                (count==1?bill is >0:bill is null&&staff is null),"AZ_CASH_BILL_MATCH");
            string? billId=count==1?Id(bill,"ord:"):null;
            string? staffId=count==1&&staff is >0?Id(staff):null;
            data["cash_bill_match_count"]=count;
            data["cash_bill_id"]=billId;data["cash_bill_provider_id"]=staffId;
            if(billId is null)missing.Add("cash_bill_id");
            if(staffId is null)missing.Add("cash_bill_provider_id");
        }
        return Row("pi:"+Id(r.NeedInt("ID")),data,missing);
    }
    // The previously compared IDENT reference uses first consultation and
    // treatment timestamps, not the first row in a truncated visit history.
    // Unknown or contradictory/cross-day evidence remains unknown.
    internal static string VisitKind(DateTime start,DateTime end,DateTime? plan,
        DateTime? firstConsultation,DateTime? firstTreat)
    {
        if(end.Date!=start.Date||plan is null||plan.Value.Date!=start.Date||
           firstConsultation is null||firstConsultation>start||
           (firstTreat.HasValue&&firstTreat.Value<firstConsultation.Value))
            return "unknown";
        if(firstConsultation==start)return "primary";
        if(firstTreat.HasValue&&firstTreat.Value<start)return "repeat";
        return "consulted";
    }
    internal static Dictionary<string,object?> Visit(AzRaw r,AzPatientKeys keys,AzWindow w,TimeZoneInfo z,DateTime asOf,bool kindsR2=false)
    {
        var start=r.NeedDate("ReceptionStarted");var end=r.NeedDate("ReceptionEnded");
        var day=DateOnly.FromDateTime(start);
        Guard.Require(w.Contains(day)&&end>start&&end<asOf&&r.Date("ReceptionCanceled") is null&&
            r.Int("ID_ReceptionCancelReasons") is null,"AZ_VISIT_NOT_COMPLETED");
        var startUtc=ToUtc(start,z);var endUtc=ToUtc(end,z);
        Guard.Require(endUtc>startUtc,"AZ_VISIT_TIME");
        var missing=new List<string>();
        string? planStart=null,planEnd=null;
        try
        {
            var ps=ToUtc(r.NeedDate("PlanStart"),z);var pe=ToUtc(r.NeedDate("PlanEnd"),z);
            Guard.Require(pe>ps,"AZ_PLAN_INTERVAL");planStart=Utc(ps);planEnd=Utc(pe);
        }
        catch(Blocked){missing.Add("plan_starts_at");missing.Add("plan_ends_at");}
        string kind=kindsR2&&planStart is not null?VisitKind(start,end,r.Date("PlanStart"),
            r.Date("FirstConsultation"),r.Date("FirstTreat")):"unknown";
        if(kind=="unknown")missing.Add("visit_kind");
        string id=Id(r.NeedInt("ID"));
        string? branch=Id(r.Int("ID_OwnCompanies"),"branch:");
        if(branch is null)missing.Add("department_id");
        var data=Obj(("visit_date",Guard.Day(day)),("patient_key",keys.Get(r.NeedInt("ID_Patients"))),
            ("provider_id",Id(r.NeedInt("ID_Staffs"))),("department_id",branch),("visit_kind",kind),
            ("source_kind","Receptions"),("status","completed"),("starts_at",Utc(startUtc)),("ends_at",Utc(endUtc)),
            ("actual_seconds",AzMoney.Format(new BigInteger((endUtc-startUtc).Ticks),7)),
            ("plan_starts_at",planStart),("plan_ends_at",planEnd),("appointment_id",id));
        string? updated=null;try{updated=Timestamp(r.Date("DateTimeChanged"),z);}catch(Blocked){}
        byte[]? rv=r.Bytes("RowVersion");
        return Row(id,data,missing,updated,rv?.Length==8?Convert.ToHexString(rv).ToLowerInvariant():null);
    }
    internal static Dictionary<string,object?> Provider(AzRaw r)
    {
        string name=string.Join(" ",new[]{r.Str("Surname"),r.Str("Name"),r.Str("Patronymic")}.Where(s=>!string.IsNullOrWhiteSpace(s)).Select(s=>s!.Trim()));
        Guard.Require(Text(name) is not null,"AZ_PROVIDER_NAME");
        return Row(Id(r.NeedInt("provider_id")),Obj(("display_name",name),("active",!r.Bit("Archive")),
            ("specialty",null),("department_ids",null),("source_role",null)),new[]{"specialty","department_ids","source_role"});
    }
    internal static Dictionary<string,object?> Department(AzRaw r)
    {
        string id="branch:"+Id(r.NeedInt("ID"));
        string name=Text(r.Str("BranchName"))??Text(r.Str("Name"))??throw new Blocked("AZ_BRANCH_NAME");
        return Row(id,Obj(("name",name),("parent_id",null),("branch_id",id),("active",null)),new[]{"parent_id","active"});
    }
    internal static Dictionary<string,object?> Register(AzRaw r)
    {
        Guard.Require(r.NeedInt("fiscal_pair_observed")==1,"AZ_REGISTER_NOT_PROVEN");
        // MachineNumber is used only if the physical fiscal-device pair
        // confirms it as the actual registration number, never as serial.
        string registration=r.NeedText("MachineNumber");
        Guard.Require(Text(r.Str("SerialNumber")) is not null,"AZ_REGISTER_SERIAL");
        return Row("kkm:"+Id(r.NeedInt("ID")),Obj(("registration_number",registration),("legal_entity_id",null),
            ("name",Text(r.Str("Label"))),("branch_id",null),("active",null)),new[]{"legal_entity_id","branch_id","active"});
    }
    private static string DiagnosticCode(string reason)=>Regex.IsMatch(reason,@"\A[A-Z0-9_]{1,80}\z",
        RegexOptions.CultureInvariant)?reason:"AZ_DIAGNOSTIC_OTHER";
    internal static AzInvoiceControlDiagnostic DiagnoseInvoiceControls(IReadOnlyList<Dictionary<string,object?>> rows,
        IReadOnlyList<AzRaw> control)
    {
        try
        {
            // Exact existing per-invoice sums in both independent source views.
            // Neither equality of totals nor success of the other view suffices.
            var expected=new Dictionary<string,(BigInteger Gross,BigInteger Billed)>(StringComparer.Ordinal);
            foreach(var row in rows)
            {
                var d=(Dictionary<string,object?>)row["data"]!;
                string id=(string)d["invoice_id"]!;expected.TryGetValue(id,out var old);
                expected[id]=(old.Gross+Guard.Money((string)d["gross_amount"]!,10),old.Billed+Guard.Money((string)d["billed_amount"]!,10));
            }
            var actual=new Dictionary<string,(BigInteger Gross,BigInteger Billed)>(StringComparer.Ordinal);
            foreach(var r in control)
            {
                string id="ord:"+Id(r.NeedInt("ID_Orders"));actual.TryGetValue(id,out var old);
                actual[id]=(old.Gross+r.NeedMoney("Amount"),old.Billed+r.NeedMoney("AmountWithDiscount"));
            }
            int missing=expected.Keys.Count(k=>!actual.ContainsKey(k)),extra=actual.Keys.Count(k=>!expected.ContainsKey(k)),
                mismatched=expected.Count(k=>actual.TryGetValue(k.Key,out var a)&&a!=k.Value);
            string Sum(IEnumerable<(BigInteger Gross,BigInteger Billed)> values,bool gross)
                =>AzMoney.Format(values.Aggregate(BigInteger.Zero,(n,v)=>n+(gross?v.Gross:v.Billed)));
            return new(true,expected.Count,actual.Count,missing,extra,mismatched,
                Sum(expected.Values,true),Sum(expected.Values,false),Sum(actual.Values,true),Sum(actual.Values,false),null);
        }
        catch(Blocked e){return new(false,null,null,null,null,null,null,null,null,null,DiagnosticCode(e.Message));}
    }
    internal static bool MatchesInvoiceControls(IReadOnlyList<Dictionary<string,object?>> rows,IReadOnlyList<AzRaw> control)
        =>DiagnoseInvoiceControls(rows,control).Matches;
    // Independent invoice context is taken from the raw formed-bill cohort,
    // never from the subset of successfully normalized/emitted rows.
    private sealed record ServiceBillContext(DateTime Date,int Provider,bool HasCompany,BigInteger CompanyAmount);
    private static Dictionary<int,ServiceBillContext> ServiceBillContexts(IReadOnlyList<AzRaw> source,AzWindow window)
    {
        var bills=new Dictionary<int,ServiceBillContext>();
        foreach(var r in source)
        {
            int id=r.NeedInt("order_id"),provider=r.NeedInt("ID_Staffs");
            var date=r.NeedDate("DateTimeBill");
            Guard.Require(r.Bit("IsBillFormed")&&window.Contains(DateOnly.FromDateTime(date)),"AZ_CONTROL_BILL_WINDOW");
            bool company=r.Int("ID_Companies").HasValue;
            // Only the empirically verified pending-company split (state=1)
            // is supported. Confirmed/rejected/paid/warranty/coupon/deferred
            // variants stay partial until their exact semantics are proven.
            Guard.Require(company?r.Int("CompanyPaymentState")==1:r.Int("CompanyPaymentState") is null,
                "AZ_CONTROL_COMPANY_STATE");
            var (_,_,billed)=InvoiceMoney(r,detailed:true);
            if(!bills.TryGetValue(id,out var previous))previous=new(date,provider,false,BigInteger.Zero);
            Guard.Require(previous.Date==date&&previous.Provider==provider,"AZ_CONTROL_SOURCE_CONTEXT");
            bills[id]=previous with{HasCompany=previous.HasCompany||company,
                CompanyAmount=previous.CompanyAmount+(company?billed:BigInteger.Zero)};
        }
        return bills;
    }
    private static AzInvoiceControlDiagnostic DiagnoseCorrectedControl(
        IReadOnlyList<Dictionary<string,object?>> rows,IReadOnlyList<AzRaw> source,
        IReadOnlyList<AzRaw> control,AzWindow window,bool payments)
    {
        try
        {
            var bills=ServiceBillContexts(source,window);
            var ids=new HashSet<int>();
            var adjusted=new List<AzRaw>(control.Count);
            foreach(var r in control)
            {
                int id=r.NeedInt("ID_Orders");
                Guard.Require(bills.TryGetValue(id,out var context),"AZ_CONTROL_EXTRA_INVOICE");
                var ctx=context??throw new Blocked("AZ_CONTROL_EXTRA_INVOICE");
                Guard.Require(r.NeedDate("journal_date")==ctx.Date&&r.NeedInt("ID_Staffs")==ctx.Provider,
                    "AZ_CONTROL_DATE_PROVIDER");
                var gross=r.NeedMoney("Amount");var amount=r.NeedMoney("AmountWithDiscount");
                Guard.Require(gross>=0&&amount>=0,"AZ_CONTROL_NEGATIVE");
                if(payments)
                {
                    Guard.Require(ids.Add(id),"AZ_CONTROL_DUPLICATE_PAYMENT_INVOICE");
                    Guard.Require(r.Bit("IsBillFormed")&&r.Bit("HasInsurance")==ctx.HasCompany&&
                        !r.Bit("HasWarranty")&&!r.Bit("HasCoupon")&&r.Bit("HasNotWarranty"),"AZ_CONTROL_PAYMENT_FLAGS");
                    foreach(string name in new[]{"InsuranceRejectedAmount","InsuranceConfirmedAmount","WarrantyAmount",
                        "CouponAmount","CouponRejectedAmount","CouponConfirmedAmount","PaymentDeferredDiscount"})
                        Guard.Require(r.NeedMoney(name).IsZero,"AZ_CONTROL_UNPROVEN_PAYMENT_SPLIT");
                    var insurance=r.NeedMoney("InsuranceAmount");
                    Guard.Require(insurance>=0&&insurance==ctx.CompanyAmount,"AZ_CONTROL_COMPANY_AMOUNT");
                    // This is a control reconstruction only. The original
                    // service-line amount is never increased by insurance.
                    amount+=insurance;
                }
                adjusted.Add(new AzRaw(Obj(("ID_Orders",id),("Amount",gross),("AmountWithDiscount",amount))));
            }
            // Both views must still match each emitted invoice gross and
            // billed amount exactly. Independently selected missing/extra
            // invoices, even zero-valued ones, cannot be waived.
            var result=DiagnoseInvoiceControls(rows,adjusted);
            if(bills.Count!=result.expected_invoices)return result with{valid=false,error="AZ_CONTROL_SOURCE_INVOICE_COUNT"};
            return result;
        }
        catch(Blocked ex){return new(false,null,null,null,null,null,null,null,null,null,DiagnosticCode(ex.Message));}
    }
    // Completeness of the positive fiscal receipt component, not the whole
    // legacy cash workbook: invoice due and allocations remain unavailable.
    internal static bool CashCoreControls(IReadOnlyList<Dictionary<string,object?>> rows,
        IReadOnlyList<AzRaw> controls,AzWindow window)
    {
        try
        {
            var actual=new Dictionary<string,(long Count,BigInteger Net,BigInteger Positive)>(StringComparer.Ordinal);
            foreach(var row in rows)
            {
                var d=(Dictionary<string,object?>)row["data"]!;
                string day=(string)d["operation_date"]!;
                var amount=Guard.Money((string)d["amount"]!,10);
                bool nonFiscal=d.GetValueOrDefault("source_status") as string=="no_fiscal_check"&&
                    d["operation_kind"] as string=="unknown"&&d["status"] as string=="unknown"&&
                    d["kkm_id"] is null&&d["kkm_number"] is null;
                if(amount>0&&!nonFiscal&&(d["operation_kind"] as string!="receipt"||d["status"] as string!="posted"||
                    d["kkm_id"] is null||d["kkm_number"] is null))return false;
                actual.TryGetValue(day,out var a);
                actual[day]=(checked(a.Count+1),a.Net+amount,a.Positive+BigInteger.Max(amount,BigInteger.Zero));
            }
            var expected=new HashSet<string>(StringComparer.Ordinal);
            foreach(var r in controls)
            {
                var day=DateOnly.FromDateTime(r.NeedDate("control_day"));string key=Guard.Day(day);
                if(!window.Contains(day)||!expected.Add(key)||!actual.TryGetValue(key,out var a)||
                    a.Count!=r.Long("payment_count")||a.Net!=r.NeedMoney("net_amount")||
                    a.Positive!=r.NeedMoney("positive_amount"))return false;
            }
            return expected.Count==actual.Count;
        }
        catch(Blocked){return false;}
        catch(OverflowException){return false;}
    }
    internal static AzReportData Build(string dataset,AzWindow window,DateTimeOffset started,DateTimeOffset observed,
        IReadOnlyList<IReadOnlyList<AzRaw>> sets,AzPatientKeys keys,TimeZoneInfo z,DateTime asOf,bool correctedServiceControls=false,bool visitKindsR2=false,bool cashCoreR2=false,bool cashReportLinksR3=false)
    {
        Guard.Require(!cashReportLinksR3||cashCoreR2,"AZ_CASH_LINK_REVISION");
        if(dataset==AzPaidPeriod.Dataset)
        {
            Guard.Require(!correctedServiceControls&&!visitKindsR2&&!cashCoreR2,"AZ_CONTROL_REVISION_DATASET");
            return AzPaidPeriod.Build(window,started,observed,sets,keys);
        }
        Guard.Require(!correctedServiceControls||dataset=="service_lines_v1","AZ_CONTROL_REVISION_DATASET");
        Guard.Require(!visitKindsR2||dataset=="completed_visits_v1","AZ_VISIT_REVISION_DATASET");
        Guard.Require(!cashCoreR2||dataset=="cash_operations_v1","AZ_CASH_REVISION_DATASET");
        Guard.Require(sets.Count==(dataset=="service_lines_v1"?4:dataset=="service_payment_allocations_v1"||cashCoreR2?2:1),"AZ_SQL_RESULTS");
        var rows=new List<Dictionary<string,object?>>();var ids=new HashSet<string>(StringComparer.Ordinal);
        bool complete=dataset is not ("service_payment_allocations_v1" or "cash_operations_v1" or "completed_visits_v1");
        // R2 can prove the completed-count cohort only for closed local days
        // and only if every selected row is classified. Current day remains
        // provisional; an unknown category cannot promote the entire window.
        if(visitKindsR2)complete=window.End.HasValue&&window.End.Value<=DateOnly.FromDateTime(asOf);
        bool cashClosed=window.End.HasValue&&window.End.Value<=DateOnly.FromDateTime(asOf);
        // The same SQL snapshot and control are meaningful during the day.
        // Keep their observation completeness separate from final day coverage.
        if(cashCoreR2)complete=true;
        // For those three streams the observed facts are usable, but the
        // complete old report semantics are not yet established.
        var groups=dataset is "service_lines_v1" or "service_payment_allocations_v1"?new AzGroups(sets[1]):null;
        var reasons=new Dictionary<string,int>(StringComparer.Ordinal);
        void Reject(string reason)
        {
            complete=false;
            if(dataset!="service_lines_v1")return;
            reason=DiagnosticCode(reason);
            reasons.TryGetValue(reason,out int n);reasons[reason]=checked(n+1);
        }
        void Add(Func<Dictionary<string,object?>> normalize)
        {
            try
            {
                var row=normalize();
                Guard.Require(ids.Add((string)row["external_id"]!),"AZ_DUPLICATE_SOURCE_PK");rows.Add(row);
            }
            catch(Blocked e){Reject(e.Message);}
            catch(OverflowException){Reject("AZ_NORMALIZATION_OVERFLOW");}
            catch(ArgumentException){Reject("AZ_NORMALIZATION_ARGUMENT");}
        }
        if(dataset=="cash_operations_v1")
        {
            foreach(var group in sets[0].GroupBy(x=>x.NeedInt("ID")))Add(()=>Payment(group.ToArray(),keys,window,z,cashCoreR2,cashReportLinksR3));
        }
        else foreach(var r in sets[0])
            Add(()=>dataset switch{
                "service_lines_v1"=>Service(r,groups!,keys,window),
                "service_payment_allocations_v1"=>Company(r,groups!,keys,window),
                "completed_visits_v1"=>Visit(r,keys,window,z,asOf,visitKindsR2),
                "providers_v1"=>Provider(r),"departments_v1"=>Department(r),"cash_registers_v1"=>Register(r),
                _=>throw new Blocked("AZ_DATASET")});
        AzServiceDiagnostics? diagnosis=null;
        if(dataset=="service_lines_v1")
        {
            // Evaluate both controls even if the first fails; the previous &&
            // short circuit hid the second cause. No gate is removed.
            var rendered=correctedServiceControls?DiagnoseCorrectedControl(rows,sets[0],sets[2],window,false):DiagnoseInvoiceControls(rows,sets[2]);
            var payments=correctedServiceControls?DiagnoseCorrectedControl(rows,sets[0],sets[3],window,true):DiagnoseInvoiceControls(rows,sets[3]);
            complete&=rendered.Matches&&payments.Matches;
            diagnosis=new(sets[0].Count,rows.Count,sets[0].Count-rows.Count,reasons,rendered,payments);
        }
        if(cashCoreR2)complete&=CashCoreControls(rows,sets[1],window);
        if(visitKindsR2)complete&=rows.Count==sets[0].Count&&
            rows.All(row=>((Dictionary<string,object?>)row["data"]!)["visit_kind"] is string kind&&kind!="unknown");
        string[] fields=rows.SelectMany(x=>(string[])x["unavailable_fields"]!).Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).ToArray();
        // An empty partial result cannot be reinterpreted as a complete zero.
        return new(dataset,window,started,observed,complete&&(!cashCoreR2||cashClosed)?"full_window":"partial_window",
            rows.OrderBy(x=>(string)x["external_id"]!,StringComparer.Ordinal).ToList(),fields){ServiceDiagnostics=diagnosis,ServiceControlsR2=correctedServiceControls,VisitKindsR2=visitKindsR2,CashCoreR2=cashCoreR2,
            CashObservationComplete=cashCoreR2?complete:null,CashReportLinksR3=cashReportLinksR3};
    }
}
