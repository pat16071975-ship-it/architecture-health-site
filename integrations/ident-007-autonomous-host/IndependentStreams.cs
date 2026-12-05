// SOURCE-ONLY extension core. Existing financial Runner, Settings, Journal and
// Receiver remain byte-for-byte unchanged. No new stream is activated here.
using System.Security.Cryptography;

internal enum FlowStep { Idle, Progress }

// One task per independently authorized stream; synchronous SQL work in one
// worker cannot delay starting another. A failed worker cannot cancel siblings.
internal static class IndependentStreams
{
    internal static readonly TimeSpan AzPeriod=TimeSpan.FromHours(12);
    internal static readonly TimeSpan CrmPeriod=TimeSpan.FromMinutes(5);

    internal sealed record Worker(string Id,Func<CancellationToken,Task<FlowStep>> Tick,
        Action<string> Report);

    internal static bool Due(DateTimeOffset now,DateTimeOffset? previous,
        TimeSpan period,bool catchUp)
    {
        Guard.Require(period==AzPeriod || period==CrmPeriod,"STREAM_PERIOD");
        if(previous.HasValue)
            Guard.Require(previous.Value<=now.AddMinutes(5),"STREAM_CLOCK_REGRESSION");
        return catchUp || !previous.HasValue || now-previous.Value>=period;
    }

    // Exact clinic-local 03:00, 15:00 and 21:30 wall-clock slots.
    // After an offline period, a missed slot is caught up once; no drift or
    // duplicate send after its observed timestamp. CRM remains independent.
    // TimeZoneInfo originates from the existing trusted IDENT configuration.
    internal static DateTimeOffset LatestAzSlot(DateTimeOffset now, TimeZoneInfo zone)
    {
        DateTime local=TimeZoneInfo.ConvertTime(now,zone).DateTime;
        DateTime day=local.Date;
        DateTime slot=local.TimeOfDay>=new TimeSpan(21,30,0)?day.AddHours(21).AddMinutes(30):
                      local.Hour>=15?day.AddHours(15):
                      local.Hour>=3?day.AddHours(3):day.AddDays(-1).AddHours(21).AddMinutes(30);
        return new DateTimeOffset(slot,zone.GetUtcOffset(slot));
    }

    internal static bool DueAtAzSlot(DateTimeOffset now, DateTimeOffset? previous,
        TimeZoneInfo zone, bool catchUp=false)
    {
        if(previous.HasValue)
            Guard.Require(previous.Value<=now.AddMinutes(5),"STREAM_CLOCK_REGRESSION");
        return catchUp || !previous.HasValue || previous.Value<LatestAzSlot(now,zone);
    }

    private static void Report(Worker w,string code)
    {
        // Never allow a diagnostics callback to stop a different worker.
        try { w.Report(code); } catch { }
    }

    private static string SafeCode(string code,string fallback)=>System.Text.RegularExpressions.Regex.IsMatch(code,@"\A[A-Z0-9_]{1,100}\z")?code:fallback;
    private static async Task RunOne(Worker w,CancellationToken ct)
    {
        int backoff=30;
        try
        {
            while(!ct.IsCancellationRequested)
            {
                try
                {
                    var step=await w.Tick(ct).ConfigureAwait(false);
                    Report(w,step==FlowStep.Idle?"IDLE":"PROGRESS");
                    backoff=30;
                    await Task.Delay(TimeSpan.FromSeconds(step==FlowStep.Idle?15:1),ct)
                        .ConfigureAwait(false);
                }
                catch(Retry e)
                {
                    Report(w,SafeCode(e.Message,"RETRY"));
                    await Task.Delay(TimeSpan.FromSeconds(backoff),ct).ConfigureAwait(false);
                    backoff=Math.Min(900,backoff*2);
                }
                catch(Blocked e)
                {
                    Report(w,"BLOCKED_"+SafeCode(e.Message,"VALIDATION"));
                    await Task.Delay(Timeout.Infinite,ct).ConfigureAwait(false);
                }
                catch(OperationCanceledException) when(ct.IsCancellationRequested){throw;}
                catch(Exception)
                {
                    Report(w,"LOCAL_RUNTIME_FAILURE");
                    await Task.Delay(Timeout.Infinite,ct).ConfigureAwait(false);
                }
            }
        }
        catch(OperationCanceledException) when(ct.IsCancellationRequested){}
    }

    internal static Task Run(IReadOnlyList<Worker> workers,CancellationToken ct)
    {
        Guard.Require(workers.Count>0 && workers.Select(x=>Guard.Uuid(x.Id))
            .Distinct(StringComparer.Ordinal).Count()==workers.Count,"STREAM_ID_CONFLICT");
        return Task.WhenAll(workers.Select(w=>Task.Run(()=>RunOne(w,ct),CancellationToken.None)));
    }
}

// Storage and wire are bound to one AZ v2 stream. The extractor is a compiled,
// typed provider, not an arbitrary SQL/JSON response from a remote server.
// A complete logical snapshot must be extracted/materialized before delivery.
internal sealed class AzV2Cycle(
    AzV2Outbox outbox, IAzV2Receiver receiver,
    Func<AzV2Packet?,DateTimeOffset,bool> due,
    Func<long,DateTimeOffset,CancellationToken,Task<IReadOnlyList<byte[]>>> extract,
    Func<DateTimeOffset> clock)
{
    internal async Task<FlowStep> Tick(CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        if(outbox.HasPending)
        {
            outbox.VerifyRemote(await receiver.Status(ct).ConfigureAwait(false));
            byte[] raw=outbox.PendingBytes(clock());
            try
            {
                byte[] ack=await receiver.Send(raw,ct).ConfigureAwait(false);
                try { outbox.Ack(ack,clock()); }
                finally { CryptographicOperations.ZeroMemory(ack); }
            }
            finally { CryptographicOperations.ZeroMemory(raw); }
            return FlowStep.Progress;
        }
        if(!due(outbox.Last,clock()))return FlowStep.Idle;
        try{outbox.VerifyRemote(await receiver.Status(ct).ConfigureAwait(false));}
        catch(Retry){ct.ThrowIfCancellationRequested();}
        var parts=await extract(checked(outbox.LastSequence+1),clock(),ct).ConfigureAwait(false);
        try
        {
            ct.ThrowIfCancellationRequested();
            outbox.Append(parts,clock());
        }
        finally { foreach(var bytes in parts)CryptographicOperations.ZeroMemory(bytes); }
        return FlowStep.Progress;
    }
}
