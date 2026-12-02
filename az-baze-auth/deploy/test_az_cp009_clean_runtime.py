"""AZ-CP-009 source-only closure check; no app startup, SQL or G1.

The 22 files are a clinical overlay, not a standalone copy of AZ BAZE.
Existing app dependencies and template inheritance are checked against the
pre-clinical Git baseline. The protected clinical modules run from only the
verified allowlist in a fresh temporary directory and a dedicated venv.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from jinja2 import Environment, meta

import az_cp008_installer as install

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "fca41e2d1cefb4ee2c5efb2efb9e5c487810d05d"
MANIFEST = ROOT / "deploy/az_cp008_release_manifest.json"


def git(*args):
    return subprocess.check_output(
        ["git", "-C", str(ROOT), *args], text=True,
    ).strip()


def exact_blob(ref, relative):
    return git("rev-parse", "--verify", f"{ref}:az-baze-auth/{relative}")


def check_baseline(source_head, paths):
    # Resolve static local absolute imports from the overlaid app/server and
    # their existing local modules. This is Git/source evidence, not physical
    # proof; do not import the existing app or server (they can open databases).
    pending = ["app.py", "server.py"]
    visited = set()
    inherited = set()
    while pending:
        relative = pending.pop()
        if relative in visited:
            continue
        visited.add(relative)
        source_file = ROOT / relative
        if relative not in paths:
            assert exact_blob(BASELINE, relative) == exact_blob(source_head, relative), relative
            assert install.blob(source_file.read_bytes()) == exact_blob(source_head, relative), relative
            inherited.add(relative)
        for node in ast.walk(ast.parse(source_file.read_bytes(), filename=relative)):
            names = []
            if isinstance(node, ast.Import):
                names = [entry.name for entry in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for name in names:
                stem = name.replace(".", "/")
                for candidate in (stem + ".py", stem + "/__init__.py"):
                    if (ROOT / candidate).is_file():
                        # Clinical dependencies must be in the actual overlay;
                        # never treat a legacy clinical file as baseline.
                        if candidate.startswith("clinical_presentations/"):
                            assert candidate in paths, candidate
                        else:
                            pending.append(candidate)
                        break
    templates = [p for p in paths if p.startswith("templates/")]
    seen = set()
    while templates:
        relative = templates.pop()
        if relative in seen:
            continue
        seen.add(relative)
        source_file = ROOT / relative
        if relative not in paths:
            assert exact_blob(BASELINE, relative) == exact_blob(source_head, relative), relative
            assert install.blob(source_file.read_bytes()) == exact_blob(source_head, relative), relative
            inherited.add(relative)
        parsed = Environment().parse(source_file.read_text(encoding="utf-8"))
        for ref in meta.find_referenced_templates(parsed):
            assert isinstance(ref, str), f"Dynamic template dependency: {relative}"
            candidate = "templates/" + ref
            install.valid_relative(candidate)
            templates.append(candidate)
    print("SOURCE_BASELINE_STATIC_DEPENDENCIES=PASS; count=" + str(len(inherited)))
    for relative in sorted(inherited):
        print("BASELINE_REQUIRED " + relative + " " + exact_blob(BASELINE, relative))


CHILD = r'''
import importlib
from importlib.metadata import version
import importlib.util
import io
from pathlib import Path
import sys
from types import SimpleNamespace

root = Path(sys.argv[1]).resolve()
assert sys.prefix != sys.base_prefix, "Dedicated venv required"
sys.path.insert(0, str(root))
assert not (root / "clinical_presentations/web.py").exists()
assert not (root / "clinical_presentations/integration.py").exists()
assert not (root / "clinical_presentations/offline_workbench.html").exists()

pins = {}
for line in (root / "requirements.txt").read_text().splitlines():
    name, expected = line.split("==")
    assert version(name) == expected, name
    pins[name] = expected
assert pins["Pillow"] == "11.3.0"
print("EXACT_DIRECT_DEPENDENCIES=PASS; count=" + str(len(pins)))

package = root / "clinical_presentations"
for file in sorted(package.glob("*.py")):
    name = "clinical_presentations" if file.stem == "__init__" else "clinical_presentations." + file.stem
    module = importlib.import_module(name)
    assert Path(module.__file__).resolve().is_relative_to(package), name
assert importlib.util.find_spec("clinical_presentations.web") is None
assert importlib.util.find_spec("clinical_presentations.integration") is None
assert "clinical_presentations.web" not in sys.modules
assert "clinical_presentations.integration" not in sys.modules

from PIL import Image
from flask import Flask
from clinical_presentations.engine import _read_logo, _load_protocol
from clinical_presentations.template_geometry import load_reference_geometry
from clinical_presentations.site_mount import configure_clinical_site, MODE_ENV, PROVIDER_CONTRACT

assert _read_logo().size[0] > 0
assert _load_protocol()
geometry = load_reference_geometry()
assert len(geometry) == 30 and sum(map(len, geometry)) == 64
buffer = io.BytesIO()
Image.new("RGB", (32, 32), (20, 50, 80)).save(buffer, "JPEG")
with Image.open(io.BytesIO(buffer.getvalue())) as jpeg:
    assert jpeg.format == "JPEG" and jpeg.size == (32, 32)
print("CLINICAL_IMPORTS_AND_JPEG_ASSETS=PASS")

def never(*args, **kwargs):
    raise AssertionError("Database, key, AV and font provider calls forbidden")

def fresh_app(name):
    return Flask(name, root_path=str(root), template_folder="templates")

disabled = fresh_app("azcp009_disabled")
assert not configure_clinical_site(disabled, never, settings={}, load_provider=never)
assert not any("clinical-presentations" in str(rule) for rule in disabled.url_map.iter_rules())
settings = {MODE_ENV: "protected", "AZBAZE_CLINICAL_CASE_DB": str(root / "never-created.db")}
missing = fresh_app("azcp009_missing")
def absent():
    raise ImportError("synthetic missing provider")
try:
    configure_clinical_site(missing, never, settings=settings, load_provider=absent)
except RuntimeError:
    pass
else:
    raise AssertionError("Missing provider must fail closed")
assert not any("clinical-presentations" in str(rule) for rule in missing.url_map.iter_rules())

app = fresh_app("azcp009_protected")
provider = SimpleNamespace(AZCP_PROVIDER_CONTRACT=PROVIDER_CONTRACT,
                           open_private_case_db=never, encryption_keyring=never,
                           local_antivirus_scan=never, font_paths=never)
assert configure_clinical_site(app, never, settings=settings, load_provider=lambda: provider)
rules = {str(rule) for rule in app.url_map.iter_rules()}
assert "/clinical-presentations" in rules
assert "/clinical-presentations/cases/<case_id>/editor" in rules
with app.test_client() as client:
    assert client.get("/clinical-presentations").status_code == 403
    assert client.get("/clinical-presentations/cases/synthetic/editor").status_code == 403
for filename in ("clinical_presentations_form.html", "clinical_presentations_full_editor.html",
                 "clinical_presentations_full_version.html"):
    app.jinja_env.get_template(filename)
assert not (root / "never-created.db").exists()
assert "clinical_presentations.web" not in sys.modules
assert "clinical_presentations.integration" not in sys.modules
print("PROTECTED_MOUNT_AND_ANONYMOUS_DENIAL=PASS; SQL=NO; G1=NO; LEGACY_IMPORT=NO")
'''


def main():
    manifest = install.load_manifest(MANIFEST)
    paths = {entry["path"] for entry in manifest["runtime"]}
    assert len(paths) == 22
    assert {"app.py", "server.py", "requirements.txt",
            "clinical_presentations/auth_contract.py",
            "clinical_presentations/secure_integration.py"} <= paths
    assert not paths.intersection({"clinical_presentations/web.py",
                                   "clinical_presentations/integration.py",
                                   "clinical_presentations/offline_workbench.html"})
    install.verify_source(manifest, ROOT)
    assert git("rev-parse", manifest["source_head"] + "^{tree}") == manifest["source_tree"]
    for entry in manifest["runtime"]:
        assert exact_blob(manifest["source_head"], entry["path"]) == entry["blob"], entry["path"]
    print("EXACT_SOURCE_TREE_AND_BLOBS=PASS; count=22")
    check_baseline(manifest["source_head"], paths)
    with tempfile.TemporaryDirectory(prefix="azcp009-clean-") as directory:
        overlay = Path(directory)
        for relative in sorted(paths):
            destination = overlay / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, destination)
            if relative.endswith(".py"):
                compile(destination.read_bytes(), relative, "exec")
        assert {str(f.relative_to(overlay)) for f in overlay.rglob("*") if f.is_file()} == paths
        install.verify_source(manifest, overlay)
        # Isolated interpreter ignores PYTHONPATH and user site; the only
        # project import root is the verified overlay. No service is launched.
        subprocess.run(
            [sys.executable, "-I", "-B", "-c", CHILD, str(overlay)],
            cwd=overlay, env={"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8"},
            check=True,
        )
    print("AZ_CP009_CLEAN_RUNTIME=PASS; MANIFEST=22; SOURCE_ONLY=YES; PHYSICAL=NO")


if __name__ == "__main__":
    main()
