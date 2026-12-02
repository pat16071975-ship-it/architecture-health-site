"""AZ-CP-002 SOURCE-ONLY protected clinical HTTP adapter.

IMPORTANT: Not imported or registered by AZ BAZE app.py/server.py.
Never register before storage, local AV, key custody, upload limits, backups,
physical permissions and independent security audit are approved.

Unlike legacy web.py, ALL media reads/writes use AES-GCM encrypted_store.
The only remaining case_store operations concern case/stage metadata and ACL.
No migration, production storage provider or antivirus daemon is selected.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import re
import secrets
import sqlite3
import zipfile

from flask import (
    Blueprint, abort, g, redirect, render_template, request, send_file,
    session, url_for,
)
from . import case_access, case_store, encrypted_store
from .full_routes import attach_full_routes
from .engine import MAX_IMAGE_BYTES, _load_protocol

MAX_MULTIPART_OVERHEAD = 65536
MAX_MANIFEST_BYTES = 1 * 1024 * 1024
MAX_JPEG_BYTES = 20 * 1024 * 1024


def make_secure_blueprint(*, trusted_principal, open_private_case_db,
                          existing_auth_db, explicit_create_permission,
                          encryption_keyring, local_antivirus_scan, font_paths,
                          synthetic_test_font=False):
    """Build an UNREGISTERED Blueprint using trusted, server-only injections.

    The caller must inject an authenticated AZ BAZE user/scope and an explicit
    global create check. Case-level ACL is always re-evaluated in private DB.
    The keyring must come from a trusted external provider, never this HTTP
    request. The antivirus callback must be an approved local scanner.
    """
    required = (
        trusted_principal, open_private_case_db, existing_auth_db,
        explicit_create_permission, encryption_keyring, font_paths,
    )
    if not all(callable(value) for value in required):
        raise ValueError("Trusted clinical dependencies are required")
    if type(synthetic_test_font) is not bool:
        raise ValueError("Invalid synthetic font setting")

    bp = Blueprint("clinical_presentations", __name__,
                   url_prefix="/clinical-presentations")

    def principal():
        actor, scope = trusted_principal()
        if type(actor) is not int or actor <= 0 or not isinstance(scope, str) or not scope:
            abort(403)
        return actor, scope

    def database():
        if "_cp_secure_db" not in g:
            conn = open_private_case_db()
            if not isinstance(conn, sqlite3.Connection):
                abort(503)
            try:
                encrypted_store._ensure_private_database(conn)
                conn.execute("PRAGMA foreign_keys=ON")
                # No implicit CREATE TABLE or schema initialization here.
                conn.execute("SELECT id FROM cp_cases LIMIT 0")
                conn.execute("SELECT case_id FROM cp_access LIMIT 0")
                conn.execute("SELECT id FROM cp_enc_originals LIMIT 0")
                conn.execute("SELECT id FROM cp_enc_versions LIMIT 0")
            except (sqlite3.Error, RuntimeError):
                conn.close()
                abort(503)
            g._cp_secure_db = conn
        return g._cp_secure_db

    def auth_database():
        db = existing_auth_db()
        if not isinstance(db, sqlite3.Connection) or db is database():
            abort(503)
        try:
            db.execute("SELECT id FROM users LIMIT 0")
        except sqlite3.Error:
            abort(503)
        return db

    def ring():
        try:
            secret = encryption_keyring()
        except Exception:
            # Trusted provider errors must never be treated as invalid form input.
            abort(503)
        if not isinstance(secret, encrypted_store.SecretKeyRing):
            abort(503)
        return secret

    def trusted_av_scan(payload, mime_type):
        if not callable(local_antivirus_scan):
            raise RuntimeError("Local antivirus provider unavailable")
        try:
            verdict = local_antivirus_scan(payload, mime_type)
        except Exception:
            raise RuntimeError("Local antivirus provider unavailable") from None
        if type(verdict) is not bool:
            raise RuntimeError("Local antivirus provider unavailable")
        return verdict

    def can_create():
        result = explicit_create_permission()
        if type(result) is not bool:
            abort(503)
        return result

    @bp.after_request
    def protected_cache_policy(response):
        # Include redirects and all Blueprint-handled 4xx/5xx failures.
        response.headers["Cache-Control"] = "no-store, private"
        return response

    @bp.teardown_request
    def close_database(_exc):
        db = g.pop("_cp_secure_db", None)
        if db is not None:
            db.close()

    @bp.before_request
    def protect():
        principal()
        if request.method == "POST":
            # A separate clinical-size allowance is needed before Production.
            # AZ BAZE global 2 MiB limit remains unchanged and is a STOP gate.
            if (request.content_length is None
                    or request.content_length > MAX_IMAGE_BYTES + MAX_MULTIPART_OVERHEAD):
                abort(413)
            expected = session.get("_cp_csrf")
            supplied = request.form.get("csrf_token", "")
            if not isinstance(expected, str) or not hmac.compare_digest(
                    expected, supplied):
                abort(403)

    def csrf_token():
        if "_cp_csrf" not in session:
            session["_cp_csrf"] = secrets.token_urlsafe(32)
        return session["_cp_csrf"]

    @bp.errorhandler(PermissionError)
    def denied(_exc):
        return "Объект не найден или нет доступа.", 404

    @bp.errorhandler(ValueError)
    def bad_form(_exc):
        return "Некорректные данные формы.", 400

    @bp.errorhandler(RuntimeError)
    @bp.errorhandler(sqlite3.Error)
    def backend_unavailable(_exc):
        # Do not expose key IDs, DB filenames, ciphertext/ZIP details or
        # storage exceptions. A failed encryption provider is never success.
        return "Клиническое хранилище недоступно.", 503, {
            "Cache-Control": "no-store, private"
        }

    def sensitive_payload(payload, mime, filename):
        response = send_file(
            io.BytesIO(payload), mimetype=mime, as_attachment=True,
            download_name=filename,
        )
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'none'"
        return response

    def timeline(db, case_id, scope, actor):
        case_store._require(db, case_id, scope, actor, "view")
        return db.execute(
            "SELECT s.stage_date,s.id,o.slot_id,o.revision,o.mime_type,o.sha256 "
            "FROM cp_stages s "
            "JOIN cp_cases c ON c.id=s.case_id "
            "LEFT JOIN cp_enc_originals o ON o.stage_id=s.id "
            "AND o.case_id=c.id AND o.scope_key=c.scope_key "
            "WHERE s.case_id=? AND c.scope_key=? "
            "ORDER BY s.stage_date,o.slot_id,o.revision",
            (case_id, scope),
        ).fetchall()

    def versions(db, case_id, scope, actor):
        case_store._require(db, case_id, scope, actor, "view")
        case_store._require(db, case_id, scope, actor, "export")
        rows = db.execute(
            "SELECT id,version,before_date,after_date,sha256,created_at "
            "FROM cp_enc_versions WHERE case_id=? AND scope_key=? "
            "ORDER BY version DESC", (case_id, scope),
        ).fetchall()
        # The encrypted ZIP contains the signed internal manifest. Listing
        # MUST NOT decrypt archives merely to display the case index.
        # Direct JPEG downloads remain available by a known manifest filename.
        return [tuple(row) + ([],) for row in rows]

    @bp.route("", methods=["GET"])
    def index():
        actor, scope = principal()
        db = database()
        records = case_store.list_cases(db, actor_id=actor, scope_key=scope)
        case_id = request.args.get("case", "")
        selected, rows, dates, caps, saved = None, [], [], frozenset(), []
        staff, grants = [], []
        if case_id:
            selected = next((x for x in records if x[0] == case_id), None)
            if selected is None:
                abort(404)
            rows = timeline(db, case_id, scope, actor)
            dates = sorted({row[0] for row in rows})
            caps = case_store.case_capabilities(
                db, case_id=case_id, scope_key=scope, actor_id=actor)
            if "manage" in caps:
                staff, grants = case_access.list_case_access(
                    db, auth_database(), case_id=case_id,
                    scope_key=scope, actor_id=actor,
                )
            if "export" in caps:
                saved = versions(db, case_id, scope, actor)
        return render_template(
            "clinical_presentations_form.html",
            cases=records, selected=selected, timeline=rows, dates=dates,
            capabilities=caps, versions=saved, slots=_load_protocol(),
            csrf_token=csrf_token(), case_access_enabled=True,
            case_employees=staff, case_grants=grants,
            can_create=can_create(), full_editor_enabled=True,
        ), 200, {"Cache-Control": "no-store, private"}

    @bp.route("/cases", methods=["POST"])
    def create():
        if not can_create():
            abort(403)
        actor, scope = principal()
        cid = case_store.create_case(
            database(), actor_id=actor, scope_key=scope,
            case_code=request.form.get("case_code", ""),
            doctor_label=request.form.get("doctor_label", ""),
            exam_type=request.form.get("exam_type", "functional"),
            description=request.form.get("description", ""),
        )
        return redirect(url_for(".index", case=cid), code=303)

    @bp.route("/cases/<case_id>/access", methods=["POST"])
    def change_access(case_id):
        actor, scope = principal()
        action = request.form.get("action", "")
        if action not in ("grant", "revoke"):
            abort(400)
        try:
            recipient = int(request.form.get("recipient_id", ""))
        except (ValueError, TypeError):
            abort(400)
        case_access.change_case_access(
            database(), auth_database(), case_id=case_id, scope_key=scope,
            actor_id=actor, recipient_id=recipient,
            capabilities=tuple(request.form.getlist("capability")),
            enabled=(action == "grant"),
        )
        return redirect(url_for(".index", case=case_id), code=303)

    @bp.route("/cases/<case_id>/stages", methods=["POST"])
    def stage(case_id):
        actor, scope = principal()
        case_store.add_stage(
            database(), case_id=case_id, scope_key=scope, actor_id=actor,
            stage_date=request.form.get("stage_date", ""),
            stage_label=request.form.get("stage_label", ""),
            note=request.form.get("note", ""),
        )
        return redirect(url_for(".index", case=case_id), code=303)

    @bp.route("/cases/<case_id>/photos", methods=["POST"])
    def upload(case_id):
        actor, scope = principal()
        # Verify case edit permission before consuming the untrusted upload.
        case_store._require(database(), case_id, scope, actor, "edit")
        slot_id = request.form.get("slot_id", "")
        # This legacy endpoint is ONLY for the original photographic protocol.
        # All 30-slide source shapes, including text and confirmed video stills,
        # must enter via the typed /editor/text or /editor/assets routes.
        legacy_photo_slots = {
            slot["id"] for slot in _load_protocol() if not slot["allow_video"]
        }
        if slot_id.startswith("cp30_") or slot_id not in legacy_photo_slots:
            abort(400)
        photo = request.files.get("photo")
        if photo is None:
            abort(400)
        original = photo.stream.read(MAX_IMAGE_BYTES + 1)
        if len(original) > MAX_IMAGE_BYTES:
            abort(413)
        encrypted_store.add_original(
            database(), ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, stage_id=request.form.get("stage_id", ""),
            slot_id=slot_id,
            original=original, mime_type=photo.mimetype,
            local_antivirus_scan=trusted_av_scan,
        )
        return redirect(url_for(".index", case=case_id), code=303)

    @bp.route("/cases/<case_id>/versions", methods=["POST"])
    def build(case_id):
        actor, scope = principal()
        # Require both before expensive image processing.
        case_store._require(database(), case_id, scope, actor, "view")
        case_store._require(database(), case_id, scope, actor, "export")
        regular, bold = font_paths()
        saved = encrypted_store.render_secure_version(
            database(), ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, date_a=request.form.get("date_a", ""),
            date_b=request.form.get("date_b", ""),
            regular_font=regular, bold_font=bold,
            test_font=synthetic_test_font,
        )
        return redirect(url_for(".download", case_id=case_id,
                                version_id=saved.version_id), code=303)

    @bp.route("/cases/<case_id>/versions/<version_id>", methods=["GET"])
    def download(case_id, version_id):
        actor, scope = principal()
        content = encrypted_store.read_secure_version(
            database(), ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, version_id=version_id,
        )
        return sensitive_payload(
            content, "application/zip", "clinical-comparison-internal.zip")

    @bp.route("/cases/<case_id>/versions/<version_id>/slides/<filename>",
              methods=["GET"])
    def download_slide(case_id, version_id, filename):
        if not re.fullmatch(r"[0-9]{2}-[a-z0-9_]{2,40}[.]jpg", filename):
            abort(404)
        actor, scope = principal()
        bundle = encrypted_store.read_secure_version(
            database(), ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, version_id=version_id,
        )
        try:
            with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
                if len(archive.infolist()) > 100:
                    abort(409)
                manifest_info = archive.getinfo("manifest.json")
                if manifest_info.file_size > MAX_MANIFEST_BYTES:
                    abort(409)
                manifest = json.loads(archive.read("manifest.json"))
                if not isinstance(manifest, dict) or not isinstance(
                        manifest.get("slides"), list):
                    abort(409)
                expected_sha = next(
                    (slide.get("jpeg_sha256") for slide in manifest["slides"]
                     if isinstance(slide, dict) and slide.get("jpeg") == filename),
                    None,
                )
                if not isinstance(expected_sha, str) or not re.fullmatch(
                        r"[a-f0-9]{64}", expected_sha):
                    abort(404)
                jpeg_info = archive.getinfo(filename)
                if jpeg_info.file_size > MAX_JPEG_BYTES:
                    abort(409)
                jpeg = archive.read(filename)
        except (KeyError, OSError, zipfile.BadZipFile, json.JSONDecodeError):
            abort(409)
        if hashlib.sha256(jpeg).hexdigest() != expected_sha:
            abort(409)
        return sensitive_payload(jpeg, "image/jpeg", filename)

    # AZ-CP-007: private in-site 30-slide workflow using the very same
    # trusted principal, case-ACL, CSRF, AES-GCM ring, local AV and font paths.
    # No standalone HTML/IndexedDB or bypassing the protected site mount.
    attach_full_routes(
        bp, principal=principal, database=database, ring=ring,
        csrf_token=csrf_token, trusted_av_scan=trusted_av_scan,
        font_paths=font_paths, synthetic_test_font=synthetic_test_font,
    )

    return bp
