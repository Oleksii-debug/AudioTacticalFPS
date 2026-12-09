"""Exact source qualification; no application build or installation."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
OUT = ROOT / 'merge-source-results'
OUT.mkdir(exist_ok=True)
import pytest
import carr_library
assert Path(carr_library.__file__).resolve() == ROOT / 'src/carr_library/__init__.py'
actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
assert actual == os.environ['EXPECTED_SOURCE']
suites = [
    'tests/storage/test_snapshot_merge.py',
    'tests/storage/test_snapshot_merge_reading_sessions.py',
    'tests/storage/test_legacy_reading_backup.py',
    'tests/ui/test_snapshot_merge_dialog.py',
    'tests/storage/test_library_backup.py',
    'tests/storage/test_backup_assistant_state.py',
    'tests/storage/test_backup_pending_integration.py',
    'tests/ui/test_portable_sync.py',
]
code = pytest.main(['-q', '-ra', '--basetemp=' + str(OUT / 'cases'),
                    '--junitxml=' + str(OUT / 'source.xml'), *suites])
tree = ET.parse(OUT / 'source.xml')
counts = {key: sum(int(s.get(key, 0)) for s in tree.iter('testsuite'))
          for key in ('tests', 'failures', 'errors', 'skipped')}
origins = {}
for name, module in tuple(sys.modules.items()):
    origin = getattr(module, '__file__', None)
    if not origin or not name.startswith(('carr_library', 'bootstrap')):
        continue
    path = Path(origin).resolve()
    assert path.is_relative_to(ROOT)
    origins[path.relative_to(ROOT).as_posix()] = sha256(path.read_bytes()).hexdigest()
result = dict(status='PASS' if code == 0 and not counts['skipped'] else 'FAIL',
              source_commit=actual, suites=suites, counts=counts, source_sha256=origins,
              application_build='NOT_RUN', application_install='NOT_RUN',
              native_ui='NOT_RUN', manual_nvda='NOT_RUN')
(OUT / 'source-result.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
print(json.dumps(result), flush=True)
if code or counts['skipped'] or counts['tests'] < 30:
    raise SystemExit(code or 1)
