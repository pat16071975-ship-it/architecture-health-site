# IDENT-007 source-only aggregate audit: December 2026.
# No service, ACL, config, DPAPI, source SQL data or receiver modifications.
$ErrorActionPreference = 'Stop'
if ($env:COMPUTERNAME -ine 'EX-18-4') { throw 'WRONG_HOST_EX18_4_REQUIRED' }
$cfgPath = Join-Path $env:ProgramFiles 'AZ-IDENT006C\app\config.json'
if (-not (Test-Path -LiteralPath $cfgPath -PathType Leaf)) { throw 'EXISTING_IDENT_CONFIG_NOT_FOUND' }
$cfg = Get-Content -LiteralPath $cfgPath -Raw | ConvertFrom-Json
if ($cfg.sql_database -ne 'PZ' -or [string]::IsNullOrWhiteSpace($cfg.sql_user) -or $cfg.sql_host -notmatch '^[A-Za-z0-9][A-Za-z0-9.\-]*$' -or [int]$cfg.sql_port -lt 1 -or [int]$cfg.sql_port -gt 65535) { throw 'EXISTING_SQL_CONFIG_INVALID' }
Add-Type -AssemblyName System.Data
# Use the canonical SqlClient connection-string keywords directly. The host
# and port above are validated; no credentials appear in this string.
$connectionString = "Data Source=tcp:$($cfg.sql_host),$([int]$cfg.sql_port);Initial Catalog=PZ;Encrypt=True;TrustServerCertificate=True;ApplicationIntent=ReadOnly;Pooling=False;Connect Timeout=10;Application Name=IDENT-007 read-only December visit audit"
# The same approved encrypted transport and existing login; no protected secret access.
$pw = Read-Host 'SQL password (local hidden input only)' -AsSecureString
if ($pw.Length -eq 0) { throw 'EMPTY_LOCAL_CREDENTIAL' }
$pw.MakeReadOnly()
$cred = [System.Data.SqlClient.SqlCredential]::new([string]$cfg.sql_user,$pw)
$conn = [System.Data.SqlClient.SqlConnection]::new($connectionString,$cred)
$guard = @'
SELECT N'identity' AS check_name, CONVERT(int, CASE WHEN
    SUSER_SNAME() = ORIGINAL_LOGIN() AND USER_NAME() NOT IN (N'dbo', N'guest', N'sys', N'INFORMATION_SCHEMA')
    AND IS_SRVROLEMEMBER(N'sysadmin') = 0
    AND EXISTS (SELECT 1 FROM sys.login_token WHERE type = N'SQL LOGIN' AND name = ORIGINAL_LOGIN() AND usage = N'GRANT OR DENY')
    AND EXISTS (SELECT 1 FROM sys.user_token WHERE type = N'SQL USER' AND name = USER_NAME() AND usage = N'GRANT OR DENY')
    THEN 1 ELSE 0 END) AS passed
UNION ALL
SELECT N'roles', CASE WHEN
    NOT EXISTS (SELECT 1 FROM sys.login_token WHERE usage <> N'AUTHENTICATOR' AND NOT (type = N'SQL LOGIN' AND name = ORIGINAL_LOGIN() OR type = N'SERVER ROLE' AND name = N'public'))
    AND NOT EXISTS (SELECT 1 FROM sys.user_token WHERE usage <> N'AUTHENTICATOR' AND NOT (type = N'SQL USER' AND name = USER_NAME() OR type IN (N'ROLE', N'DATABASE ROLE') AND name IN (N'public', N'db_datareader')))
    THEN 1 ELSE 0 END
UNION ALL
SELECT N'server_effective', CASE WHEN
    EXISTS (SELECT 1 FROM sys.fn_my_permissions(NULL, N'SERVER') WHERE permission_name = N'CONNECT SQL')
    AND NOT EXISTS (SELECT 1 FROM sys.fn_my_permissions(NULL, N'SERVER') WHERE permission_name NOT IN (N'CONNECT SQL', N'VIEW ANY DATABASE', N'VIEW ANY DEFINITION'))
    THEN 1 ELSE 0 END
