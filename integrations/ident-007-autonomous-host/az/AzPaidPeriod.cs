// Q08 candidate: reproduce the established IDENT chronological advance rules
// (FillPaymentsForPatient, AdvanceInfo.AddValue, SpendMoney) at provider grain.
// No new AZ formulas, no guessed invoice allocation, no native DLL execution.
// The aggregate control on 02.12 matched 15/15 providers, but the original
// evidence does NOT establish every patient history or full period balances.
// Monetary coverage remains partial when it is not proven. Membership
// inventory is independent: retain each supported pair and explicitly
// identify each patient/provider whose membership is still unresolved.
using System.Numerics;
using System.Data.SqlTypes;

internal static class AzPaidPeriod
{
    internal const string Dataset="paid_services_period_v1";
    internal const string LegacyMembershipMarker="q08:zz-membership:v2";
    internal const string LegacyMembershipStatus="Q08_MEMBERSHIP_V2";
    internal const string MembershipMarker="q08:zz-membership:v3";
    internal const string MembershipStatus="Q08_MEMBERSHIP_V3";
    internal const string PositiveMembershipStatus="Q08_POSITIVE_MEMBERSHIP";
    internal static bool InventoryStatus(string status)=>status is MembershipStatus or LegacyMembershipStatus;
    internal const string KnownStatus="Q08_KNOWN";
    internal const string UnknownStatus="Q08_UNKNOWN";
    internal static readonly string[] UnknownMoney={"opening","billed","paid","closing","evidence_complete"};
    private static readonly BigInteger Cent=BigInteger.Pow(10,8);
    internal sealed record Order(int Id,int Patient,int Provider,int Branch,DateTime At,DateTime Bill,BigInteger Amount,
        IReadOnlyDictionary<int,BigInteger>? Directions=null);
    // Native RevenuePaymentType: transfer-out=1, transfer-in=2,
    // return=3, deferred discount=4. These are advance movements,
    // not additional cash receipts. Return/deferred retain source branch.
    internal sealed record Payment(int Id,int Patient,int Branch,DateTime At,int? Staff,int? Direction,BigInteger Amount,int Kind=0);
    internal sealed record Amounts(BigInteger Opening,BigInteger Billed,BigInteger Paid,BigInteger Closing);
    private sealed record Endpoint(Dictionary<int,BigInteger> Paid,Dictionary<(int Staff,int Direction),BigInteger> Funds);
    private static void CentExact(BigInteger n)=>Guard.Require(n%Cent==0,"Q08_UNPROVEN_PRECISION");

    // Archived native PZConstants.SqlRound (0x06004648): Math.Round
    // decimal to 10 places, then SqlDecimal.Round to the requested scale.
    private static decimal NativeRound(decimal value)=>SqlDecimal.Round(new SqlDecimal(Math.Round(value,10)),2).Value;
    private static decimal DecimalMoney(BigInteger n)=>decimal.Parse(AzMoney.Format(n),Guard.Inv);

