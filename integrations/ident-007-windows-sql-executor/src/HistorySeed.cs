// IDENT-007-03 SOURCE-ONLY. No Windows service, filesystem write or transport.
// This is a candidate byte array only. Never reseed a provisioned IDENT-006C journal.
using System.Globalization;
using System.Security;
using System.Security.Cryptography;
using System.Text.Json;

internal sealed record HistoryIdentity(
    string OrganizationId, string SourceId, string StreamId, string SourceTimezone);

internal sealed record HistorySeedCandidate(
    byte[] RawPacket, string Sha256, DateOnly FirstDay, DateOnly CoveredToExclusive,
    long SourceRecords, bool IndependentlyVerified);

internal static class HistorySeed
{
    internal static void VerifyIdentity(HistoryIdentity ids)
    {
        Guard.Uuid(ids.OrganizationId);
        Guard.Uuid(ids.SourceId);
        Guard.Uuid(ids.StreamId);
        Guard.Require(ids.SourceId != ids.StreamId && ids.OrganizationId != ids.SourceId &&
            ids.OrganizationId != ids.StreamId, "IDENTITY_COLLISION");
        Guard.Require(ids.SourceTimezone == "Asia/Novosibirsk", "PILOT_TIMEZONE");
        _ = Guard.Zone(ids.SourceTimezone);
    }

    internal static (DateOnly Start, DateOnly End) FirstWindow(
        FirstDayEvidence first, HistoryIdentity ids, DateTimeOffset now)
    {
        VerifyIdentity(ids);
        Guard.Require(now.Offset == TimeSpan.Zero, "NOW_MUST_BE_UTC");
        Guard.Require(first.SourceRecords > 0 && first.ObservedAt.Offset == TimeSpan.Zero &&
            first.ObservedAt <= now.AddMinutes(5), "FIRST_DAY_OBSERVATION");
        DateOnly today = Guard.LocalDay(now, Guard.Zone(ids.SourceTimezone));
        DateOnly atFirstRead = Guard.LocalDay(first.ObservedAt, Guard.Zone(ids.SourceTimezone));
        Guard.Require(first.FirstDay <= today && first.FirstDay <= atFirstRead,
            "FIRST_DAY_IN_FUTURE");
        DateOnly end = first.FirstDay.AddDays(31);
        DateOnly until = today.AddDays(1);
        if (end > until) end = until;
        Guard.Require(end > first.FirstDay && end.DayNumber - first.FirstDay.DayNumber <= 31,
            "FIRST_DAY_WINDOW");
        return (first.FirstDay, end);
    }

