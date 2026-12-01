"""AZ-CP-002: SOURCE-ONLY encrypted clinical HTTP blueprint, NOT REGISTERED.

Only the isolated clinical store may contain medical originals or ZIP files;
never register the legacy plaintext web.py next to this blueprint.
Production wiring, real keys, local antivirus, disk/metadata encryption,
backup/restore, migration and deployment require separate approval.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import zipfile

from flask import (
    Blueprint, abort, current_app, g, redirect, render_template, request, send_file,
    session, url_for,
)
from werkzeug.exceptions import HTTPException

from . import case_access, case_store, encrypted_store
from .engine import MAX_IMAGE_BYTES, _load_protocol

# Per-request override; never raise AZ BAZE's global 2 MiB limit.
PHOTO_REQUEST_LIMIT = MAX_IMAGE_BYTES + 65536
OTHER_POST_LIMIT = 65536
MAX_MANIFEST = 512 * 1024
MAX_JPEG = 16 * 1024 * 1024
MAX_ZIP_ENTRIES = 64
MAX_UNCOMPRESSED = 128 * 1024 * 1024
SLIDE_NAME = re.compile(r"[0-9]{2}-[a-z0-9_]{2,40}[.]jpg")
REQUIRED_TABLES = frozenset({
    "cp_cases", "cp_access", "cp_stages", "cp_audit",
    "cp_enc_originals", "cp_enc_versions",
})


def _private_database(conn):
    """Match the account-protection ACL database by its actual device/inode."""
    if not isinstance(conn, sqlite3.Connection) or conn.in_transaction:
        raise RuntimeError("Protected clinical storage connection unavailable")
    configured = os.environ.get("AZBAZE_CLINICAL_CASE_DB", "").strip()
    if not configured:
        raise RuntimeError("Clinical ACL source not configured")
    path = Path(configured)
    if not path.is_absolute() or path.is_symlink():
        raise RuntimeError("Clinical storage location invalid")
    expected = path.resolve(strict=True)
    if not expected.is_file():
        raise RuntimeError("Clinical source not a private file")
    bindings = conn.execute("PRAGMA database_list").fetchall()
    if len(bindings) != 1 or bindings[0][1] != "main" or not bindings[0][2]:
        raise RuntimeError("Clinical DB attachments or memory databases forbidden")
    actual = Path(bindings[0][2]).resolve(strict=True)
    a, b = actual.stat(), expected.stat()
    if (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino):
        raise RuntimeError("Clinical media and account ACL sources diverged")
    encrypted_store._ensure_private_database(conn)
    tables = {
        row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    if not REQUIRED_TABLES <= tables:
        raise RuntimeError("Clinical media schema not ready")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _version_manifest(bundle: bytes):
    """Validate a bounded internal ZIP before exposing JPEG names or content."""
    if not isinstance(bundle, bytes) or not 0 < len(bundle) <= encrypted_store.MAX_ZIP_BYTES:
        raise ValueError("Invalid encrypted version length")
    try:
        with zipfile.ZipFile(io.BytesIO(bundle), "r") as archive:
            members = archive.infolist()
            if not 2 <= len(members) <= MAX_ZIP_ENTRIES:
                raise ValueError("Unbounded presentation archive")
            names = [entry.filename for entry in members]
            if len(names) != len(set(names)) or "manifest.json" not in names:
                raise ValueError("Duplicated or missing presentation manifest")
            total = 0
            for entry in members:
                if entry.is_dir() or entry.flag_bits & 0x1:
                    raise ValueError("Directories/encrypted ZIP entries forbidden")
                if entry.filename != "manifest.json" and not SLIDE_NAME.fullmatch(entry.filename):
                    raise ValueError("Unexpected ZIP path")
                cap = MAX_MANIFEST if entry.filename == "manifest.json" else MAX_JPEG
                if entry.file_size <= 0 or entry.file_size > cap:
                    raise ValueError("Oversized presentation entry")
                total += entry.file_size
                if total > MAX_UNCOMPRESSED:
                    raise ValueError("Unbounded ZIP decompression")
            with archive.open("manifest.json") as stream:
                raw = stream.read(MAX_MANIFEST + 1)
            if len(raw) > MAX_MANIFEST:
                raise ValueError("Oversized manifest")
            meta = json.loads(raw.decode("utf-8"))
            if not isinstance(meta, dict) or meta.get("spec") != "AZ-CP-001" or meta.get("scope") != "internal":
                raise ValueError("External or unsupported presentation")
            slides = meta.get("slides")
            if not isinstance(slides, list) or not 1 <= len(slides) <= MAX_ZIP_ENTRIES - 1:
                raise ValueError("Missing or invalid slide list")
            targets = []
            digests = {}
            for slide in slides:
                if not isinstance(slide, dict):
                    raise ValueError("Invalid slide metadata")
                name, sha = slide.get("jpeg"), slide.get("jpeg_sha256")
                if (not isinstance(name, str) or not SLIDE_NAME.fullmatch(name)
                        or not isinstance(sha, str)
                        or not re.fullmatch(r"[a-f0-9]{64}", sha)):
                    raise ValueError("Untrusted slide metadata")
                targets.append(name)
                digests[name] = sha
            if len(targets) != len(set(targets)) or set(names) != set(targets) | {"manifest.json"}:
                raise ValueError("Unmatched presentation objects")
            return tuple(targets), digests
    except (zipfile.BadZipFile, UnicodeError, json.JSONDecodeError, KeyError) as exc:
        raise ValueError("Invalid presentation package") from exc


def _slide(bundle: bytes, filename: str):
    names, digests = _version_manifest(bundle)
    if filename not in names:
        raise PermissionError("Slide unavailable")
    try:
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            with archive.open(filename) as stream:
                data = stream.read(MAX_JPEG + 1)
    except (zipfile.BadZipFile, RuntimeError) as exc:
        raise ValueError("Corrupt encrypted presentation") from exc
    if len(data) > MAX_JPEG or hashlib.sha256(data).hexdigest() != digests[filename]:
        raise ValueError("Slide SHA256 mismatch")
    return data


def make_secure_blueprint(
    *, trusted_principal, open_private_case_db, existing_auth_db,
    can_create_case, external_key_ring, local_antivirus_scan, font_paths,
    _synthetic_test_fonts=False,
):
    """Create an UNREGISTERED blueprint; dependencies must be server-trusted.

    Real AZ BAZE must separately approve security, encrypted media deployment,
    filesystem privileges, anti-malware provider and endpoint registration.
    The synthetic font override is only for local, no-patient regression tests.
    """
    required = (trusted_principal, open_private_case_db, existing_auth_db,
                can_create_case, external_key_ring, local_antivirus_scan, font_paths)
    if not all(callable(arg) for arg in required):
        raise ValueError("Trusted security dependencies are mandatory")
    if type(_synthetic_test_fonts) is not bool:
        raise ValueError("Invalid synthetic test mode")

    bp = Blueprint("clinical_presentations", __name__,
                   url_prefix="/clinical-presentations")

    def principal():
        actor, scope = trusted_principal()
        if type(actor) is not int or actor <= 0 or scope != "az-baze":
            abort(403)
        return actor, scope

    def database():
        if "_secure_cp_db" not in g:
            conn = open_private_case_db()
            try:
                g._secure_cp_db = _private_database(conn)
            except Exception:
                conn.close()
                raise
        return g._secure_cp_db

    def key_ring():
        ring = external_key_ring()
        if not isinstance(ring, encrypted_store.SecretKeyRing):
            raise RuntimeError("Trusted encryption key unavailable")
        return ring

    def token():
        value = session.get("csrf")
        if not isinstance(value, str) or not value:
            abort(403)
        return value

    @bp.before_request
    def guard():
        principal()
        if request.method == "POST":
            # Werkzeug must see this before reading request.form or files.
            request.max_content_length = (
                PHOTO_REQUEST_LIMIT if request.endpoint == "clinical_presentations.upload"
                else OTHER_POST_LIMIT
            )
            if request.content_length is None or request.content_length > request.max_content_length:
                abort(413)
            supplied = request.form.get("csrf_token", "")
            if not isinstance(supplied, str) or not hmac.compare_digest(token(), supplied):
                abort(403)

    @bp.teardown_request
    def close_db(_err):
        conn = g.pop("_secure_cp_db", None)
        if conn is not None:
            conn.close()

    @bp.errorhandler(PermissionError)
    def denied(_err):
        return "Объект не найден или нет доступа.", 404

    @bp.errorhandler(ValueError)
    def invalid(_err):
        return "Некорректный клинический запрос.", 400

    @bp.errorhandler(RuntimeError)
    @bp.errorhandler(sqlite3.Error)
    def unavailable(_err):
        return "Внутреннее клиническое хранилище недоступно.", 503

    @bp.get("")
    def index():
        actor, scope = principal()
        conn = database()
        cases = case_store.list_cases(conn, scope_key=scope, actor_id=actor)
        selected_case = request.args.get("case", "")
        selected = next((row for row in cases if row[0] == selected_case), None)
        if selected_case and selected is None:
            abort(404)
        timeline, dates, versions = [], [], []
        caps = frozenset()
        employees, grants = [], []
        if selected:
            case_store._require(conn, selected_case, scope, actor, "view")
            timeline = conn.execute(
                "SELECT s.stage_date,s.id,o.slot_id,o.revision,o.mime_type,o.sha256 "
                "FROM cp_stages s LEFT JOIN cp_enc_originals o "
                "ON o.stage_id=s.id AND o.case_id=s.case_id AND o.scope_key=? "
                "WHERE s.case_id=? ORDER BY s.stage_date,o.slot_id,o.revision",
                (scope, selected_case),
            ).fetchall()
            dates = sorted({row[0] for row in timeline})
            caps = case_store.case_capabilities(
                conn, case_id=selected_case, scope_key=scope, actor_id=actor,
            )
            if "manage" in caps:
                employees, grants = case_access.list_case_access(
                    conn, existing_auth_db(), case_id=selected_case,
                    scope_key=scope, actor_id=actor,
                )
            if "export" in caps:
                rows = conn.execute(
                    "SELECT id,version,before_date,after_date,sha256,created_at "
                    "FROM cp_enc_versions WHERE case_id=? AND scope_key=? "
                    "ORDER BY version DESC", (selected_case, scope),
                ).fetchall()
                for row in rows:
                    archive = encrypted_store.read_secure_version(
                        conn, key_ring(), case_id=selected_case, scope_key=scope,
                        actor_id=actor, version_id=row[0],
                    )
                    slide_names, _ = _version_manifest(archive)
                    versions.append((*row, slide_names))
        return render_template(
            "clinical_presentations_form.html",
            cases=cases, selected=selected, timeline=timeline, dates=dates,
            slots=_load_protocol(), csrf_token=token(), capabilities=caps,
            versions=versions, case_access_enabled=True,
            case_employees=employees, case_grants=grants,
            can_create=bool(can_create_case()),
        ), 200, {"Cache-Control": "no-store, private"}

    @bp.post("/cases")
    def create():
        if can_create_case() is not True:
            abort(403)
        actor, scope = principal()
        case_id = case_store.create_case(
            database(), actor_id=actor, scope_key=scope,
            case_code=request.form.get("case_code", ""),
            doctor_label=request.form.get("doctor_label", ""),
            exam_type=request.form.get("exam_type", "functional"),
            description=request.form.get("description", ""),
        )
        return redirect(url_for(".index", case=case_id), code=303)

    @bp.post("/cases/<case_id>/access")
    def change_access(case_id):
        actor, scope = principal()
        action = request.form.get("action")
        if action not in ("grant", "revoke"):
            abort(400)
        try:
            user_id = int(request.form.get("recipient_id", ""))
        except (ValueError, TypeError):
            abort(400)
        case_access.change_case_access(
            database(), existing_auth_db(), case_id=case_id, scope_key=scope,
            actor_id=actor, recipient_id=user_id,
            capabilities=tuple(request.form.getlist("capability")),
            enabled=(action == "grant"),
        )
        return redirect(url_for(".index", case=case_id), code=303)

    @bp.post("/cases/<case_id>/stages")
    def stage(case_id):
        actor, scope = principal()
        case_store.add_stage(
            database(), case_id=case_id, scope_key=scope, actor_id=actor,
            stage_date=request.form.get("stage_date", ""),
            stage_label=request.form.get("stage_label", ""),
            note=request.form.get("note", ""),
        )
        return redirect(url_for(".index", case=case_id), code=303)

    @bp.post("/cases/<case_id>/photos")
    def upload(case_id):
        actor, scope = principal()
        conn = database()
        case_store._require(conn, case_id, scope, actor, "edit")
        uploaded = request.files.get("photo")
        if uploaded is None:
            abort(400)
        raw = uploaded.stream.read(MAX_IMAGE_BYTES + 1)
        if len(raw) > MAX_IMAGE_BYTES:
            abort(413)
        encrypted_store.add_original(
            conn, key_ring(), case_id=case_id, scope_key=scope, actor_id=actor,
            stage_id=request.form.get("stage_id", ""),
            slot_id=request.form.get("slot_id", ""),
            original=raw, mime_type=uploaded.mimetype,
            local_antivirus_scan=local_antivirus_scan,
        )
        return redirect(url_for(".index", case=case_id), code=303)

    @bp.get("/cases/<case_id>/photos/<object_id>")
    def original(case_id, object_id):
        actor, scope = principal()
        conn = database()
        case_store._require(conn, case_id, scope, actor, "view")
        row = conn.execute(
            "SELECT mime_type FROM cp_enc_originals WHERE id=? AND case_id=? AND scope_key=?",
            (object_id, case_id, scope),
        ).fetchone()
        if row is None:
            abort(404)
        original_bytes = encrypted_store.read_original(
            conn, key_ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, object_id=object_id,
        )
        mime = row[0]
        if mime not in ("image/png", "image/jpeg"):
            abort(409)
        suffix = ".png" if mime == "image/png" else ".jpg"
        return private_download(original_bytes, mime, "original" + suffix)

    @bp.post("/cases/<case_id>/versions")
    def build(case_id):
        actor, scope = principal()
        regular, bold = font_paths()
        version = encrypted_store.render_secure_version(
            database(), key_ring(), case_id=case_id, scope_key=scope, actor_id=actor,
            date_a=request.form.get("date_a", ""),
            date_b=request.form.get("date_b", ""),
            regular_font=regular, bold_font=bold,
            test_font=(_synthetic_test_fonts and current_app.testing),
        )
        return redirect(
            url_for(".download", case_id=case_id, version_id=version.version_id),
            code=303,
        )

    @bp.get("/cases/<case_id>/versions/<version_id>")
    def download(case_id, version_id):
        actor, scope = principal()
        bundle = encrypted_store.read_secure_version(
            database(), key_ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, version_id=version_id,
        )
        _version_manifest(bundle)
        return private_download(
            bundle, "application/zip", "clinical-comparison-internal.zip"
        )

    @bp.get("/cases/<case_id>/versions/<version_id>/slides/<filename>")
    def download_slide(case_id, version_id, filename):
        if not SLIDE_NAME.fullmatch(filename):
            abort(404)
        actor, scope = principal()
        bundle = encrypted_store.read_secure_version(
            database(), key_ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, version_id=version_id,
        )
        jpeg = _slide(bundle, filename)
        return private_download(jpeg, "image/jpeg", filename)

    def private_download(payload, mimetype, filename):
        response = send_file(
            io.BytesIO(payload), mimetype=mimetype, as_attachment=True,
            download_name=filename,
        )
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'none'"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    return bp
