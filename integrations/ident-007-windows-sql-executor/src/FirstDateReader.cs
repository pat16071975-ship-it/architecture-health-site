// IDENT-007-03 SOURCE-ONLY. A callable Windows library, not a CLI or service.
// Never reads a secret from a console, file, environment, argument or network.
// The eventual trusted service must supply its already protected SecureString.
using System.Data;
using System.Data.Common;
using System.Globalization;
using System.Security;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Data.SqlClient;

internal sealed record FirstDayEvidence(DateOnly FirstDay, long SourceRecords, DateTimeOffset ObservedAt);

internal static class FirstDateReader
{
    internal const string FirstDateSha256 = "7e018289a329cb19f877a9d58378c055992d1fe41b2667896fff8228eefbec37";
    internal const string GuardSha256 = "1039aba313b635ada0d75247a04e053d01e3fbbeefd9445a8a5e42529d10ae6b";
    internal const string SchemaSha256 = "e455b34a6f2e364ce979711e4afb2ba905c1ddc9c54c88bff1df04b78cfccffc";
    internal const string PaymentsSha256 = "277cc67cb4c0369f7f3461ae5d8c50ac0443c3342cb44a81625cf701c52e443f";

    internal static string ReadPinnedSql(string logicalName, string expectedHash)
    {
        Guard.Require((logicalName, expectedHash) switch
        {
            ("ident007.firstday.sql", FirstDateSha256) => true,
            ("ident.guard.sql", GuardSha256) => true,
            ("ident.schema.sql", SchemaSha256) => true,
            ("ident.payments.sql", PaymentsSha256) => true,
            _ => false
        }, "SQL_RESOURCE_NOT_APPROVED");
        using var stream = typeof(FirstDateReader).Assembly.GetManifestResourceStream(logicalName)
            ?? throw new Blocked("SQL_RESOURCE_MISSING");
        using var reader = new StreamReader(stream, new UTF8Encoding(false, true));
        string sql = reader.ReadToEnd().Replace("\r\n", "\n").Replace("\r", "\n");
        string digest = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(sql))).ToLowerInvariant();
        Guard.Require(digest == expectedHash, "SQL_RESOURCE_FINGERPRINT");
        return sql;
    }

    internal static SqlConnectionStringBuilder Settings(SqlReader.Config cfg)
    {
        Guard.Require(OperatingSystem.IsWindows() && Environment.Is64BitProcess,
            "WINDOWS_X64_REQUIRED");
        Guard.Require(cfg.Database == "PZ" && cfg.QuerySha256 == Guard.Query,
            "PILOT_DATABASE_OR_QUERY_MISMATCH");
        Guard.Require(Regex.IsMatch(cfg.ServerName ?? "", @"\A[A-Za-z0-9][A-Za-z0-9.\-]{0,252}\z") &&
            cfg.Port is >= 1 and <= 65535 && !string.IsNullOrWhiteSpace(cfg.SqlUser) &&
            !string.IsNullOrWhiteSpace(cfg.CertificatePath) &&
            Path.IsPathFullyQualified(cfg.CertificatePath) &&
            Path.GetFileName(cfg.CertificatePath) == "server.cer" &&
            Regex.IsMatch(cfg.CertificateSha256 ?? "", @"\A[0-9a-f]{64}\z"),
            "SQL_CONFIG_INVALID");
        return new SqlConnectionStringBuilder
        {
            DataSource = $"tcp:{cfg.ServerName},{cfg.Port}",
            InitialCatalog = cfg.Database,
            Encrypt = SqlConnectionEncryptOption.Mandatory,
            TrustServerCertificate = false,
            ServerCertificate = cfg.CertificatePath,
            ConnectTimeout = 10,
            ConnectRetryCount = 0,
            Pooling = false,
            ApplicationName = "IDENT-007-03 first-date READ-ONLY"
        };
    }

    private static FileStream OpenPinnedCertificate(SqlReader.Config cfg)
    {
        // Keep the exact DER locked against writes/deletion for the entire SQL read.
        Guard.Require((File.GetAttributes(cfg.CertificatePath) & FileAttributes.ReparsePoint) == 0,
            "PIN_REPARSE_POINT");
        var file = new FileStream(cfg.CertificatePath, FileMode.Open, FileAccess.Read, FileShare.Read);
        try
        {
            Guard.Require(file.Length is > 0 and <= 65536, "PIN_FILE_SIZE");
            var bytes = new byte[checked((int)file.Length)];
            file.ReadExactly(bytes);
            string hash = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
            Guard.Require(hash == cfg.CertificateSha256, "PIN_SHA256_MISMATCH");
            using var cert = X509CertificateLoader.LoadCertificate(bytes);
            var utc = DateTime.UtcNow;
            Guard.Require(cert.RawData.AsSpan().SequenceEqual(bytes) && !cert.HasPrivateKey &&
                utc >= cert.NotBefore.ToUniversalTime() && utc <= cert.NotAfter.ToUniversalTime(),
                "PIN_DER_OR_VALIDITY");
            return file;
        }
        catch
        {
            file.Dispose();
            throw;
        }
    }

    internal static void CheckRights(SqlCommand cmd)
    {
        // Identical rights and role restrictions to the unchanged IDENT-006C SqlReader.
        cmd.CommandText = "SELECT DB_NAME(), HAS_PERMS_BY_NAME(N'dbo.PaymentsIn',N'OBJECT',N'SELECT')";
        using (var first = cmd.ExecuteReader())
        {
            Guard.Require(first.Read() && first.FieldCount == 2 && !first.IsDBNull(0) &&
                first.GetString(0) == cmd.Connection!.Database &&
                !first.IsDBNull(1) && first.GetInt32(1) == 1 &&
                !first.Read() && !first.NextResult(), "SOURCE_PREFLIGHT_FAILED");
        }
        cmd.CommandText = ReadPinnedSql("ident.guard.sql", GuardSha256);
        var expected = new HashSet<string>(StringComparer.Ordinal)
        {
            "identity", "roles", "server_effective", "database_effective",
            "server_grants", "database_grants", "ownership", "payments_effective"
        };
        using var results = cmd.ExecuteReader();
        while (results.Read())
            Guard.Require(results.FieldCount == 2 && !results.IsDBNull(0) && !results.IsDBNull(1) &&
                expected.Remove(results.GetString(0)) && results.GetInt32(1) == 1,
                "SQL_READONLY_GUARD_FAILED");
        Guard.Require(expected.Count == 0 && !results.NextResult(),
            "SQL_READONLY_GUARD_INCOMPLETE");
    }

    internal static (int Precision, int Scale) CheckSchema(SqlCommand cmd)
    {
        cmd.CommandText = ReadPinnedSql("ident.schema.sql", SchemaSha256);
        var expected = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["DatePayment"] = "date", ["ID_Patients"] = "int", ["Payment"] = "decimal"
        };
        int precision = 0, scale = 0;
        using var result = cmd.ExecuteReader();
        while (result.Read())
        {
            string col = result.GetString(0);
            Guard.Require(result.FieldCount == 5 && expected.Remove(col, out var type) &&
                result.GetString(1) == type && !result.GetBoolean(2), "SQL_SOURCE_SCHEMA");
            if (col == "Payment")
            {
                precision = result.GetByte(3);
                scale = result.GetByte(4);
            }
        }
        Guard.Require(expected.Count == 0 && precision is >= 1 and <= 38 &&
            scale >= 0 && scale <= precision && !result.NextResult(), "SQL_SOURCE_SCHEMA");
        return (precision, scale);
    }

    internal static FirstDayEvidence ReadResult(DbDataReader result, DateTimeOffset observed)
    {
        Guard.Require(result.FieldCount == 2 &&
            result.GetName(0) == "first_payment_day" &&
            result.GetName(1) == "payment_records_count" &&
            result.GetFieldType(0) == typeof(string) &&
            result.GetFieldType(1) == typeof(long), "FIRST_DAY_RESULT_SHAPE");
        Guard.Require(result.Read() && !result.IsDBNull(0) && !result.IsDBNull(1),
            "NO_HISTORICAL_PAYMENTS");
        string rawDay = result.GetString(0);
        long count = result.GetInt64(1);
        bool parsed = DateOnly.TryParseExact(rawDay, "yyyy-MM-dd", CultureInfo.InvariantCulture,
            DateTimeStyles.None, out var first);
        Guard.Require(rawDay.Length == 10 && parsed &&
            first.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture) == rawDay,
            "FIRST_DAY_INVALID");
        Guard.Require(count > 0 && !result.Read() && !result.NextResult(),
            "FIRST_DAY_COUNT_OR_EXTRA_RESULT");
        Guard.Require(first <= Guard.LocalDay(observed, Guard.Zone("Asia/Novosibirsk")),
            "FIRST_DAY_IN_FUTURE");
        return new FirstDayEvidence(first, count, observed);
    }

    internal static FirstDayEvidence Read(SqlReader.Config cfg, SecureString password, CancellationToken ct)
    {
        Guard.Require(password.IsReadOnly() && password.Length > 0, "CREDENTIAL_REQUIRED");
        var builder = Settings(cfg);
        // Verify ALL four approved query resources before opening the connection.
        _ = ReadPinnedSql("ident007.firstday.sql", FirstDateSha256);
        _ = ReadPinnedSql("ident.guard.sql", GuardSha256);
        _ = ReadPinnedSql("ident.schema.sql", SchemaSha256);
        _ = ReadPinnedSql("ident.payments.sql", PaymentsSha256);
        using var pin = OpenPinnedCertificate(cfg);
        try
        {
            using var conn = new SqlConnection(builder.ConnectionString,
                new SqlCredential(cfg.SqlUser, password));
            ct.ThrowIfCancellationRequested();
            conn.OpenAsync(ct).GetAwaiter().GetResult();
            Guard.Require(conn.Database == "PZ", "DATABASE_MISMATCH");
            using var cmd = conn.CreateCommand();
            cmd.CommandTimeout = 30;
            using var cancel = ct.Register(() => { try { cmd.Cancel(); } catch { } });
            ct.ThrowIfCancellationRequested();
            CheckRights(cmd);
            ct.ThrowIfCancellationRequested();
            _ = CheckSchema(cmd);
            ct.ThrowIfCancellationRequested();
            cmd.CommandText = ReadPinnedSql("ident007.firstday.sql", FirstDateSha256);
            using var result = cmd.ExecuteReader();
            return ReadResult(result, DateTimeOffset.UtcNow);
        }
        catch (SqlException ex) when (ex.Number is 18456 or 18452)
        {
            throw new Blocked("SQL_AUTHENTICATION");
        }
        catch (SqlException)
        {
            throw new Retry("SQL_READ_FAILED");
        }
    }
}
