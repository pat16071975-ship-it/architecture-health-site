# AZ-CP-008 — SOURCE-ONLY installer with synthetic acceptance

**STATUS: SOURCE-ONLY CANDIDATE. NO DEPLOY AUTHORIZATION. NO LIVE SITE CHANGE.**

The owner wants to see **the 30-slide clinical editor inside AZ BAZE after login**, not a downloadable local demonstration. This PR implements the protected installation **transaction algorithm** and tests it in an isolated synthetic temporary folder. It deliberately **does not execute a production installation**. It cannot mark the AZ BAZE task complete.

## Immutable source basis

- Project: `pat16071975-ship-it/architecture-health-site`, BASE: independent `AZ-CP-007-01 MEDIUM PASS/CLOSE SOURCE-ONLY`.
- Base EXACT HEAD: `2311787a6d99b25ca9e7ddd9f773f5b66ceded17`.
- Base EXACT TREE: `20c1abba8e1594d06d6ad5b372be5e7ef11390c3`.
- `az_cp008_release_manifest.json` pins **21 runtime file paths**, Git SHA-1 blob IDs and expected byte lengths. The resulting immutable source can be checked without writes using `source-check` against the checked-out exact source commit.
- Exclude from actual clinical runtime: old plaintext `clinical_presentations/web.py`; browser-only offline/IndexedDB workbench; prototype draft renderer; all `test_*.py`, actions/CI workflows, non-runtime documentation; original PPTX and patient material.
- The 21-file allowlist is a **candidate** whose dependency closure and actual live baseline must still be independently confirmed. Do not copy entire working tree or override unrelated files.

## Modes

| Mode | What it does in this SOURCE-ONLY version |
| --- | --- |
| `source-check` | Read-only check of every pinned source Git blob and byte length. No site access. |
| `preflight` | Read-only inspection of a marked synthetic lab, source and initial target blobs. |
| `plan` | Creates a plan with exact source Head/Tree, manifest digest, and target baseline hash for each file, **inside synthetic lab**. |
| `apply` | Creates verified backups then atomically writes pinned source files into the **synthetic target only**, recording pending and applied receipts. No service restart. |
| `verify` | Re-checks all installed blobs, plan/receipt SHA256 and absence of pending state. |
| `rollback` | Restores synthetic baseline, removing only newly created allowlisted paths, and refuses to overwrite a foreign change or tampered backup; recovers from interrupted apply. |

**Production applies and rollbacks are intentionally NOT available** in this source-only stage. They fail with `STOP_PRODUCTION_MODE_NOT_AUTHORIZED`. Every lab operation must pass the exact marker `.azcp008-synthetic-lab`, 0700 private directory, and live under the temporary directory. The tool does not read or write server `/opt/az-baze-auth`, `/etc/az-baze/auth.env`, `/var/lib/az-baze`, SQLite patients, systemd or nginx.

No SSH, network downloads or release signing are included. The script does not add DB tables or create keys; it never enables `AZBAZE_CLINICAL_SITE_MODE=protected` on the real host. The owner is not asked to open a terminal.

## Synthetic safety tests

`python -B az-baze-auth/deploy/test_az_cp008_installer.py` tests all five synthetic modes, source-check, immutable blob integrity, rollback from partial write, changed live target rejection, tampered backup/plan/manifest, symlinks/hardlinks, path traversal, missing lab identity, double apply/rollback, no database writes, neighboring files unchanged, and physical apply rejected. Test fixtures use **invented bytes**, not case media, credentials or patient records.

CI workflow `az-cp008-source-only.yml` runs tests with **no deployment** and checks the 21 official Git blob IDs from the exact checkout. No artifact contains patient media or any key.

## Outstanding gates for a future guarded physical release

1. Independent READ-ONLY review of **this new installer PR** (the earlier audit closed only `AZ-CP-007-01`). Do not claim independent PASS on the installer based on local or CI tests.
2. READ-ONLY comparison of installed live source blobs and configuration to the approved source baseline. No physical preflight was conducted by this source-only PR. The immutable source list is not proof of what is installed.
3. Source dependency gate: `az-baze-auth/requirements.txt` does **not** pin Pillow, although clinical renderer imports `PIL`. Need approved, reproducible wheel/build and compatibility; do not install automatically.
4. G1 clinical key custody/restore; on-premise antivirus, Montserrat, independent private clinical SQLite (encrypted payloads/metadata access), secure backup/isolated restore, real service-user permissions, reverse proxy and HTTPS body/session limits. Each absent proof is STOP.
5. A separately audited production release adapter with physical preflight/backup/apply/verify/rollback, receipt SHA and an **explicit fresh owner authorization**, including any separately approved SQL/migrations or nginx adjustments. Synthetic `apply` is not that adapter.
6. After approved installation, sign-in test **on the actual AZ BAZE**: authorized `200` for `/clinical-presentations` and case `/editor`, anonymous/foreign-case denial, synthetic case and two dates, encrypted upload, 30 verified 1920×1080 JPEG, preserved historic ZIP, session/logout/cache restrictions. Only such **physical acceptance** counts as completion. Until then **NOT LIVE**.

Do not change or deploy deferred PR #294; no G1, MERGE, DEPLOY, SQL/migrations, nginx, Test, Production, real identifiable patient material or Git history rewrite.

## AZ-CP-009 dependency closure (SOURCE-ONLY candidate)

The manifest now pins 22 files at runtime commit `d628f2db36f33bb21814219501896aea1621546b`, tree `def0c82d70168b3c0e096adc7d5cc5fdcbc11113`. It replaces the legacy integration adapter with `clinical_presentations/auth_contract.py`, retains the legacy source in Git only, and adds the exact dependency file `requirements.txt` (Pillow==13.0.0, matching updated clinical CI; earlier 11.3.0 pin superseded after upstream security review). The installer accepts that exact root requirements filename as a byte-verified synthetic overlay file only; it does not install packages. The new isolated CI check installs all nine directly pinned dependencies in a fresh venv, checks pip dependency consistency and all 22 immutable Git blobs, then imports the protected modules from only the verified 22-file overlay, checks JPEG support/assets and gated route registration/anonymous denial with provider functions that must never be called. No SQL, real key, AV, font provider or service startup is involved. Static local app/server and template dependencies inherited from exact pre-clinical baseline `fca41e2d1cefb4ee2c5efb2efb9e5c487810d05d` are separately checked against source; the overlay does not replace the rest of AZ BAZE. This is not a full transitive lock, a production dependency/security approval or physical baseline proof. The 008 historical evidence above remains historical. Real provider, closed storage, physical adapter and release authorization are still required.

Pillow security selection: version 13.0.0 (released 2026-10-16) is the current upstream stable version; it includes fixes for JPEG decoder memory safety and EXIF parsing. References: https://pillow.readthedocs.io/en/stable/releasenotes/13.0.0.html and https://github.com/advisories/GHSA-wqgw-9xfh-qf2g. This is not a blanket absence-of-vulnerabilities claim; CPython >=3.11 and physical wheel/platform compatibility and remaining security review are release gates.
