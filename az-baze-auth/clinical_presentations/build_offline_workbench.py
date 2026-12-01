"""SOURCE-ONLY packaging: replace logo marker with SHA-verified existing official PNG.

No patient media, no network and no installation/deployment. Only outputs an
offline HTML for local synthetic/nonclinical demonstration.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
from pathlib import Path

LOGO_SHA256 = '2c36ca5387657c38808e9445ef55887eb2d553eeb690bb3a277be84c4e9de68f'
MARKER = '__AZ_CP_OFFICIAL_LOGO_DATA_URI__'


def package(source: Path, logo: Path, output: Path) -> Path:
    original = source.read_text(encoding='utf-8')
    if original.count(MARKER) != 1:
        raise ValueError('STOP: exact official logo marker missing or duplicated')
    raw = logo.read_bytes()
    if hashlib.sha256(raw).hexdigest() != LOGO_SHA256 or not raw.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('STOP: logo is not the verified brandbook original')
    image = 'data:image/png;base64,' + base64.b64encode(raw).decode('ascii')
    baked = original.replace(MARKER, image)
    if any(value in baked for value in ('Дубский Никита', 'social security number', 'patient_name =')):
        raise ValueError('STOP: potential personal identifier in output')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(baked, encoding='utf-8')
    return output


def main():
    parser = argparse.ArgumentParser(description='Build synthetic-only AZ-CP offline workbench')
    parser.add_argument('--source', type=Path, default=Path(__file__).with_name('offline_workbench.html'))
    parser.add_argument('--logo', type=Path, default=Path(__file__).with_name('assets') / 'logo-black-original.png')
    parser.add_argument('--output', type=Path, required=True)
    a = parser.parse_args()
    path = package(a.source, a.logo, a.output)
    print('OFFLINE_WORKBENCH_PACKAGED=' + str(path))


if __name__ == '__main__':
    main()
