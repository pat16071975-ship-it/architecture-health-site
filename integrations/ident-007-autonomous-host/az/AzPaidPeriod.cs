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
    internal sealed record Order(int Id,int Patient,int Provider,int Branch,DateTime At,DateTime Bill,BigInteger Amount);
    internal sealed record Payment(int Id,int Patient,int Branch,DateTime At,int? Staff,int? Direction,BigInteger Amount);
    internal sealed record Amounts(BigInteger Opening,BigInteger Billed,BigInteger Paid,BigInteger Closing);
    private sealed record Endpoint(Dictionary<int,BigInteger> Paid,Dictionary<int,BigInteger> Funds);
    private static void CentExact(BigInteger n)=>Guard.Require(n%Cent==0,"Q08_UNPROVEN_PRECISION");

    private static Endpoint Replay(Order[] orders,Payment[] payments,DateTime end)
    {
        var selected=orders.Where(o=>o.Bill<end).OrderBy(o=>o.At).ToArray();
        var paid=selected.ToDictionary(o=>o.Id,_=>BigInteger.Zero);
        var funds=new Dictionary<int,BigInteger>();
        BigInteger Fund(int key)=>funds.GetValueOrDefault(key);
        void Spend(DateTime time)
        {
            foreach(var o in selected)
            {
                if(o.At>time)break;
                // With no direction-targeted operation, the sum spent on
                // all directions of one order is invariant at provider grain.
                // Staff-bound advances are used before the general advance.
                foreach(int bucket in new[]{o.Provider,0})
                {
                    BigInteger n=BigInteger.Min(BigInteger.Max(0,Fund(bucket)),o.Amount-paid[o.Id]);
                    paid[o.Id]+=n;funds[bucket]=Fund(bucket)-n;
                }
            }
        }
        foreach(var p in payments.Where(p=>p.At<end).OrderBy(p=>p.At))
        {
            // The original method spends prior positive advances on orders
            // available at the event, then accumulates the signed movement.
            Spend(p.At);
            int k=p.Staff??0;funds[k]=Fund(k)+p.Amount;
        }
        Spend(DateTime.MaxValue);
        // Unresolved negative advances are not a proven patient balance.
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
            !p.Direction.HasValue&&(!p.Staff.HasValue||p.Staff.Value>0)),"Q08_UNSUPPORTED_HISTORY");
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
                        amount+=price*qty-discount;
                    }
                    invoiceRows.Add(new(invoice.Key,patient,provider,branch,at,bill,amount));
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
