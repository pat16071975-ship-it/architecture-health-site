# IDENT-007-03 — protected Windows SQL executor (SOURCE-ONLY)

**Goal:** prepare the missing Windows read-only execution stage for the autonomous data path \`IDENT PZ → EX-18-4 → encrypted/authenticated HTTPS receiver → AZ BAZE shadow\`, **without** OpenAI Tunnel, ChatGPT, Amnezia or a browser operator. This package contains a callable **class library** and a disposable CI-only test executable. No Windows Service, interactive CLI, installer, backend HTTP endpoint, autorun, physical query, token, provisioning, persisted first packet, CRM import or Production release is included.

## Scope of authorized source development

Independent predecessor: PR #291 \`IDENT-007-02-01 MEDIUM — INDEPENDENT PASS/CLOSE SOURCE-ONLY\`, exact HEAD \`acf9209024039c727495e4ed351f82a59525e0ec\`, TREE \`c36be98e0288dda3bf3eca8cedd945e50104c9ce\`. Its first-date SQL resource, Python candidate and tests are **unchanged**.

This PR adds **only** the \`integrations/ident-007-windows-sql-executor/\` directory and one GitHub Actions workflow. The following are compiled directly from their original audited path, not copied/modified:
- \`integrations/ident-006-sender/src/Contract.cs\`;
- \`integrations/ident-006-sender/src/SqlReader.cs\`;
- \`integrations/ident-006-sender/sql/guard_readonly.sql\`;
- \`integrations/ident-006-sender/sql/payments_daily_v1_schema.sql\`;
- \`integrations/ident-006-sender/sql/payments_daily_v1.sql\`;
- \`integrations/ident-007-historical-seed/first_payment_day.sql\`.

The complete new \`packages.lock.json\` files are identical Git blobs to the original independently-audited IDENT-006C SqlClient 7.1.2 lock, with pinned .NET 10.0.404 SDK in CI. There is NO dependency on ModelContextProtocol, OpenAI, cloud tunneling, browser cookies, patient-level data or executable remote instructions.

## Security / source proof

\`src/FirstDateReader.cs\` contains a new fixed \`MIN(DatePayment)\` + \`COUNT_BIG(*)\` reader only. The SQL resource is the previously independently approved IDENT-007-02 original: SHA256 \`7e018289a329cb19f877a9d58378c055992d1fe41b2667896fff8228eefbec37\`. All 4 linked SQL resources have immutable runtime SHA-256 checks before connecting.

- Windows x64 only, \`PZ\` only, explicit source host/port, TLS \`Encrypt=Mandatory\`, \`TrustServerCertificate=false\`, exact previously approved DER \`ServerCertificate\` with SHA-256 and validity checked and opened with a lock; no TOFU, alternate address, TLS downgrade, proxy, fallback or publish of SQL TCP port.
- Caller supplies its existing protected, read-only \`SecureString\` credential. There is no password CLI, environment lookup, secret debug logging or raw token. A future host must enforce independent Windows service identity/NTFS/DPAPI protections; this pure library cannot establish those on its own.
- First SQL connection performs the same original \`DB_NAME\`, SELECT permission, eight audited \`guard_readonly.sql\` assertions, and non-null original column schema check before the fixed first-day query. Exactly one result row/two typed columns, non-NULL date, positive \`COUNT_BIG\`, strictly one result set. Empty or malformed history **STOP**, never silently substitute zero or today's date.
- \`HistorySeed.CaptureWindows\` brackets the original audited \`SqlReader.Collect\` (which independently repeats the original pinned TLS and all guards) between **two** first-day reads. The sample first-day/count must agree before/after, with exact UTC observation ordering. There is no arbitrary SQL invocation, data-write command or exposed HTTP listener.
- \`HistorySeed.Build\` checks source/stream UUID and source-local day, <=31 days, first actual day present, duplicate/out-of-window rows, decimal arithmetic with original **\`SUM(decimal(p,s)) → decimal(38,s)\`** precision rules, counts, no extra rows, and creates the source-compatible sequence-1 \`payments_daily_v1\` packet in memory only. Missing dates are filled with zeros **only after a complete, successful** original SQL query. Hashing and all metadata follow the exact original sender/receiver schema. Candidate returns \`IndependentlyVerified=false\` deliberately.
- Test program compiles the product and **exact** IDENT-006C source files; it tests resource SHA, SqlClient builder TLS, a synthetic \`DataTableReader\` with malformed/extra results, and calls the original \`Batch.Read\` on generated packet bytes. No SQL connection in CI; test program only starts on Windows GitHub Actions with the dedicated branch and no real configuration.

## Known limits / next source work

1. These SOURCE-ONLY classes are internal and have no runnable production entry point. The existing \`AzIdentResearch\` service is a separate, stopped OpenAI-tunnel research component: DO NOT install this library there or overwrite its DPAPI data. A separately audited \`AzIdent006C\` protected service package and a new authorized, unprovisioned stream will be needed. No automatic seed generation or transmission is occurring on EX-18-4.
2. Multiple short SQL SELECTs **do not create a transactionally consistent source snapshot**: unchanged first day and \`COUNT_BIG\` before/after cannot detect every concurrent UPDATE or offsetting INSERT/DELETE. Enabling SQL Snapshot Isolation or making schema/index changes in IDENT is explicitly forbidden; source reconciliation and safe snapshot acceptance require separate approval and design.
3. No Windows test uses the real IDENT SQL connection, actual DPAPI identity/ACL or actual certificate. CI validates build/static shape and synthetic behavior only. Real authorization, server pin, privilege checks, SQL load and reliable catch-up must be separately witnessed on EX-18-4.
4. IDENT-006C sender cannot insert periods older than an existing immutable first packet. This candidate may only start **a new separately approved stream**. It does NOT rebind source IDs, import into current AZ BAZE reports, compare to prior Excel, or alter financial formulas. Existing \`payments_daily_v1\` amounts are not automatically clinic cash, earned service revenue, ZTL, net profit or patient-level reporting.
5. The associated Python candidate \`history_seed.py\` remains the independently audited SOURCE-ONLY historical proof. Windows candidate is an alternative typed implementation for eventual integration, **not an authorization to replace existing approved contracts**.
6. No networked first-day read, service start, SQL permission/connection changes, new credentials, MERGE/DEPLOY, nginx, database, CRM, MD Control or AZ BAZE changes have been performed.

## Independent audit target

Check EXACT NEW HEAD/TREE and only the nine new files (2 C# sources, 2 csproj, 2 exact locks, 1 Windows test, this README and 1 workflow). Verify four embedded resources use exact original Git blobs and SHA256, first-date SQL guard and PZ restriction, exact certificate pin, cancellation and credential boundaries, SQL SELECT-only and compatibility of the generated first packet with original \`Batch.Read\` and independently approved \`history_seed.py\`. Check timestamp and money/record safeguards, no unproved transactional guarantees, negative Windows tests, fail-closed handling and no accidental physical access.

Return independent \`PASS/CLOSE SOURCE-ONLY\` or \`RETURN\` with severity/file/lines. PR must stay Draft/OPEN/UNMERGED. Physical stages require separate direct owner authorization.
