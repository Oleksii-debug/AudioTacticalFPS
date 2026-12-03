"""Exact product-module origin checks for native source acceptance.

The verifier is retained from frozen source 9a3829501a6dfa1d56daaabd8598fb49fe120f52,
scripts/windows_nvda_reader_smoke.py. Keeping its source-only caller independent
of the NVDA runner avoids importing unrelated speech and process prerequisites.
"""
from hashlib import sha256
from pathlib import Path
import sys
import sysconfig


CHECKOUT = Path(__file__).resolve().parents[2]


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def module_origins(mode, *, required_modules=None):
    require(mode in ('source', 'installed'), 'Unknown application qualification mode.')
    sources = {
        'carr_library': CHECKOUT / 'src/carr_library',
        'bootstrap': CHECKOUT / 'bootstrap',
    }
    installed = Path(sysconfig.get_paths()['purelib'])
    hashes = {}
    for name, module in tuple(sys.modules.items()):
        root_name = name.split('.', 1)[0]
        if root_name not in sources:
            continue
        source = sources[root_name].resolve()
        expected = source if mode == 'source' else (installed / root_name).resolve()
        relative = Path(*name.split('.')[1:])
        filename = getattr(module, '__file__', None)
        if filename is None:
            require(list(map(lambda p: Path(p).resolve(), module.__path__)) == [expected / relative],
                    'Namespace package belongs to another installation: ' + name)
            continue
        relative = relative / '__init__.py' if hasattr(module, '__path__') else relative.with_suffix('.py')
        origin = Path(filename).resolve(strict=True)
        require(origin == expected / relative, 'Unexpected product module origin: ' + name)
        digest = sha256(origin.read_bytes()).hexdigest()
        require(digest == sha256((source / relative).read_bytes()).hexdigest(),
                'Executed product bytes differ from the selected source: ' + name)
        hashes[name] = digest
    if required_modules is None:
        required_modules = ('bootstrap', 'carr_library.application', 'carr_library.ui.desktop_app',
                            'carr_library.ui.reading_desk', 'carr_library.ui.reading_shortcuts',
                            'carr_library.reader.reading_desk', 'carr_library.reader.reading_state')
    for name in required_modules:
        require(name in hashes, 'Required production module was not executed: ' + name)
    return hashes
