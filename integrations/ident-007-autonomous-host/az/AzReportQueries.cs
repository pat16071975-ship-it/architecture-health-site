using System.Text;
internal static class AzReportQueries
{
    internal static readonly string[] Datasets={"service_lines_v1","service_payment_allocations_v1","cash_operations_v1","completed_visits_v1","providers_v1","departments_v1","cash_registers_v1"};
    internal static bool Dictionary(string dataset)=>dataset is "providers_v1" or "departments_v1" or "cash_registers_v1";
    internal static string Read(string dataset)
    {
        Guard.Require(Datasets.Contains(dataset,StringComparer.Ordinal),"AZ_DATASET");
        using var s=typeof(AzReportQueries).Assembly.GetManifestResourceStream("ident.az."+dataset+".sql")
            ??throw new Blocked("AZ_SQL_RESOURCE");
        using var reader=new StreamReader(s,new UTF8Encoding(false,true));
        string sql=reader.ReadToEnd().Replace("\r\n","\n").Replace("\r","\n");
        Guard.Require(sql.EndsWith("\n",StringComparison.Ordinal),"AZ_SQL_ENDING");
        return sql;
    }
    internal static string Hash(string dataset)=>Guard.Hash(Encoding.UTF8.GetBytes(Read(dataset)));
}
