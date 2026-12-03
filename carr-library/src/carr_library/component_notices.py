"""Read the existing sealed installation notices without loading bundle code."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath
import re

from . import __version__
from .data_paths import program_directories
from .security._files import component, json_value, read_bytes


MAX_MANIFEST = 8 * 1024 * 1024
MAX_DOCUMENT = 2 * 1024 * 1024
MAX_TOTAL = 8 * 1024 * 1024
MAX_DOCUMENTS = 512
_METADATA = frozenset({'runtime-sbom.cdx.json', 'application-source.json',
                       'python-provenance.json', 'spelling-component.json'})
_NOTICE_ROOTS = frozenset({'notices', 'runtime', 'models', 'ocr', 'native-runtime', 'audio-runtime'})
# Exact original filenames in the sealed OCR license tree, not general suffixes.
_OCR_LICENSE_NAMES = frozenset({'copying.gplv3', 'copying.gplv2', 'copying.lgplv2.1',
                                'copying.0bsd', 'copying.lib', 'copying.runtime', 'license.lib'})
_OCR_NOTICE_PATHS = frozenset({
    'ocr/licenses/JBIGKIT_GRANT.txt',
    'ocr/licenses/mingw-w64-ucrt-x86_64-libjpeg-turbo/libjpeg-turbo/README.ijg',
})


@dataclass(frozen=True)
class NoticeDocument:
    path: str
    text: str
    sha256: str


@dataclass(frozen=True)
class NoticeCatalog:
    version: str
    source_commit: str | None
    documents: tuple[NoticeDocument, ...]


def _cancelled(cancelled):
    if cancelled():
        raise InterruptedError('Reading component notices cancelled.')


def _notice_path(name):
    if type(name) is not str or '\\' in name:
        raise ValueError('Invalid component notice path.')
    path = PurePosixPath(name)
    if path.is_absolute() or path.as_posix() != name:
        raise ValueError('Invalid component notice path.')
    for part in path.parts:
        component(part)
    if name in _METADATA or name in _OCR_NOTICE_PATHS:
        return True
    if len(path.parts) < 2 or path.parts[0] not in _NOTICE_ROOTS:
        return False
    # Inspect only text supplied with the bundle, never binaries, archives,
    # models, application scripts or arbitrary files beside the installation.
    text = (path.suffix.casefold() in ('.txt', '.md', '.rst', '.json') or not path.suffix
            or (path.parts[:2] == ('ocr', 'licenses')
                and path.name.casefold() in _OCR_LICENSE_NAMES))
    label = path.name.upper()
    return text and (path.parts[0] == 'notices'
                     or any(token in label for token in ('LICENSE', 'LICENCE', 'COPYING', 'NOTICE', 'COPYRIGHT')))


def read_notices(*, cancelled=lambda: False):
    """Return captured, hash-checked text; no download or rights decision."""
    _cancelled(cancelled)
    roots = []
    for candidate in program_directories():
        if (candidate / 'bundle-manifest.json').exists() and candidate not in roots:
            roots.append(candidate)
    if not roots:
        return NoticeCatalog(__version__, None, ())
    if len(roots) != 1:
        raise ValueError('The installed component notice location is ambiguous.')
    root = Path(roots[0])
    raw = read_bytes(root / 'bundle-manifest.json', MAX_MANIFEST)
    manifest = json_value(raw, maximum=MAX_MANIFEST)
    if (type(manifest) is not dict or type(manifest.get('schema')) is not int
            or manifest['schema'] != 1 or type(manifest.get('files')) is not dict
            or len(manifest['files']) > 50_000
            or not re.fullmatch('[0-9a-f]{40}', str(manifest.get('source_commit', '')))):
        raise ValueError('Invalid installed component inventory.')
    selected, aliases = [], set()
    for name, digest in manifest['files'].items():
        if not _notice_path(name):
            continue
        if (name.casefold() in aliases or type(digest) is not str
                or not re.fullmatch('[0-9a-f]{64}', digest)):
            raise ValueError('Invalid component notice identity.')
        aliases.add(name.casefold())
        selected.append((name, digest))
        if len(selected) > MAX_DOCUMENTS:
            raise ValueError('Too many component notice documents.')
    documents, total = [], 0
    for name, digest in sorted(selected):
        _cancelled(cancelled)
        body = read_bytes(root.joinpath(*PurePosixPath(name).parts), min(MAX_DOCUMENT, MAX_TOTAL - total))
        total += len(body)
        if sha256(body).hexdigest() != digest:
            raise ValueError('A component notice differs from the installed inventory.')
        text = body.decode('utf-8-sig')
        if '\x00' in text:
            raise ValueError('A component notice is not ordinary text.')
        documents.append(NoticeDocument(name, text, digest))
    _cancelled(cancelled)
    if read_bytes(root / 'bundle-manifest.json', MAX_MANIFEST) != raw:
        raise ValueError('The installed component inventory changed while reading.')
    return NoticeCatalog(__version__, manifest['source_commit'], tuple(documents))