    internal static HistorySeedCandidate Build(
        HistoryIdentity ids, FirstDayEvidence before, SqlReader.Result aggregate,
        FirstDayEvidence after, string batchId, DateTimeOffset now)
    {
        var (start, end) = FirstWindow(before, ids, now);
        Guard.Uuid(batchId);
        Guard.Require(after.FirstDay == before.FirstDay &&
            after.SourceRecords == before.SourceRecords && after.SourceRecords > 0,
            "FIRST_DATE_OR_COUNT_DRIFT");
        Guard.Require(aggregate.Precision is >= 1 and <= 38 &&
            aggregate.Scale >= 0 && aggregate.Scale <= aggregate.Precision,
            "SOURCE_DECIMAL_SCHEMA");

        DateTimeOffset started = Guard.Utc(aggregate.Started);
        DateTimeOffset finished = Guard.Utc(aggregate.Finished);
        Guard.Require(before.ObservedAt <= started && started <= finished &&
            finished <= after.ObservedAt && after.ObservedAt <= now.AddMinutes(5),
            "OBSERVATION_ORDER");
        Guard.Require(end <= Guard.LocalDay(finished, Guard.Zone(ids.SourceTimezone)).AddDays(1),
            "FUTURE_AGGREGATE_WINDOW");
        Guard.Require(aggregate.Rows is not null && aggregate.Rows.Count <= 31,
            "AGGREGATE_ROW_COUNT");

        var rawRows = new Dictionary<string, SqlReader.Row>(StringComparer.Ordinal);
        long totalRecords = 0;
        foreach (var row in aggregate.Rows)
        {
            DateOnly d = Guard.Date(row.date);
            Guard.Require(d >= start && d < end &&
                rawRows.TryAdd(row.date, row), "DUPLICATE_OR_INVALID_PAYMENT_DAY");
            Guard.Require(row.records_count >= 0 && row.records_count <= Guard.MaxSequence &&
                row.paying_patients >= 0 && row.paying_patients <= row.records_count,
                "AGGREGATE_COUNT");
            var positive = Guard.Money(row.positive_amount, aggregate.Scale);
            var negative = Guard.Money(row.negative_amount, aggregate.Scale);
            var net = Guard.Money(row.net_amount, aggregate.Scale);
            Guard.Require(positive >= 0 && negative <= 0 && positive + negative == net &&
                (row.paying_patients > 0) == (positive > 0) &&
                (row.records_count > 0 ||
                    (row.paying_patients == 0 && positive == 0 && negative == 0 && net == 0)),
                "AGGREGATE_MONEY_OR_PATIENT");
            totalRecords = checked(totalRecords + row.records_count);
        }
        Guard.Require(rawRows.TryGetValue(Guard.Day(start), out var opening) &&
            opening.records_count > 0, "EARLIEST_DAY_NOT_COLLECTED");
        Guard.Require(totalRecords <= before.SourceRecords, "AGGREGATE_GREATER_THAN_SOURCE");
        var rows = new List<SqlReader.Row>(end.DayNumber - start.DayNumber);
        for (var date = start; date < end; date = date.AddDays(1))
        {
            string key = Guard.Day(date);
            rows.Add(rawRows.Remove(key, out var row)
                ? row : new SqlReader.Row(key, 0, 0, "0", "0", "0"));
        }
        Guard.Require(rawRows.Count == 0, "AGGREGATE_EXTRA_DAY");

        // Match unchanged IDENT-006C Batch.Create's property names and financial
        // schema (source precision p, SQL SUM(decimal(p,s)) precision=38, scale s).
        byte[] raw = JsonSerializer.SerializeToUtf8Bytes(new
        {
            contract_version = 1, dataset = Guard.Dataset, scope = "whole_source_database",
            source_id = ids.SourceId, stream_id = ids.StreamId, batch_id = batchId, sequence = 1,
            source_timezone = ids.SourceTimezone, date_from = Guard.Day(start),
            date_to_exclusive = Guard.Day(end), query_started_at = aggregate.Started,
            observed_at = aggregate.Finished, coverage = "full_query_window_as_observed",
            query_sha256 = Guard.Query,
            schema = new {payment_precision = aggregate.Precision, payment_scale = aggregate.Scale},
            rows
        });
        try
        {
            Guard.Require(raw.Length is > 0 and <= Guard.MaxPayload, "SEED_SIZE");
            return new HistorySeedCandidate(raw, Guard.Hash(raw), start, end,
                before.SourceRecords, IndependentlyVerified: false);
        }
        catch
        {
            CryptographicOperations.ZeroMemory(raw);
            throw;
        }
    }

    internal static HistorySeedCandidate CaptureWindows(
        HistoryIdentity ids, SqlReader.Config cfg, SecureString password,
        string batchId, CancellationToken ct)
    {
        // NO command-line entry point. This routine requires an external,
        // separately authorized protected Windows service to invoke it.
        VerifyIdentity(ids);
        Guard.Require(cfg.Database == "PZ" && cfg.QuerySha256 == Guard.Query,
            "SOURCE_BINDING");
        Guard.Require(password.IsReadOnly() && password.Length > 0,
            "CREDENTIAL_REQUIRED");
        ct.ThrowIfCancellationRequested();
        FirstDayEvidence before = FirstDateReader.Read(cfg, password, ct);
        var (start, end) = FirstWindow(before, ids, DateTimeOffset.UtcNow);
        // Existing IDENT-006C SqlReader.Collect performs its own original guard,
        // schema, pinned DER validation and fixed payments_daily_v1 query.
        var window = cfg with { DateFrom = Guard.Day(start), DateToExclusive = Guard.Day(end) };
        SqlReader.Result totals = SqlReader.Collect(window, password, ct);
        ct.ThrowIfCancellationRequested();
        FirstDayEvidence after = FirstDateReader.Read(cfg, password, ct);
        ct.ThrowIfCancellationRequested();
        return Build(ids, before, totals, after, batchId, DateTimeOffset.UtcNow);
    }
}