    private static Dictionary<int,BigInteger> NativeShares(int[] ids,
        Dictionary<int,BigInteger> debt,BigInteger spend,BigInteger total)
    {
        // Exact shares need no native enumeration order. For fractional
        // shares reproduce GetRoundWaste exactly, and accept only a result
        // invariant under the as-yet unproven native direction order.
        var exact=new Dictionary<int,BigInteger>();bool allExact=true;
        foreach(int k in ids)
        {
            var n=BigInteger.DivRem(spend*debt[k],total,out var rest);
            if(!rest.IsZero||n%Cent!=0){allExact=false;break;}
            exact.Add(k,n);
        }
        if(allExact)return exact;
        Guard.Require(ids.Length<=6,"Q08_DIRECTION_ROUNDING_UNPROVEN");
        decimal amount=DecimalMoney(spend),denominator=DecimalMoney(total);
        var raw=ids.ToDictionary(k=>k,k=>amount*DecimalMoney(debt[k])/denominator);
        Dictionary<int,BigInteger>? accepted=null;
        var order=new int[ids.Length];var used=new bool[ids.Length];
        void Visit(int depth)
        {
            if(depth<ids.Length)
            {
                for(int i=0;i<ids.Length;i++)if(!used[i])
                {used[i]=true;order[depth]=ids[i];Visit(depth+1);used[i]=false;}
                return;
            }
            decimal previous=0,left=amount;
            var shares=new Dictionary<int,BigInteger>();
            foreach(int k in order)
            {
                decimal share=raw[k];
                if(NativeRound(share)!=share)share=NativeRound(previous+share)-NativeRound(previous);
                previous+=raw[k];
                share=Math.Min(share,left);
                var n=AzMoney.FromSql(new SqlDecimal(share));
                Guard.Require(n>=0&&n<=debt[k]&&n%Cent==0,"Q08_DIRECTION_ROUNDING_UNPROVEN");
                shares[k]=n;left-=share;
            }
            if(accepted is null)accepted=shares;
            else Guard.Require(ids.All(k=>accepted[k]==shares[k]),"Q08_DIRECTION_ROUNDING_UNPROVEN");
        }
        Visit(0);
        return accepted??throw new Blocked("Q08_DIRECTION_ROUNDING_UNPROVEN");
    }

    private static Endpoint Replay(Order[] orders,Payment[] payments,DateTime end,BigInteger initial)
    {
        var selected=orders.Where(o=>o.Bill<end).OrderBy(o=>o.At).ToArray();
        var paid=selected.ToDictionary(o=>o.Id,_=>BigInteger.Zero);
        bool directional=payments.Any(p=>p.Direction.HasValue);
        var remaining=selected.ToDictionary(o=>o.Id,o=>directional
            ?o.Directions!.ToDictionary(x=>x.Key,x=>x.Value)
            :new Dictionary<int,BigInteger>{{0,o.Amount}});
        // Native GetInitialAdvances/AddValue(patient,0,0,InitialBalance)
        // keeps the signed opening advance in the general bucket.
        var funds=new Dictionary<(int Staff,int Direction),BigInteger>{{(0,0),initial}};
        BigInteger Fund((int Staff,int Direction) key)=>funds.GetValueOrDefault(key);
        void Spend(DateTime time)
        {
            foreach(var o in selected)
            {
                if(o.At>time)break;
                var debt=remaining[o.Id];
                if(debt.Values.All(n=>n==0))continue;
                // Native SpendMoney filters positive advances for this patient
                // and staff, then spends staff+direction, direction-only,
                // staff-only (untargeted directions before targeted), general.
                // The targeted set is captured before spending.
                var eligible=funds.Where(x=>x.Value>0&&(x.Key.Staff==0||x.Key.Staff==o.Provider))
                    .Select(x=>x.Key).ToArray();
                var targeted=eligible.Where(k=>k.Direction!=0).Select(k=>k.Direction).ToHashSet();
                void Apply((int Staff,int Direction) bucket,int direction,BigInteger n)
                {
                    Guard.Require(n>=0&&n<=debt[direction]&&n<=Fund(bucket),"Q08_DIRECTION_SPEND");
                    debt[direction]-=n;paid[o.Id]+=n;funds[bucket]=Fund(bucket)-n;
                }
                void Direct((int Staff,int Direction) bucket)
                {
                    if(debt.TryGetValue(bucket.Direction,out var owed)&&owed>0)
                        Apply(bucket,bucket.Direction,BigInteger.Min(Fund(bucket),owed));
                }
                void Ratio((int Staff,int Direction) bucket,IEnumerable<int> candidates)
                {
                    var ids=candidates.Where(k=>debt[k]>0).ToArray();
                    BigInteger total=ids.Aggregate(BigInteger.Zero,(n,k)=>n+debt[k]);
                    BigInteger spend=BigInteger.Min(BigInteger.Max(0,Fund(bucket)),total);
                    if(spend==0)return;
                    if(spend==total){foreach(int k in ids)Apply(bucket,k,debt[k]);return;}
                    foreach(var (direction,amount) in NativeShares(ids,debt,spend,total))
                        Apply(bucket,direction,amount);
                }
                foreach(var k in eligible.Where(k=>k.Staff==o.Provider&&k.Direction!=0))Direct(k);
                foreach(var k in eligible.Where(k=>k.Staff==0&&k.Direction!=0))Direct(k);
                Ratio((o.Provider,0),debt.Keys.Where(k=>!targeted.Contains(k)));
                Ratio((o.Provider,0),debt.Keys.Where(targeted.Contains));
                Ratio((0,0),debt.Keys);
            }
        }
        foreach(var p in payments.Where(p=>p.At<end).OrderBy(p=>p.At))
        {
            // Spend prior positive advances on available orders, then add
            // the signed movement to its original staff/direction bucket.
            Spend(p.At);
            var k=(p.Staff??0,p.Direction??0);funds[k]=Fund(k)+p.Amount;
        }
        Spend(DateTime.MaxValue);
        Guard.Require(funds.Values.All(n=>n>=0),"Q08_NEGATIVE_REMAINDER");
        return new(paid,funds);
    }

