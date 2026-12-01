# IDENT-007-03 — protected Windows SQL executor (SOURCE-ONLY, no install)

This separate .NET 10 win-x64 **library** is a candidate for the autonomous
IDENT → HTTPS → AZ BAZE pipeline. It contains NO \`Main\`, service installer,
automatic scheduler, HTTP listener, Azure/OpenAI tunnel or external interface.
There is no SQL access or machine configuration in synthetic CI.
It is **not deployed** to EX-18-4 and does not modify existing
\`AzIdentResearch\`, \`AzIdent006C\`, any production database or report.

## Implemented code

- \`HistoricalSqlExecutor.Execute(identity, sqlConfig, SecureString password, CancellationToken)\`
  is an internal library method. It refuses non-Windows/non-x64 and non
  \`NT SERVICE\AzIdent006C\` service identities, verifies canonical organization,
  source, stream and fixed pilot timezone, PZ database, immutable SQL query
  SHA, pinned valid DER certificate and hash before connecting. It accepts
  credentials only as a **read-only SecureString** from a future authorized
  service adapter; never reads any secret from the environment, command line,
  file or network. A later provisioned caller must enforce existing DPAPI,
  ACLs, source selection, exclusive journal and private store boundaries.
- Uses \`Microsoft.Data.SqlClient 7.1.2\`, exact original
  \`SqlReader.cs\` and \`Contract.cs\` linked unchanged, locked NuGet 7.1.2
  graph, \`Encrypt=Mandatory\`, \`TrustServerCertificate=false\`, exact
  \`ServerCertificate=server.cer\`, \`ConnectRetryCount=0\`, \`Pooling=false\`,
  \`ApplicationIntent=ReadOnly\`, fixed DNS/port, bounded timeouts. Pinned
  DER is locked for the whole connection. No SQL certificate enrollment or
  insecure fallback.
- Before first SQL data query checks the **original** eight read-only account
  guards from exact \`guard_readonly.sql\`, the PZ database and SELECT rights,
  and the exact non-null \`DatePayment, ID_Patients, Payment\` schema from
  original \`payments_daily_v1_schema.sql\`. All original SQL blobs are
  pinned in CI, embedded as immutable resources. Future release must pin
  exact hashes/manifests as well.
- In the same single guarded SQL connection:
  \`SELECT MIN(DatePayment), COUNT_BIG(*)\` using the immutable first-date
  SQL from independently audited IDENT-007-02, original parameterized
  \`payments_daily_v1\` for the first 1–31 days, then first-date SQL again.
  NO SQL write commands and NO arbitrary SQL text. Uses only fixed exact
  embedded resources, never interpolates user or server-provided SQL text.
- The collection result is validated against exact date windows, typed
  result row/column counts, money \`decimal(38,s)\`, patient counts,
  strict day ordering and bounds. Before/after earliest date/count must match.
  A completed query can fill missing calendar days with explicit zero rows,
  but missing first payment day or inconsistent data is STOP.
- \`BuildSeed\` returns the **original IDENT-006C \`payments_daily_v1\`**
  envelope with \`sequence=1\`, source/stream UUID, exact SQL SHA and
  original source \`payment_precision=p\`, \`payment_scale=s\` while allowing
  SUM totals up to \`decimal(38,s)\`. The seed exists ONLY IN MEMORY.
  No token, DPAPI, journaling, network, file write or receiver interaction.
- The same-session before/after record count and first-day checks are
  **NOT a consistent transactional snapshot**. The executor intentionally
  does not take locking/serializable SQL transactions or alter IDENT.
  Updates preserving count and minimum date may go unnoticed; full historical
  source reconciliation and correction/backfill remain separate.

## Synthetic CI

\`tests/HistoryTests.cs\` is a separate **synthetic-only** Windows executable.
It never calls \`Execute\`; it verifies the first-date query fingerprint,
typed positive/NULL/duplicate/multiple-result cases, PZ source binding,
time ordering, missing/out-of-window/duplicate days, integer and patient
counts, \`decimal(38,s)\` positive extreme and overflow, and original
\`Batch.Read\` compatibility with generated seed. CI also reruns the
independently audited Python seed and finance view regression tests.

The build runs on GitHub Actions \`windows-2025\` with SDK \`10.0.404\`,
\`--locked-mode\`, hashes the two original audit source blobs and three
original SQL blobs, verifies the source-only delta and fails on restore,
build, or synthetic test failures. Compiled output is **not packaged or
installed**. No real query, key, patient or payment is present.

## Future steps — NOT authorized by this source-only stage

1. Independent READ-ONLY audit of this Draft PR's exact HEAD/TREE,
   source and tests.
2. Separately approved source-only Windows service adapter with guarded
   DPAPI provisioning, fresh/unprovisioned stream, full history loop and
   crash-safe send/ACK integration to existing IDENT-006C sender,
   including exact source identity, source permission, and rollback.
3. Independently audited receiver installation and real HTTPS path without
   VPN, with authorized Physical EX-18-4 read-only preflight and staged
   release only after the owner's separate permission.
4. Financial reconciliation against original IDENT for historical dates
   (including corrections older than lookback), then separate AZ BAZE
   browser-permission/UI approval and CRM patient/appointment contract.

**Hard STOP:** no MERGE, DEPLOY, SQL, nginx, service starts, installer,
Production, data import or modification to IDENT, IDENT-006A/C,
the audited first-date query, AZ BAZE, MD Control or CRM.
