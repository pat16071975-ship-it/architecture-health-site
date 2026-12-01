"""AZ-CP-001 SOURCE-ONLY form blueprint; NOT registered by AZ BAZE.

Trusted adapters are mandatory. Never derive actor or scope from URL, form
fields, cookies controlled by patients, or request headers. Before deploying,
audit session integration, global permissions, backup encryption, media quotas,
CSRF behaviour, and direct URL access.
"""
from __future__ import annotations

import hmac
import io
import json
import re
import secrets
import zipfile

from flask import (
    Blueprint, abort, g, redirect, render_template, request, send_file,
    session, url_for,
)

from . import case_store as store
from . import case_access
from .engine import MAX_IMAGE_BYTES, _load_protocol


def make_blueprint(*, trusted_principal, open_database, font_paths,
                   can_create_case, case_access_auth_db=None):
    """Dependency-injected, unregistered blueprint.

    trusted_principal() -> (authenticated integer actor_id, trusted scope_key).
    open_database() -> new sqlite3 connection to protected AZ BAZE database.
    font_paths() -> (Montserrat regular path, Montserrat bold path).
    can_create_case() -> true only for the existing verified global permission.
    case_access_auth_db() -> trusted, request-owned AZ BAZE auth connection.
    Case ACL forms fail closed if this dependency is not supplied.
    Schema creation is intentionally not performed here.
    """
    bp = Blueprint("clinical_presentations", __name__,
                   url_prefix="/clinical-presentations")

    def principal():
        actor_id, scope_key = trusted_principal()
        if type(actor_id) is not int or actor_id <= 0 or not scope_key:
            abort(403)
        return actor_id, scope_key

    def database():
        if not hasattr(g, "_cp_db"):
            g._cp_db = open_database()
            g._cp_db.execute("PRAGMA foreign_keys = ON")
        return g._cp_db

    @bp.teardown_request
    def close_database(_exc):
        db = g.pop("_cp_db", None)
        if db is not None:
            db.close()

    @bp.before_request
    def protect():
        principal()
        if request.method == "POST":
            # Reject an oversized multipart body BEFORE Werkzeug parses it.
            if request.content_length is None or request.content_length > MAX_IMAGE_BYTES + 65536:
                abort(413)
            expected = session.get("_cp_csrf")
            provided = request.form.get("csrf_token", "")
            if not isinstance(expected, str) or not hmac.compare_digest(expected, provided):
                abort(403)

    def token():
        if "_cp_csrf" not in session:
            session["_cp_csrf"] = secrets.token_urlsafe(32)
        return session["_cp_csrf"]

    @bp.errorhandler(PermissionError)
    def denied(_exc):
        return "Объект не найден или нет доступа.", 404

    @bp.errorhandler(ValueError)
    def bad_form(_exc):
        return "Некорректные данные формы.", 400

    @bp.route("", methods=["GET"])
    def index():
        actor, scope = principal()
        db = database()
        records = store.list_cases(db, actor_id=actor, scope_key=scope)
        case_id = request.args.get("case", "")
        selected = None
        timeline = []
        dates = []
        capabilities = frozenset()
        versions = []
        case_employees, case_grants = [], []
        if case_id:
            timeline = store.get_timeline(
                db, case_id=case_id, scope_key=scope, actor_id=actor,
            )
            # Do not get cases from other scopes even if their IDs were guessed.
            selected = next((r for r in records if r[0] == case_id), None)
            if selected is None:
                abort(404)
            dates = sorted({r[0] for r in timeline})
            capabilities = store.case_capabilities(
                db, case_id=case_id, scope_key=scope, actor_id=actor)
            if "manage" in capabilities and case_access_auth_db is not None:
                case_employees, case_grants = case_access.list_case_access(
                    db, case_access_auth_db(), case_id=case_id,
                    scope_key=scope, actor_id=actor)
            if 'export' in capabilities:
                version_rows = store.list_versions(
                    db, case_id=case_id, scope_key=scope, actor_id=actor)
                versions = [
                    (*row[:6], [
                        item["jpeg"] for item in json.loads(row[6])["slides"]
                    ]) for row in version_rows
                ]
        response = render_template(
            "clinical_presentations_form.html",
            cases=records, selected=selected, timeline=timeline,
            dates=dates, slots=_load_protocol(), csrf_token=token(),
            capabilities=capabilities, versions=versions,
            case_access_enabled=case_access_auth_db is not None,
            case_employees=case_employees, case_grants=case_grants,
            can_create=bool(can_create_case()),
        )
        return response, 200, {"Cache-Control": "no-store"}

    @bp.route("/cases", methods=["POST"])
    def create():
        if not can_create_case():
            abort(403)
        actor, scope = principal()
        cid = store.create_case(
            database(), actor_id=actor, scope_key=scope,
            case_code=request.form.get("case_code", ""),
            doctor_label=request.form.get("doctor_label", ""),
            exam_type=request.form.get("exam_type", "functional"),
            description=request.form.get("description", ""),
        )
        return redirect(url_for(".index", case=cid), code=303)

    @bp.route("/cases/<case_id>/access", methods=["POST"])
    def change_access(case_id):
        if case_access_auth_db is None:
            abort(404)
        actor, scope = principal()
        action = request.form.get("action", "")
        if action not in ("grant", "revoke"):
            abort(400)
        try:
            recipient_id = int(request.form.get("recipient_id", ""))
        except (ValueError, TypeError):
            abort(400)
        case_access.change_case_access(
            database(), case_access_auth_db(), case_id=case_id,
            scope_key=scope, actor_id=actor, recipient_id=recipient_id,
            capabilities=tuple(request.form.getlist("capability")),
            enabled=(action == "grant"),
        )
        return redirect(url_for(".index", case=case_id), code=303)

    @bp.route("/cases/<case_id>/stages", methods=["POST"])
    def stage(case_id):
        actor, scope = principal()
        store.add_stage(
            database(), case_id=case_id, scope_key=scope, actor_id=actor,
            stage_date=request.form.get("stage_date", ""),
            stage_label=request.form.get("stage_label", ""),
            note=request.form.get("note", ""),
        )
        return redirect(url_for(".index", case=case_id), code=303)

    @bp.route("/cases/<case_id>/photos", methods=["POST"])
    def upload(case_id):
        actor, scope = principal()
        item = request.files.get("photo")
        if item is None:
            abort(400)
        raw = item.stream.read(MAX_IMAGE_BYTES + 1)
        if len(raw) > MAX_IMAGE_BYTES:
            abort(413)
        # Exact MIME is validated against image magic by case_store.
        store.add_photo(
            database(), case_id=case_id, scope_key=scope, actor_id=actor,
            stage_id=request.form.get("stage_id", ""),
            slot_id=request.form.get("slot_id", ""),
            original=raw, mime_type=item.mimetype,
        )
        return redirect(url_for(".index", case=case_id), code=303)

    @bp.route("/cases/<case_id>/versions", methods=["POST"])
    def build(case_id):
        actor, scope = principal()
        regular, bold = font_paths()
        version_id, _ = store.render_version(
            database(), case_id=case_id, scope_key=scope, actor_id=actor,
            date_a=request.form.get("date_a", ""),
            date_b=request.form.get("date_b", ""),
            regular_font=regular, bold_font=bold,
        )
        return redirect(url_for(".download", case_id=case_id, version_id=version_id),
                        code=303)

    @bp.route("/cases/<case_id>/versions/<version_id>", methods=["GET"])
    def download(case_id, version_id):
        actor, scope = principal()
        payload = store.get_version(
            database(), case_id=case_id, scope_key=scope,
            actor_id=actor, version_id=version_id,
        )
        response = send_file(
            io.BytesIO(payload), mimetype="application/zip", as_attachment=True,
            download_name="clinical-comparison-internal.zip",
        )
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'none'"
        return response

    @bp.route("/cases/<case_id>/versions/<version_id>/slides/<filename>",
              methods=["GET"])
    def download_slide(case_id, version_id, filename):
        if not re.fullmatch(r"[0-9]{2}-[a-z0-9_]{2,40}[.]jpg", filename):
            abort(404)
        actor, scope = principal()
        bundle = store.get_version(
            database(), case_id=case_id, scope_key=scope,
            actor_id=actor, version_id=version_id,
        )
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            matching = next((slide for slide in manifest["slides"]
                             if slide["jpeg"] == filename), None)
            if matching is None:
                abort(404)
            jpeg = archive.read(filename)
        import hashlib
        if hashlib.sha256(jpeg).hexdigest() != matching["jpeg_sha256"]:
            abort(409)
        response = send_file(
            io.BytesIO(jpeg), mimetype="image/jpeg", as_attachment=True,
            download_name=filename,
        )
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'none'"
        return response

    return bp
