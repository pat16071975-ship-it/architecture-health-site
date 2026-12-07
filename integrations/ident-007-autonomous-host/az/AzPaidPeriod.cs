// Q08 candidate: reproduce the established IDENT chronological advance rules
// (FillPaymentsForPatient, AdvanceInfo.AddValue, SpendMoney) at provider grain.
// No new AZ formulas, no guessed invoice allocation, no native DLL execution.
// The aggregate control on 02.12 matched 15/15 providers, but the original
// evidence does NOT establish every patient history or full period balances.
// Consequently this revision is always partial, never authoritative.
using System.Numerics;

internal static class AzPaidPeriod
{
    internal const string Dataset="paid_services_period_v1";
    private static readonly BigInteger Cent=BigInteger.Pow(10,8);
    internal sealed record Order(int Id,int Patient,int Provider,int Branch,DateTime At,DateTime Bill,BigInteger Amount,
        IReadOnlyDictionary<int,BigInteger>? Directions=null);
    internal sealed record Payment(int Id,int Patient,int Branch,DateTime At,int? Staff,int? Direction,BigInteger Amount);
    internal sealed record Amounts(BigInteger Opening,BigInteger Billed,BigInteger Paid,BigInteger Closing);
    private sealed record Endpoint(Dictionary<int,BigInteger> Paid,Dictionary<(int Staff,int Direction),BigInteger> Funds);
    private static void CentExact(BigInteger n)=>Guard.Require(n%Cent==0,"Q08_UNPROVEN_PRECISION");

