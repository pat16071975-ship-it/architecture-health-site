# IDENT-007-04 — SOURCE-ONLY composition of historical SQL → protected IDENT-006C queue

**Goal:** make the independently audited \`HistoricalSqlExecutor\` (IDENT-007-03)
and the existing, separately audited IDENT-006C Windows sender work through the
**same exact source/stream identity**, seed contract, encrypted journal, strictly
ordered ACKs and outbound HTTPS receiver. This is a new library, not a deployment
or a new Windows service registration. **No OpenAI Tunnel, MCP, Amnezia or VPN** is
required by the business design.

## SOURCE-only scope

All existing originals are **unchanged** and *linked as actual compiled sources*:
\`integrations/ident-006-sender/src/{Contract,SqlReader,PrivateStore,Journal,Receiver,Program}.cs\`,
\`integrations/ident-007-03-windows-executor/HistoricalSqlExecutor.cs\`,
original \`guard_readonly.sql\`, \`payments_daily_v1_schema.sql\`,
\`payments_daily_v1.sql\` and independently approved \`first_payment_day.sql\`.
Windows CI also pins their exact Git blobs. The two copied lockfiles are from
the independently tested \`Microsoft.Data.SqlClient 7.1.2\` dependency graph;
.NET SDK is pinned \`10.0.404\` (\`net10.0-windows\`, \`win-x64\`).

### Interfaces and actual links

1. **Service-side source preparation:**
   \`HistoryQueueBridge.CollectHistoricalSeed(identity, sql, readOnlyPassword, ct)\`
   calls the original IDENT-007-03 \`HistoricalSqlExecutor.Execute\`. The latter
   requires the dedicated virtual service identity, pinned TLS DER, all original
   SQL READ-ONLY guards, exact SQL fingerprints, fixed PZ and full type/schema
   checks. It builds the first packet **only in memory** and freezes
   \`ReadWindow\` before collecting the days.
2. **Admin-only first seed validation/provisioning:**
   \`ValidateFreshBootstrap\` invokes unmodified IDENT-006C
   \`Provision.MakeConfig\`, \`Settings.Read\` and \`Batch.Read\` to bind
   organization, source, stream, zone, SQL database, token verifier and
   \`initial_batch_sha256\`. \`ProvisionOnlyOnFreshProtectedLayout\` delegates
   exclusively to original \`Provision.Write\`: its clean-layout/no-old-files
   requirements, exact certificate pin, DPAPI encryption, immutable
   \`Journal.Seed\` and final config marker remain mandatory. No overwrite or
   re-seed of an already provisioned 006C stream is permitted.
3. **Service-side existing protected sender:**
   \`OpenProtectedSender\` requires \`NT SERVICE\AzIdent006C\`, verifies
   existing protected layout, source/stream and SQL/zone scope, and takes the
   **same exclusive \`service.lock\`** as original \`Runner.Run\`; concurrent
   producers are rejected. Opens ORIGINAL DPAPI \`Journal\`, authenticated
   \`Receiver\` and ORIGINAL \`Cycle\`, with original pinned/parameterized
   \`SqlReader.Collect\` as callback and \`Batch.Create\` preserving journal
   sequence. \`DeliverySession.TickAsync\` rechecks protected config hash and
   ACL before every operation. \`RunUntilCancelledAsync\` respects
   transient backoff (30...900 seconds), STOP on \`Blocked\` and cancellation.
4. **No reimplementation** of journal packet format, ACK, replay, hashing,
   encryption, queue progression, offline buffer or remote prefix guard. The
   original \`Cycle\` persists a packet before sending, never collects a new
   SQL window while pending, retries the *same* bytes on lost ACK, and only
   advances after a verified durable ACK.

### Synthetic integration proof

On **disposable GitHub-hosted Windows runner only**, test harness creates a
**disabled, never-started** dummy \`AzIdent006C\` SCM identity for NT SERVICE SID
resolution, an isolated test-only protected NTFS ACL directory under
\`RUNNER_TEMP\`, then deletes the entire fixture and dummy entry. There is no
install, stage, service start, real endpoint or database on EX-18-4.

The test executable compiles original IDENT-006C \`PrivateStore\`/\`Dpapi\`,
\`Journal\`/\`Cycle\`/\`Receiver\` and original \`Program\`, plus audited
IDENT-007-03 and new bridge code. It builds a synthetic historical first packet,
verifies exact IDENT-006C \`Batch.Read\`, encrypts the seed via original
\`Journal.Seed\`, simulates lost-ACK-after-remote-commit, restart and byte-exact
resend, receiver rollback/ahead, offline buffering of one pending packet,
contiguous 31-day catchup, restored journal ACK, source/tenant mismatch and
token/seed hash protections. Fake \`IReceiver\` never uses HTTP; no SQL is run.

The lab runs as CI admin, not as the production service. Because CI-created
synthetic packet/ACK files have the admin test process owner instead of a
service SID, test-only code normalizes owners **of its own isolated fixture**
before restart. This is not a production repair facility or proof of a real
service identity's privileges. Service identity/ACL and real remote HTTPS
acceptance remain separate physical gates.

## Critical missing gate — safe service ↔ admin bootstrap handoff

The historical SQL executor is intentionally limited to the dedicated
\`NT SERVICE\AzIdent006C\` identity. However the unchanged original
\`Provision.Write\` requires an **elevated administrator** and needs the
complete seed as an input to bind its final DPAPI password/token.

This source-only bridge implements the TWO validated halves but **does not**
silently invent an unsafe transfer between them. There is **no authorization
and no implementation yet** for a protected, authenticated cross-identity
handoff of the initial packet and credentials, service installer/bootstrap
or initial replay. A plaintext JSON file, manual SQL export, shared directory,
HTTP upload, chatbot or console transfer of live finance/credentials would
violate the owner's automation and privacy requirements.

Before declaring an autonomous ready-to-install bridge, a separate SOURCE-ONLY
guarded provisioning/handoff plan with durable encrypted staging, ACLs,
fail-closed recovery, exact receipt and Windows negative tests must be audited,
followed by **separate physical release authorization**. Without this,
\`CollectHistoricalSeed\` and \`ProvisionOnlyOnFreshProtectedLayout\`
cannot safely form a live end-to-end startup by themselves.

## Additional limits

- Existing installed \`AzIdentResearch\`/OpenAI Tunnel stays stopped/untouched;
  no service registration/start or changes to EX-18-4.
- The implemented \`DeliverySession\` is a library, not wired to the installed
  \`AzIdent006C\` SCM entry point. Production must separately authorize a
  guarded release that chooses the runtime entry point/host. The existing
  \`Runner.Run\` is untouched and already implements scheduled catch-up *after*
  protected first-seed provisioning; the new bridge must not run concurrently.
- The first-date before/after observations remain **not an atomic SQL snapshot**.
  Corrections older than rolling lookback are not automatically discovered.
  Automatic full-history physical readback, SQL provenance, payer/advance/refund
  semantics, and financial reconciliation are pending.
- IDENT \`PaymentsIn\` is not automatically cash, clinical earned revenue,
  patient-level records, specialist revenue, ZTL payment or profit.
- AZ BAZE shadow receiver, browser finance permissions, existing reports,
  CRM, MD Control and SQL permissions remain unchanged. No patient-level data.
- Real HTTPS/SQL or DPAPI credentials, tokens, private keys, live data,
  production user accounts, \`MERGE\`, \`DEPLOY\`, \`nginx\`, \`SQL\` updates,
  service operations or any physical installation are forbidden in this PR.

**Next action:** independent READ-ONLY SOURCE-ONLY audit of this exact Draft PR.
