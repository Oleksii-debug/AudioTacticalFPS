"""Restore all four retained GitHub artifact ZIPs without a network or model call."""
import argparse
import base64
from hashlib import sha256
import io
import json
from pathlib import Path, PurePosixPath
import stat
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True,
                        help='A new, absent directory for decoded primary evidence.')
    args = parser.parse_args()
    package = Path(__file__).resolve().parent
    manifest = json.loads((package / 'manifest.json').read_text(encoding='utf-8'))
    assert manifest['schema'] == 'immutable-research-evidence-package/1'
    target = args.output.resolve()
    if target.exists():
        raise FileExistsError('Refusing to overwrite an existing evidence directory.')
    admitted = []
    total_files = 0
    for artifact in manifest['primary_artifacts']:
        encoded = (package / artifact['encoded_file']).read_bytes()
        assert sha256(encoded).hexdigest() == artifact['encoded_sha256']
        raw = base64.b64decode(b''.join(encoded.split()), validate=True)
        assert len(raw) == artifact['archive_bytes']
        assert sha256(raw).hexdigest() == artifact['archive_sha256']
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            assert archive.testzip() is None
            names = [entry.filename for entry in archive.infolist() if not entry.is_dir()]
            assert len(names) == len(set(names)) == len(artifact['files'])
            assert set(names) == set(artifact['files'])
            assert len(names) <= 256
            assert sum(entry.file_size for entry in archive.infolist()) < 2_000_000
            for entry in archive.infolist():
                path = PurePosixPath(entry.filename)
                assert not path.is_absolute() and '..' not in path.parts
                assert '\\' not in entry.filename
                assert stat.S_IFMT(entry.external_attr >> 16) != stat.S_IFLNK
                if entry.is_dir():
                    continue
                content = archive.read(entry)
                expected = artifact['files'][entry.filename]
                assert len(content) == expected['bytes']
                assert sha256(content).hexdigest() == expected['sha256']
        admitted.append((artifact, raw))
        total_files += len(names)
    # All archive names, members, sizes and hashes are admitted before writing.
    target.mkdir(parents=True, exist_ok=False)
    for artifact, raw in admitted:
        (target / artifact['archive']).write_bytes(raw)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            archive.extractall(target / artifact['name'])
    print(json.dumps(dict(status='PASS', output=str(target),
                          exact_archives=len(admitted), exact_primary_files=total_files,
                          network_calls=0, model_calls=0)))


if __name__ == '__main__':
    main()
