# AZ-CP-007 — Protected 30-slide AZ BAZE editor, SOURCE-ONLY

**Goal:** complete the owner’s product task inside the authenticated AZ BAZE site, not in a local standalone HTML or public ZIP. This PR adds an in-site editor for all 30 original slide numbers / 64 source shapes and stores uploaded photos, explicitly typed captions, physician-confirmed video stills and 30-JPEG ZIPs in the existing AES-256-GCM private clinical tables. Old source revisions and ZIP versions remain immutable.

## What the actual protected case editor supports

- A visible **«Открыть конструктор 30 JPEG-слайдов»** link from the existing case page, only after the AZ-CP-006 secure Blueprint has been mounted and the user holds real per-case `view` permission.
- Case stage dates; choose **any two existing dates** with chronology enforced; navigate slides 01–30; assign an uploaded JPEG/PNG explicitly to one original picture or diagnostic-shape position. **Never infer a clinical plan from another photo or invent an empty slot.**
- Secure caption entry for the 12 original text objects; server rasterizes the label to PNG before encrypting. No plaintext captions in the public source repository.
- A video cell can accept **a manually selected JPEG/PNG still** only after the user checks explicit confirmation. **Original videos are not uploaded or archived by this version.** That is an independent missing clinical requirement; the draft never claims it preserves the underlying video recording. Original recordings must remain in their approved external system until a distinct encrypted video schema, policy and release are authorized.
- Visual alignment controls (uniform scale 0.6–1.5, ±12° rotation, ±20% translation) show an approximate browser preview. On explicit confirmation the server **reads the previous encrypted image and appends a separately encrypted PNG revision**; it never replaces or edits source bytes. This is a manual visual adjustment, **not an anatomical landmark detector**, and cannot be treated as clinical position confirmation.
- Internal server-generated **30 JPEG at 1920×1080** with original PPTX shape rectangles embedded in separate «ДО / ПОСЛЕ» panels; uniform scale/contain, no mirror, no content generation or inferred source label; blank shapes clearly marked. Private ZIP includes manifest.json, source hashes and `publication_approved=false`. A completed ZIP is encrypted in `cp_enc_versions`; all old versions remain bytewise retrievable. One-slide private preview and download require case view + export permission and valid ZIP SHA.
- No new public file, client-side localStorage or IndexedDB, no patient photo in GitHub or CI. Every JPEG and PNG read is authenticated, uses no-store cache policy and strict mime/SHA validation.

## Why this remains an audited SOURCE-ONLY candidate, not an installed clinical service

- Current live AZ BAZE has **no registered clinical Blueprint**, and `AZBAZE_CLINICAL_SITE_MODE` remains default disabled. PR #295 supplies a fail-closed mount; this source PR only adds protected subroutes.
- Deployment requires a separate private, verified clinical database; a trusted G1-approved external keyring provider and AV; OS permissions, backup/restore, HTTPS and nginx limits, and independent source audit. **No G1 implementation, merge, server changes or migration is done here.**
- The 30-slide two-date layout is an editable draft based on exact geometry. It is not a physician-approved determination of correct anatomical landmarks. We deliberately preserve clinical uncertainty and never substitute a face, bite or other modality.
- Actual original video upload/encrypted archive, automated landmark detection and final original-PPTX pixel/brand signoff remain product gaps. Do not silently substitute synthetic demonstrations for those functions.

## Controlled installation preparation — not authorization

A guarded installer must first verify the audited BASE/HEAD/TREE/blobs of the full dependency chain #278 → #281 → #285 → #288 → #290 → #292 → #295 → this PR. Then run the existing read-only `secure_install_preflight.py` against the real host, protected directory and DB; verify approved key custody, AV, Montserrat, backup/recovery, reverse-proxy limits and role-based user access. Any failure means STOP before changes. Prepare a reversible immutable code release and a separate verified backup under the owner's explicit release authorization.

After an authorized guarded activation on the actual site, the physical acceptance receipt must check authenticated HTTPS navigation of AZ BAZE to `/clinical-presentations` and `/clinical-presentations/cases/<id>/editor`, creation of a fully synthetic case under the explicitly permitted user, two dates, photo upload, encrypted original revision, explicitly confirmed still, full 30 JPEG/ZIP build, old ZIP bytewise recovery, forbidden access for other users, logout refusal and zero public/anonymous access. Record HTTP status, release SHA, exact date/time and receipt SHA. **Only then can the task be reported as placed on AZ BAZE.**

Never wipe or roll back the latest private DB after clinical writes, even if code rollback is needed. No SQL, nginx, G1, MERGE, DEPLOY or Test/Production action is authorized by this source-only PR. The unrelated completed-visits import Draft PR #294 stays untouched.
