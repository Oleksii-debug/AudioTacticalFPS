"""Use the repository's existing installed identity verifier, recording origins."""
import hashlib
import importlib
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path('/workspace/scratch/72bb2e44fd80/canonical-settlement-union/carr-library')
OUT = Path(__file__).resolve().parent
SITE = Path('/workspace/scratch/72bb2e44fd80/canonical-settlement-installed-validation/installed-venv/lib/python3.12/site-packages')
spec = importlib.util.spec_from_file_location('_installed_origin_controller', ROOT / 'scripts/ci_check.py')
controller = importlib.util.module_from_spec(spec)
spec.loader.exec_module(controller)
namespace = {}
exec(controller.INSTALLED_IDENTITY, namespace)
selected = {name: Path(importlib.import_module(name).__file__).resolve().parent
            for name in ('carr_library', 'bootstrap')}
assert all(path.parent == SITE for path in selected.values())
checked = namespace['verify_packaged_python'](ROOT, selected)
origins = {}
for package, directory in selected.items():
    for path in sorted(directory.rglob('*.py')):
        parts = path.relative_to(directory).with_suffix('').parts
        is_package = parts[-1] == '__init__'
        module = '.'.join((package, *(parts[:-1] if is_package else parts)))
        parent = path.parent.parent if is_package else path.parent
        found = importlib.machinery.PathFinder.find_spec(module, [str(parent)])
        assert found is not None and Path(found.origin).resolve() == path
        origins[module] = dict(origin=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
assert len(origins) == checked
loaded = importlib.import_module('carr_library.ingest.publication_settlement')
assert Path(loaded.__file__).resolve() == selected['carr_library'] / 'ingest/publication_settlement.py'
assert str(ROOT / 'src') not in sys.path
proof = dict(status='PASS', declared_python_files=checked, package_roots={k:str(v) for k,v in selected.items()},
             imported_publication_settlement=loaded.__file__, module_origins=origins)
(OUT / 'installed-origins.json').write_text(json.dumps(proof, indent=2, sort_keys=True) + '\n')
print('PASS: all ' + str(checked) + ' declared Python module files resolve inside the fresh installed wheel and match source bytes.', flush=True)
