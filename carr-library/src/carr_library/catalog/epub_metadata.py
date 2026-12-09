"""Read-only EPUB metadata hints; never source identity or verified attribution."""
from dataclasses import dataclass, field
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

from .metadata_preview import _hint

OCF = '{urn:oasis:names:tc:opendocument:xmlns:container}'
OPF = '{http://www.idpf.org/2007/opf}'
DC = '{http://purl.org/dc/elements/1.1/}'
from ..extract.epub_ordered import (MAX_PACKAGE_XML as MAX_XML, _Budget, _xml,
                                    _resource, _one, _flat_package_descriptors)


@dataclass(frozen=True)
class EpubHints:
    asset_sha256: str
    titles: tuple[str, ...]
    creators: tuple[str, ...]
    languages: tuple[str, ...]
    identifiers: tuple[str, ...]
    publishers: tuple[str, ...]
    verification: str = field(default='unverified', init=False)


def _values(metadata, tag):
    result = []
    for node in metadata.findall(DC + tag):
        # Do not flatten markup or infer identity from creator role refinements.
        value = _hint(node.text)
        if not len(node) and value is not None:
            result.append(value)
    return tuple(result)


def preview_epub(snapshot):
    """Call in the approved parser worker; never reopen an original path."""
    from .office_archive import validate_office
    data = snapshot.data
    if (snapshot.mime != 'application/epub+zip' or not isinstance(data, bytes)
            or not 0 < len(data) <= 64 * 1024 * 1024
            or type(snapshot.size) is not int or snapshot.size != len(data) or sha256(data).hexdigest() != snapshot.digest):
        raise ValueError('invalid EPUB snapshot')
    try:
        validate_office(data, '.epub')
        with ZipFile(BytesIO(data)) as archive:
            budget = _Budget()
            container = _xml(archive, 'META-INF/container.xml', budget)
            if container.tag != OCF + 'container':
                raise ValueError('invalid EPUB container')
            rootfiles = _one(container, OCF + 'rootfiles', 'missing or ambiguous EPUB rootfiles')
            roots = rootfiles.findall(OCF + 'rootfile')
            if len(roots) != 1 or roots[0].get('media-type') != 'application/oebps-package+xml':
                raise ValueError('missing or ambiguous EPUB rendition')
            _flat_package_descriptors(container, rootfiles, OCF + 'rootfile',
                                      'unsupported EPUB rootfiles structure')
            name = _resource('', roots[0].get('full-path', ''))
            package = _xml(archive, name, budget)
            metadata = package.findall(OPF + 'metadata')
            if (package.tag != OPF + 'package' or len(metadata) != 1
                    or sum(1 for _ in package.iter(OPF + 'metadata')) != 1):
                raise ValueError('missing or ambiguous metadata')
            return EpubHints(snapshot.digest, *(_values(metadata[0], tag) for tag in
                ('title', 'creator', 'language', 'identifier', 'publisher')))
    except (InterruptedError, TimeoutError):
        raise
    except ImportError:
        raise ValueError('EPUB metadata support unavailable') from None
    except Exception:
        # Do not include private paths, raw XML or parser error text.
        raise ValueError('EPUB metadata preview rejected') from None
