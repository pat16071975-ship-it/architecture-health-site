// Execute precisely the 11 SELECT sections of the pinned, previously prepared
// Probe-AZ-CRM-06-12-A.ps1 through the existing protected SQL credential.
// No additional schema discovery, no raw UID, patient record, comment or secret output.
using System.Data;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Data.SqlClient;

internal static class ContextEvidence
{
    internal static IReadOnlyList<(string Name,string Sql)> Sections()
    {
        var names=new[]{"COMMUNICATION_CONTEXT","MANUAL_TICKET_LINKS","ONLINE_TICKET_LINKS","CHAT_COMMENT_UID_LINKS",
            "CONTACT_GROUP_CODES","JOB_LINKS","JOB_COMMENT_CODES","CANCEL_REASON_CODES","CONFIRMATION_CODES","DELAY_LINKS","EPISODE_REFERENCE_COUNTS"};
        var sections=Regex.Matches(ContextCatalog.Current.ProbeScript,@"(?ms)^    Probe '([A-Z_]+)' @'\r?\n(.*?)\r?\n'@\r?$")
            .Cast<Match>().Select(m=>(Name:m.Groups[1].Value,Sql:m.Groups[2].Value)).ToArray();
        Guard.Require(sections.Select(x=>x.Name).SequenceEqual(names)&&sections.All(x=>x.Sql.StartsWith("SELECT ",StringComparison.Ordinal)),"CONTEXT_PROBE_SECTIONS");
        return sections;
    }
    internal static int Run(Settings cfg)
    {
        PrivateStore.AssertAdmin();
        var p=ContextCatalog.Current.Profiles["Q7"];
        using(var legacy=CrmCredentials.OpenActive(cfg))ContextCredentials.Check(cfg,legacy,p);
        var options=SqlReader.BuildConnectionOptions(new SqlReader.Config(cfg.Host,cfg.Port,cfg.Database,cfg.User,PrivateStore.Pin,cfg.PinHash,"","",Guard.Query));
        using var password=Dpapi.ReadPassword(cfg);
        using var conn=new SqlConnection(options.ConnectionString,new SqlCredential(cfg.User,password));
        conn.Open();Guard.Require(conn.Database=="PZ","CONTEXT_PROBE_DB");
        // Same established read-only guard, not new schema discovery.
        using(var resource=typeof(SqlReader).Assembly.GetManifestResourceStream("ident.guard.sql")??throw new Blocked("CONTEXT_GUARD_RESOURCE"))
        using(var reader=new StreamReader(resource,new UTF8Encoding(false,true)))
        using(var guard=conn.CreateCommand())
        {
            guard.CommandTimeout=30;guard.CommandText=reader.ReadToEnd();
            var checks=new HashSet<string>(StringComparer.Ordinal){"identity","roles","server_effective","database_effective","server_grants","database_grants","ownership","payments_effective"};
            using var r=guard.ExecuteReader();
            while(r.Read())Guard.Require(r.FieldCount==2&&!r.IsDBNull(0)&&!r.IsDBNull(1)&&checks.Remove(r.GetString(0))&&r.GetInt32(1)==1,"CONTEXT_PROBE_READONLY");
            Guard.Require(checks.Count==0&&!r.NextResult(),"CONTEXT_PROBE_GUARD");
        }
        Console.WriteLine("READ_ONLY_SELECT_ONLY=YES; SOURCE=PZ; BRANCH=2; FROM=2026-12-01; END_EXCLUSIVE=2026-12-07");
        Console.WriteLine("OBSERVED_UTC="+Guard.UtcText(DateTimeOffset.UtcNow));
        Console.WriteLine("CURRENT_OBSERVATIONS_NOT_HISTORICAL_SNAPSHOTS=YES");
        Console.WriteLine("ORIGINAL_PROBE_SHA256=496e57c81c8361bc7a505154152e34068000770a55f02eade20fdf45beba6c37; EXISTING_PROTECTED_SQL_CREDENTIAL=REUSED");
        int failed=0;
        using var tx=conn.BeginTransaction(IsolationLevel.Snapshot);
        foreach(var section in Sections())
        {
            Console.WriteLine();Console.WriteLine("["+section.Name+"]");
            try
            {
                using var cmd=conn.CreateCommand();cmd.Transaction=tx;cmd.CommandText=section.Sql;cmd.CommandTimeout=45;
                cmd.Parameters.Add("@from",SqlDbType.DateTime).Value=new DateTime(2026,12,1);
                cmd.Parameters.Add("@to",SqlDbType.DateTime).Value=new DateTime(2026,12,7);
                cmd.Parameters.Add("@branch",SqlDbType.Int).Value=2;
                using var r=cmd.ExecuteReader();int n=0;
                Console.WriteLine(string.Join("\t",Enumerable.Range(0,r.FieldCount).Select(r.GetName)));
                while(r.Read())
                {
                    Guard.Require(++n<=10000,"CONTEXT_PROBE_ROW_LIMIT");
                    var line=Enumerable.Range(0,r.FieldCount).Select(i=>r.IsDBNull(i)?"<NULL>":
                        (Convert.ToString(r.GetValue(i),Guard.Inv)??"").Replace('\r',' ').Replace('\n',' ').Replace('\t',' '));
                    Console.WriteLine(string.Join("\t",line));
                }
                Guard.Require(!r.NextResult(),"CONTEXT_PROBE_EXTRA_RESULT");Console.WriteLine("SECTION_ROWS="+n.ToString(Guard.Inv));
            }
            catch(SqlException e){failed++;Console.WriteLine("SECTION_ERROR_SQL="+e.Number.ToString(Guard.Inv));}
            catch(Blocked){failed++;Console.WriteLine("SECTION_ERROR=VALIDATION");}
        }
        tx.Rollback();
        Console.WriteLine("CALL_UID_CROSSWALK=NOT_PROVEN; PROVIDER_SCOPE_NOT_ASSUMED; ENUM_SEMANTICS_NOT_ASSUMED");
        Console.WriteLine("FAILED_SECTIONS="+failed.ToString(Guard.Inv)+"; SQL_WRITES=NONE; SERVICE_CHANGES=NONE; PATIENT_ROWS_OUTPUT=NONE; CONTACT_TEXT_OUTPUT=NONE; UID_OUTPUT=NONE; HTTP=NONE");
        return failed==0?0:2;
    }
}
