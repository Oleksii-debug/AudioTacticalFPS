"""Rebuild the reviewed PDFium notice corpus from the exact pinned wheel.

This is independent evidence replay, not historical build or distribution clearance.
Never extract or execute wheel members. Emit nothing until the corpus is admitted.
"""
import argparse
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
import stat
import sys
from zipfile import ZipFile

import verify_pdfium_source_candidate as v

MAX_WHEEL = 8 * 1024 * 1024
MAX_MEMBER = 128 * 1024
MAX_MEMBERS = 1024
ROOT = v.PREFIX.split('/licenses/', 1)[0] + '/licenses/'


def rebuild(raw):
    v.require(0 < len(raw) <= MAX_WHEEL and hashlib.sha256(raw).hexdigest() == v.WHEEL,
              'wheel identity mismatch')
    found = {}
    seen_keys = set()
    with ZipFile(BytesIO(raw)) as archive:
        members = archive.infolist()
        v.require(len(members) <= MAX_MEMBERS, 'too many wheel members')
        for member in members:
            # Detect Windows-equivalent aliases as well as exact names.
            name = member.filename
            key = '/'.join(part.rstrip(' .').casefold() for part in name.replace('\\', '/').split('/')
                           if part not in ('', '.'))
            if not key.startswith(ROOT.casefold()) or member.is_dir():
                continue
            v.require(name.startswith(ROOT) and name == member.orig_filename
                      and name == '/'.join(part.rstrip(' .') for part in name.split('/')
                                             if part not in ('', '.'))
                      and '\\' not in name and key not in seen_keys,
                      'invalid or duplicate wheel notice')
            kind = stat.S_IFMT(member.external_attr >> 16)
            v.require(not member.external_attr & 0x10
                      and kind in (0, stat.S_IFREG) and 0 < member.file_size <= MAX_MEMBER,
                      'invalid wheel notice member')
            with archive.open(member) as stream:
                body = stream.read(MAX_MEMBER + 1)
            v.require(len(body) == member.file_size, 'incomplete wheel notice')
            found[name] = body
            seen_keys.add(key)
    v.require(len(found) == 19, 'unexpected wheel notice count')
    rows = [{'path': name, 'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest(),
             'base64': base64.b64encode(body).decode('ascii')}
            for name, body in sorted(found.items())]
    corpus = (json.dumps({'wheel_sha256': v.WHEEL, 'redistribution_clearance': 'NOT_ESTABLISHED',
                          'notices': rows}, indent=2) + '\n').encode('utf-8')
    v.retained(corpus)  # Exact previously reviewed corpus hash and per-notice identity.
    return corpus


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wheel', type=Path)
    args = parser.parse_args()
    sys.stdout.buffer.write(rebuild(v.read_bounded(args.wheel, MAX_WHEEL)))


if __name__ == '__main__':
    main()
