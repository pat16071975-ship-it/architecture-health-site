# AZ-CP-002 — Secure clinical HTTP adapter: SOURCE-ONLY

**Status: NOT REGISTERED, NOT DEPLOYABLE.** The clinical HTTP layer is an
independent Flask Blueprint constructed by `secure_web.make_secure_blueprint`
and a trusted AZ BAZE adapter in `secure_integration.py`. Neither is imported
or registered by AZ BAZE's live `app.py` / `server.py`. The legacy
`clinical_presentations/web.py` must remain unregistered.

## Exact behavior implemented

1. Server-sourced active identity from AZ BAZE `g.user`; explicit
   `clinical_presentations_create` for creating a case; each existing case
   requires its independent `cp_access` capability at the backend.
   No implicit system-admin/owner case ACL, no user-/scope IDs from requests.
2. One private clinical SQLite connection per HTTP request. The exact file is
   matched by device+inode to the server-configured
   `AZBAZE_CLINICAL_CASE_DB`, which is also the read-only account-protection
   ACL source. Missing configuration, divergent file, attached database,
   auth tables, in-memory database or missing encrypted tables fail closed.
3. `POST /cases/{id}/photos` goes **only** through
   `encrypted_store.add_original`: append-only AES-256-GCM ciphertext and
   trusted local antivirus callback (exact True required); no plaintext
   `cp_media.original_bytes`. Historical timeline queries only
   `cp_enc_originals` joined with `cp_stages`.
4. `POST /cases/{id}/versions` invokes
   `encrypted_store.render_secure_version`; historical ZIP and separate
   JPEG downloads decrypt via `read_secure_version` and recheck export ACL,
   case, scope, AES-GCM and SHA. A bounded ZIP reader checks manifest,
   entries, paths, duplicates and per-entry size. Older versions do not change
   when a new photo is uploaded.
5. The existing approved case ACL form uses `case_access.change_case_access`
   for grant/revoke with last-manager protection and audit. Original
   downloads require explicit case view; private ZIP/JPEG require export.
   Authenticated encrypted reads are audited by `encrypted_store`.
6. The existing AZ BAZE session `csrf` value is required server-side for
   POST; GET does not mint a second clinical token. Only the clinical upload
   request gets a 12 MiB + framing *request-local* body limit; other clinical
   POST requests use 64 KiB. Global Flask 2 MiB remains unchanged. Responses
   are private/no-store, with nosniff and restrictive CSP.
7. Synthetic HTTP tests exercise original bytes, ZIP/JPEG, chronology and
   revisions, direct URL access and revoked permissions, CSRF, bad image,
   oversize, wrong DB, missing key/AV, and a real AZ BAZE auth binding.
   The tests explicitly create their own temporary private SQLite schemas;
   there is **no DDL or migration in runtime HTTP code**.

## Mandatory independent STOP gates before any connection or use

- **Security and code:** all exact-HEAD CI must be successful and an
  independent READ-ONLY auditor must accept the new code. Prior independent
  PASS/CLOSE of PR #281 does not automatically cover PR #284.
- **Medical data and metadata:** AES-GCM currently covers media payloads and
  ZIPs, not case/stage descriptions. Approve an isolated encrypted volume,
  filesystem rights, disk encryption, encrypted backup, retention, recovery
  and incident procedures before the first real patient image. Validate
  backup/restore of original revisions, immutable ZIPs, audit and ACL rows.
- **Keys and antivirus:** authorize a local confidential 256-bit key provider,
  rotation/revocation/recovery of old keys, and an approved on-premises AV
  scanner. Never persist keys in Git, the SQLite DB, logs or CI. The callbacks
  are fail-closed but **no live provider is installed**.
- **Ingress and limits:** Flask request-local override cannot bypass nginx or
  reverse-proxy body-size limits. A narrow, protected upload ingress and
  consistent request bounds require a separate release design and approval.
  Never increase global 2 MiB for all AZ BAZE sections.
- **Functional:** ensure the final source and renderer support agreed
  photographic plans, long-running treatment with new date comparisons,
  Montserrat/brandbook logo, physician alignment confirmation and usable
  desktop/phone layout. Do not equate synthetic UI tests with clinical signoff.
- **Operations:** no actual `register_blueprint`, server changes, SQL,
  MIGRATE, MERGE, DEPLOY, Test/Production writes or real patient content
  without separate explicit owner authorization. No automatic migration or
  retrieval of legacy plaintext `cp_media`/`cp_versions`. A controlled
  conversion plan requires its own separate approval if legacy data exists.

## Deliberate limitations

This SOURCE-ONLY adapter does not provide a production AV/key manager,
encrypted case metadata, storage filesystem ACL, operational backup/restore
mechanism, nginx ingress configuration, owner release workflow, or production
client registration. ZIP/JPEG pages currently read the encrypted version to
enumerate slide links; performance and bounded pagination for large histories
need an isolated performance/functional review. Request-local body-limit
behavior requires later reverse-proxy verification. Consent to any public
external export is **not** granted.