    private static Dictionary<int,Amounts> CalculateCore(Order[] orders,Payment[] payments,DateTime from,DateTime to,BigInteger initial)
    {
        var a=Replay(orders,payments,from,initial);var b=Replay(orders,payments,to,initial);
        return orders.GroupBy(o=>o.Provider).ToDictionary(g=>g.Key,g=>{
            BigInteger opening=0,billed=0,paid=0,closing=0;
            foreach(var o in g)
            {
                var old=a.Paid.GetValueOrDefault(o.Id);var current=b.Paid.GetValueOrDefault(o.Id);
                if(o.Bill<from)opening+=o.Amount-old;else billed+=o.Amount;
                paid+=current-old;closing+=o.Amount-current;
            }
            Guard.Require(opening+billed-paid==closing,"Q08_BALANCE");
            return new Amounts(opening,billed,paid,closing);
        });
    }

    internal static Dictionary<int,Amounts> Calculate(Order[] orders,Payment[] payments,DateTime from,DateTime to,BigInteger initial=default)
    {
        var (global,scoped)=CalculateScenarios(orders,payments,from,to,initial);
        Guard.Require(scoped is null||(global.Count==scoped.Count&&global.All(x=>scoped.GetValueOrDefault(x.Key)==x.Value)),
            "Q08_BRANCH_UNRESOLVED");
        return global;
    }

