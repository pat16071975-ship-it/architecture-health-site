"""AZ-CP-006 guarded AZ BAZE site integration.

The site is unchanged unless AZBAZE_CLINICAL_SITE_MODE=protected. This module
only mounts the independently checked AES-GCM/ACL protected Blueprint with
trusted in-process providers. It does NOT turn the offline HTML/IndexedDB
prototype into a clinical web app or create storage, keys, or schema.
"""
from __future__ import annotations

import importlib
import os

from flask import request

from .engine import MAX_IMAGE_BYTES
from .secure_integration import build_secure_source_only_adapter
from .secure_web import MAX_MULTIPART_OVERHEAD

MODE_ENV = "AZBAZE_CLINICAL_SITE_MODE"
ENABLED_VALUE = "protected"
TRUSTED_PROVIDER_MODULE = "az_cp_trusted_runtime"  # deployment-owned, NOT part of public GitHub
PROVIDER_CONTRACT = "AZCP_TRUSTED_RUNTIME_V1"
REQUIRED_CALLBACKS = (
    "open_private_case_db",
    "encryption_keyring",
    "local_antivirus_scan",
    "font_paths",
)
PHOTO_REQUEST_LIMIT = MAX_IMAGE_BYTES + MAX_MULTIPART_OVERHEAD


def _trusted_provider(module):
    if getattr(module, "AZCP_PROVIDER_CONTRACT", None) != PROVIDER_CONTRACT:
        raise RuntimeError("AZ clinical provider contract unavailable")
    for name in REQUIRED_CALLBACKS:
        if not callable(getattr(module, name, None)):
            raise RuntimeError("AZ clinical provider contract unavailable")
    return module


def configure_clinical_site(app, existing_auth_db, *,
                            settings=None, load_provider=None):
    """Mount only after explicit protected-mode release configuration.

    Missing, unknown or incomplete provider => startup STOP, never plaintext
    fallback. No private provider import or case-storage read when disabled.
    """
    settings = os.environ if settings is None else settings
    setting = settings.get(MODE_ENV, "").strip()
    if setting in ("", "disabled"):
        return False
    if setting != ENABLED_VALUE:
        raise RuntimeError("Unsupported clinical site mode")
    if app.extensions.get("az_cp_protected_mounted"):
        raise RuntimeError("Clinical site already mounted")
    if not callable(existing_auth_db):
        raise RuntimeError("Trusted AZ BAZE auth database unavailable")
    if not settings.get("AZBAZE_CLINICAL_CASE_DB", "").strip():
        raise RuntimeError("Protected clinical database configuration unavailable")
    try:
        private = (load_provider() if load_provider is not None
                   else importlib.import_module(TRUSTED_PROVIDER_MODULE))
    except (ImportError, OSError, RuntimeError) as exc:
        # Never start an incomplete deployment. Do not expose paths/keys.
        raise RuntimeError("Approved clinical runtime provider unavailable") from None
    private = _trusted_provider(private)
    # Construct the protected Flask blueprint before registering any route.
    blueprint = build_secure_source_only_adapter(
        existing_auth_db=existing_auth_db,
        open_private_case_db=private.open_private_case_db,
        encryption_keyring=private.encryption_keyring,
        local_antivirus_scan=private.local_antivirus_scan,
        font_paths=private.font_paths,
    )

    @app.before_request
    def _protected_upload_limit():
        # The existing global Flask limit is NOT raised. Only authenticated
        # clinical photo-upload requests receive the specific larger cap;
        # secure_web.protect() independently checks CSRF and actual bytes.
        if request.method == "POST" and request.path.startswith("/clinical-presentations/"):
            if (request.path.startswith("/clinical-presentations/cases/")
                    and request.path.endswith(("/photos", "/editor/assets"))):
                request.max_content_length = PHOTO_REQUEST_LIMIT
            else:
                request.max_content_length = 128 * 1024

    app.register_blueprint(blueprint)
    app.extensions["az_cp_protected_mounted"] = True
    return True


def inject_home_clinical_link(html, *, mounted, can_access):
    """Do not show a dead or unauthorized navigation destination."""
    if not mounted or not can_access or 'id="az-clinical-menu"' in html:
        return html
    if "</nav>" not in html:
        return html
    link = ('<a class="menu-btn active" href="/clinical-presentations" '
            'id="az-clinical-menu">Клинические презентации</a>\n')
    return html.replace("</nav>", link + "</nav>", 1)