    private static Endpoint Replay(Order[] orders,Payment[] payments,DateTime end)
    {
        var selected=orders.Where(o=>o.Bill<end).OrderBy(o=>o.At).ToArray();
        var paid=selected.ToDictionary(o=>o.Id,_=>BigInteger.Zero);
        bool directional=payments.Any(p=>p.Direction.HasValue);
        var remaining=selected.ToDictionary(o=>o.Id,o=>directional
            ?o.Directions!.ToDictionary(x=>x.Key,x=>x.Value)
            :new Dictionary<int,BigInteger>{{0,o.Amount}});
        var funds=new Dictionary<(int Staff,int Direction),BigInteger>();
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
                    // The native proportional split is proven; accept only
                    // exact-cent shares. The native rounding/remainder order
                    // has not been fully established, so do not invent it.
                    var shares=ids.Select(k=>{
                        BigInteger q=BigInteger.DivRem(spend*debt[k],total,out var rest);
                        Guard.Require(rest.IsZero&&q%Cent==0,"Q08_DIRECTION_ROUNDING_UNPROVEN");
                        return (Direction:k,Amount:q);
                    }).ToArray();
                    foreach(var share in shares)Apply(bucket,share.Direction,share.Amount);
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

    private static Dictionary<int,Amounts> CalculateCore(Order[] orders,Payment[] payments,DateTime from,DateTime to)
    {
        var a=Replay(orders,payments,from);var b=Replay(orders,payments,to);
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

    internal static Dictionary<int,Amounts> Calculate(Order[] orders,Payment[] payments,DateTime from,DateTime to)
    {
        Guard.Require(from<to&&orders.All(o=>o.Bill<to&&o.At.Date==o.Bill.Date&&o.At<=o.Bill&&
            o.Provider>0&&o.Branch>0&&o.Amount>=0)&&payments.All(p=>p.At<to&&p.Branch>0&&
            (!p.Direction.HasValue||p.Direction.Value>0)&&(!p.Staff.HasValue||p.Staff.Value>0)),"Q08_UNSUPPORTED_HISTORY");
        if(payments.Any(p=>p.Direction.HasValue))
            Guard.Require(orders.All(o=>o.Directions is not null&&o.Directions.All(x=>x.Key>0&&x.Value>=0&&x.Value%Cent==0)
                &&o.Directions.Values.Aggregate(BigInteger.Zero,(n,v)=>n+v)==o.Amount),
                "Q08_DIRECTION_SOURCE");
        Guard.Require(orders.Select(o=>o.Id).Distinct().Count()==orders.Length&&
            payments.Select(p=>p.Id).Distinct().Count()==payments.Length&&
            orders.Select(o=>o.Patient).Concat(payments.Select(p=>p.Patient)).Distinct().Count()<=1,
            "Q08_IDENTITY");
        // The extra native PAYMENTS_ORDER tie-break is not reconstructed.
        Guard.Require(orders.Where(o=>o.Amount>0).GroupBy(o=>o.At).All(g=>g.Count()==1)&&
            payments.GroupBy(p=>p.At).All(g=>g.Count()==1),"Q08_TIME_TIE");
        foreach(var o in orders)CentExact(o.Amount);
        foreach(var p in payments)CentExact(p.Amount);
        var global=CalculateCore(orders,payments,from,to);
        var branches=orders.Select(o=>o.Branch).Concat(payments.Select(p=>p.Branch)).Distinct().ToArray();
        if(branches.Length>1)
        {
            // The preserved branch/global probes are alternative scenarios.
            // Admit only the histories where provider results agree; never
            // choose an allocation scope because it happens to match a total.
            var scoped=new Dictionary<int,Amounts>();
            foreach(int branch in branches)
                foreach(var (id,v) in CalculateCore(orders.Where(o=>o.Branch==branch).ToArray(),
                    payments.Where(p=>p.Branch==branch).ToArray(),from,to))
                {
                    var q=scoped.GetValueOrDefault(id)??new Amounts(0,0,0,0);
                    scoped[id]=new(q.Opening+v.Opening,q.Billed+v.Billed,q.Paid+v.Paid,q.Closing+v.Closing);
                }
            Guard.Require(global.Count==scoped.Count&&global.All(x=>scoped.GetValueOrDefault(x.Key)==x.Value),
                "Q08_BRANCH_UNRESOLVED");
        }
        return global;
    }

    internal static AzReportData Build(AzWindow window,DateTimeOffset started,DateTimeOffset observed,
        IReadOnlyList<IReadOnlyList<AzRaw>> sets,AzPatientKeys keys)
    {
        Guard.Require(sets.Count==4&&window.From.HasValue&&window.End.HasValue,"Q08_SQL_RESULTS");
        var first=window.From!.Value;var end=window.End!.Value;
        Guard.Require(first.Day==1&&end>first&&end.AddDays(-1).Month==first.Month&&
            end.AddDays(-1).Year==first.Year,"Q08_PERIOD");
        DateTime from=first.ToDateTime(TimeOnly.MinValue),to=end.ToDateTime(TimeOnly.MinValue);
        var result=new List<Dictionary<string,object?>>();
        var initial=sets[0].ToDictionary(r=>r.NeedInt("patient_id"));
        var orders=sets[1].ToLookup(r=>r.NeedInt("patient_id"));
        var payments=sets[2].ToLookup(r=>r.NeedInt("patient_id"));
        var excluded=sets[3].Select(r=>r.NeedInt("patient_id")).ToHashSet();
        foreach(var patient in initial.Keys.Concat(orders.Select(g=>g.Key)).Concat(payments.Select(g=>g.Key)).Distinct().Order())
        {
            try
            {
                Guard.Require(initial.TryGetValue(patient,out var i)&&i.Money("initial_balance")==BigInteger.Zero&&
                    !excluded.Contains(patient),"Q08_INITIAL_OR_MOVES");
                var invoiceRows=new List<Order>();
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
                        Guard.Require(line.Int("return_id") is null&&!line.Bit("warranty")&&
                            (line.Money("deferred")??0)==0,"Q08_SPECIAL_LINE");
                        // The original patient report separates company-paid
                        // lines. Do not mix their sums with patient advances.
                        if(line.Int("company_id").HasValue||line.Int("company_state").HasValue||
                            line.Date("company_paid_at").HasValue)continue;
                        int qty=line.NeedInt("quantity");var price=line.NeedMoney("price");var discount=line.Money("discount")??0;
                        CentExact(price);CentExact(discount);
                        Guard.Require(qty>0&&price>=0&&discount>=0&&price*qty>=discount,"Q08_LINE_MONEY");
                        var net=price*qty-discount;amount+=net;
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
                    p.Int("target_direction"),p.NeedMoney("amount"))).ToArray();
                var calculated=Calculate(invoiceRows.ToArray(),movements,from,to);
                var token=keys.Get(patient);
                var local=new List<Dictionary<string,object?>>();
                foreach(var (provider,v) in calculated.OrderBy(x=>x.Key))
                {
                    if(v.Opening==0&&v.Billed==0&&v.Paid==0&&v.Closing==0)continue;
                    string providerId=AzNormalize.Id(provider);
                    string Money(BigInteger n){string s=AzMoney.Format(n);_=Guard.Money(s,10);return s;}
                    local.Add(AzNormalize.Row("q08:"+providerId+":"+token,
                        AzNormalize.Obj(("period_from",Guard.Day(first)),("period_to_exclusive",Guard.Day(end)),
                            ("level","patient_provider"),("provider_id",providerId),("patient_key",token),("group_id",null),
                            ("opening",Money(v.Opening)),("billed",Money(v.Billed)),("paid",Money(v.Paid)),("closing",Money(v.Closing)),
                            ("evidence_complete",false)),new[]{"evidence_complete"}));
                }
                result.AddRange(local);
            }
            catch(Blocked){/* unsupported patient history stays absent, never zero */}
            catch(OverflowException){/* keep partial evidence */}
        }
        // No authoritative total row: incomplete/unknown histories and
        // unresolved source semantics cannot be advertised as a complete sum.
        var missing=result.SelectMany(r=>(string[])r["unavailable_fields"]!).Append("evidence_complete")
            .Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).ToArray();
        return new(Dataset,window,started,observed,"partial_window",
            result.OrderBy(r=>(string)r["external_id"]!,StringComparer.Ordinal).ToList(),missing);
    }
}
