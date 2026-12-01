"""AZ-CP-001: conservative, offline JPEG comparison engine.

No patient files are ever sent to external endpoints. No Flask routes or public
exports are enabled by this source-only stage.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

HERE = Path(__file__).resolve().parent
BLUE = "#2080C4"
GOLD = "#DEBC19"
WHITE = "#FFFFFF"
BLACK = "#000000"
GRAY = "#737373"
CANVAS = (1920, 1080)
LOGO_SHA256 = "2c36ca5387657c38808e9445ef55887eb2d553eeb690bb3a277be84c4e9de68f"
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_IMAGE_PIXELS = 32_000_000


@dataclass(frozen=True)
class Asset:
    """One historical source; the original payload is never modified."""
    stage_date: str
    slot_id: str
    original: bytes
    mime_type: str
    alignment_confirmed: bool = False


@dataclass(frozen=True)
class Presentation:
    slides: tuple[tuple[str, bytes], ...]
    manifest: dict
    zip_bytes: bytes


def _check_date(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Дата должна быть ГГГГ-ММ-ДД.")
    return date.fromisoformat(value).isoformat()


def _clean_label(value: str, maximum: int, field: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= maximum:
        raise ValueError(f"{field}: некорректная длина.")
    result = value.strip()
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in result):
        raise ValueError(f"{field}: запрещён управляющий символ.")
    return result


def _load_protocol() -> list[dict]:
    data = json.loads((HERE / "seed_protocol.json").read_text(encoding="utf-8"))
    if data["status"] != "SEED_ONLY_PENDING_SLOT_TO_SLIDE_MATCH":
        raise RuntimeError("Неверифицированная карта протокола.")
    slots = data["slots"]
    ids = [row["id"] for row in slots]
    if len(set(ids)) != len(ids) or not all(re.fullmatch(r"[a-z0-9_]{2,40}", sid) for sid in ids):
        raise RuntimeError("Некорректная карта слотов.")
    return slots


def _font(path: str | Path, size: int, *, test_font: bool) -> ImageFont.FreeTypeFont:
    if not path:
        raise ValueError("Для экспорта требуется шрифт Montserrat из официального комплекта.")
    font = ImageFont.truetype(str(path), size)
    if not test_font and "montserrat" not in font.getname()[0].casefold():
        raise ValueError("В экспорте разрешён только Montserrat.")
    return font


def _read_logo() -> Image.Image:
    original = (HERE / "assets" / "logo-black-original.png").read_bytes()
    if hashlib.sha256(original).hexdigest() != LOGO_SHA256:
        raise RuntimeError("Подменён исходный логотип из брендбука.")
    with Image.open(io.BytesIO(original)) as image:
        if image.format != "PNG":
            raise ValueError("Официальный логотип должен быть PNG.")
        rgba = image.convert("RGBA")
    if not rgba.getchannel("A").getbbox():
        raise ValueError("Пустой логотип.")
    return rgba


def _read_photo(asset: Asset) -> Image.Image:
    if asset.mime_type not in ("image/jpeg", "image/png"):
        raise ValueError("Для JPEG-слайда допустимы только фотографии JPEG/PNG.")
    raw = asset.original
    if not isinstance(raw, bytes) or len(raw) == 0 or len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("Размер исходной фотографии недопустим.")
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            if probe.format not in ("JPEG", "PNG"):
                raise ValueError("Неизвестный формат исходной фотографии.")
            if probe.width * probe.height > MAX_IMAGE_PIXELS:
                raise ValueError("Слишком большие размеры фотографии.")
            if (probe.format == "JPEG") != (asset.mime_type == "image/jpeg"):
                raise ValueError("Формат файла не совпадает с заявленным.")
            orientation = probe.getexif().get(274, 1)
            if orientation in (2, 4, 5, 7):
                # EXIF may request mirroring; clinical left/right must never
                # be flipped without an explicit physician decision.
                raise ValueError("Исходник требует зеркального отражения EXIF; нужно ручное подтверждение.")
            probe.load()
            return ImageOps.exif_transpose(probe).convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Не удалось открыть оригинальную фотографию.") from exc


def _paste_contained(canvas: Image.Image, photo: Image.Image, box: tuple[int, int, int, int]) -> None:
    """Uniform scale + translation; NO cropping, mirroring, or distortion."""
    left, top, width, height = box
    contained = ImageOps.contain(photo, (width, height), method=Image.Resampling.LANCZOS)
    x = left + (width - contained.width) // 2
    y = top + (height - contained.height) // 2
    canvas.paste(contained, (x, y))


def _draw_slide(
    case_code: str,
    doctor: str,
    title: str,
    date_a: str,
    date_b: str,
    before: Asset | None,
    after: Asset | None,
    regular: ImageFont.FreeTypeFont,
    bold: ImageFont.FreeTypeFont,
    label_font: ImageFont.FreeTypeFont,
    logo: Image.Image,
) -> bytes:
    canvas = Image.new("RGB", CANVAS, WHITE)
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, CANVAS[0], 15), fill=BLUE)
    draw.rectangle((78, 177, 1745, 182), fill=BLUE)
    draw.text((83, 61), title, font=bold, fill=BLACK)
    draw.text((83, 121), f"Кейс {case_code}   ·   {doctor}", font=regular, fill=GRAY)
    # Crop transparent margins only; preserve all nontransparent original logo pixels.
    logo_box = logo.getchannel("A").getbbox()
    emblem = logo.crop(logo_box)
    emblem.thumbnail((140, 150), resample=Image.Resampling.LANCZOS)
    canvas.paste(emblem, (CANVAS[0] - emblem.width - 92, 26), emblem)

    def panel(x: int, stage_date: str, media: Asset | None, label: str):
        draw.rounded_rectangle((x, 225, x + 820, 942), radius=20, fill="#F6F8FA", outline="#D5DFE6", width=3)
        draw.text((x + 25, 238), label, font=bold, fill=BLUE)
        draw.text((x + 195, 249), stage_date, font=regular, fill=GRAY)
        image_box = (x + 15, 322, 790, 566)
        if media is None:
            draw.text((x + 210, 590), "НЕТ ИЗОБРАЖЕНИЯ", font=label_font, fill=GRAY)
        else:
            photo = _read_photo(media)
            _paste_contained(canvas, photo, image_box)
            if not media.alignment_confirmed:
                draw.text((x + 26, 899), "Масштаб и ориентиры требуют проверки", font=label_font, fill=GRAY)

    panel(86, date_a, before, "ДО")
    panel(1014, date_b, after, "ПОСЛЕ")
    draw.text((88, 974), "Внутреннее клиническое сравнение. Для публикации требуется отдельное согласие.", font=label_font, fill=GRAY)
    draw.rectangle((88, 1026, 1850, 1030), fill=GOLD)
    out = io.BytesIO()
    canvas.save(out, format="JPEG", quality=94, subsampling=0, dpi=(96, 96))
    return out.getvalue()


def _zip_file(name: str, contents: bytes) -> zipfile.ZipInfo:
    item = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    item.compress_type = zipfile.ZIP_DEFLATED
    item.external_attr = (0o600 << 16)
    return item


def build_internal_comparison(
    *,
    case_code: str,
    doctor: str,
    date_a: str,
    date_b: str,
    assets: list[Asset],
    regular_font: str | Path,
    bold_font: str | Path,
    slot_ids: list[str] | None = None,
    export_scope: str = "internal",
    test_font: bool = False,
) -> Presentation:
    """Generate an INTERNAL-only JPEG/ZIP version; no persistent writes.

    A future case service must handle ACLs, source and export version storage,
    consent, clinician confirmation, and audit before exposing any endpoint.
    """
    if export_scope != "internal":
        raise PermissionError("Публичный экспорт отключён до проверки согласия и прав.")
    code = _clean_label(case_code, 80, "Идентификатор кейса")
    if not re.fullmatch(r"[A-Za-zА-Яа-яЁё0-9_-]{1,80}", code):
        raise ValueError("Идентификатор кейса должен быть псевдонимом без пути.")
    clinician = _clean_label(doctor, 120, "Врач")
    date_a, date_b = _check_date(date_a), _check_date(date_b)
    if date_a >= date_b:
        raise ValueError("Дата «ДО» должна быть строго раньше даты «ПОСЛЕ».")
    slots = _load_protocol()
    by_slot = {x["id"]: x for x in slots}
    images = {}
    for media in assets:
        if not isinstance(media, Asset) or media.slot_id not in by_slot:
            raise ValueError("Неизвестный диагностический план.")
        key = (_check_date(media.stage_date), media.slot_id)
        if key in images:
            raise ValueError("Повторный оригинал одного ракурса требует отдельной ревизии.")
        # Eagerly validate all images, not just those in the selected comparison.
        _read_photo(media)
        images[key] = media
    if slot_ids is None:
        selected = [s for s in slots if (date_a, s["id"]) in images or (date_b, s["id"]) in images]
    else:
        if len(set(slot_ids)) != len(slot_ids) or any(sid not in by_slot for sid in slot_ids):
            raise ValueError("Неизвестный или повторяющийся слот.")
        selected = [by_slot[sid] for sid in slot_ids]
    if not selected:
        raise ValueError("Нет изображений или выбранных диагностических планов.")
    # Loaded original as a byte-exact, checked asset.
    logo = _read_logo()
    regular = _font(regular_font, 26, test_font=test_font)
    bold = _font(bold_font, 50, test_font=test_font)
    label_font = _font(regular_font, 22, test_font=test_font)
    slides, summary = [], []
    for index, slot in enumerate(selected, 1):
        a, b = images.get((date_a, slot["id"])), images.get((date_b, slot["id"]))
        jpeg = _draw_slide(code, clinician, slot["title"], date_a, date_b, a, b,
                           regular, bold, label_font, logo)
        filename = f"{index:02d}-{slot['id']}.jpg"
        slides.append((filename, jpeg))
        summary.append({
            "slot_id": slot["id"],
            "jpeg": filename,
            "jpeg_sha256": hashlib.sha256(jpeg).hexdigest(),
            "before_original_sha256": hashlib.sha256(a.original).hexdigest() if a else None,
            "after_original_sha256": hashlib.sha256(b.original).hexdigest() if b else None,
            "missing": [d for d, m in ((date_a, a), (date_b, b)) if m is None],
            "alignment_confirmed": bool(a and b and a.alignment_confirmed and b.alignment_confirmed),
        })
    manifest = {
        "spec": "AZ-CP-001", "prototype": True, "scope": "internal",
        "case_code": code, "doctor": clinician,
        "dates": [date_a, date_b],
        "protocol": "az-cp-001-seed", "protocol_status": "PENDING_SLOT_TO_SLIDE_MATCH",
        "logo_sha256": LOGO_SHA256, "canvas": list(CANVAS),
        "slides": summary,
    }
    encoded = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w") as archive:
        for name, jpeg in slides:
            archive.writestr(_zip_file(name, jpeg), jpeg)
        archive.writestr(_zip_file("manifest.json", encoded), encoded)
    return Presentation(tuple(slides), manifest, bundle.getvalue())