    private static (Dictionary<int,Amounts> Global,Dictionary<int,Amounts>? Scoped) CalculateScenarios(
        Order[] orders,Payment[] payments,DateTime from,DateTime to,BigInteger initial)
    {
        Guard.Require(from<to&&orders.All(o=>o.Bill<to&&o.At.Date==o.Bill.Date&&o.At<=o.Bill&&
            o.Provider>0&&o.Branch>0&&o.Amount>=0)&&payments.All(p=>p.At<to&&
            (p.Kind==0?p.Branch>0:
                (p.Kind is 1 or 2?p.Branch==0:p.Kind is 3 or 4&&p.Branch>0)&&
                !p.Staff.HasValue&&!p.Direction.HasValue)&&
            (!p.Direction.HasValue||p.Direction.Value>0)&&(!p.Staff.HasValue||p.Staff.Value>0)),"Q08_UNSUPPORTED_HISTORY");
        CentExact(initial);
        if(payments.Any(p=>p.Direction.HasValue))
            Guard.Require(orders.All(o=>o.Directions is not null&&o.Directions.All(x=>x.Key>0&&x.Value>=0&&x.Value%Cent==0)
                &&o.Directions.Values.Aggregate(BigInteger.Zero,(n,v)=>n+v)==o.Amount),
                "Q08_DIRECTION_SOURCE");
        Guard.Require(orders.Select(o=>o.Id).Distinct().Count()==orders.Length&&
            payments.Select(p=>(p.Kind,p.Id)).Distinct().Count()==payments.Length&&
            orders.Select(o=>o.Patient).Concat(payments.Select(p=>p.Patient)).Distinct().Count()<=1,
            "Q08_IDENTITY");
        // A tie among orders of one provider has the same provider total
        // and leaves the same staff/general funds when there are no direction
        // buckets. Positive simultaneous payments in one undirected bucket
        // likewise commute. Do not select an arbitrary cross-provider or
        // signed movement tie-break.
        bool undirected=payments.All(p=>!p.Direction.HasValue);
        Guard.Require(orders.Where(o=>o.Amount>0).GroupBy(o=>o.At).All(g=>g.Count()==1||
                (undirected&&g.Select(o=>o.Provider).Distinct().Count()==1))&&
            payments.GroupBy(p=>p.At).All(g=>g.Count()==1||
                (undirected&&g.All(p=>p.Amount>=0)&&g.Select(p=>p.Staff??0).Distinct().Count()==1)),
            "Q08_TIME_TIE");
        foreach(var o in orders)CentExact(o.Amount);
        foreach(var p in payments)CentExact(p.Amount);
        var branches=orders.Select(o=>o.Branch).Concat(payments.Where(p=>p.Branch>0).Select(p=>p.Branch)).Distinct().ToArray();
        // Initial advances and transfers have no source branch. Do not copy
        // them into several branches or invent a branch allocation.
        Guard.Require(branches.Length<=1||(initial.IsZero&&payments.All(p=>p.Branch>0)),"Q08_BRANCH_UNRESOLVED");
        var global=CalculateCore(orders,payments,from,to,initial);
        if(branches.Length>1)
        {
            // The preserved branch/global probes are alternative scenarios.
            // Admit only the histories where provider results agree; never
            // choose an allocation scope because it happens to match a total.
            var scoped=new Dictionary<int,Amounts>();
            foreach(int branch in branches)
                foreach(var (id,v) in CalculateCore(orders.Where(o=>o.Branch==branch).ToArray(),
                    payments.Where(p=>p.Branch==branch).ToArray(),from,to,BigInteger.Zero))
                {
                    var q=scoped.GetValueOrDefault(id)??new Amounts(0,0,0,0);
                    scoped[id]=new(q.Opening+v.Opening,q.Billed+v.Billed,q.Paid+v.Paid,q.Closing+v.Closing);
                }
            return (global,scoped);
        }
        return (global,null);
    }

    // ReturnEntity.Amount is copied verbatim to RevenuePaymentDTO by
    // 0x0600C0A4 (type 3). The returned service operation is separate:
    // 0x0600C08D negates price and discount; 0x0600C0D9 adds the
    // difference to the signed return amount once per return ID.
    // 0x0600C0EA excludes returned relations from MustPaid, and
    // 0x0600C02F excludes them from paid-relation allocation. Therefore
    // preserve the original repayable order and add one signed advance
    // movement; do not insert returned/remainder rows as another debt
    // or another payment. This is the patient-debt grain, not gross revenue.
    private sealed record ReturnLine(int Order,int Branch,BigInteger Net);
    private sealed record DeferredLine(int Order,int Sanation,BigInteger Amount);

