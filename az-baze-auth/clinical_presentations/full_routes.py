"""Protected in-site AZ-CP-007 30-slide case editor routes.

SOURCE-ONLY. Auth/CSRF/private AES-GCM/AV/font services are injected by the
existing secure Blueprint; no offline localStorage or public media endpoints.
"""
from __future__ import annotations

import io
import json
import re
import sqlite3
import zipfile

from flask import abort, redirect, render_template, request, send_file, url_for

from . import case_store, encrypted_store, protected_30slide
from .engine import MAX_IMAGE_BYTES

SLIDE_NAME = re.compile(r"\A(?:0[1-9]|[12][0-9]|30)-comparison[.]jpg\Z")
MAX_JPEG = 20 * 1024 * 1024
MAX_MANIFEST = 1024 * 1024


def _position(form):
    try:
        slide = int(form.get("slide", ""))
        index = int(form.get("shape", ""))
    except (ValueError, TypeError):
        raise ValueError("Invalid source slide cell") from None
    if str(slide) != form.get("slide") or str(index) != form.get("shape"):
        raise ValueError("Noncanonical source slide cell")
    return slide, index, protected_30slide.shape_slot(slide, index)


def _verified_jpeg(bundle: bytes, filename: str):
    if not SLIDE_NAME.fullmatch(filename):
        abort(404)
    try:
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            files = archive.infolist()
            if len(files) > 40 or len({x.filename for x in files}) != len(files):
                abort(409)
            info = archive.getinfo("manifest.json")
            if info.file_size > MAX_MANIFEST:
                abort(409)
            manifest = json.loads(archive.read("manifest.json"))
            if (not isinstance(manifest, dict) or manifest.get("spec") != "AZ-CP-007"
                    or manifest.get("publication_approved") is not False):
                abort(409)
            rows = manifest.get("slides")
            if not isinstance(rows, list) or len(rows) != 30:
                abort(409)
            item = next((r for r in rows if isinstance(r, dict)
                         and r.get("jpeg") == filename), None)
            if item is None or not re.fullmatch(r"[a-f0-9]{64}",
                                                str(item.get("jpeg_sha256", ""))):
                abort(404)
            slide = archive.getinfo(filename)
            if slide.file_size > MAX_JPEG:
                abort(409)
            data = archive.read(filename)
            import hashlib
            if hashlib.sha256(data).hexdigest() != item["jpeg_sha256"]:
                abort(409)
            return data
    except (KeyError, OSError, zipfile.BadZipFile, json.JSONDecodeError):
        abort(409)


def _secure_image(payload, mime):
    result = send_file(io.BytesIO(payload), mimetype=mime, as_attachment=False)
    result.headers["Cache-Control"] = "no-store, private"
    result.headers["X-Content-Type-Options"] = "nosniff"
    result.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return result


