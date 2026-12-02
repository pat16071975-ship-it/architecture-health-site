// IDENT-007-04 SOURCE-ONLY: composition of the independently audited first-date
// Windows SQL executor and ORIGINAL, unchanged IDENT-006C provisioning,
// DPAPI-protected Journal, Cycle, Receiver, and bounded SQL collector.
// Library only: NO CLI, no SCM registration/start, no installer or live endpoint.
using System.Security;
using System.Security.Cryptography;
using System.Text;
using Microsoft.Data.SqlClient;

internal static class HistoryQueueBridge
{
    // This first phase deliberately produces unpersisted bytes under the
    // restricted SQL-service identity. NO files, tokens, HTTP, or queue writes.
    // The safe identity-crossing handoff to an admin-only provisioner is NOT
    // implemented: never send seed/password via an open file, command line,
    // message, env var, unencrypted socket, or chat. Physical activation STOP.
    internal static byte[] CollectHistoricalSeed(
        HistoricalSqlExecutor.Identity identity, SqlReader.Config source,
        SecureString sqlPassword, CancellationToken cancellation)
    {
        identity.Validate();
        Guard.Require(source.Database == "PZ" &&
                      source.QuerySha256 == Guard.Query, "HISTORY_SQL_SOURCE_BINDING");
        return HistoricalSqlExecutor.Execute(identity, source, sqlPassword, cancellation);
    }

    // Exact 006C initial package binding, in memory only. Provision.MakeConfig
    // is reused unchanged: it binds the first packet hash and source/stream
    // to the private config and eventual DPAPI entropy. No write here.
    internal sealed record BootstrapCandidate(byte[] Config, byte[] Seed,
                                              string Source, string Stream);
    internal static BootstrapCandidate ValidateFreshBootstrap(
        HistoricalSqlExecutor.Identity identity, byte[] auditedTemplate,
        byte[] firstPacket, byte[] token, DateTimeOffset now)
    {
        identity.Validate();
        Guard.Require(firstPacket is {Length: > 0 and <= Guard.MaxPayload} &&
                      token is {Length: 64} &&
                      token.All(c => c is >= (byte)'0' and <= (byte)'9'
                                         or >= (byte)'a' and <= (byte)'f'),
                      "BOOTSTRAP_INPUT");
        byte[] cfgBytes = Provision.MakeConfig(auditedTemplate, firstPacket, token);
        var cfg = Settings.Read(cfgBytes);
        RequireIdentity(identity, cfg);
        var packet = Batch.Read(firstPacket, cfg, now);
        Guard.Require(packet.Sequence == 1 &&
                      packet.Digest == cfg.SeedDigest &&
                      packet.From <= packet.End &&
                      Guard.Hash(firstPacket) == cfg.SeedDigest,
                      "BOOTSTRAP_FIRST_PACKET");
        return new BootstrapCandidate(cfgBytes, firstPacket, cfg.Source, cfg.Stream);
    }

    // Admin-only, explicit and irreversible if not clean: ORIGINAL Provision.Write
    // checks all existing protected paths and an empty journal, verifies certificate,
    // then DPAPI-encrypts the secrets and publishes the first packet atomically.
    // Caller must already provide a trusted in-memory seed by a separately audited
    // identity-bound handoff. No new handoff or installer is authorized here.
    internal static Settings ProvisionOnlyOnFreshProtectedLayout(
        HistoricalSqlExecutor.Identity identity, BootstrapCandidate candidate,
        byte[] derCertificate, SecureString password, byte[] token,
        DateTimeOffset now)
    {
        PrivateStore.AssertAdmin();
        var checkedCandidate = candidate ?? throw new Blocked("BOOTSTRAP_CANDIDATE_REQUIRED");
        var cfg = Settings.Read(checkedCandidate.Config);
        RequireIdentity(identity, cfg);
        var packet = Batch.Read(checkedCandidate.Seed, cfg, now);
        Guard.Require(packet.Sequence == 1 && packet.Digest == cfg.SeedDigest,
                      "BOOTSTRAP_FIRST_PACKET");
        Guard.Require(token is {Length: 64} &&
                      CryptographicOperations.FixedTimeEquals(
                          SHA256.HashData(token),
                          Convert.FromHexString(cfg.TokenHash)),
                      "BOOTSTRAP_TOKEN_BINDING");
        // ORIGINAL implementation refuses a preexisting config, DPAPI secret,
        // journal or partial install; never overwrite/reseed an active sender.
        return Provision.Write(checkedCandidate.Config, checkedCandidate.Seed,
                               derCertificate, password, token);
    }

    internal static void RequireIdentity(
        HistoricalSqlExecutor.Identity expected, Settings cfg)
    {
        expected.Validate();
        Guard.Require(cfg.Organization == expected.Organization &&
                      cfg.Source == expected.Source &&
                      cfg.Stream == expected.Stream &&
                      cfg.ZoneName == expected.ZoneName &&
                      cfg.Database == "PZ" &&
                      cfg.Source != cfg.Stream,
                      "BOOTSTRAP_OR_SENDER_IDENTITY_MISMATCH");
    }

    // Exactly the ORIGINAL Cycle, not a duplicate implementation of ACK or
    // journaling. Journal itself checks first-seed hash, packet and ACK chain.
    // The same scope must be bound before allowing HTTPS or SQL collection.
    internal static Cycle BindExistingCycle(
        HistoricalSqlExecutor.Identity expected, Settings cfg, Journal journal,
        IReceiver remote, Func<DateOnly, DateOnly, CancellationToken, byte[]> collect,
        Func<DateTimeOffset> clock)
    {
        RequireIdentity(expected, cfg);
        var safeJournal = journal ?? throw new Blocked("HISTORY_JOURNAL_NOT_PROVISIONED");
        var safeRemote = remote ?? throw new Blocked("HISTORY_REMOTE_REQUIRED");
        var safeCollect = collect ?? throw new Blocked("HISTORY_COLLECTOR_REQUIRED");
        var safeClock = clock ?? throw new Blocked("HISTORY_CLOCK_REQUIRED");
        Guard.Require(safeJournal.LastSequence >= 1 &&
                      safeJournal.Start <= safeJournal.CoveredEnd,
                      "HISTORY_JOURNAL_NOT_PROVISIONED");
        return new Cycle(cfg, safeJournal, safeRemote, safeCollect, safeClock);
    }

