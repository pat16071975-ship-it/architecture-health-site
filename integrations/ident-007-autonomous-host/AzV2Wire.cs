// AZ-IDENT-AZBAZE-001 v1.0 + v1.1 addendum, sections 5/6.
// New wire only. Dataset-level schema and financial control validator is mandatory;
// it will be supplied by each approved extractor, not guessed by the transport.
using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;

internal sealed record AzV2Binding(string Source,string Stream,string Dataset,string Zone,
    string Scope,string QueryHash,Uri Origin,string TokenHash)
{
    internal const string ServiceLegacyQuery="693693b886d1053b7cd875f4d864b37d547a29e5bd35a98bb1bba52183ef31d7";
    internal const string ServiceControlsR2Query="320a56f29b917ab60b491a4c1cead6e0c77ff245c128157f7b24fce00d228ef0";
    internal const string VisitLegacyQuery="2301b3fe513e44e60803d681eaef272b03f0265adeed68e458d1f4e3b331a445";
    internal const string VisitKindsR2Query="f550c26bb269d12e91701d234134c2efcffb8388c3ef5c036f2eb8ce3028182a";
    internal const string VisitKindsR3Query="f4761a94f515571b294c8ef5e8e570332186e78955769e4995ab79610d0352e2";
    internal const string CashLegacyQuery="33d852e53f6cca79396fb0ea89c1137e4449df9f18a4a2a14fafc77426b44b2f";
    internal const string CashCoreR2Query="f4dadb3bcf57e2a6f99906767373c67bff6a40b1ee7852d39ad6b33cc08f38e4";
    internal const string CashLinksR3Query="a93a3a7a5a35eae7f022585e8ce00ad74513c72e4b7df624e21e01fff311ecb9";
    internal static bool IsCashCoreQuery(string? query)=>query is CashCoreR2Query or CashLinksR3Query;
    // QueryHash stays the immutable registered anchor used by old encrypted
    // files. The explicit revision is the only additional permitted hash.
    internal string? RevisionQueryHash{get;init;}
    internal string ActiveQueryHash=>RevisionQueryHash??QueryHash;
    internal static bool IsVisitKindsQuery(string? query)=>query is VisitKindsR2Query or VisitKindsR3Query;
    internal bool AcceptsQuery(string query)=>query==QueryHash||query==ActiveQueryHash||
        (Dataset=="completed_visits_v1"&&RevisionQueryHash==VisitKindsR3Query&&query==VisitKindsR2Query)||
        (Dataset=="cash_operations_v1"&&RevisionQueryHash==CashLinksR3Query&&query==CashCoreR2Query);
    internal static readonly HashSet<string> Datasets=new(StringComparer.Ordinal){
        "providers_v1","departments_v1","service_catalog_v1","cash_registers_v1","patient_analytics_v1",
        "cash_operations_v1","service_payment_allocations_v1","paid_services_period_v1","service_lines_v1",
        "completed_visits_v1","completed_visit_daily_v1","work_intervals_v1","invoice_balances_v1",
        "lab_work_v1","lab_work_payments_v1","patient_sources_v1"};
    internal void Validate()
    {
        Guard.Uuid(Source);Guard.Uuid(Stream);Guard.Zone(Zone);
        Guard.Require(Datasets.Contains(Dataset)&&Guard.Hex(QueryHash)&&Guard.Hex(TokenHash),
            "V2_PROFILE_BINDING");
        Guard.Require(RevisionQueryHash is null||(Dataset=="service_lines_v1"&&QueryHash==ServiceLegacyQuery&&
            RevisionQueryHash==ServiceControlsR2Query)||(Dataset=="completed_visits_v1"&&QueryHash==VisitLegacyQuery&&
            IsVisitKindsQuery(RevisionQueryHash))||(Dataset=="cash_operations_v1"&&QueryHash==CashLegacyQuery&&
            IsCashCoreQuery(RevisionQueryHash)),"V2_QUERY_REVISION");
        Guard.Require(Scope is "whole_source_database" or "registered_branches","V2_SCOPE");
        Guard.Require(Origin.IsAbsoluteUri&&Origin.Scheme=="https"&&Origin.Port==443&&
            Origin.HostNameType==UriHostNameType.Dns&&Origin.IdnHost.Contains('.')&&
            Origin.UserInfo==""&&Origin.AbsolutePath=="/"&&Origin.Query==""&&Origin.Fragment=="",
            "V2_HTTPS_ORIGIN");
    }
}
internal sealed record AzV2Packet(string BatchId,long Sequence,string SnapshotId,int PartIndex,int PartCount,
    long SnapshotRows,int RowCount,DateTimeOffset Observed,string SharedMetadata,string Digest,
    string Coverage,string[] RowIds)
{
    internal string QueryHash{get;init;}="";
    internal bool? CashObservationComplete{get;init;}
    internal DateOnly? From{get;init;}
    internal DateOnly? End{get;init;}
    internal static DateTimeOffset Time(string s)
    {
        Guard.Require(Regex.IsMatch(s,@"\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,7})?Z\z"),
            "V2_TIME");
        Guard.Require(DateTimeOffset.TryParse(s,Guard.Inv,
            DateTimeStyles.AssumeUniversal|DateTimeStyles.AdjustToUniversal,out var t),"V2_TIME");
        return t;
    }
    private static string Id(JsonElement e)
    {
        Guard.Require(e.ValueKind==JsonValueKind.String,"V2_ID");
        string s=e.GetString()!;
        Guard.Require(s.Length is >0 and <=128&&!s.Any(char.IsControl)&&!string.IsNullOrWhiteSpace(s),"V2_ID");
        return s;
    }
    private static void NoDuplicates(JsonElement e)
    {
        if(e.ValueKind==JsonValueKind.Object)
        {
            var names=new HashSet<string>(StringComparer.Ordinal);
            foreach(var p in e.EnumerateObject())
            {Guard.Require(names.Add(p.Name),"DUPLICATE_JSON_KEY");NoDuplicates(p.Value);}
        }
        else if(e.ValueKind==JsonValueKind.Array)
            foreach(var child in e.EnumerateArray())NoDuplicates(child);
    }
    private static void FieldList(JsonElement e)
    {
        Guard.Require(e.ValueKind==JsonValueKind.Array,"V2_UNAVAILABLE_FIELDS");
        var seen=new HashSet<string>(StringComparer.Ordinal);
        foreach(var x in e.EnumerateArray())
            Guard.Require(seen.Add(Id(x)),"V2_UNAVAILABLE_FIELDS");
    }
    private static void NullableText(JsonElement e)
    {
        if(e.ValueKind!=JsonValueKind.Null)_=Id(e);
    }
    internal static AzV2Packet Read(byte[] raw,AzV2Binding b,DateTimeOffset now,
        Action<JsonElement> validateProfile)
    {
        b.Validate();
        using var doc=Guard.Parse(raw);var root=doc.RootElement;NoDuplicates(root);
        var d=Guard.Object(root,"contract_version","dataset","source_id","stream_id","batch_id",
            "sequence","source_timezone","currency","date_from","date_to_exclusive",
            "query_started_at","observed_at","query_sha256","scope","coverage","snapshot_id",
            "part_index","part_count","schema","rows","control");
        string T(string k)=>Guard.Text(d,k);
        Guard.Require(Guard.Int(d,"contract_version",2,2)==2&&T("dataset")==b.Dataset&&
            T("source_id")==b.Source&&T("stream_id")==b.Stream&&T("source_timezone")==b.Zone&&
            T("scope")==b.Scope&&b.AcceptsQuery(T("query_sha256")),"V2_BINDING");
        var started=Time(T("query_started_at"));var observed=Time(T("observed_at"));
        Guard.Require(started<=observed&&observed<=now.AddMinutes(5),"V2_OBSERVATION");
        Guard.Require(d["currency"].ValueKind==JsonValueKind.Null||T("currency")=="RUB","V2_CURRENCY");
        if(d["date_from"].ValueKind==JsonValueKind.Null)
            Guard.Require(d["date_to_exclusive"].ValueKind==JsonValueKind.Null,"V2_WINDOW");
        else Guard.Require(Guard.Date(T("date_from"))<Guard.Date(T("date_to_exclusive")),"V2_WINDOW");
        string coverage=T("coverage");
        // Delta and tombstones are deliberately not emitted by this initial
        // snapshot-only transport until their source semantics are proven.
        Guard.Require(coverage is "full_window" or "partial_window" or "unavailable","V2_COVERAGE");
        int count=(int)Guard.Int(d,"part_count",1,int.MaxValue),
            index=(int)Guard.Int(d,"part_index",1,count);
        var schema=Guard.Object(d["schema"],"version","money_scale","qty_scale");
        Guard.Int(schema,"version",1,1);
        foreach(var key in new[]{"money_scale","qty_scale"})
            if(schema[key].ValueKind!=JsonValueKind.Null)Guard.Int(schema,key,0,key=="money_scale"?18:38);
        var controlKeys=new[]{"row_count","totals","snapshot_row_count","snapshot_totals","unavailable_fields"};
        bool hasCashProof=d["control"].TryGetProperty("cash_observed_complete",out var proof);
        if(hasCashProof)controlKeys=controlKeys.Append("cash_observed_complete").ToArray();
        var c=Guard.Object(d["control"],controlKeys);
        bool? cashProofValue=null;
        if(hasCashProof)
        {
            Guard.Require(b.Dataset=="cash_operations_v1"&&proof.ValueKind is JsonValueKind.True or JsonValueKind.False,
                "V2_CASH_OBSERVATION");
            cashProofValue=proof.GetBoolean();
        }
        Guard.Require(c["totals"].ValueKind==JsonValueKind.Object&&c["snapshot_totals"].ValueKind==JsonValueKind.Object,
            "V2_TOTALS");
        FieldList(c["unavailable_fields"]);
        Guard.Require(d["rows"].ValueKind==JsonValueKind.Array,"V2_ROWS");
        int rows=d["rows"].GetArrayLength();
        Guard.Require(Guard.Int(c,"row_count")==rows,"V2_ROW_COUNT");
        long snapshotRows=Guard.Int(c,"snapshot_row_count",rows);
        var ids=new HashSet<string>(StringComparer.Ordinal);
        foreach(var row in d["rows"].EnumerateArray())
        {
            var r=Guard.Object(row,"external_id","operation","source_updated_at","source_version",
                "unavailable_fields","data","tombstone");
            Guard.Require(ids.Add(Id(r["external_id"])),"V2_DUPLICATE_ID");
            Guard.Require(Guard.Text(r,"operation")=="upsert"&&r["data"].ValueKind==JsonValueKind.Object&&
                r["tombstone"].ValueKind==JsonValueKind.Null,"V2_SNAPSHOT_OPERATION");
            if(r["source_updated_at"].ValueKind!=JsonValueKind.Null)_=Time(Guard.Text(r,"source_updated_at"));
            NullableText(r["source_version"]);FieldList(r["unavailable_fields"]);
        }
        if(coverage=="unavailable")
            Guard.Require(rows==0&&snapshotRows==0&&index==1&&count==1&&
                !c["totals"].EnumerateObject().Any()&&!c["snapshot_totals"].EnumerateObject().Any()&&
                c["unavailable_fields"].GetArrayLength()>0,"V2_UNAVAILABLE_SHAPE");
        // Profile validator checks exact data keys/types/nullable fields and
        // control totals against source semantics. Never accept arbitrary data
        // solely because the envelope parsed.
        validateProfile(root);
        string shared=string.Join("\n",new[]{"dataset","source_id","stream_id","source_timezone","currency",
            "date_from","date_to_exclusive","query_started_at","observed_at","query_sha256","scope","coverage",
            "snapshot_id","part_count","schema"}.Select(k=>d[k].GetRawText())
            .Concat(new[]{c["snapshot_row_count"].GetRawText(),c["snapshot_totals"].GetRawText(),c["unavailable_fields"].GetRawText()}));
        // Preserve the exact old shared metadata for immutable pending bytes.
        if(hasCashProof)shared+="\n"+proof.GetRawText();
        return new(Guard.Uuid(T("batch_id")),Guard.Int(d,"sequence",1),Guard.Uuid(T("snapshot_id")),
            index,count,snapshotRows,rows,observed,shared,Guard.Hash(raw),coverage,ids.ToArray()) { QueryHash=T("query_sha256"), CashObservationComplete=cashProofValue, From=d["date_from"].ValueKind==JsonValueKind.Null?null:Guard.Date(T("date_from")), End=d["date_to_exclusive"].ValueKind==JsonValueKind.Null?null:Guard.Date(T("date_to_exclusive")) };
    }
    internal static AzV2Packet[] ReadSnapshot(IReadOnlyList<byte[]> parts,AzV2Binding b,DateTimeOffset now,
        Action<JsonElement> validateProfile,Action<IReadOnlyList<byte[]>> validateSnapshot)
    {
        Guard.Require(parts.Count>0,"V2_EMPTY_SNAPSHOT");
        var packets=parts.Select(raw=>Read(raw,b,now,validateProfile)).ToArray();
        var first=packets[0];var ids=new HashSet<string>(StringComparer.Ordinal);var batches=new HashSet<string>(StringComparer.Ordinal);
        Guard.Require(first.PartCount==packets.Length,"V2_INCOMPLETE_SNAPSHOT");
        long total=0;
        for(int i=0;i<packets.Length;i++)
        {
            var p=packets[i];
            Guard.Require(p.SharedMetadata==first.SharedMetadata&&p.PartIndex==i+1&&
                p.Sequence==checked(first.Sequence+i)&&batches.Add(p.BatchId)&&
                p.RowIds.All(ids.Add),"V2_SNAPSHOT_CONFLICT");
            total=checked(total+p.RowCount);
        }
        Guard.Require(total==first.SnapshotRows,"V2_SNAPSHOT_ROW_COUNT");
        // Snapshot-level checks cannot be replaced with sum of unrelated levels.
        validateSnapshot(parts);
        return packets;
    }
    internal void VerifyAck(byte[] raw,AzV2Binding b,DateTimeOffset now)
    {
        using var doc=Guard.Parse(raw,8192);
        var a=Guard.Object(doc.RootElement,"contract_version","dataset","source_id","stream_id",
            "batch_id","sequence","payload_sha256","accepted_at","status");
        string T(string k)=>Guard.Text(a,k);
        Guard.Require(Guard.Int(a,"contract_version",2,2)==2&&T("dataset")==b.Dataset&&
            T("source_id")==b.Source&&T("stream_id")==b.Stream&&T("batch_id")==BatchId&&
            Guard.Int(a,"sequence",1)==Sequence&&T("payload_sha256")==Digest&&
            T("status") is "accepted" or "already_accepted","V2_ACK_MISMATCH");
        var accepted=Time(T("accepted_at"));
        Guard.Require(accepted<=now.AddMinutes(5),"V2_ACK_TIME");
    }
    internal static long ParseStatus(byte[] raw,AzV2Binding b,DateTimeOffset now)
    {
        using var doc=Guard.Parse(raw,8192);
        var s=Guard.Object(doc.RootElement,"status","dataset","source_id","stream_id","accepted_batches",
            "max_sequence","last_accepted_at","mode","last_applied_snapshot_id","last_applied_at",
            "last_applied_coverage","last_error_code");
        string T(string k)=>Guard.Text(s,k);
        Guard.Require(T("status")=="ready"&&T("dataset")==b.Dataset&&T("source_id")==b.Source&&
            T("stream_id")==b.Stream&&T("mode")=="ingest_v2","V2_STATUS_BINDING");
        long count=Guard.Int(s,"accepted_batches");
        if(count==0)Guard.Require(s["max_sequence"].ValueKind==JsonValueKind.Null&&
            s["last_accepted_at"].ValueKind==JsonValueKind.Null,"V2_STATUS_EMPTY");
        else Guard.Require(Guard.Int(s,"max_sequence",1)==count&&Time(T("last_accepted_at"))<=now.AddMinutes(5),
            "V2_STATUS_PREFIX");
        if(s["last_applied_snapshot_id"].ValueKind==JsonValueKind.Null)
            Guard.Require(s["last_applied_at"].ValueKind==JsonValueKind.Null&&
                s["last_applied_coverage"].ValueKind==JsonValueKind.Null,"V2_STATUS_APPLIED");
        else
        {
            Guard.Uuid(T("last_applied_snapshot_id"));
            Guard.Require(count>0&&Time(T("last_applied_at"))<=now.AddMinutes(5)&&
                T("last_applied_coverage")=="full_window","V2_STATUS_APPLIED");
        }
        if(s["last_error_code"].ValueKind!=JsonValueKind.Null)
            Guard.Require(Regex.IsMatch(T("last_error_code"),@"\A[A-Z0-9_]{1,80}\z"),"V2_STATUS_ERROR");
        return count;
    }
}
