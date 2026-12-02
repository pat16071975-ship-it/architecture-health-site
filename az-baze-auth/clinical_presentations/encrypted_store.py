"""AZ-CP-001 SOURCE-ONLY encrypted clinical object store (NOT registered).

Medical payloads are AES-256-GCM ciphertext in a separate, restricted private
SQLite case database. Never put this database or the encryption keys in the
AZ BAZE authentication DB, public site root, Git, logs or public backups.
Actual disk encryption, backup custody, retention and deployment remain STOP
gates requiring a separate approval and independent audit.

Metadata such as case labels and stage notes in cp_cases/cp_stages remains
sensitive plaintext: the entire private DB needs OS-level restrictions and
encrypted disk/backup. This module protects original image and exported ZIP
payloads at the application layer, not metadata.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
import secrets
import sqlite3

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import case_store
from .engine import Asset, build_internal_comparison, _load_protocol, MAX_IMAGE_BYTES

MAX_ZIP_BYTES = 100 * 1024 * 1024
MAX_CASE_BYTES = 512 * 1024 * 1024
MAX_ORIGINALS_PER_CASE = 500

SCHEMA = """
CREATE TABLE IF NOT EXISTS cp_enc_originals (
 id TEXT PRIMARY KEY, scope_key TEXT NOT NULL,
 case_id TEXT NOT NULL REFERENCES cp_cases(id) ON DELETE RESTRICT,
 stage_id TEXT NOT NULL REFERENCES cp_stages(id) ON DELETE RESTRICT,
 slot_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision > 0),
 mime_type TEXT NOT NULL CHECK(mime_type IN ('image/png','image/jpeg')),
 key_id TEXT NOT NULL, nonce BLOB NOT NULL CHECK(length(nonce)=12),
 ciphertext BLOB NOT NULL, sha256 TEXT NOT NULL, size_bytes INTEGER NOT NULL
 CHECK(size_bytes > 0 AND size_bytes <= 12582912),
 created_by INTEGER NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(stage_id,slot_id,revision)
);
CREATE INDEX IF NOT EXISTS ix_cp_enc_originals_case
 ON cp_enc_originals(case_id,stage_id,slot_id,revision);
CREATE TABLE IF NOT EXISTS cp_enc_versions (
 id TEXT PRIMARY KEY, scope_key TEXT NOT NULL,
 case_id TEXT NOT NULL REFERENCES cp_cases(id) ON DELETE RESTRICT,
 version INTEGER NOT NULL CHECK(version > 0),
 before_date TEXT NOT NULL, after_date TEXT NOT NULL,
 key_id TEXT NOT NULL, nonce BLOB NOT NULL CHECK(length(nonce)=12),
 ciphertext BLOB NOT NULL, sha256 TEXT NOT NULL, size_bytes INTEGER NOT NULL
 CHECK(size_bytes > 0 AND size_bytes <= 104857600),
 created_by INTEGER NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(case_id,version), CHECK(before_date < after_date)
);
CREATE INDEX IF NOT EXISTS ix_cp_enc_versions_case
 ON cp_enc_versions(case_id,version);