    // Source-only component for eventual protected SCM service wiring.
    // Does NOT register a service; uses original immutable DPAPI journal/ACK
    // and original fixed-query SQL reader for all subsequent historical chunks.
    internal static DeliverySession OpenProtectedSender(
        HistoricalSqlExecutor.Identity expected)
    {
        PrivateStore.AssertService();
        PrivateStore.VerifyLayout();
        string lockPath = Path.Combine(PrivateStore.State, "service.lock");
        if(File.Exists(lockPath))
            PrivateStore.AssertAcl(new FileInfo(lockPath), true);
        FileStream? runLock = null;
        Receiver? receiver = null;
        try
        {
            // Prevent a second producer: original AzIdent006C Runner uses
            // this same exclusive lock for the entire service lifetime.
            runLock = PrivateStore.OpenLock(lockPath);
            byte[] config = PrivateStore.Read(PrivateStore.ConfigPath, 8192, false);
            var cfg = Settings.Read(config);
            RequireIdentity(expected, cfg);
            Provision.VerifyPin(PrivateStore.Read(PrivateStore.Pin, 65536, false), cfg);
            var journal = new Journal(cfg, PrivateStore.JournalDir,
                                      DateTimeOffset.UtcNow);
            receiver = new Receiver(cfg);
            byte[] Collect(DateOnly from, DateOnly end, CancellationToken ct)
            {
                ct.ThrowIfCancellationRequested();
                using var password = Dpapi.ReadPassword(cfg);
                var sql = new SqlReader.Config(cfg.Host, cfg.Port, cfg.Database, cfg.User,
                    PrivateStore.Pin, cfg.PinHash,
                    Guard.Day(from), Guard.Day(end), Guard.Query);
                try
                {
                    var snapshot = SqlReader.Collect(sql, password, ct);
                    return Batch.Create(cfg, journal.LastSequence + 1,
                                        from, end, snapshot);
                }
                catch(SqlException e) when(e.Number is 18456 or 18452)
                {throw new Blocked("HISTORY_SQL_AUTHENTICATION");}
                catch(SqlException){throw new Retry("HISTORY_SQL_CONNECTION_OR_QUERY");}
            }
            var cycle = BindExistingCycle(expected, cfg, journal, receiver,
                                          Collect, () => DateTimeOffset.UtcNow);
            return new DeliverySession(cfg, config, runLock, receiver, cycle);
        }
        catch
        {
            receiver?.Dispose();
            runLock?.Dispose();
            throw;
        }
    }

    internal sealed class DeliverySession : IDisposable
    {
        private readonly Settings cfg;
        private readonly byte[] originalConfig;
        private readonly FileStream exclusiveLock;
        private readonly Receiver receiver;
        private readonly Cycle cycle;
        private bool disposed;

        internal DeliverySession(Settings settings, byte[] configBytes,
            FileStream lockHandle, Receiver remote, Cycle originalCycle)
        {
            cfg = settings;
            originalConfig = configBytes;
            exclusiveLock = lockHandle;
            receiver = remote;
            cycle = originalCycle;
        }

        internal async Task<string> TickAsync(CancellationToken cancellation)
        {
            Guard.Require(!disposed, "DELIVERY_CLOSED");
            cancellation.ThrowIfCancellationRequested();
            PrivateStore.VerifyLayout();
            byte[] current = PrivateStore.Read(PrivateStore.ConfigPath, 8192, false);
            try
            {
                Guard.Require(CryptographicOperations.FixedTimeEquals(
                    cfg.Binding, SHA256.HashData(current)) &&
                    CryptographicOperations.FixedTimeEquals(originalConfig, current),
                    "DELIVERY_CONFIG_CHANGED");
            }
            finally{CryptographicOperations.ZeroMemory(current);}
            // Exactly original Cycle.Tick: pending before new collection,
            // durable packet before POST, exact ACK before sequence advance,
            // bounded catchup/rolling window, prefix/replay protection.
            return await cycle.Tick(cancellation).ConfigureAwait(false);
        }

        internal async Task RunUntilCancelledAsync(CancellationToken cancellation)
        {
            int backoff = 30;
            try
            {
                while(!cancellation.IsCancellationRequested)
                {
                    try
                    {
                        var result = await TickAsync(cancellation).ConfigureAwait(false);
                        backoff = 30;
                        await Task.Delay(TimeSpan.FromSeconds(result == "IDLE" ? 30 : 1),
                                         cancellation).ConfigureAwait(false);
                    }
                    catch(Retry)
                    {
                        // Only transient SQL/HTTP errors get bounded backoff.
                        // A permanent Blocked error stops this producer.
                        await Task.Delay(TimeSpan.FromSeconds(backoff),
                                         cancellation).ConfigureAwait(false);
                        backoff = Math.Min(900, backoff * 2);
                    }
                }
            }
            catch(OperationCanceledException) when(cancellation.IsCancellationRequested){}
        }

        public void Dispose()
        {
            if(disposed)return;
            disposed = true;
            receiver.Dispose();
            exclusiveLock.Dispose();
            CryptographicOperations.ZeroMemory(originalConfig);
        }
    }
}