    private static Payment[] Corrections(int patient,DateTime end,List<Order> orders,
        Dictionary<int,List<ReturnLine>> returnedLines,List<DeferredLine> deferredLines,
        IEnumerable<AzRaw> returns,IEnumerable<AzRaw> deferred)
    {
        var result=new List<Payment>();
        var byOrder=orders.ToDictionary(o=>o.Id);
        var returnRecords=returns.ToDictionary(r=>r.NeedInt("return_id"));
        foreach(var (id,lines) in returnedLines)
        {
            if(!returnRecords.TryGetValue(id,out var r))throw new Blocked("Q08_RETURN_LINK");
            var order=r.NeedInt("order_id");var branch=r.NeedInt("branch_id");
            Guard.Require(r.NeedInt("patient_id")==patient&&byOrder.TryGetValue(order,out var original)&&
                original.Branch==branch&&lines.All(l=>l.Order==order&&l.Branch==branch&&l.Net>=0),
                "Q08_RETURN_LINK");
            var time=r.NeedDate("return_time");var amount=r.NeedMoney("amount");
            Guard.Require(time>=byOrder[order].Bill,"Q08_RETURN_DATE");
            CentExact(amount);
            // The native return-waste relation makes the return operation's
            // signed service total equal -Amount. It has MustPaid=false.
            // Retain the identity without making that residual spendable twice.
            var net=lines.Aggregate(BigInteger.Zero,(n,l)=>n+l.Net);
            var returnWaste=net-amount;
            Guard.Require(-net+returnWaste==-amount,"Q08_RETURN_BALANCE");
            if(time<end)result.Add(new Payment(id,patient,branch,time,null,null,amount,3));
        }
        foreach(var (id,r) in returnRecords)
            Guard.Require(r.NeedDate("return_time")>=end||returnedLines.ContainsKey(id),"Q08_RETURN_RELATIONS_UNAVAILABLE");

        // Native GetDeferredDiscountsDataImpl (0x060064FD) filters canceled
        // records, joins the billed sanction order, and joins the source
        // order/sanation group. DTO type 4 uses DateTimePayment and the
        // grouped value (0x0600C0AB). The preserved report-cache path
        // 0x06006426/0x0600BF49/0x0600BF4A reads positive DeferredDiscountSum
        // on matching ID_Orders + ID_SanationTypes and sums those values.
        // The archived report-cache DiscountValue is not proof of the
        // native PaymentValue. Preserve source/eligibility mapping, but
        // never turn a positive stored discount into a guessed payment.
        // An effective discount with unknown PaymentValue makes this
        // patient's history unavailable, even inside a partial snapshot.
        var groups=deferredLines.GroupBy(l=>(l.Order,l.Sanation))
            .ToDictionary(g=>g.Key,g=>g.Aggregate(BigInteger.Zero,(n,l)=>n+l.Amount));
        var effective=new HashSet<(int Order,int Sanation)>();
        var ids=new HashSet<int>();
        foreach(var d in deferred)
        {
            int id=d.NeedInt("deferred_id");
            Guard.Require(ids.Add(id),"Q08_DEFERRED_DUPLICATE");
            if(d.Bit("canceled")||d.NeedDate("payment_time")>=end)continue;
            // Native inner join to a formed sanction bill: pending or
            // canceled discounts do not introduce a payment.
            if(d.Int("sanation_order_id") is null||!d.Bit("sanation_bill_formed"))continue;
            int order=d.NeedInt("order_id"),sanation=d.NeedInt("sanation_type"),branch=d.NeedInt("branch_id");
            var time=d.NeedDate("payment_time");
            Guard.Require(d.NeedInt("patient_id")==patient&&d.Int("sanation_patient_id")==patient&&
                d.Int("sanation_branch_id")==branch&&byOrder.TryGetValue(order,out var original)&&
                original.Branch==branch&&time>=original.Bill&&
                d.Date("sanation_bill_time") is DateTime sanctionBill&&sanctionBill<end&&
                byOrder.ContainsKey(d.NeedInt("sanation_order_id"))&&sanation>0,
                "Q08_DEFERRED_LINK");
            var key=(order,sanation);
            Guard.Require(effective.Add(key)&&groups.TryGetValue(key,out var amount)&&amount>0,
                "Q08_DEFERRED_AMOUNT_UNPROVEN");
            // No established PaymentValue for this effective record.
            // Abort only this patient, not other patients or the stream.
            // Canceled, pending and future discounts above do not block
            // an otherwise supported history.
            throw new Blocked("Q08_DEFERRED_PAYMENT_VALUE_UNAVAILABLE");
        }
        return result.ToArray();
    }

