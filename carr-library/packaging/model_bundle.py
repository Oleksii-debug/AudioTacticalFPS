"""Build-time MiniLM provenance seal; never run this on application startup."""
import argparse
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path

REPO = 'Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q'
REVISION = 'faf4aa4225822f3bc6376869cb1164e8e3feedd0'
FILES = frozenset({'.gitattributes', 'README.md', 'config.json',
                   'model_optimized.onnx', 'ort_config.json', 'special_tokens_map.json',
                   'tokenizer.json', 'tokenizer_config.json', 'unigram.json'})
PUBLISHED = {
    'model_optimized.onnx': '634d0f66c29dc934c8fa72b8a4fe91dd4d420a22f1d82a241058d4316e659a99',
    'tokenizer.json': 'fa685fc160bbdbab64058d4fc91b60e62d207e8dc60b9af5c002c5ab946ded00',
    'unigram.json': 'da145b5e7700ae40f16691ec32a0b1fdc1ee3298db22a31ea55f57a966c4a65d',
}


def _unaliased(info):
    return (not stat.S_ISLNK(info.st_mode)
            and not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _directory_identity(root):
    identities = []
    for directory in (*reversed(root.parents), root):
        info = directory.lstat()
        if not _unaliased(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError('expected a dedicated local directory without linked ancestors')
        identities.append((info.st_dev, info.st_ino))
    return tuple(identities)


def _inventory(root):
    # Reject the first unexpected entry instead of collecting an unbounded list.
    found = set()
    with os.scandir(root) as entries:
        for entry in entries:
            if entry.name not in FILES or entry.name in found:
                raise ValueError('unexpected or missing model files')
            found.add(entry.name)
    if found != FILES:
        raise ValueError('unexpected or missing model files')


def _file_identity(info):
    if not _unaliased(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('linked or non-regular model file')
    timestamp = (getattr(info, 'st_birthtime_ns', info.st_ctime_ns)
                 if os.name == 'nt' else info.st_ctime_ns)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, timestamp)


def _hash_file(path, expected):
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0)
    flags |= getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        if _file_identity(os.fstat(stream.fileno())) != expected:
            raise ValueError('model file changed before hashing')
        digest = hashlib.sha256()
        remaining = expected[2]
        while remaining:
            block = stream.read(min(remaining, 1024 * 1024))
            if not block:
                raise ValueError('model file shortened during hashing')
            digest.update(block)
            remaining -= len(block)
        if stream.read(1) or _file_identity(os.fstat(stream.fileno())) != expected:
            raise ValueError('model file changed during hashing')
    return digest.hexdigest()


def hashes(root):
    # Do not resolve() before inspecting the original path: it hides linked ancestors.
    root = Path(root).absolute()
    if '..' in root.parts:
        raise ValueError('model directory must not contain parent traversal')
    directories = _directory_identity(root)
    _inventory(root)
    admitted = {name: _file_identity((root / name).lstat()) for name in sorted(FILES)}
    result = {name: _hash_file(root / name, identity) for name, identity in admitted.items()}
    if (_directory_identity(root) != directories
            or any(_file_identity((root / name).lstat()) != identity
                   for name, identity in admitted.items())):
        raise ValueError('model files changed during hashing')
    _inventory(root)
    return result


def seal(root):
    # Use a private, quiescent staging directory; not safe against concurrent writers.
    before = hashes(root)
    if any(before[name] != expected for name, expected in PUBLISHED.items()):
        raise ValueError('published SHA256 mismatch')
    from huggingface_hub import HfApi
    report = HfApi(endpoint='https://huggingface.co', token=False).verify_repo_checksums(
        REPO, revision=REVISION, local_dir=root, token=False)
    if (report.revision != REVISION or report.checked_count != len(FILES)
            or report.mismatches or report.missing_paths or report.extra_paths):
        raise ValueError('upstream repository verification failed')
    if hashes(root) != before:
        raise ValueError('staged files changed during verification')
    return {'repo': REPO, 'revision': REVISION, 'license': 'Apache-2.0', 'hashes': before}


def _publish_manifest(destination, result):
    """Publish complete bytes without overwriting an existing manifest.

    Requires a local filesystem supporting hard links (including NTFS).
    Keep the destination parent trusted; this is not a filesystem sandbox.
    """
    destination = Path(destination).absolute()
    fd, name = tempfile.mkstemp(prefix='.model-manifest-', dir=destination.parent)
    stage = Path(name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as stream:
            json.dump(result, stream, indent=2, sort_keys=True)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.link(stage, destination)
    finally:
        stage.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('manifest', type=Path)
    args = parser.parse_args()
    if args.manifest.resolve().is_relative_to(args.directory.resolve()):
        parser.error('manifest must be outside model directory')
    result = seal(args.directory)
    _publish_manifest(args.manifest, result)


if __name__ == '__main__':
    main()