UNION ALL
SELECT N'database_effective', CASE WHEN
    EXISTS (SELECT 1 FROM sys.fn_my_permissions(NULL, N'DATABASE') WHERE permission_name = N'CONNECT')
    AND NOT EXISTS (SELECT 1 FROM sys.fn_my_permissions(NULL, N'DATABASE') WHERE permission_name NOT IN (N'CONNECT', N'SELECT', N'VIEW DEFINITION', N'VIEW ANY COLUMN MASTER KEY DEFINITION', N'VIEW ANY COLUMN ENCRYPTION KEY DEFINITION'))
    THEN 1 ELSE 0 END
UNION ALL
SELECT N'server_grants', CASE WHEN NOT EXISTS (
    SELECT 1 FROM sys.server_permissions AS p
    JOIN sys.login_token AS t ON t.principal_id = p.grantee_principal_id
    WHERE t.usage = N'GRANT OR DENY' AND p.state IN (N'G', N'W')
      AND (p.state = N'W' OR p.permission_name NOT IN (N'CONNECT', N'CONNECT SQL', N'VIEW ANY DATABASE', N'VIEW ANY DEFINITION', N'VIEW DEFINITION'))
    ) THEN 1 ELSE 0 END
UNION ALL
SELECT N'database_grants', CASE WHEN NOT EXISTS (
    SELECT 1 FROM sys.database_permissions AS p
    JOIN sys.user_token AS t ON t.principal_id = p.grantee_principal_id
    WHERE t.usage = N'GRANT OR DENY' AND p.state IN (N'G', N'W')
      AND (p.state = N'W' OR p.permission_name NOT IN (N'CONNECT', N'SELECT', N'VIEW DEFINITION', N'VIEW ANY COLUMN MASTER KEY DEFINITION', N'VIEW ANY COLUMN ENCRYPTION KEY DEFINITION'))
    ) THEN 1 ELSE 0 END
UNION ALL
SELECT N'ownership', CASE WHEN
    NOT EXISTS (SELECT 1 FROM sys.schemas AS s JOIN sys.user_token AS t ON t.principal_id = s.principal_id WHERE t.usage = N'GRANT OR DENY')
    AND NOT EXISTS (SELECT 1 FROM sys.objects AS o JOIN sys.user_token AS t ON t.principal_id = o.principal_id WHERE t.usage = N'GRANT OR DENY')
    AND NOT EXISTS (SELECT 1 FROM sys.database_principals AS p JOIN sys.user_token AS t ON t.principal_id = p.owning_principal_id WHERE t.usage = N'GRANT OR DENY')
    AND NOT EXISTS (SELECT 1 FROM sys.server_principals AS p JOIN sys.login_token AS t ON t.principal_id = p.owning_principal_id WHERE t.usage = N'GRANT OR DENY')
    THEN 1 ELSE 0 END
UNION ALL
SELECT N'payments_effective', CASE WHEN
    HAS_PERMS_BY_NAME(N'dbo.PaymentsIn', N'OBJECT', N'SELECT') = 1
    AND HAS_PERMS_BY_NAME(N'dbo.PaymentsIn', N'OBJECT', N'SELECT', N'DatePayment', N'COLUMN') = 1
    AND HAS_PERMS_BY_NAME(N'dbo.PaymentsIn', N'OBJECT', N'SELECT', N'ID_Patients', N'COLUMN') = 1
    AND HAS_PERMS_BY_NAME(N'dbo.PaymentsIn', N'OBJECT', N'SELECT', N'Payment', N'COLUMN') = 1
    AND HAS_PERMS_BY_NAME(N'dbo.PaymentsIn', N'OBJECT', N'INSERT') = 0
    AND HAS_PERMS_BY_NAME(N'dbo.PaymentsIn', N'OBJECT', N'UPDATE') = 0
    AND HAS_PERMS_BY_NAME(N'dbo.PaymentsIn', N'OBJECT', N'DELETE') = 0
    AND HAS_PERMS_BY_NAME(N'dbo.PaymentsIn', N'OBJECT', N'ALTER') = 0
    AND HAS_PERMS_BY_NAME(N'dbo.PaymentsIn', N'OBJECT', N'CONTROL') = 0
    AND NOT EXISTS (SELECT 1 FROM sys.fn_my_permissions(N'dbo.PaymentsIn', N'OBJECT') WHERE permission_name NOT IN (N'SELECT', N'VIEW DEFINITION'))
    THEN 1 ELSE 0 END;