    internal static AzReportData Build(AzWindow window,DateTimeOffset started,DateTimeOffset observed,
        IReadOnlyList<IReadOnlyList<AzRaw>> sets,AzPatientKeys keys)
    {
        Guard.Require(sets.Count==6&&window.From.HasValue&&window.End.HasValue,"Q08_SQL_RESULTS");
        var first=window.From!.Value;var end=window.End!.Value;
        Guard.Require(first.Day==1&&end>first&&end.AddDays(-1).Month==first.Month&&
            end.AddDays(-1).Year==first.Year,"Q08_PERIOD");
        DateTime from=first.ToDateTime(TimeOnly.MinValue),to=end.ToDateTime(TimeOnly.MinValue);
        var result=new List<Dictionary<string,object?>>();
        Dictionary<string,object?> UnknownRow(string id,string level,string? provider,string? token,string status)=>
            AzNormalize.Row(id,AzNormalize.Obj(
                ("period_from",Guard.Day(first)),("period_to_exclusive",Guard.Day(end)),
                ("level",level),("provider_id",provider),("patient_key",token),("group_id",null),
                ("opening",null),("billed",null),("paid",null),("closing",null),
                ("evidence_complete",false),("source_status",status)),UnknownMoney);
        var initial=sets[0].ToDictionary(r=>r.NeedInt("patient_id"));
        var orders=sets[1].ToLookup(r=>r.NeedInt("patient_id"));
        var payments=sets[2].ToLookup(r=>r.NeedInt("patient_id"));
        var returns=sets[3].ToLookup(r=>r.NeedInt("patient_id"));
        var deferred=sets[5].ToLookup(r=>r.NeedInt("patient_id"));
        var transferRows=sets[4];
        Guard.Require(transferRows.Select(r=>r.NeedInt("transfer_id")).Distinct().Count()==transferRows.Count,"Q08_TRANSFER_IDENTITY");
        var transfers=transferRows.SelectMany(r=>new[]{
            new Payment(r.NeedInt("transfer_id"),r.NeedInt("from_patient"),0,r.NeedDate("transfer_time"),null,null,-r.NeedMoney("amount"),1),
            new Payment(r.NeedInt("transfer_id"),r.NeedInt("to_patient"),0,r.NeedDate("transfer_time"),null,null,r.NeedMoney("amount"),2)
        }).ToLookup(p=>p.Patient);
        void RecordUnknown(int patient)
        {
            var token=keys.Get(patient);
            // No new bill or movement between the two endpoints means
            // the endpoint inputs are identical for this patient. A
            // historical calculation error alone cannot add an MTD payer.
            // If any relevant date/link is missing, retain uncertainty.
            try
            {
                bool activity=orders[patient].Any(r=>r.NeedDate("bill_time")>=from)||
                    payments[patient].Any(r=>r.NeedDate("payment_time")>=from)||
                    transfers[patient].Any(p=>p.At>=from)||
                    returns[patient].Any(r=>r.NeedDate("return_time")>=from&&r.NeedDate("return_time")<to)||
                    deferred[patient].Any(r=>!r.Bit("canceled")&&r.Bit("sanation_bill_formed")&&
                        r.NeedDate("payment_time")>=from&&r.NeedDate("payment_time")<to);
                if(!activity)return;
                var billIds=orders[patient].Select(r=>r.NeedInt("order_id")).ToHashSet();
                var possible=orders[patient].Select(r=>r.NeedInt("provider_id")).Distinct().Order().ToArray();
                if(possible.Length==0||possible.Any(p=>p<=0)||
                    returns[patient].Any(r=>r.NeedDate("return_time")<to&&!billIds.Contains(r.NeedInt("order_id")))||
                    deferred[patient].Any(r=>!r.Bit("canceled")&&r.Bit("sanation_bill_formed")&&
                        r.NeedDate("payment_time")<to&&(!billIds.Contains(r.NeedInt("order_id"))||
                        !billIds.Contains(r.NeedInt("sanation_order_id")))))
                    throw new Blocked("Q08_UNKNOWN_PROVIDER");
                foreach(var provider in possible)
                {
                    var id=AzNormalize.Id(provider);
                    result.Add(UnknownRow("q08:unknown:"+id+":"+token,"patient_provider",id,token,UnknownStatus));
                }
                return;
            }
            catch(Blocked){}
            catch(OverflowException){}
            // A missing provider is an unknown membership possibility for
            // this patient, not an invented provider or a zero payment.
            result.Add(UnknownRow("q08:unknown:all:"+token,"residual",null,token,UnknownStatus));
        }

        foreach(var patient in initial.Keys.Concat(orders.Select(g=>g.Key)).Concat(payments.Select(g=>g.Key))
            .Concat(transfers.Select(g=>g.Key)).Concat(returns.Select(g=>g.Key)).Concat(deferred.Select(g=>g.Key))
            .Distinct().Order())
        {
            try
            {
                if(!initial.TryGetValue(patient,out var i))
                    throw new Blocked("Q08_INITIAL_OR_UNSUPPORTED_MOVES");
                var initialBalance=i.NeedMoney("initial_balance");
                var invoiceRows=new List<Order>();
                var returnedLines=new Dictionary<int,List<ReturnLine>>();
                var deferredLines=new List<DeferredLine>();
                foreach(var invoice in orders[patient].GroupBy(r=>r.NeedInt("order_id")))
                {
                    var r=invoice.First();
                    var provider=r.NeedInt("provider_id");var branch=r.NeedInt("branch_id");
                    var at=r.NeedDate("order_time");var bill=r.NeedDate("bill_time");
                    BigInteger amount=0;var seen=new HashSet<int>();
                    var directions=new Dictionary<int,BigInteger>();bool mapped=true;
                    foreach(var line in invoice)
                    {
                        Guard.Require(line.NeedInt("provider_id")==provider&&line.NeedInt("branch_id")==branch&&
                            line.NeedDate("order_time")==at&&line.NeedDate("bill_time")==bill&&seen.Add(line.NeedInt("line_id")),
                            "Q08_ORDER_IDENTITY");
                        int? returnId=line.Int("return_id");
                        var deferredAmount=line.Money("deferred")??0;
                        bool company=line.Int("company_id").HasValue||line.Int("company_state").HasValue||
                            line.Date("company_paid_at").HasValue;
                        Guard.Require(!line.Bit("warranty")&&deferredAmount>=0&&
                            !(returnId.HasValue&&deferredAmount!=0)&&
                            !(company&&(returnId.HasValue||deferredAmount!=0)),"Q08_SPECIAL_LINE");
                        // The original patient report separates company-paid
                        // lines. Mixed company correction remains unproven.
                        if(company)continue;
                        int qty=line.NeedInt("quantity");var price=line.NeedMoney("price");var discount=line.Money("discount")??0;
                        CentExact(price);CentExact(discount);
                        Guard.Require(qty>0&&price>=0&&discount>=0&&price*qty>=discount,"Q08_LINE_MONEY");
                        var net=price*qty-discount;amount+=net;
                        if(returnId is int rid)
                        {
                            Guard.Require(rid>0,"Q08_RETURN_LINK");
                            if(!returnedLines.TryGetValue(rid,out var linked))returnedLines[rid]=linked=new();
                            linked.Add(new ReturnLine(invoice.Key,branch,net));
                        }
                        if(deferredAmount>0)
                        {
                            int sanation=line.NeedInt("sanation_type");
                            CentExact(deferredAmount);
                            Guard.Require(sanation>0&&deferredAmount<=net,"Q08_DEFERRED_AMOUNT_UNPROVEN");
                            deferredLines.Add(new DeferredLine(invoice.Key,sanation,deferredAmount));
                        }
                        if(net>0)
                        {
                            int? direction=line.Int("direction_id");
                            if(direction is null||direction.Value<=0)mapped=false;
                            else directions[direction.Value]=directions.GetValueOrDefault(direction.Value)+net;
                        }
                    }
                    invoiceRows.Add(new(invoice.Key,patient,provider,branch,at,bill,amount,mapped?directions:null));
                }
                var movements=payments[patient].Select(p=>new Payment(p.NeedInt("payment_id"),patient,
                    p.NeedInt("branch_id"),p.NeedDate("payment_time"),p.Int("target_staff"),
                    p.Int("target_direction"),p.NeedMoney("amount"))).Concat(transfers[patient])
                    .Concat(Corrections(patient,to,invoiceRows,returnedLines,deferredLines,returns[patient],deferred[patient])).ToArray();
                var (calculated,scoped)=CalculateScenarios(invoiceRows.ToArray(),movements,from,to,initialBalance);
                var token=keys.Get(patient);
                var local=new List<Dictionary<string,object?>>();
                foreach(var (provider,v) in calculated.OrderBy(x=>x.Key))
                {
                    string providerId=AzNormalize.Id(provider);
                    // The existing global/branch alternatives can disagree on
                    // money but agree exactly on membership. Preserve that
                    // positive-paid fact without assigning any invented amount.
                    if(scoped is not null&&scoped.GetValueOrDefault(provider)!=v)
                    {
                        if(scoped.TryGetValue(provider,out var alternative)&&(alternative.Paid>0)==(v.Paid>0))
                        {
                            if(v.Paid>0)local.Add(UnknownRow("q08:member:"+providerId+":"+token,
                                "patient_provider",providerId,token,PositiveMembershipStatus));
                        }
                        else local.Add(UnknownRow("q08:unknown:"+providerId+":"+token,
                            "patient_provider",providerId,token,UnknownStatus));
                        continue;
                    }
                    if(v.Opening==0&&v.Billed==0&&v.Paid==0&&v.Closing==0)continue;
                    string Money(BigInteger n){string s=AzMoney.Format(n);_=Guard.Money(s,10);return s;}
                    local.Add(AzNormalize.Row("q08:"+providerId+":"+token,
                        AzNormalize.Obj(("period_from",Guard.Day(first)),("period_to_exclusive",Guard.Day(end)),
                            ("level","patient_provider"),("provider_id",providerId),("patient_key",token),("group_id",null),
                            ("opening",Money(v.Opening)),("billed",Money(v.Billed)),("paid",Money(v.Paid)),("closing",Money(v.Closing)),
                            ("evidence_complete",true),("source_status",KnownStatus)),Array.Empty<string>()));
                }
                result.AddRange(local);
            }
            catch(Blocked){RecordUnknown(patient);}
            catch(OverflowException){RecordUnknown(patient);}
        }
        // This marker attests enumeration, NOT a complete monetary total.
        // Sort it last so the existing acknowledged history can identify
        // this revision without changing registrations or pending bytes.
        result.Add(UnknownRow(MembershipMarker,"residual",null,null,MembershipStatus));
        var missing=result.SelectMany(r=>(string[])r["unavailable_fields"]!).Append("evidence_complete")
            .Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).ToArray();
        return new(Dataset,window,started,observed,"partial_window",
            result.OrderBy(r=>(string)r["external_id"]!,StringComparer.Ordinal).ToList(),missing);
    }
}
