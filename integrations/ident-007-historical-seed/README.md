# IDENT-007-02 — first payment day and immutable historical batch-1 (SOURCE-ONLY)

## Purpose

This **separate source-only candidate** prepares one first-date SQL profile and the exact batch-1 contract for the autonomous clinic IDENT → AZ BAZE finance path. It requires **neither OpenAI Tunnel, ChatGPT, Amnezia nor any VPN** for eventual transport, and it does not modify the source IDENT database.

**No physical deployment, real SQL, EX-18-4 service or HTTPS call occurs in this PR. No new patient data.** The current installed \`AzIdentResearch\`/OpenAI Tunnel stays stopped/untouched. This is not a switch to an active AZ BAZE report or commercial MD Control.

## Boundary: independently audited predecessor remains exact and unchanged

- Independent audit: \`IDENT-007-01 MEDIUM — PASS/CLOSE SOURCE-ONLY\`, PR #289 at HEAD \`eba34fd71c25968a65eee0d73db826a1ed0f0df7\`, TREE \`27bb82c96fa0f089a59e586882c395dbf4e9ef51\`, SOURCE-only 20/20 synthetic PASS.
- Existing \`integrations/ident-006-sender/\` (IDENT-006C Windows), \`integrations/ident-006-receiver/\` (IDENT-006A Linux) and ALL original \`payments_daily_v1.sql\` files are immutable in this change.
- The standalone shadow finance view \`integrations/ident-007-autonomous-finance/\` and existing AZ BAZE reports, accounting and CRM routes are immutable.

## Fixed first-payment day query

\`first_payment_day.sql\` is one exact SQL Server 2014-compatible **SELECT** of \`MIN(DatePayment)\` and \`COUNT_BIG(*)\` from \`dbo.PaymentsIn\`, with SHA-256 \`7e018289a329cb19f877a9d58378c055992d1fe41b2667896fff8228eefbec37\`. There is no \`NOLOCK\`, SQL DDL, DML, dynamic SQL, stored-proc execution, changing permissions or CDC. The query contains **no patient-level rows or money values**, only the earliest day and total payment-record count.

The \`history_seed.py\` Python adapter **does not execute** that query. It only returns its immutable bytes to a trusted caller and validates typed result rows. The future *separately approved*, Windows-restricted SQL executor MUST:

1. Verify the previously approved exact DER pinned certificate, hostname/server endpoint, certificate validity, \`Encrypt=Mandatory\`, \`TrustServerCertificate=false\`, dedicated read-only SQL login, \`DB_NAME() = PZ\`, all eight IDENT-006C permission guard assertions and the exact non-null \`DatePayment\` schema.
2. Execute only the SHA-pinned query with a bounded SQL timeout, strict columns/types, exactly one row and one result set. Feed raw date \`YYYY-MM-DD\` (or NULL if no payments) and typed \`COUNT_BIG\` into \`evidence_from_typed_sql_row\`. No interactive SQL text, remote parameters, new SQL rights, fallback to insecure TLS or server-wide queries.
3. Collect the first \`[earliest_date, earliest_date + 31 days)\` (capped to source-local today+1) using the unmodified audited \`payments_daily_v1\` source query. Obtain independent first-date observations **before and after** collection, both from the same authorized source.
4. Only if first date, whole-table record count, source binding and times are consistent, \`create_historical_seed\` produces exact \`payments_daily_v1\` sequence=1 bytes with the original query SHA \`277cc67cb4c0369f7f3461ae5d8c50ac0443c3342cb44a81625cf701c52e443f\`. Missing calendar days become explicit zero rows, **only after a successful complete original SQL query**. The first day must have at least one source payment record. Empty/NULL earliest proof is STOP, not a fictional zero-amount history.
5. The seed is a **candidate in memory**. No filesystem write, new stream creation, original stream overwrite, DPAPI re-key, journal tampering, network transfer or Windows service start happens here. A later independently audited installer must ensure a completely new unprovisioned stream, protected paths, token handling, machine service identity, legal data boundaries and an audited initial packet \`Provision.Write\` before enabling IDENT-006C. Source/stream UUIDs and the one-time random batch UUID belong to that later controlled step.

### Data semantics / concurrency limitations

\`dbo.PaymentsIn\` records are not automatically clinical earned revenue, paid services, cash drawer, ZTL payment, profit, department income or annual unique paying patients. Original payment date controls this dataset; refunds/advance payments and attribution require separately agreed reconciliation. The original source reports cannot be overwritten by this code.

Checking two \`MIN(DatePayment), COUNT_BIG(*)\` observations around the first 31-day query catches some concurrent inserts/deletions and earlier-date drift; **equal date/count do not prove an immutable SQL snapshot** (updates/cancelling changes may preserve count). This candidate does not change SQL Server isolation settings or request snapshot privileges. Before production acceptance an authorized engineer must specify a consistent read strategy or reconciliation against source; until then the receipt clearly says \`independent_source_verified=false\`. Empty histories and historical corrections older than the sender rolling lookback are unresolved; extra backfill/remigration requires its own agreement and audit.

For an already provisioned IDENT-006C stream, the first packet is permanently bound to \`initial_batch_sha256\` and the encrypted journal. This proposal MUST NOT prepend earlier dates or overwrite an existing seed/ACK. A new approved stream with distinct UUIDs, deduplication and rollback/preservation of old receipts is a separate physical release.

## Validation

- New synthetic Python tests verify exact SQL hash and absence of non-SELECT syntax; NULL/empty/duplicate/corrupted first-date output; incorrect DB/timezone/source IDs; before/after count/day/time drift; first-day omission; invalid amounts/counts and dates; explicit missing-day zeros.
- **Most important:** generated seed bytes are validated against the ORIGINAL unmodified IDENT-006A \`core.receiver.validate()\` and independent audited \`IDENT-007-01\` packet verifier. That proves source-only envelope/schema compatibility, not real SQL or Windows SCM acceptance.
- CI additionally checks protected Git blob IDs and exact five-file scope and reruns the original IDENT-007 shadow view tests.
- No secrets, real medical data, live SQL, real HTTP, deployment commands or permission changes.

## Work remaining after audit

1. **Independent READ-ONLY audit of this exact Draft PR and CI.**
2. Separate SOURCE-ONLY Windows executor with the exact TLS/permission guarded connection and safe source observation pipeline; independent Windows CI and audit.
3. Explicit owner authorization for physical first-source-read on EX-18-4 and installation of the autonomous sender/receiver; protected receipt, independent financial reconciliation (oldest day, selected days and months), automatic scheduled transfer and failover/power-cycle.
4. Only after proved full history and finance semantics, separately approved AZ BAZE UI integration, then patient/appointments/CRM with separate safety contract.

No merge, deploy, SQL, nginx, migrations, IDENT edits, real patients or financial report replacement authorized here.