'@
$query = @'
;WITH visits AS (
    SELECT r.ID, CONVERT(date,r.ReceptionStarted) AS visit_day,
           a.ID_OwnCompanies AS branch_id,
           CASE WHEN r.PlanStart IS NULL OR r.PlanEnd IS NULL OR r.PlanEnd<=r.PlanStart
                  OR CONVERT(date,r.PlanStart)<>CONVERT(date,r.ReceptionStarted)
                  OR CONVERT(date,r.ReceptionEnded)<>CONVERT(date,r.ReceptionStarted)
                  OR p.FirstConsultation IS NULL OR p.FirstConsultation>r.ReceptionStarted
                  OR (p.FirstTreat IS NOT NULL AND p.FirstTreat<p.FirstConsultation) THEN 'unknown'
                WHEN p.FirstConsultation=r.ReceptionStarted THEN 'primary'
                WHEN p.FirstTreat<r.ReceptionStarted THEN 'repeat'
                ELSE 'consulted' END AS visit_kind
    FROM dbo.Receptions AS r
    LEFT JOIN dbo.Armchairs AS a ON a.ID=r.ID_Armchairs
    LEFT JOIN dbo.Patients AS p ON p.ID_Persons=r.ID_Patients
    WHERE r.ReceptionStarted>=@from AND r.ReceptionStarted<@to
      AND r.ReceptionEnded IS NOT NULL AND r.ReceptionEnded>r.ReceptionStarted
      AND r.ReceptionEnded<@as_of
      AND r.ReceptionCanceled IS NULL AND r.ID_ReceptionCancelReasons IS NULL
)
SELECT visit_day, branch_id, GROUPING(branch_id) AS all_branches,
       COUNT_BIG(*) AS completed, COUNT_BIG(DISTINCT ID) AS distinct_completed,
       COALESCE(SUM(CONVERT(bigint,CASE WHEN visit_kind='primary' THEN 1 ELSE 0 END)),0) AS primary_visits,
       COALESCE(SUM(CONVERT(bigint,CASE WHEN visit_kind='repeat' THEN 1 ELSE 0 END)),0) AS repeat_strict,
       COALESCE(SUM(CONVERT(bigint,CASE WHEN visit_kind='consulted' THEN 1 ELSE 0 END)),0) AS consulted,
       COALESCE(SUM(CONVERT(bigint,CASE WHEN visit_kind='unknown' THEN 1 ELSE 0 END)),0) AS unknown_visits