"""


def _ensure_private_database(conn: sqlite3.Connection) -> None:
    """Never allow medical ciphertext to share the AZ BAZE auth users DB."""
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' "
        "AND name IN ('users','permissions') LIMIT 1"
    ).fetchone() is not None:
        raise RuntimeError("Clinical media must use a separate private database")


def init_schema(conn: sqlite3.Connection) -> None:
    """Explicit test/migration entry point; never invoked by GET or app startup."""
    _ensure_private_database(conn)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)


@dataclass(frozen=True)
class ProtectedVersion:
    version_id: str
    number: int
    slide_count: int


class SecretKeyRing:
    """Externally provided 256-bit secrets; old keys required for old versions.

    This class does NOT generate, persist, export, or log real service keys.
    The actual key provider must be authenticated and separate from the DB.
    """

    def __init__(self, *, write_key_id: str, keys: dict[str, bytes]):
        if not isinstance(keys, dict) or not keys:
            raise ValueError("An external encryption key mapping is required")
        if not isinstance(write_key_id, str) or write_key_id not in keys:
            raise ValueError("Active write key is missing")
        self.__keys = {}
        for identifier, value in keys.items():
            if not isinstance(identifier, str) or not re.fullmatch(r"[a-z0-9_-]{1,32}", identifier):
                raise ValueError("Invalid key identifier")
            if not isinstance(value, bytes) or len(value) != 32:
                raise ValueError("Only 256-bit AES-GCM keys are supported")
            self.__keys[identifier] = value
        self.write_key_id = write_key_id

    def __repr__(self):
        return "SecretKeyRing(<redacted>)"

    def encrypt(self, original: bytes, metadata: dict) -> tuple[str, bytes, bytes]:
        identifier = self.write_key_id
        nonce = secrets.token_bytes(12)
        sealed = AESGCM(self.__keys[identifier]).encrypt(
            nonce, original, _aad(metadata, identifier),
        )
        return identifier, nonce, sealed

    def decrypt(self, *, key_id: str, nonce: bytes, ciphertext: bytes, metadata: dict) -> bytes:
        key = self.__keys.get(key_id)
        if key is None:
            raise RuntimeError("Encrypted clinical object key unavailable")
        try:
            clear = AESGCM(key).decrypt(bytes(nonce), bytes(ciphertext), _aad(metadata, key_id))
        except (InvalidTag, ValueError, TypeError) as exc:
            raise RuntimeError("Encrypted clinical object integrity failure") from exc
        if hashlib.sha256(clear).hexdigest() != metadata["sha256"] or len(clear) != metadata["size"]:
            raise RuntimeError("Original clinical object SHA256/size mismatch")
        return clear


def _aad(metadata: dict, key_id: str) -> bytes:
    # Metadata is authenticated; swapping case/stage/slot/revision/position fails.
    return ("az-cp-001:v1:" + json.dumps(
        {**metadata, "key_id": key_id},
        sort_keys=True, ensure_ascii=True, separators=(",", ":"),
    )).encode("ascii")


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _case_usage(conn, case_id):
    original_bytes = conn.execute(
        "SELECT COALESCE(SUM(size_bytes),0),COUNT(*) FROM cp_enc_originals WHERE case_id=?",
        (case_id,),
    ).fetchone()
    version_bytes = conn.execute(
        "SELECT COALESCE(SUM(size_bytes),0) FROM cp_enc_versions WHERE case_id=?",
        (case_id,),
    ).fetchone()[0]
    return int(original_bytes[0]) + int(version_bytes), int(original_bytes[1])


def _original_metadata(row):
    # Exact tuple order defined in the SELECT of _latest_rows/read_original.
    (item_id, scope, case_id, stage_id, slot_id, rev, mime, key_id,
     nonce, ciphertext, sha, size) = row
    return {
        "type": "original", "id": item_id, "scope": scope, "case": case_id,
        "stage": stage_id, "slot": slot_id, "revision": rev, "mime": mime,
        "sha256": sha, "size": size,
    }


def _version_metadata(row):
    (item_id, scope, case_id, version, date_a, date_b, key_id,
     nonce, ciphertext, sha, size) = row
    return {
        "type": "version", "id": item_id, "scope": scope, "case": case_id,
        "version": version, "before": date_a, "after": date_b,
        "sha256": sha, "size": size,
    }


ORIGINAL_COLUMNS = ("o.id,o.scope_key,o.case_id,o.stage_id,o.slot_id,o.revision,"
                    "o.mime_type,o.key_id,o.nonce,o.ciphertext,o.sha256,o.size_bytes")
VERSION_COLUMNS = ("v.id,v.scope_key,v.case_id,v.version,v.before_date,v.after_date,"
                   "v.key_id,v.nonce,v.ciphertext,v.sha256,v.size_bytes")


def add_original(conn: sqlite3.Connection, ring: SecretKeyRing, *,
                 case_id, scope_key, actor_id, stage_id, slot_id,
                 original: bytes, mime_type: str,
                 local_antivirus_scan=None,
                 video_still_confirmed: bool = False) -> tuple[str, int]:
    """Append encrypted revision, fail closed without a local AV verdict.

    The scanner must be an approved on-premises validator, never a remote
    model, external messaging service or user-controlled boolean. This source
    stage does not select or install an antivirus provider.
    """
    _ensure_private_database(conn)
    case_store._require(conn, case_id, scope_key, actor_id, "edit")
    allowed = {r["id"] for r in _load_protocol() if not r["allow_video"]}
    kind = None
    if slot_id not in allowed:
        # Exact source-slide identities rather than inferred clinical plans.
        from .protected_30slide import parse_slot
        match = parse_slot(slot_id)
        if match is None:
            raise ValueError("Only known source-slide cells are supported")
        kind = match[0]
    if kind == "m" and video_still_confirmed is not True:
        raise PermissionError("Video still requires explicit clinician confirmation")
    if kind != "m" and video_still_confirmed is not False:
        raise ValueError("Video confirmation only belongs to video stills")
    case_store._check_image(original, mime_type)
    if not callable(local_antivirus_scan):
        raise RuntimeError("Approved local antivirus scanner is required")
    if local_antivirus_scan(original, mime_type) is not True:
        raise PermissionError("Clinical image rejected by local antivirus scanner")
    with case_store._write(conn):
        case_store._require(conn, case_id, scope_key, actor_id, "edit")
        stage = conn.execute(
            "SELECT case_id FROM cp_stages WHERE id=?", (stage_id,)
        ).fetchone()
        if stage is None or stage[0] != case_id:
            raise PermissionError("Stage is outside the authorized case")
        used, count = _case_usage(conn, case_id)
        if count >= MAX_ORIGINALS_PER_CASE or used + len(original) > MAX_CASE_BYTES:
            raise ValueError("Clinical case storage quota exceeded")
        revision = conn.execute(
            "SELECT COALESCE(MAX(revision),0)+1 FROM cp_enc_originals "
            "WHERE stage_id=? AND slot_id=?",
            (stage_id, slot_id),
        ).fetchone()[0]
        object_id = secrets.token_hex(16)
        raw = bytes(original)
        metadata = {
            "type": "original", "id": object_id, "scope": scope_key,
            "case": case_id, "stage": stage_id, "slot": slot_id,
            "revision": revision, "mime": mime_type,
            "sha256": _digest(raw), "size": len(raw),
        }
        key_id, nonce, ciphertext = ring.encrypt(raw, metadata)
        conn.execute(
            "INSERT INTO cp_enc_originals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (object_id, scope_key, case_id, stage_id, slot_id, revision,
             mime_type, key_id, nonce, ciphertext, metadata["sha256"],
             len(raw), actor_id, case_store._utc()),
        )
        case_store._audit(conn, case_id, actor_id, "encrypted_original.added",
                          slot_id + ":" + str(revision))
    return object_id, revision


def _latest_rows(conn, *, case_id, scope_key, dates):
    return conn.execute(
        "SELECT " + ORIGINAL_COLUMNS + ",s.stage_date "
        "FROM cp_enc_originals o JOIN cp_stages s ON s.id=o.stage_id "
        "WHERE o.case_id=? AND o.scope_key=? AND s.case_id=? "
        "AND s.stage_date IN (?,?) AND o.revision=("
        "SELECT MAX(x.revision) FROM cp_enc_originals x "
        "WHERE x.stage_id=o.stage_id AND x.slot_id=o.slot_id) "
        "ORDER BY s.stage_date,o.slot_id",
        (case_id, scope_key, case_id, *dates),
    ).fetchall()


def _latest_assets(conn, ring, *, case_id, scope_key, dates):
    result = []
    for row in _latest_rows(conn, case_id=case_id, scope_key=scope_key, dates=dates):
        metadata = _original_metadata(row[:12])
        clear = ring.decrypt(
            key_id=row[7], nonce=row[8], ciphertext=row[9], metadata=metadata,
        )
        result.append(Asset(row[12], row[4], clear, row[6], False))
    return result


def read_original(conn, ring, *, case_id, scope_key, actor_id, object_id) -> bytes:
    """Read only for explicit per-case view permission; every read is audited."""
    _ensure_private_database(conn)
    with case_store._write(conn):
        case_store._require(conn, case_id, scope_key, actor_id, "view")
        row = conn.execute(
            "SELECT " + ORIGINAL_COLUMNS + " FROM cp_enc_originals o "
            "WHERE o.id=? AND o.case_id=? AND o.scope_key=?",
            (object_id, case_id, scope_key),
        ).fetchone()
        if row is None:
            raise PermissionError("Original unavailable")
        clear = ring.decrypt(
            key_id=row[7], nonce=row[8], ciphertext=row[9],
            metadata=_original_metadata(row),
        )
        case_store._audit(conn, case_id, actor_id, "encrypted_original.read")
        return clear


def render_secure_version(conn, ring, *, case_id, scope_key, actor_id,
                          date_a, date_b, regular_font, bold_font,
                          test_font=False) -> ProtectedVersion:
    """Build and atomically save an immutable, ENCRYPTED internal JPEG/ZIP."""
    _ensure_private_database(conn)
    date_a, date_b = case_store._day(date_a), case_store._day(date_b)
    if date_a >= date_b:
        raise ValueError("Before date must be strictly earlier")
    _ensure_private_database(conn)
    with case_store._write(conn):
        case_store._require(conn, case_id, scope_key, actor_id, "export")
        case_store._require(conn, case_id, scope_key, actor_id, "view")
        case = case_store._case(conn, case_id, scope_key)
        assets = _latest_assets(
            conn, ring, case_id=case_id, scope_key=scope_key,
            dates=(date_a, date_b),
        )
        result = build_internal_comparison(
            case_code=case[1], doctor=case[2], date_a=date_a, date_b=date_b,
            assets=assets, regular_font=regular_font, bold_font=bold_font,
            test_font=test_font, export_scope="internal",
        )
        zip_bytes = result.zip_bytes
        if not zip_bytes or len(zip_bytes) > MAX_ZIP_BYTES:
            raise ValueError("Encrypted presentation export exceeds limit")
        used, _count = _case_usage(conn, case_id)
        if used + len(zip_bytes) > MAX_CASE_BYTES:
            raise ValueError("Clinical case storage quota exceeded")
        version = conn.execute(
            "SELECT COALESCE(MAX(version),0)+1 FROM cp_enc_versions WHERE case_id=?",
            (case_id,),
        ).fetchone()[0]
        object_id = secrets.token_hex(16)
        metadata = {
            "type": "version", "id": object_id, "scope": scope_key,
            "case": case_id, "version": version,
            "before": date_a, "after": date_b,
            "sha256": _digest(zip_bytes), "size": len(zip_bytes),
        }
        key_id, nonce, ciphertext = ring.encrypt(zip_bytes, metadata)
        conn.execute(
            "INSERT INTO cp_enc_versions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (object_id, scope_key, case_id, version, date_a, date_b,
             key_id, nonce, ciphertext, metadata["sha256"],
             len(zip_bytes), actor_id, case_store._utc()),
        )
        case_store._audit(conn, case_id, actor_id, "encrypted_version.created",
                          str(version))
        return ProtectedVersion(object_id, version, len(result.slides))


def read_secure_version(conn, ring, *, case_id, scope_key, actor_id, version_id) -> bytes:
    """Authenticated download of an old immutable ZIP, including audit event."""
    with case_store._write(conn):
        case_store._require(conn, case_id, scope_key, actor_id, "export")
        row = conn.execute(
            "SELECT " + VERSION_COLUMNS + " FROM cp_enc_versions v "
            "WHERE v.id=? AND v.case_id=? AND v.scope_key=?",
            (version_id, case_id, scope_key),
        ).fetchone()
        if row is None:
            raise PermissionError("Version unavailable")
        result = ring.decrypt(
            key_id=row[6], nonce=row[7], ciphertext=row[8],
            metadata=_version_metadata(row),
        )
        case_store._audit(conn, case_id, actor_id, "encrypted_version.read")
        return result


def verify_case_recovery(conn, ring, *, case_id, scope_key, actor_id) -> dict:
    """Read-only integrity verification of ALL saved case media and versions.

    Use this against an independently restored isolated DB to verify backups.
    The verification returns counts only, never raw medical content.
    """
    _ensure_private_database(conn)
    case_store._require(conn, case_id, scope_key, actor_id, "manage")
    originals = conn.execute(
        "SELECT " + ORIGINAL_COLUMNS + " FROM cp_enc_originals o "
        "WHERE o.case_id=? AND o.scope_key=? ORDER BY o.id",
        (case_id, scope_key),
    ).fetchall()
    versions = conn.execute(
        "SELECT " + VERSION_COLUMNS + " FROM cp_enc_versions v "
        "WHERE v.case_id=? AND v.scope_key=? ORDER BY v.id",
        (case_id, scope_key),
    ).fetchall()
    for row in originals:
        ring.decrypt(key_id=row[7], nonce=row[8], ciphertext=row[9],
                     metadata=_original_metadata(row))
    for row in versions:
        ring.decrypt(key_id=row[6], nonce=row[7], ciphertext=row[8],
                     metadata=_version_metadata(row))
    return {"originals": len(originals), "versions": len(versions), "verified": True}