def attach_full_routes(bp, *, principal, database, ring, csrf_token,
                       trusted_av_scan, font_paths, synthetic_test_font=False):
    """Register additional case-level protected endpoints on an unregistered BP."""
    def editor_url(case_id, slide):
        return url_for(".full_editor", case_id=case_id, slide=slide)

    @bp.get("/cases/<case_id>/editor")
    def full_editor(case_id):
        actor, scope = principal()
        connection = database()
        case_store._require(connection, case_id, scope, actor, "view")
        try:
            slide = int(request.args.get("slide", "2"))
        except (ValueError, TypeError):
            abort(400)
        cells = protected_30slide.cell_layout(slide)
        stages = connection.execute(
            "SELECT id,stage_date,stage_label FROM cp_stages WHERE case_id=? "
            "ORDER BY stage_date", (case_id,)
        ).fetchall()
        dates = [row[1] for row in stages]
        date_a, date_b = request.args.get("before"), request.args.get("after")
        if date_a not in dates:
            date_a = dates[0] if dates else None
        if date_b not in dates:
            date_b = dates[-1] if dates else None
        caps = case_store.case_capabilities(
            connection, case_id=case_id, scope_key=scope, actor_id=actor)
        entries = []
        for stage in stages:
            rows = connection.execute(
                "SELECT o.id,o.slot_id,o.revision,o.mime_type,o.sha256 "
                "FROM cp_enc_originals o WHERE o.case_id=? AND o.scope_key=? "
                "AND o.stage_id=? AND o.revision=(SELECT MAX(x.revision) "
                "FROM cp_enc_originals x WHERE x.stage_id=o.stage_id "
                "AND x.slot_id=o.slot_id) ORDER BY o.slot_id",
                (case_id, scope, stage[0]),
            ).fetchall()
            current = {row[1]: row for row in rows}
            entries.append({"stage_id": stage[0], "date": stage[1],
                            "label": stage[2], "assets": current})
        version_rows = []
        if "export" in caps:
            version_rows = connection.execute(
                "SELECT id,version,before_date,after_date,created_at "
                "FROM cp_enc_versions WHERE case_id=? AND scope_key=? "
                "ORDER BY version DESC", (case_id, scope),
            ).fetchall()
        case = case_store._case(connection, case_id, scope)
        return render_template(
            "clinical_presentations_full_editor.html", case_id=case_id,
            case_code=case[1], case_doctor=case[2], slides=list(range(1, 31)),
            slide=slide, cells=cells, stages=entries, date_a=date_a,
            date_b=date_b, dates=dates, capabilities=caps,
            versions=version_rows, csrf_token=csrf_token(),
        ), 200, {"Cache-Control": "no-store, private"}

    @bp.post("/cases/<case_id>/editor/stages")
    def full_stage(case_id):
        actor, scope = principal()
        case_store.add_stage(
            database(), case_id=case_id, scope_key=scope, actor_id=actor,
            stage_date=request.form.get("stage_date", ""),
            stage_label=request.form.get("stage_label", ""),
        )
        return redirect(editor_url(case_id, 2), code=303)

    @bp.post("/cases/<case_id>/editor/assets")
    def full_upload(case_id):
        actor, scope = principal()
        connection = database()
        case_store._require(connection, case_id, scope, actor, "edit")
        slide, index, slot = _position(request.form)
        kind = protected_30slide.parse_slot(slot)[0]
        if kind == "t":
            raise ValueError("Text cells use text editor")
        photo = request.files.get("photo")
        if photo is None:
            abort(400)
        raw = photo.stream.read(MAX_IMAGE_BYTES + 1)
        if len(raw) > MAX_IMAGE_BYTES:
            abort(413)
        is_video = kind == "m"
        approved_still = request.form.get("confirm_still") == "yes"
        if is_video and not approved_still:
            raise PermissionError("Explicit source-video still confirmation required")
        encrypted_store.add_original(
            connection, ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, stage_id=request.form.get("stage_id", ""),
            slot_id=slot, original=raw, mime_type=photo.mimetype,
            local_antivirus_scan=trusted_av_scan,
            video_still_confirmed=is_video and approved_still,
        )
        return redirect(editor_url(case_id, slide), code=303)

    @bp.post("/cases/<case_id>/editor/text")
    def full_text(case_id):
        actor, scope = principal()
        connection = database()
        case_store._require(connection, case_id, scope, actor, "edit")
        slide, index, slot = _position(request.form)
        if protected_30slide.parse_slot(slot)[0] != "t":
            raise ValueError("Caption may be saved only in text cell")
        regular, _bold = font_paths()
        image = protected_30slide.render_label_png(
            request.form.get("label", ""), regular_font=regular,
            test_font=synthetic_test_font,
        )
        encrypted_store.add_original(
            connection, ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, stage_id=request.form.get("stage_id", ""),
            slot_id=slot, original=image, mime_type="image/png",
            local_antivirus_scan=trusted_av_scan,
        )
        return redirect(editor_url(case_id, slide), code=303)

    @bp.post("/cases/<case_id>/editor/align")
    def full_align(case_id):
        actor, scope = principal()
        connection = database()
        case_store._require(connection, case_id, scope, actor, "view")
        case_store._require(connection, case_id, scope, actor, "edit")
        if request.form.get("confirm") != "yes":
            raise PermissionError("Explicit clinician alignment confirmation required")
        source_id = request.form.get("source_id", "")
        if not re.fullmatch(r"[a-f0-9]{32}", source_id):
            raise ValueError("Invalid source media")
        record = connection.execute(
            "SELECT stage_id,slot_id,mime_type FROM cp_enc_originals "
            "WHERE id=? AND case_id=? AND scope_key=?",
            (source_id, case_id, scope),
        ).fetchone()
        if not record:
            raise PermissionError("Case media unavailable")
        source = protected_30slide.parse_slot(record[1])
        if source is None or source[0] == "t":
            raise ValueError("Only explicit picture/video still may be aligned")
        raw = encrypted_store.read_original(
            connection, ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, object_id=source_id,
        )
        try:
            values = [float(request.form[k]) for k in
                      ("scale", "dx", "dy", "rotation")]
        except (ValueError, TypeError, KeyError, OverflowError):
            raise ValueError("Invalid alignment transform") from None
        transformed = protected_30slide.align_to_canvas(
            raw, record[2], scale=values[0], dx=values[1],
            dy=values[2], rotation=values[3],
        )
        encrypted_store.add_original(
            connection, ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, stage_id=record[0], slot_id=record[1],
            original=transformed, mime_type="image/png",
            local_antivirus_scan=trusted_av_scan,
            video_still_confirmed=(source[0] == "m"),
        )
        return redirect(editor_url(case_id, source[1]), code=303)

    def examination_assets(connection, actor, scope, case_id, value, *, only_slide=None):
        case_store._require(connection, case_id, scope, actor, "view")
        case_store._require(connection, case_id, scope, actor, "export")
        stage_date = case_store._day(value)
        if not connection.execute(
            "SELECT 1 FROM cp_stages WHERE case_id=? AND stage_date=?",
            (case_id, stage_date),
        ).fetchone():
            raise PermissionError("Case examination date unavailable")
        # Existing query accepts two parameters. Repeating the same date
        # only selects that one real stage; never create a second stage.
        photos = protected_30slide._read_latest(
            connection, ring(), case_id, scope, (stage_date, stage_date),
            only_slide=only_slide,
        )
        return stage_date, photos

    @bp.get("/cases/<case_id>/editor/stage-preview")
    def full_stage_preview(case_id):
        actor, scope = principal()
        connection = database()
        try:
            number = int(request.args.get("slide", "1"))
        except (ValueError, TypeError):
            abort(400)
        protected_30slide.cell_layout(number)
        with case_store._write(connection):
            stage_date, photos = examination_assets(
                connection, actor, scope, case_id,
                request.args.get("date", ""), only_slide=number)
            regular, bold = font_paths()
            payload = protected_30slide.render_stage_jpeg(
                slide=number, stage_date=stage_date, photos=photos,
                regular_font=regular, bold_font=bold, test_font=synthetic_test_font)
            case_store._audit(connection, case_id, actor, "stage30.preview.read")
        return _secure_image(payload, "image/jpeg")

    @bp.post("/cases/<case_id>/editor/stage-export")
    def full_stage_export(case_id):
        # The existing blueprint CSRF guard applies to this POST. No new
        # storage/DDL: a single-date ZIP is generated from retained originals.
        actor, scope = principal()
        connection = database()
        with case_store._write(connection):
            stage_date, photos = examination_assets(
                connection, actor, scope, case_id, request.form.get("stage_date", ""))
            regular, bold = font_paths()
            presentation = protected_30slide.build_single_date_slides(
                stage_date=stage_date, photos=photos, regular_font=regular,
                bold_font=bold, test_font=synthetic_test_font)
            case_store._audit(connection, case_id, actor, "stage30.export.download")
        response = send_file(io.BytesIO(presentation.zip_bytes),
                             mimetype="application/zip", as_attachment=True,
                             download_name=f"clinical-stage-{stage_date}.zip")
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return response

    @bp.post("/cases/<case_id>/editor/render")
    def full_render(case_id):
        actor, scope = principal()
        connection = database()
        case_store._require(connection, case_id, scope, actor, "view")
        case_store._require(connection, case_id, scope, actor, "export")
        regular, bold = font_paths()
        version = protected_30slide.save_encrypted_30_version(
            connection, ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, before=request.form.get("before", ""),
            after=request.form.get("after", ""), regular_font=regular,
            bold_font=bold, test_font=synthetic_test_font,
        )
        return redirect(url_for(".full_version", case_id=case_id,
                                version_id=version.version_id), code=303)

    @bp.get("/cases/<case_id>/editor/versions/<version_id>")
    def full_version(case_id, version_id):
        actor, scope = principal()
        connection = database()
        case_store._require(connection, case_id, scope, actor, "view")
        bundle = encrypted_store.read_secure_version(
            connection, ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, version_id=version_id,
        )
        try:
            with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
                info = archive.getinfo("manifest.json")
                if info.file_size > MAX_MANIFEST:
                    abort(409)
                manifest = json.loads(archive.read("manifest.json"))
                if manifest.get("spec") != "AZ-CP-007":
                    # Historical pre-30-slide encrypted ZIP is still
                    # downloadable, but cannot be mislabelled as 30 JPEGs.
                    return redirect(url_for(".download", case_id=case_id,
                                            version_id=version_id), code=303)
        except (KeyError, OSError, zipfile.BadZipFile, json.JSONDecodeError):
            abort(409)
        slide = request.args.get("slide", "01")
        if not re.fullmatch(r"(?:0[1-9]|[12][0-9]|30)", slide):
            abort(400)
        return render_template(
            "clinical_presentations_full_version.html", case_id=case_id,
            version_id=version_id, manifest=manifest,
            slide=slide, slides=list(range(1, 31)),
        ), 200, {"Cache-Control": "no-store, private"}

    @bp.get("/cases/<case_id>/editor/versions/<version_id>/preview/<filename>")
    def full_preview(case_id, version_id, filename):
        actor, scope = principal()
        connection = database()
        case_store._require(connection, case_id, scope, actor, "view")
        bundle = encrypted_store.read_secure_version(
            connection, ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, version_id=version_id,
        )
        return _secure_image(_verified_jpeg(bundle, filename), "image/jpeg")

    @bp.get("/cases/<case_id>/editor/originals/<source_id>")
    def full_original(case_id, source_id):
        actor, scope = principal()
        connection = database()
        case_store._require(connection, case_id, scope, actor, "view")
        if not re.fullmatch(r"[a-f0-9]{32}", source_id):
            abort(404)
        mime = connection.execute(
            "SELECT mime_type FROM cp_enc_originals WHERE id=? AND case_id=? "
            "AND scope_key=?", (source_id, case_id, scope),
        ).fetchone()
        if not mime:
            abort(404)
        raw = encrypted_store.read_original(
            connection, ring(), case_id=case_id, scope_key=scope,
            actor_id=actor, object_id=source_id,
        )
        return _secure_image(raw, mime[0])