FROM visits
GROUP BY GROUPING SETS ((),(branch_id),(visit_day),(visit_day,branch_id))
ORDER BY visit_day, all_branches DESC, branch_id;
'@
$tx = $null
try {
    $conn.Open()
    if ($conn.Database -ne 'PZ') { throw 'WRONG_DATABASE' }
    $g = $conn.CreateCommand()
    try {
        $g.CommandText = $guard
        $g.CommandTimeout = 30
        $checks = @{}
        $gr = $g.ExecuteReader()
        try {
            while ($gr.Read()) {
                $k = $gr.GetString(0)
                if ($checks.ContainsKey($k) -or $gr.GetInt32(1) -ne 1) { throw ('SQL_READ_ONLY_GUARD_FAILED_'+$k) }
                $checks[$k] = $true
            }
            if ($gr.NextResult()) { throw 'UNEXPECTED_GUARD_RESULT' }
        } finally { $gr.Dispose() }
        foreach ($k in @('identity','roles','server_effective','database_effective','server_grants','database_grants','ownership','payments_effective')) {
            if (-not $checks.ContainsKey($k)) { throw 'SQL_READ_ONLY_GUARD_INCOMPLETE' }
        }
        if ($checks.Count -ne 8) { throw 'SQL_READ_ONLY_GUARD_INCOMPLETE' }
    } finally { $g.Dispose() }
    $tx = $conn.BeginTransaction([System.Data.IsolationLevel]::Snapshot)
    $local = [DateTime]::UtcNow.AddHours(7)
    $asOf = ([System.Data.SqlTypes.SqlDateTime]::new($local)).Value
    if ($asOf -gt $local) { $asOf = ([System.Data.SqlTypes.SqlDateTime]::new($local.AddMilliseconds(-4))).Value }
    $from = [datetime]'2026-12-01'
    $to = [datetime]'2027-01-01'
    if ($local.Date.AddDays(1) -lt $to) { $to = $local.Date.AddDays(1) }
    if ($to -le $from) { throw 'AUDIT_WINDOW_NOT_STARTED' }
    $cmd = $conn.CreateCommand()
    $rows = New-Object 'System.Collections.Generic.List[object]'
    try {
        $cmd.Transaction = $tx
        $cmd.CommandText = $query
        $cmd.CommandTimeout = 120
        $cmd.Parameters.Add('@from',[System.Data.SqlDbType]::DateTime).Value = $from
        $cmd.Parameters.Add('@to',[System.Data.SqlDbType]::DateTime).Value = $to
        $cmd.Parameters.Add('@as_of',[System.Data.SqlDbType]::DateTime).Value = $asOf
        $rr = $cmd.ExecuteReader()
        try {
            while ($rr.Read()) {
                $completed = $rr.GetInt64(3)
                $distinct = $rr.GetInt64(4)
                $primary = $rr.GetInt64(5)
                $repeat = $rr.GetInt64(6)
                $consulted = $rr.GetInt64(7)
                $unknown = $rr.GetInt64(8)
                if ($completed -ne $distinct -or $completed -ne ($primary+$repeat+$consulted+$unknown)) { throw 'VISIT_COUNT_RECONCILIATION_FAILED' }
                $day = if ($rr.IsDBNull(0)) {'TOTAL'} else {$rr.GetDateTime(0).ToString('yyyy-MM-dd')}
                $branch = if ([int]$rr.GetValue(2) -eq 1) {'ALL'} elseif ($rr.IsDBNull(1)) {'UNASSIGNED'} else {[string]$rr.GetValue(1)}
                $rows.Add([pscustomobject][ordered]@{date=$day;scope=$branch;primary=$primary;repeat_strict=$repeat;consulted=$consulted;repeat_AZ=($repeat+$consulted);unknown=$unknown;completed=$completed})
            }
            if ($rr.NextResult()) { throw 'UNEXPECTED_VISIT_RESULT' }
        } finally { $rr.Dispose() }
    } finally { $cmd.Dispose() }
    $tx.Rollback()
    $tx.Dispose()
    $tx = $null
    Write-Output ('SOURCE=IDENT_SQL_PZ; READ_ONLY_GUARD=PASS; FROM='+$from.ToString('yyyy-MM-dd')+'; TO_EXCLUSIVE='+$to.ToString('yyyy-MM-dd')+'; AS_OF_NOVOSIBIRSK='+$asOf.ToString('yyyy-MM-dd HH:mm:ss'))
    Write-Output 'TOTALS_ALL_BRANCHES_AND_EACH_BRANCH'
    $rows | Where-Object {$_.date -eq 'TOTAL'} | ConvertTo-Csv -NoTypeInformation
    Write-Output 'DAILY_ALL_BRANCHES_AND_BRANCH_2'
    $rows | Where-Object {$_.date -ne 'TOTAL' -and $_.scope -in @('ALL','2')} | ConvertTo-Csv -NoTypeInformation
    Write-Output 'IDENT_DECEMBER_VISIT_SQL_AUDIT=PASS; NO_PATIENT_IDENTITIES; NO_DATABASE_WRITES; NO_SERVICE_CHANGES'
} finally {
    if ($null -ne $tx) { try {$tx.Rollback()} catch {} ; $tx.Dispose() }
    $conn.Dispose()
    $pw.Dispose()
}


