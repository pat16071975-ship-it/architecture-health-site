using System.Text;
internal static class AzReportQueries
{
    internal static readonly string[] Datasets={"service_lines_v1","service_payment_allocations_v1","cash_operations_v1","completed_visits_v1","providers_v1","departments_v1","cash_registers_v1"};
    internal static bool Dictionary(string dataset)=>dataset is "providers_v1" or "departments_v1" or "cash_registers_v1";
    internal static string Read(string dataset)
    {
        Guard.Require(Datasets.Contains(dataset,StringComparer.Ordinal)||dataset==AzPaidPeriod.Dataset,"AZ_DATASET");
        using var s=typeof(AzReportQueries).Assembly.GetManifestResourceStream("ident.az."+dataset+".sql")
            ??throw new Blocked("AZ_SQL_RESOURCE");
        using var reader=new StreamReader(s,new UTF8Encoding(false,true));
        string sql=reader.ReadToEnd().Replace("\r\n","\n").Replace("\r","\n");
        Guard.Require(sql.EndsWith("\n",StringComparison.Ordinal),"AZ_SQL_ENDING");
        return sql;
    }
    internal static string Hash(string dataset)=>Guard.Hash(Encoding.UTF8.GetBytes(Read(dataset)));
    // Keep the registered legacy resource and hash immutable for DPAPI binding
    // and exact historical packet verification. Only the service profile has
    // a separately pinned, corrected control-query revision.
    internal static string ReadActive(AzV2Binding binding)
    {
        binding.Validate();
        if(binding.RevisionQueryHash is null)return Read(binding.Dataset);
        string resource=binding.Dataset switch{
            "completed_visits_v1" when binding.RevisionQueryHash==AzV2Binding.VisitKindsR3Query=>"ident.az.completed_visits_v1_kinds_r3.sql",
            "completed_visits_v1"=>"ident.az.completed_visits_v1_kinds_r2.sql",
            "cash_operations_v1" when binding.RevisionQueryHash==AzV2Binding.CashLinksR3Query=>"ident.az.cash_operations_v1_links_r3.sql",
            "cash_operations_v1"=>"ident.az.cash_operations_v1_core_r2.sql",
            _=>"ident.az.service_lines_v1_controls_r2.sql"};
        using var s=typeof(AzReportQueries).Assembly.GetManifestResourceStream(resource)
            ??throw new Blocked("AZ_SQL_REVISION_RESOURCE");
        using var reader=new StreamReader(s,new UTF8Encoding(false,true));
        string sql=reader.ReadToEnd().Replace("\r\n","\n").Replace("\r","\n");
        Guard.Require(sql.EndsWith("\n",StringComparison.Ordinal)&&
            Guard.Hash(Encoding.UTF8.GetBytes(sql))==binding.ActiveQueryHash,"AZ_SQL_REVISION_HASH");
        return sql;
    }
}
