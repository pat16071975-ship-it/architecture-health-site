"""AZ-CP-004: isolated SOURCE-ONLY, synthetic 30-slide JPEG layout preview.

This is NOT a registered clinical renderer. It uses exact source slide geometry
but does not assign unapproved clinical slots, diagnose landmarks, or store media.
Only explicit, synthetic per-cell fixtures are accepted. It creates no files,
DB rows, routes, exports, or medical source contents outside the returned bytes.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

from PIL import Image, ImageDraw

from .engine import (
    Asset, BLUE, CANVAS, GOLD, LOGO_SHA256, MAX_IMAGE_BYTES, Presentation,
    _check_date, _font, _paste_contained, _read_logo, _read_photo, _zip_file,
)
from .template_geometry import CANVAS_EMU, REFERENCE_SHA256, load_reference_geometry

HERE = Path(__file__).resolve().parent
MAP_PATH = HERE / "template_slide_map_v1.json"
MAX_TOTAL_INPUT_BYTES = 96 * 1024 * 1024
MAX_DRAFT_ZIP_BYTES = 100 * 1024 * 1024
CONTENT_SIZE = (784, 441)  # Exact 16:9 PPTX coordinate ratio, at preview scale.
PANEL_X = (78, 1058)  # Each source slide scaled uniformly into its own date pane.
PANEL_Y = 238
PANEL_W = 784
PANEL_H = 710
GRID_Y = 353
GRID_H = 441


@dataclass(frozen=True)
class DraftCellAsset:
    """An EXPLICIT synthetic reference to a source-shape, never a clinical slot.

    'p': JPEG/PNG picture. 'm': separately confirmed JPEG/PNG video still with
    an opaque synthetic source_video_id. 't': a synthetic caption, not patient
    text or an inferred original PowerPoint label. Empty shapes are omitted.
    """
    stage_date: str
    slide_number: int
    shape_index: int
    source_kind: str
    original: bytes | None = None
    mime_type: str | None = None
    text: str | None = None
    clinician_confirmed_still: bool = False
    source_video_id: str | None = None
    synthetic_source: bool = False


def _reference_map() -> dict:
    """Fail closed if the map or any of its unapproved shapes drift."""
    source = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    if (source.get("map_status") != "SOURCE_ONLY_DRAFT_PENDING_OWNER_AND_CLINICIAN_APPROVAL"
            or source.get("rendering_enabled") is not False):
        raise RuntimeError("The source slide map is not an unapproved draft")
    ref = source.get("reference", {})
    if (ref.get("private_pptx_sha256") != REFERENCE_SHA256
            or ref.get("canvas_emu") != list(CANVAS_EMU)
            or ref.get("slide_count") != 30
            or ref.get("shape_totals") != {"picture": 42, "video": 10, "text": 12}):
        raise RuntimeError("Source slide reference has changed")
    originals = load_reference_geometry()
    slides = source.get("slides")
    if not isinstance(slides, list) or len(slides) != len(originals):
        raise RuntimeError("Source slide count changed")
    for number, (slide, expected_shapes) in enumerate(zip(slides, originals), 1):
        if (slide.get("slide_number") != number
                or slide.get("cell_bindings_approved") is not False
                or slide.get("two_date_layout_approved") is not False
                or slide.get("required_cells") is not None):
            raise RuntimeError("Unapproved clinical binding or layout")
        cells = slide.get("cells")
        if not isinstance(cells, list) or len(cells) != len(expected_shapes):
            raise RuntimeError("Reference cell count changed")
        for index, (cell, reference) in enumerate(zip(cells, expected_shapes), 1):
            if (cell.get("shape_index") != index
                    or cell.get("source_kind") != reference.kind
                    or cell.get("rect_emu") != [reference.x, reference.y,
                                               reference.width, reference.height]
                    or cell.get("assigned_slot_id") is not None):
                raise RuntimeError("Source geometry or pending binding changed")
    return source


def _safe_text(content: str) -> str:
    if (not isinstance(content, str) or not 1 <= len(content) <= 60
            or any(ord(char) < 32 or ord(char) == 127 for char in content)):
        raise ValueError("Invalid synthetic text cell")
    return content


def _validated_cells(assets: list[DraftCellAsset], slides: list[dict],
                     date_a: str, date_b: str) -> dict:
    if not isinstance(assets, (list, tuple)) or len(assets) > 128:
        raise ValueError("Bounded synthetic cell collection required")
    cells = {}
    input_bytes = 0
    for item in assets:
        if not isinstance(item, DraftCellAsset) or item.synthetic_source is not True:
            raise PermissionError("Only explicit synthetic cell sources may be previewed")
        if item.stage_date not in (date_a, date_b) or type(item.slide_number) is not int:
            raise ValueError("Invalid draft date or slide number")
        if not (1 <= item.slide_number <= 30) or type(item.shape_index) is not int:
            raise ValueError("Invalid source slide reference")
        slide = slides[item.slide_number - 1]
        if not 1 <= item.shape_index <= len(slide["cells"]):
            raise ValueError("Draft source shape outside slide")
        expected = slide["cells"][item.shape_index - 1]["source_kind"]
        if item.source_kind != expected:
            raise ValueError("Source shape kind mismatch; no automatic pairing")
        key = (item.stage_date, item.slide_number, item.shape_index)
        if key in cells:
            raise ValueError("Duplicate cell for the same date and source shape")
        if item.source_kind == "t":
            if (item.original is not None or item.mime_type is not None
                    or item.source_video_id is not None or item.clinician_confirmed_still):
                raise ValueError("Text cells may not contain media")
            _safe_text(item.text)
        else:
            if (item.text is not None or not isinstance(item.original, bytes)
                    or not 0 < len(item.original) <= MAX_IMAGE_BYTES):
                raise ValueError("JPEG/PNG synthetic source required")
            if item.mime_type not in ("image/png", "image/jpeg"):
                raise ValueError("Only JPEG or PNG still images supported")
            input_bytes += len(item.original)
            if input_bytes > MAX_TOTAL_INPUT_BYTES:
                raise ValueError("Draft inputs exceed bounded synthetic size")
            if item.source_kind == "m":
                if (item.clinician_confirmed_still is not True
                        or not isinstance(item.source_video_id, str)
                        or not re.fullmatch(r"[a-z0-9_-]{1,40}", item.source_video_id)):
                    raise PermissionError("Video still and source token need explicit confirmation")
            elif item.clinician_confirmed_still or item.source_video_id is not None:
                raise ValueError("Picture cannot impersonate a video source")
            # Validate every supplied source, including those on later slides.
            _read_photo(Asset(item.stage_date, "explicit_draft_cell",
                              item.original, item.mime_type))
        cells[key] = item
    return cells


def _ellipsize(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> str:
    if max_width < 15:
        return ""
    while text and draw.textlength(text, font=font) > max_width:
        text = text[:-2].rstrip() + "…" if len(text) > 2 else ""
    return text


def _scaled_cell(rect: list[int], panel_x: int) -> tuple[int, int, int, int]:
    x, y, width, height = rect
    left = panel_x + round(x * PANEL_W / CANVAS_EMU[0])
    top = GRID_Y + round(y * GRID_H / CANVAS_EMU[1])
    right = panel_x + round((x + width) * PANEL_W / CANVAS_EMU[0])
    bottom = GRID_Y + round((y + height) * GRID_H / CANVAS_EMU[1])
    return left, top, max(1, right-left), max(1, bottom-top)


def _draw_draft_slide(slide: dict, date_a: str, date_b: str, cells: dict,
                      regular, bold, small, logo: Image.Image) -> bytes:
    canvas = Image.new("RGB", CANVAS, "#FFFFFF")
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, CANVAS[0], 14), fill=BLUE)
    title = f"{slide['slide_number']:02d} · {slide['role_label_ru']}"
    draw.text((80, 53), _ellipsize(draw, title, bold, 1490), fill="#111111", font=bold)
    draw.text((82, 124), "ДЕМО • СИНТЕТИЧЕСКИЕ ДАННЫЕ • КОМПОНОВКА НА ПРОВЕРКУ",
              fill="#737373", font=small)
    cropped = logo.crop(logo.getchannel("A").getbbox())
    cropped.thumbnail((122, 132), resample=Image.Resampling.LANCZOS)
    canvas.paste(cropped, (CANVAS[0] - cropped.width - 92, 24), cropped)
    draw.rectangle((83, 177, 1837, 182), fill=BLUE)

    for panel_index, (stage_date, label) in enumerate(((date_a, "ДО"), (date_b, "ПОСЛЕ"))):
        px = PANEL_X[panel_index]
        draw.rounded_rectangle((px-18, PANEL_Y, px+PANEL_W+18, PANEL_Y+PANEL_H),
                               radius=18, fill="#F6F8FA", outline="#D5DFE6", width=3)
        draw.text((px+20, PANEL_Y+22), f"{label}     {stage_date}", fill=BLUE, font=regular)
        draw.rectangle((px, GRID_Y, px+PANEL_W-1, GRID_Y+GRID_H-1),
                       fill="#FFFFFF", outline="#E3E9EE", width=2)
        for cell in slide["cells"]:
            x, y, w, h = _scaled_cell(cell["rect_emu"], px)
            shape_index = cell["shape_index"]
            kind = cell["source_kind"]
            item = cells.get((stage_date, slide["slide_number"], shape_index))
            outline = "#D5DFE6"
            if item is None:
                draw.rectangle((x, y, x+w-1, y+h-1), fill="#ECF1F4", outline=outline)
                placeholder = "ТЕКСТ НЕ ПЕРЕНЕСЁН" if kind == "t" else (
                    "ВИДЕО: НЕТ СТОП-КАДРА" if kind == "m" else "НЕТ ИЗОБРАЖЕНИЯ")
                fitted = _ellipsize(draw, placeholder, small, max(0, w-10))
                if fitted and h >= 21:
                    draw.text((x+5, y+max(2, (h-19)//2)), fitted, fill="#6C7884", font=small)
            elif kind == "t":
                draw.rectangle((x, y, x+w-1, y+h-1), fill="#FDFCF5", outline=outline)
                fitted = _ellipsize(draw, item.text, small, max(0, w-10))
                if fitted and h >= 20:
                    draw.text((x+5, y+2), fitted, fill="#374151", font=small)
            else:
                photo = _read_photo(Asset(stage_date, "explicit_draft_cell",
                                          item.original, item.mime_type))
                _paste_contained(canvas, photo, (x, y, w, h))
                draw.rectangle((x, y, x+w-1, y+h-1), outline="#ADBFCB", width=2)
        draw.text((px+18, PANEL_Y+PANEL_H-43), "Ракурсы и масштаб требуют проверки врача",
                  font=small, fill="#737373")

    draw.text((80, 994), "ЧЕРНОВИК · КЛИНИЧЕСКИЕ ПРИВЯЗКИ НЕ УТВЕРЖДЕНЫ · НЕ ДЛЯ ПУБЛИКАЦИИ",
              font=small, fill="#737373")
    draw.rectangle((83, 1035, 1837, 1040), fill=GOLD)
    output = io.BytesIO()
    canvas.save(output, format="JPEG", quality=94, subsampling=0, dpi=(96, 96))
    return output.getvalue()


def build_draft_30slide_comparison(*, date_a: str, date_b: str,
                                   assets: list[DraftCellAsset],
                                   regular_font: str | Path, bold_font: str | Path,
                                   preview_is_synthetic: bool = False,
                                   export_scope: str = "internal",
                                   test_font: bool = False) -> Presentation:
    """Create exactly thirty 1920x1080 draft JPEGs + deterministic ZIP in memory.

    Source geometry is scaled to TWO separate date panes; no patient, clinical
    slot, video caption, or medical interpretation is inferred. This deliberately
    cannot be called with unapproved real medical images or through Flask.
    """
    if preview_is_synthetic is not True or export_scope != "internal":
        raise PermissionError("Only internal synthetic draft rendering is enabled")
    date_a, date_b = _check_date(date_a), _check_date(date_b)
    if date_a >= date_b:
        raise ValueError("The 'before' date must precede the 'after' date")
    source = _reference_map()
    cells = _validated_cells(assets, source["slides"], date_a, date_b)
    regular = _font(regular_font, 24, test_font=test_font)
    bold = _font(bold_font, 42, test_font=test_font)
    small = _font(regular_font, 16, test_font=test_font)
    logo = _read_logo()
    generated, rows = [], []
    for slide in source["slides"]:
        number = slide["slide_number"]
        jpeg = _draw_draft_slide(slide, date_a, date_b, cells, regular, bold, small, logo)
        file_name = f"{number:02d}-draft.jpg"
        images = [item for key,item in cells.items() if key[1] == number]
        rows.append({
            "slide_number": number, "jpeg": file_name,
            "jpeg_sha256": hashlib.sha256(jpeg).hexdigest(),
            "source_shape_count": len(slide["cells"]),
            "explicit_synthetic_inputs": len(images),
            "video_stills_confirmed": sum(item.source_kind == "m" for item in images),
            "missing_by_date": [
                {"date": d, "shape_indices": [c["shape_index"] for c in slide["cells"]
                                                   if (d, number, c["shape_index"]) not in cells]}
                for d in (date_a, date_b)
            ],
        })
        generated.append((file_name, jpeg))
    manifest = {
        "spec": "AZ-CP-004", "status": "SOURCE_ONLY_SYNTHETIC_DRAFT",
        "rendering_enabled_in_AZ_BAZE": False,
        "clinical_cell_bindings_approved": False,
        "two_date_layout_approved": False,
        "reference_sha256": REFERENCE_SHA256,
        "map_id": source["map_id"],
        "dates": [date_a, date_b], "canvas": list(CANVAS),
        "logo_sha256": LOGO_SHA256, "slides": rows,
    }
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w") as archive:
        for file_name, jpeg in generated:
            archive.writestr(_zip_file(file_name, jpeg), jpeg)
        encoded = json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")
        archive.writestr(_zip_file("manifest.json", encoded), encoded)
    if len(bundle.getvalue()) > MAX_DRAFT_ZIP_BYTES:
        raise ValueError("Synthetic draft export exceeds bounded ZIP size")
    return Presentation(tuple(generated), manifest, bundle.getvalue())
