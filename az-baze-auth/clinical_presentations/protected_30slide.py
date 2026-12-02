"""Encrypted, authenticated AZ BAZE 30-slide renderer and case media workflow.

SOURCE-ONLY. A clinician explicitly assigns each source shape. No clinical
landmarks, slot labels, mirroring or source-video provenance are inferred.
All real input and ZIP output must remain inside private AES-GCM case storage.
"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import re
import secrets
import sqlite3
import zipfile

from PIL import Image, ImageDraw, ImageOps

from . import case_store, encrypted_store
from .engine import (
    Asset, BLUE, CANVAS, GOLD, LOGO_SHA256, MAX_IMAGE_BYTES, Presentation,
    _font, _paste_contained, _read_logo, _read_photo, _zip_file,
)
from .template_geometry import CANVAS_EMU, load_reference_geometry

CELL_PATTERN = re.compile(r"\Acp30_([pmt])_([0-9]{2})_([0-9]{2})\Z")
PANEL_X = (78, 1058)
PANEL_Y = 238
PANEL_W, PANEL_H = 784, 710
GRID_Y, GRID_H = 353, 441
MAX_RENDER_INPUT_BYTES = 96 * 1024 * 1024
MAX_TEXT_LENGTH = 180


def shape_slot(slide: int, shape: int) -> str:
    if type(slide) is not int or type(shape) is not int or not 1 <= slide <= 30:
        raise ValueError("Invalid source slide")
    layout = load_reference_geometry()
    if not 1 <= shape <= len(layout[slide - 1]):
        raise ValueError("Invalid source cell")
    kind = layout[slide - 1][shape - 1].kind
    return f"cp30_{kind}_{slide:02d}_{shape:02d}"


def parse_slot(slot_id: str):
    if not isinstance(slot_id, str):
        return None
    result = CELL_PATTERN.fullmatch(slot_id)
    if not result:
        return None
    kind, slide, shape = result.group(1), int(result.group(2)), int(result.group(3))
    try:
        if shape_slot(slide, shape) == slot_id:
            return kind, slide, shape
    except ValueError:
        pass
    return None


def cell_layout(slide: int):
    if type(slide) is not int or not 1 <= slide <= 30:
        raise ValueError("Invalid slide")
    result = []
    for i, cell in enumerate(load_reference_geometry()[slide - 1], 1):
        result.append({"index": i, "kind": cell.kind,
                       "slot": shape_slot(slide, i),
                       "x": cell.x, "y": cell.y,
                       "width": cell.width, "height": cell.height})
    return result


def _content_box(rect, origin):
    left, top, width, height = rect
    x = origin + round(left * PANEL_W / CANVAS_EMU[0])
    y = GRID_Y + round(top * GRID_H / CANVAS_EMU[1])
    right = origin + round((left + width) * PANEL_W / CANVAS_EMU[0])
    bottom = GRID_Y + round((top + height) * GRID_H / CANVAS_EMU[1])
    return x, y, max(1, right - x), max(1, bottom - y)


def _draw_fit(draw, label, font, max_width):
    while label and draw.textlength(label, font=font) > max_width:
        label = label[:-2].rstrip() + "…" if len(label) > 2 else ""
    return label


def _render_page(slide, before, after, photos, regular, bold, tiny, logo):
    canvas = Image.new("RGB", CANVAS, "#fff")
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, CANVAS[0], 14), fill=BLUE)
    titles = {
        1: "Паспорт исследования", 2: "Осанка", 3: "Лицо", 4: "Лицо · улыбка",
        5: "Ретракторы", 6: "Окклюзия", 7: "Зубные дуги",
        8: "Движения челюсти", 9: "Функциональные видеопробы",
        10: "Движение и функция",
    }
    heading = f"{slide:02d} · {titles.get(slide, 'Диагностика / заключение')}"
    draw.text((80, 52), _draw_fit(draw, heading, bold, 1490), fill="#111", font=bold)
    draw.text((82, 124), "ВНУТРЕННИЙ КЛИНИЧЕСКИЙ ЧЕРНОВИК · ТРЕБУЕТ ПРОВЕРКИ ВРАЧА",
              fill="#626d75", font=tiny)
    trimmed = logo.crop(logo.getchannel("A").getbbox())
    trimmed.thumbnail((122, 132), resample=Image.Resampling.LANCZOS)
    canvas.paste(trimmed, (CANVAS[0] - trimmed.width - 92, 24), trimmed)
    draw.rectangle((83, 177, 1837, 182), fill=BLUE)
    geometry = load_reference_geometry()[slide - 1]
    for stage_date, label, px in ((before, "ДО", PANEL_X[0]), (after, "ПОСЛЕ", PANEL_X[1])):
        draw.rounded_rectangle((px - 18, PANEL_Y, px + PANEL_W + 18,
                               PANEL_Y + PANEL_H), radius=18, fill="#f6f8fa",
                               outline="#d5dfe6", width=3)
        draw.text((px + 20, PANEL_Y + 22), f"{label}    {stage_date}", fill=BLUE, font=regular)
        draw.rectangle((px, GRID_Y, px + PANEL_W - 1, GRID_Y + GRID_H - 1),
                       fill="#fff", outline="#e3e9ee", width=2)
        for shape, rectangle in enumerate(geometry, 1):
            x, y, w, h = _content_box(
                (rectangle.x, rectangle.y, rectangle.width, rectangle.height), px)
            item = photos.get((stage_date, slide, shape))
            if item is None:
                draw.rectangle((x, y, x + w - 1, y + h - 1),
                               fill="#edf1f4", outline="#d5dfe6")
                label = ("НЕТ ПОДПИСИ" if rectangle.kind == "t" else
                         "НЕТ СТОП-КАДРА" if rectangle.kind == "m" else
                         "НЕТ ИЗОБРАЖЕНИЯ")
                label = _draw_fit(draw, label, tiny, max(0, w - 12))
                if label and h > 23:
                    draw.text((x + 5, y + (h - 18) // 2), label, fill="#647482", font=tiny)
            else:
                photo = _read_photo(Asset(stage_date, shape_slot(slide, shape),
                                          item["bytes"], item["mime"]))
                _paste_contained(canvas, photo, (x, y, w, h))
                draw.rectangle((x, y, x + w - 1, y + h - 1),
                               outline="#adbccb", width=2)
        draw.text((px + 18, PANEL_Y + PANEL_H - 43),
                  "Ракурсы и масштаб требуют проверки врача", font=tiny, fill="#69747a")
    draw.text((80, 993), "ЧЕРНОВИК · НЕ ПУБЛИКОВАТЬ БЕЗ КЛИНИЧЕСКОЙ ПРОВЕРКИ",
              font=tiny, fill="#69747a")
    draw.rectangle((83, 1035, 1837, 1040), fill=GOLD)
    output = io.BytesIO()
    canvas.save(output, "JPEG", quality=94, subsampling=0, dpi=(96, 96))
    return output.getvalue()


def _render_stage_page(slide, stage_date, photos, regular, bold, tiny, logo):
    """First examination: one full-size reference layout, not a fake comparison."""
    canvas = Image.new("RGB", CANVAS, "#ffffff")
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, CANVAS[0] - 1, 13), fill=BLUE)
    draw.text((80, 23), f"{slide:02d} · Обследование", font=bold, fill="#172a38")
    draw.text((82, 77), f"Дата обследования: {stage_date}", font=regular, fill=BLUE)
    trimmed = logo.crop(logo.getchannel("A").getbbox())
    trimmed.thumbnail((125, 86), Image.Resampling.LANCZOS)
    canvas.paste(trimmed, (CANVAS[0] - trimmed.width - 80, 20), trimmed)
    # The source canvas is exactly 16:9. Use a much larger 16:9 frame than
    # either panel of the two-date layout, preserving all relative positions.
    origin_x, origin_y, frame_w, frame_h = 160, 130, 1600, 900
    for shape, rect in enumerate(load_reference_geometry()[slide - 1], 1):
        x = origin_x + round(rect.x * frame_w / CANVAS_EMU[0])
        y = origin_y + round(rect.y * frame_h / CANVAS_EMU[1])
        right = origin_x + round((rect.x + rect.width) * frame_w / CANVAS_EMU[0])
        bottom = origin_y + round((rect.y + rect.height) * frame_h / CANVAS_EMU[1])
        # Tolerance in the source EMU geometry must not escape the frame.
        w, h = max(1, min(origin_x + frame_w, right) - x), max(1, min(origin_y + frame_h, bottom) - y)
        item = photos.get((stage_date, slide, shape))
        if item is None:
            draw.rectangle((x, y, x + w - 1, y + h - 1),
                           fill="#edf1f4", outline="#d5dfe6")
            label = {"p": "НЕТ ИЗОБРАЖЕНИЯ", "m": "НЕТ СТОП-КАДРА",
                     "t": "НЕТ ПОДПИСИ"}[rect.kind]
            label = _draw_fit(draw, label, tiny, max(0, w - 12))
            if label and h > 23:
                draw.text((x + 5, y + (h - 18) // 2), label,
                          fill="#647482", font=tiny)
        else:
            photo = _read_photo(Asset(stage_date, shape_slot(slide, shape),
                                      item["bytes"], item["mime"]))
            _paste_contained(canvas, photo, (x, y, w, h))
    draw.text((80, 1040), "ВНУТРЕННИЙ КЛИНИЧЕСКИЙ ЧЕРНОВИК · ТРЕБУЕТ ПРОВЕРКИ ВРАЧА",
              font=tiny, fill="#626d75")
    draw.rectangle((83, 1065, 1837, 1069), fill=GOLD)
    output = io.BytesIO()
    canvas.save(output, "JPEG", quality=94, subsampling=0, dpi=(96, 96))
    return output.getvalue()


def render_stage_jpeg(*, slide, stage_date, photos, regular_font, bold_font,
                      test_font=False):
    stage_date = case_store._day(stage_date)
    cell_layout(slide)  # Reject invalid/noncanonical slide values.
    regular = _font(regular_font, 24, test_font=test_font)
    bold = _font(bold_font, 42, test_font=test_font)
    tiny = _font(regular_font, 16, test_font=test_font)
    return _render_stage_page(slide, stage_date, photos, regular, bold, tiny,
                              _read_logo())


def build_single_date_slides(*, stage_date, photos, regular_font, bold_font,
                             test_font=False):
    """Produce a genuine 30-JPEG examination without inventing a second date.

    A single-date ZIP is downloadable on demand; the existing immutable
    comparison-version storage (strict earlier/later dates) is not modified.
    The case and its input revisions remain stored in the existing case DB.
    """
    stage_date = case_store._day(stage_date)
    regular = _font(regular_font, 24, test_font=test_font)
    bold = _font(bold_font, 42, test_font=test_font)
    tiny = _font(regular_font, 16, test_font=test_font)
    logo = _read_logo()
    slides, rows = [], []
    for slide, geometry in enumerate(load_reference_geometry(), 1):
        name = f"{slide:02d}-stage.jpg"
        payload = _render_stage_page(slide, stage_date, photos, regular, bold,
                                     tiny, logo)
        sources, missing = [], []
        for shape in range(1, len(geometry) + 1):
            record = photos.get((stage_date, slide, shape))
            if record is None:
                missing.append(shape)
            else:
                sources.append({"date": stage_date, "slot": shape_slot(slide, shape),
                                "sha256": record["sha256"],
                                "revision": record["revision"]})
        rows.append({"slide_number": slide, "jpeg": name,
                     "jpeg_sha256": hashlib.sha256(payload).hexdigest(),
                     "sources": sources, "missing_by_date": {stage_date: missing},
                     "source_shape_count": len(geometry)})
        slides.append((name, payload))
    manifest = {
        "spec": "AZ-CP-SINGLE-DATE-V1", "status": "INTERNAL_CLINICAL_REVIEW_REQUIRED",
        "publication_approved": False, "clinical_binding_auto_inferred": False,
        "video_originals_managed": False, "dates": [stage_date],
        "slides": rows, "canvas": list(CANVAS), "logo_sha256": LOGO_SHA256,
    }
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, payload in slides:
            archive.writestr(_zip_file(name, payload), payload)
        encoded = json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")
        archive.writestr(_zip_file("manifest.json", encoded), encoded)
    bundle = output.getvalue()
    if len(bundle) > encrypted_store.MAX_ZIP_BYTES:
        raise ValueError("30-slide ZIP exceeds private export limit")
    return Presentation(tuple(slides), manifest, bundle)


def _read_latest(conn, ring, case_id, scope, dates, *, only_slide=None):
    assets = {}
    total = 0
    rows = encrypted_store._latest_rows(
        conn, case_id=case_id, scope_key=scope, dates=dates)
    for row in rows:
        decoded = parse_slot(row[4])
        if decoded is None:
            continue  # Unrelated historical seed slots do not get guessed.
        kind, slide, index = decoded
        if only_slide is not None and slide != only_slide:
            continue
        metadata = encrypted_store._original_metadata(row[:12])
        clear = ring.decrypt(key_id=row[7], nonce=row[8], ciphertext=row[9],
                             metadata=metadata)
        total += len(clear)
        if total > MAX_RENDER_INPUT_BYTES:
            raise ValueError("Too many input image bytes for one comparison")
        _read_photo(Asset(row[12], row[4], clear, row[6]))
        assets[(row[12], slide, index)] = {
            "bytes": clear, "mime": row[6], "sha256": row[10],
            "kind": kind, "source_object_id": row[0],
            "revision": row[5],
        }
    return assets


def build_30_slides(*, before, after, photos, regular_font, bold_font,
                    test_font=False):
    before, after = case_store._day(before), case_store._day(after)
    if before >= after:
        raise ValueError("Earlier date required for comparison")
    regular = _font(regular_font, 24, test_font=test_font)
    bold = _font(bold_font, 42, test_font=test_font)
    tiny = _font(regular_font, 16, test_font=test_font)
    logo = _read_logo()
    slides, manifest_rows = [], []
    for slide in range(1, 31):
        name = f"{slide:02d}-comparison.jpg"
        payload = _render_page(slide, before, after, photos, regular, bold, tiny, logo)
        sources = []
        missing = {}
        for d in (before, after):
            missing[d] = []
            for i, geo in enumerate(load_reference_geometry()[slide - 1], 1):
                record = photos.get((d, slide, i))
                if record:
                    sources.append({"date": d, "slot": shape_slot(slide, i),
                                    "sha256": record["sha256"],
                                    "revision": record["revision"]})
                else:
                    missing[d].append(i)
        manifest_rows.append({
            "slide_number": slide, "jpeg": name,
            "jpeg_sha256": hashlib.sha256(payload).hexdigest(),
            "sources": sources, "missing_by_date": missing,
            "source_shape_count": len(load_reference_geometry()[slide - 1]),
        })
        slides.append((name, payload))
    manifest = {
        "spec": "AZ-CP-007", "status": "INTERNAL_CLINICAL_REVIEW_REQUIRED",
        "publication_approved": False, "clinical_binding_auto_inferred": False,
        "video_originals_managed": False,
        "dates": [before, after], "slides": manifest_rows,
        "canvas": list(CANVAS), "logo_sha256": LOGO_SHA256,
    }
    zip_out = io.BytesIO()
    with zipfile.ZipFile(zip_out, "w") as archive:
        for name, payload in slides:
            archive.writestr(_zip_file(name, payload), payload)
        encoded = json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")
        archive.writestr(_zip_file("manifest.json", encoded), encoded)
    if len(zip_out.getvalue()) > encrypted_store.MAX_ZIP_BYTES:
        raise ValueError("30-slide ZIP exceeds private export limit")
    return Presentation(tuple(slides), manifest, zip_out.getvalue())


def save_encrypted_30_version(conn, ring, *, case_id, scope_key, actor_id,
                              before, after, regular_font, bold_font,
                              test_font=False):
    """Append one immutable encrypted ZIP in the existing cp_enc_versions table."""
    encrypted_store._ensure_private_database(conn)
    before, after = case_store._day(before), case_store._day(after)
    if before >= after:
        raise ValueError("Chronological dates required")
    with case_store._write(conn):
        case_store._require(conn, case_id, scope_key, actor_id, "view")
        case_store._require(conn, case_id, scope_key, actor_id, "export")
        stages = {row[0] for row in conn.execute(
            "SELECT stage_date FROM cp_stages WHERE case_id=?", (case_id,))}
        if before not in stages or after not in stages:
            raise ValueError("Both case stages must exist")
        photos = _read_latest(conn, ring, case_id, scope_key, (before, after))
        presentation = build_30_slides(
            before=before, after=after, photos=photos,
            regular_font=regular_font, bold_font=bold_font, test_font=test_font,
        )
        payload = presentation.zip_bytes
        size = len(payload)
        used, _count = encrypted_store._case_usage(conn, case_id)
        if used + size > encrypted_store.MAX_CASE_BYTES:
            raise ValueError("Case storage quota exceeded")
        number = conn.execute(
            "SELECT COALESCE(MAX(version),0)+1 FROM cp_enc_versions WHERE case_id=?",
            (case_id,),
        ).fetchone()[0]
        object_id = secrets.token_hex(16)
        metadata = {
            "type": "version", "id": object_id, "scope": scope_key,
            "case": case_id, "version": number, "before": before,
            "after": after, "sha256": hashlib.sha256(payload).hexdigest(),
            "size": size,
        }
        key_id, nonce, ciphertext = ring.encrypt(payload, metadata)
        conn.execute(
            "INSERT INTO cp_enc_versions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (object_id, scope_key, case_id, number, before, after,
             key_id, nonce, ciphertext, metadata["sha256"], size,
             actor_id, case_store._utc()),
        )
        case_store._audit(conn, case_id, actor_id, "encrypted_version30.created",
                          str(number))
        return encrypted_store.ProtectedVersion(object_id, number, 30)


def render_label_png(text: str, *, regular_font, test_font=False) -> bytes:
    """Rasterize an explicitly typed caption; never guess patient text."""
    if (not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_LENGTH
            or any(ord(char) < 32 or ord(char) == 127 for char in text)):
        raise ValueError("Invalid explicit text label")
    font = _font(regular_font, 32, test_font=test_font)
    canvas = Image.new("RGB", (1400, 180), "white")
    draw = ImageDraw.Draw(canvas)
    label = _draw_fit(draw, text.strip(), font, 1380)
    draw.text((10, 55), label, fill="#111111", font=font)
    output = io.BytesIO()
    canvas.save(output, "PNG")
    return output.getvalue()


def align_to_canvas(raw: bytes, mime: str, *, scale: float,
                    dx: float, dy: float, rotation: float) -> bytes:
    """Create a bounded VISUAL alignment revision; source remains encrypted and immutable.

    This is not a clinical landmark inference or source correction. It uses
    only uniform scale / translation / rotation (no mirror or retouch).
    """
    for value, lower, upper in ((scale, 0.6, 1.5), (dx, -0.2, 0.2),
                                (dy, -0.2, 0.2), (rotation, -12, 12)):
        if type(value) not in (int, float) or not lower <= value <= upper:
            raise ValueError("Alignment transform outside supported bounds")
    photo = _read_photo(Asset("2000-01-01", "explicit-alignment", raw, mime))
    # Transparent composition remains in original pixel geometry. No EXIF
    # mirroring, non-uniform stretch, content fill or external image AI.
    width, height = photo.size
    content = ImageOps.contain(photo, (max(1, int(width * scale)), max(1, int(height * scale))),
                               method=Image.Resampling.LANCZOS)
    content = content.rotate(rotation, resample=Image.Resampling.BICUBIC,
                             expand=True, fillcolor=(255, 255, 255))
    image = Image.new("RGB", (width, height), "white")
    x = int((width - content.width) / 2 + dx * width)
    y = int((height - content.height) / 2 + dy * height)
    image.paste(content, (x, y))
    output = io.BytesIO()
    image.save(output, "PNG", optimize=True)
    if len(output.getvalue()) > MAX_IMAGE_BYTES:
        raise ValueError("Visual alignment output exceeds image limit")
    return output.getvalue()
