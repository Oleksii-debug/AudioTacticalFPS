"""Bind the remaining four reviewed wheel notices to immutable upstream blobs."""
import argparse
import base64
import hashlib
import json
from pathlib import Path

import verify_pdfium_source_candidate as v

PACKAGE = 'a4659102e4c258ee18c661232c0f9763f6c85ad0'
BUILDER = 'b9132659ca171211a8b7a996e0e4df2d317961ad'
STAGE_BLOB = '1058bca4ef26672827c1a44b09ff528fa307b73d'
SUFFIX = b'\nThis package also includes third-party software. See the licenses/ directory for their respective licenses.\n'
ROOT = v.PREFIX.split('/licenses/', 1)[0] + '/licenses/'
ROWS = {
    'LICENSES/Apache-2.0.txt': ('pypdfium2-team/pypdfium2', PACKAGE, 'LICENSES/Apache-2.0.txt', 'd645695673349e3947e8e5ae42332d0ac3164cd7'),
    'LICENSES/BSD-3-Clause.txt': ('pypdfium2-team/pypdfium2', PACKAGE, 'LICENSES/BSD-3-Clause.txt', '7baa27a311ec3d9924a4e2e50451b64d97947656'),
    'LICENSES/CC-BY-4.0.txt': ('pypdfium2-team/pypdfium2', PACKAGE, 'LICENSES/CC-BY-4.0.txt', '49ce653bfc366fab544037dd1db759c9bb4c502b'),
    'data/windows_x64/BUILD_LICENSES/pdfium-binaries.txt': ('bblanchon/pdfium-binaries', BUILDER, 'LICENSE', '6c5b763ff1ae65dbf43b2fc4a9d7fca53ed93216'),
}
LIMIT = 1024 * 1024


def reconstruct(body, builder):
    if builder:
        v.require(body.endswith(SUFFIX), 'builder attribution suffix mismatch')
        body = body[:-len(SUFFIX)]
    source = body.replace(b'\r\n', b'\n')
    v.require(b'\r' not in source and source.replace(b'\n', b'\r\n') == body,
              'unexpected notice line endings')
    return source


def stage_matches(data):
    v.require(v.blob(data) == STAGE_BLOB, 'builder staging script identity mismatch')
    begin = b'cat >>"$STAGING/LICENSE" <<END\n'
    v.require(data.count(begin) == 1, 'builder staging projection missing or ambiguous')
    suffix, separator, _ = data.split(begin, 1)[1].partition(b'END\n')
    v.require(separator and suffix == SUFFIX, 'builder staging projection mismatch')


def audit(raw, source_root=None):
    v.retained(raw)
    notices = {row['path']: base64.b64decode(row['base64'], validate=True)
               for row in v.strict_json(raw)['notices']}
    if source_root is not None:
        stage_matches(v.read_bounded(source_root / 'stage.sh', LIMIT))
    result = {}
    for name, (repo, rev, path, identity) in ROWS.items():
        body = notices[ROOT + name]
        reconstructed = reconstruct(body, rev == BUILDER)
        v.require(v.blob(reconstructed) == identity, 'source blob mismatch: ' + name)
        status = 'NOT_RUN'
        if source_root is not None:
            source = v.read_bounded(source_root / name, LIMIT)
            v.require(v.blob(source) == identity and source == reconstructed,
                      'downloaded source mismatch: ' + name)
            status = 'MATCH'
        result[name] = {'repo': repo, 'revision': rev, 'source_path': path,
                        'source_blob': identity, 'reconstructed_blob': 'MATCH',
                        'downloaded_source': status, 'notice_sha256': hashlib.sha256(body).hexdigest()}
    return {'wheel_sha256': v.WHEEL, 'notices': result, 'stage_blob': STAGE_BLOB,
            'stage_source': 'MATCH' if source_root is not None else 'NOT_RUN',
            'historical_build_source': 'NOT_ESTABLISHED',
            'native_dependency_graph': 'NOT_ESTABLISHED',
            'redistribution_clearance': 'NOT_ESTABLISHED'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('notices', type=Path)
    parser.add_argument('--source-root', type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(v.read_bounded(args.notices, 4 * LIMIT), args.source_root), indent=2))


if __name__ == '__main__':
    main()
