"""AZ-CP-001 SOURCE-ONLY case persistence.

No Flask registration and no automatic schema migration. The trusted caller
must authenticate the actor and resolve scope_key server-side. This prototype
MUST NOT be deployed before an independent review of medical-data storage,
backups, ACL integration and encryption-at-rest requirements.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import io
import re
import secrets
import sqlite3

from PIL import Image, UnidentifiedImageError

from .engine import Asset, MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS, build_internal_comparison, _load_protocol

SCHEMA = """
CREATE TABLE IF NOT EXISTS cp_cases (
  id TEXT PRIMARY KEY, scope_key TEXT NOT NULL, case_code TEXT NOT NULL,
  doctor_label TEXT NOT NULL, exam_type TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '', created_by INTEGER NOT NULL,
  created_at TEXT NOT NULL, UNIQUE(scope_key, case_code),
  CHECK(exam_type IN ('functional','before_after','timeline'))
);
CREATE TABLE IF NOT EXISTS cp_access (
  case_id TEXT NOT NULL REFERENCES cp_cases(id), actor_id INTEGER NOT NULL,
  capability TEXT NOT NULL CHECK(capability IN ('view','edit','export','manage')),
  PRIMARY KEY(case_id, actor_id, capability)
);
CREATE TABLE IF NOT EXISTS cp_stages (
  id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cp_cases(id),
  stage_date TEXT NOT NULL, stage_label TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '', created_by INTEGER NOT NULL,
  created_at TEXT NOT NULL, UNIQUE(case_id, stage_date)
);
CREATE TABLE IF NOT EXISTS cp_media (
  id TEXT PRIMARY KEY, stage_id TEXT NOT NULL REFERENCES cp_stages(id),
  slot_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision > 0),
  mime_type TEXT NOT NULL, original_bytes BLOB NOT NULL,
  sha256 TEXT NOT NULL, alignment_confirmed INTEGER NOT NULL DEFAULT 0,
  uploaded_by INTEGER NOT NULL, uploaded_at TEXT NOT NULL,
  UNIQUE(stage_id, slot_id, revision)
);
CREATE INDEX IF NOT EXISTS ix_cp_media_stage ON cp_media(stage_id,slot_id,revision);
CREATE TABLE IF NOT EXISTS cp_versions (
  id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cp_cases(id),
  version INTEGER NOT NULL CHECK(version > 0), before_date TEXT NOT NULL,
  after_date TEXT NOT NULL, zip_bytes BLOB NOT NULL, sha256 TEXT NOT NULL,
  manifest_json TEXT NOT NULL, created_by INTEGER NOT NULL,
  created_at TEXT NOT NULL, UNIQUE(case_id, version)
);
CREATE TABLE IF NOT EXISTS cp_audit (
  id INTEGER PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cp_cases(id),
  actor_id INTEGER NOT NULL, action TEXT NOT NULL, created_at TEXT NOT NULL,
  details TEXT NOT NULL DEFAULT ''
);
"""

_CAPABILITIES = ("view", "edit", "export", "manage")
_MIMES = {"image/png": "PNG", "image/jpeg": "JPEG"}


def init_schema(conn: sqlite3.Connection) -> None:
    """Explicit, controlled migration only; never run from ordinary GET."""
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)


@contextmanager
def _write(conn):
    if conn.in_transaction:
        raise RuntimeError("Nested case-store transaction prohibited")
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def _utc():
    return datetime.now(timezone.utc).isoformat()


def _id():
    return secrets.token_hex(16)


def _label(value, limit=120):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise ValueError("Invalid field length")
    value = value.strip()
    if any(ord(x) < 32 or ord(x) == 127 for x in value):
        raise ValueError("Control characters prohibited")
    return value


def _optional_text(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError("Invalid note length")
    if any((ord(ch) < 32 and ch not in "\n\r\t") or ord(ch) == 127 for ch in value):
        raise ValueError("Control characters prohibited")
    return value.strip()


def _day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Invalid stage date")
    return date.fromisoformat(value).isoformat()


def _actor(actor_id):
    if type(actor_id) is not int or actor_id <= 0:
        raise ValueError("Authenticated numeric actor ID required")
    return actor_id


def _case(conn, case_id, scope_key):
    scope_key = _label(scope_key, 80)
    row = conn.execute("SELECT id,case_code,doctor_label FROM cp_cases "
                       "WHERE id=? AND scope_key=?", (case_id, scope_key)).fetchone()
    if row is None:
        raise PermissionError("Case unavailable")
    return row


def _require(conn, case_id, scope_key, actor_id, capability):
    _case(conn, case_id, scope_key)
    _actor(actor_id)
    row = conn.execute("SELECT 1 FROM cp_access WHERE case_id=? AND actor_id=? "
                       "AND capability=?", (case_id, actor_id, capability)).fetchone()
    if row is None:
        raise PermissionError("Case access denied")


def _audit(conn, case_id, actor_id, action, details=""):
    conn.execute("INSERT INTO cp_audit(case_id,actor_id,action,created_at,details)"
                 " VALUES(?,?,?,?,?)", (case_id, actor_id, action, _utc(), details))


def create_case(conn, *, scope_key, case_code, doctor_label, actor_id,
                exam_type="functional", description=""):
    """The trusted caller supplies scope and actor, NOT public form fields."""
    scope_key = _label(scope_key, 80)
    case_code = _label(case_code, 80)
    doctor_label = _label(doctor_label)
    description = _optional_text(description, 1000)
    if exam_type not in ("functional", "before_after", "timeline"):
        raise ValueError("Invalid examination protocol")
    _actor(actor_id)
    if not re.fullmatch(r"[A-Za-zА-Яа-яЁё0-9_-]+", case_code):
        raise ValueError("Opaque case code required; no personal identifiers")
    case_id = _id()
    with _write(conn):
        conn.execute("INSERT INTO cp_cases "
                     "(id,scope_key,case_code,doctor_label,exam_type,description,created_by,created_at) "
                     "VALUES(?,?,?,?,?,?,?,?)",
                     (case_id, scope_key, case_code, doctor_label,
                      exam_type, description, actor_id, _utc()))
        for capability in _CAPABILITIES:
            conn.execute("INSERT INTO cp_access VALUES(?,?,?)",
                         (case_id, actor_id, capability))
        _audit(conn, case_id, actor_id, "case.created")
    return case_id


def grant(conn, *, case_id, scope_key, actor_id, recipient_id, capabilities):
    """No implicit admin privilege: only an explicit case manager may grant."""
    _actor(recipient_id)
    selected = tuple(capabilities)
    if not selected or len(set(selected)) != len(selected) or not set(selected) <= set(_CAPABILITIES):
        raise ValueError("Invalid grant")
    with _write(conn):
        _require(conn, case_id, scope_key, actor_id, "manage")
        for cap in selected:
            conn.execute("INSERT OR IGNORE INTO cp_access VALUES(?,?,?)",
                         (case_id, recipient_id, cap))
        _audit(conn, case_id, actor_id, "case.grant", ",".join(sorted(selected)))


def list_cases(conn, *, scope_key, actor_id):
    """Never reveal case metadata of another scope or an ungranted case."""
    _actor(actor_id)
    return conn.execute(
        "SELECT c.id,c.case_code,c.doctor_label FROM cp_cases c "
        "JOIN cp_access a ON a.case_id=c.id AND a.actor_id=? AND a.capability='view' "
        "WHERE c.scope_key=? ORDER BY c.created_at,c.id",
        (actor_id, _label(scope_key, 80)),
    ).fetchall()


def add_stage(conn, *, case_id, scope_key, actor_id, stage_date,
              stage_label="", note=""):
    stage_date = _day(stage_date)
    stage_label = _optional_text(stage_label, 120)
    note = _optional_text(note, 1000)
    stage_id = _id()
    with _write(conn):
        _require(conn, case_id, scope_key, actor_id, "edit")
        conn.execute("INSERT INTO cp_stages "
                     "(id,case_id,stage_date,stage_label,note,created_by,created_at) "
                     "VALUES(?,?,?,?,?,?,?)",
                     (stage_id, case_id, stage_date, stage_label, note,
                      actor_id, _utc()))
        _audit(conn, case_id, actor_id, "stage.created", stage_date)
    return stage_id


def _check_image(raw, mime_type):
    if mime_type not in _MIMES or not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_IMAGE_BYTES:
        raise ValueError("Only bounded original JPEG/PNG bytes are supported")
    try:
        # Pillow requires verify() to run immediately after opening the image.
        # Inspect EXIF on a fresh instance only after file-integrity validation.
        with Image.open(io.BytesIO(raw)) as probe:
            if probe.format != _MIMES[mime_type] or probe.width * probe.height > MAX_IMAGE_PIXELS:
                raise ValueError("Image format or dimensions invalid")
            probe.verify()
        with Image.open(io.BytesIO(raw)) as im:
            if im.getexif().get(274, 1) in (2, 4, 5, 7):
                raise ValueError("EXIF mirror requires clinical review")
            im.load()
    except (OSError, UnidentifiedImageError) as exc:
        raise ValueError("Invalid original image") from exc


def add_photo(conn, *, case_id, scope_key, actor_id, stage_id, slot_id, original, mime_type):
    """Append immutable revision. Never overwrite bytes from earlier treatment."""
    valid = {s["id"] for s in _load_protocol() if not s["allow_video"]}
    if slot_id not in valid:
        raise ValueError("Unknown or video-only slot")
    _check_image(original, mime_type)
    asset_id = _id()
    with _write(conn):
        _require(conn, case_id, scope_key, actor_id, "edit")
        stage = conn.execute("SELECT case_id FROM cp_stages WHERE id=?", (stage_id,)).fetchone()
        if stage is None or stage[0] != case_id:
            raise PermissionError("Stage unavailable")
        rev = conn.execute("SELECT COALESCE(MAX(revision),0)+1 FROM cp_media "
                           "WHERE stage_id=? AND slot_id=?", (stage_id, slot_id)).fetchone()[0]
        conn.execute("INSERT INTO cp_media VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (asset_id, stage_id, slot_id, rev, mime_type, original,
                      hashlib.sha256(original).hexdigest(), 0, actor_id, _utc()))
        _audit(conn, case_id, actor_id, "photo.added", f"{slot_id}:{rev}")
    return asset_id, rev


def get_timeline(conn, *, case_id, scope_key, actor_id):
    _require(conn, case_id, scope_key, actor_id, "view")
    return conn.execute(
        "SELECT s.stage_date,s.id,m.slot_id,m.revision,m.mime_type,m.sha256 "
        "FROM cp_stages s LEFT JOIN cp_media m ON m.stage_id=s.id "
        "WHERE s.case_id=? ORDER BY s.stage_date,m.slot_id,m.revision",
        (case_id,),
    ).fetchall()


def latest_photos(conn, *, case_id, scope_key, actor_id, dates):
    """Resolve revisions only within the authorized case, never across patients."""
    _require(conn, case_id, scope_key, actor_id, "view")
    normalized = tuple(_day(v) for v in dates)
    if len(normalized) != 2 or normalized[0] >= normalized[1]:
        raise ValueError("Comparison dates must be strictly chronological")
    rows = conn.execute(
        "SELECT s.stage_date,m.slot_id,m.original_bytes,m.mime_type,m.sha256 "
        "FROM cp_media m JOIN cp_stages s ON s.id=m.stage_id "
        "WHERE s.case_id=? AND s.stage_date IN (?,?) AND m.revision=("
        "SELECT MAX(x.revision) FROM cp_media x "
        "WHERE x.stage_id=m.stage_id AND x.slot_id=m.slot_id) "
        "ORDER BY s.stage_date,m.slot_id",
        (case_id, *normalized),
    ).fetchall()
    assets = []
    for stage_date, slot, original, mime, stored_sha256 in rows:
        # Verify ORIGINAL stored bytes before decoding, displaying or rendering.
        # A visually valid but altered PNG/JPEG must never silently pass.
        payload = bytes(original)
        if hashlib.sha256(payload).hexdigest() != stored_sha256:
            raise RuntimeError("Stored original image integrity mismatch")
        assets.append(Asset(stage_date, slot, payload, mime, False))
    return assets


def render_version(conn, *, case_id, scope_key, actor_id, date_a, date_b,
                   regular_font, bold_font, test_font=False):
    """Internal ZIP snapshot; source image history is never changed.

    Caller must provide verified Montserrat fonts. test_font must never be
    surfaced as a web request parameter; it exists only for isolated tests.
    """
    _require(conn, case_id, scope_key, actor_id, "export")
    _require(conn, case_id, scope_key, actor_id, "view")
    case = _case(conn, case_id, scope_key)
    assets = latest_photos(conn, case_id=case_id, scope_key=scope_key,
                           actor_id=actor_id, dates=(date_a, date_b))
    result = build_internal_comparison(
        case_code=case[1], doctor=case[2], date_a=date_a, date_b=date_b,
        assets=assets, regular_font=regular_font, bold_font=bold_font,
        test_font=test_font, export_scope="internal",
    )
    import json
    version_id = _id()
    with _write(conn):
        _require(conn, case_id, scope_key, actor_id, "export")
        version = conn.execute("SELECT COALESCE(MAX(version),0)+1 FROM cp_versions "
                               "WHERE case_id=?", (case_id,)).fetchone()[0]
        conn.execute("INSERT INTO cp_versions VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (version_id, case_id, version, date_a, date_b,
                      result.zip_bytes, hashlib.sha256(result.zip_bytes).hexdigest(),
                      json.dumps(result.manifest, ensure_ascii=False, sort_keys=True),
                      actor_id, _utc()))
        _audit(conn, case_id, actor_id, "presentation.created", str(version))
    return version_id, version


def case_capabilities(conn, *, case_id, scope_key, actor_id):
    """For UI affordances only; every write still checks server ACL."""
    _require(conn, case_id, scope_key, actor_id, "view")
    return frozenset(row[0] for row in conn.execute(
        "SELECT capability FROM cp_access WHERE case_id=? AND actor_id=?",
        (case_id, actor_id),
    ))



def list_versions(conn, *, case_id, scope_key, actor_id):
    """Only explicit export grantees can discover historical ZIP snapshots."""
    _require(conn, case_id, scope_key, actor_id, "export")
    return conn.execute(
        "SELECT id,version,before_date,after_date,sha256,created_at,manifest_json "
        "FROM cp_versions WHERE case_id=? ORDER BY version DESC",
        (case_id,),
    ).fetchall()


def get_version(conn, *, case_id, scope_key, actor_id, version_id):
    _require(conn, case_id, scope_key, actor_id, "export")
    row = conn.execute("SELECT zip_bytes,sha256 FROM cp_versions "
                       "WHERE id=? AND case_id=?", (version_id, case_id)).fetchone()
    if row is None:
        raise PermissionError("Presentation unavailable")
    payload = bytes(row[0])
    if hashlib.sha256(payload).hexdigest() != row[1]:
        raise RuntimeError("Presentation snapshot checksum mismatch")
    with _write(conn):
        _audit(conn, case_id, actor_id, "presentation.read")
    return payload
