"""Collect the affected real suites without changing application import origin."""
import json
from pathlib import Path
import subprocess
import sys

import bootstrap
import carr_library

ROOT = Path(__file__).resolve().parents[2]
SUITES = (
    'tests/assistant/test_res09_archive_pair_content.py',
    'tests/assistant/test_res09_archive_pair_freshness.py',
    'tests/assistant/test_res09_quality_literal_slices.py',
    'tests/audio/test_dordiai_output_identity.py',
    'tests/audio/test_res01_direct_stage_authority.py',
    'tests/audio/test_res04_book_provenance_inventory.py',
    'tests/audio/test_res04_output_inventory.py',
    'tests/audio/test_res04_recording_publication.py',
    'tests/audio/test_res04_short_fixed_effects.py',
    'tests/audio/test_res04_stem_publication_authority.py',
)
HELPERS = (
    'tests.assistant.test_res09_archive_pair_cli',
    'tests.assistant.test_res09_quality_cases',
    'tests.audio.test_dordiai_discovery',
    'tests.audio.test_openvoice_direct_semantics',
    'tests.audio.test_res04_completed_output_set',
    'tests.audio.test_res04_recording_reopen',
    'tests.audio.test_res04_short_voice_resample',
    'tests.audio.test_res04_dsp_cache_convergence',
    'tests.audio.test_res03_stem_inventory',
    'tests.audio.test_production_integrity',
)

CHILD = r"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
import bootstrap
import carr_library
import pytest

root, output, mode, expected, suites, helpers = sys.argv[1:]
root, output = Path(root), Path(output)
expected, suites, helpers = json.loads(expected), json.loads(suites), json.loads(helpers)
def origins():
    return [str(Path(module.__file__).resolve()) for module in (carr_library, bootstrap)]
assert origins() == expected, (origins(), expected)
# The real installed route uses -I and an empty pytest pythonpath. For source
# qualification keep only the already selected application import roots.
# Pytest must resolve the test package itself; sibling directories are not
# supplied as ambient top-level helper locations.
test_roots = {root, root / 'tests', root / 'tests/assistant', root / 'tests/audio'}
sys.path[:] = [item for item in sys.path if Path(item or '.').resolve() not in test_roots]
class Evidence:
    def pytest_collection_finish(self, session):
        counts = Counter(item.path.relative_to(root).as_posix() for item in session.items)
        helper_origins = {}
        for name in helpers:
            module = sys.modules.get(name)
            if module is not None:
                helper_origins[name] = str(Path(module.__file__).resolve())
        nodeids = '\n'.join(sorted(item.nodeid for item in session.items)).encode()
        output.write_text(json.dumps(dict(mode=mode, application_origins=origins(),
            counts=dict(counts), nodeids_sha256=sha256(nodeids).hexdigest(),
            helper_origins=helper_origins), sort_keys=True), encoding='utf-8')
code = pytest.main(['--collect-only', '-qq', '--import-mode=' + mode,
                    '-o', 'pythonpath=', *suites], plugins=[Evidence()])
assert origins() == expected, (origins(), expected)
raise SystemExit(code)
"""


def test_real_siblings_collect_in_both_modes_without_source_fallback(tmp_path, source_child_env):
    expected = [str(Path(module.__file__).resolve()) for module in (carr_library, bootstrap)]
    installed = not Path(expected[0]).is_relative_to(ROOT / 'src')
    records = []
    for mode in ('prepend', 'importlib'):
        output = tmp_path / (mode + '.json')
        # Installed acceptance must use the actual installed interpreter's
        # imports: -I ignores PYTHONPATH and cwd. Never inject checkout src.
        command = [sys.executable, *(['-I'] if installed else []), '-B', '-c', CHILD,
                   str(ROOT), str(output), mode, json.dumps(expected),
                   json.dumps(SUITES), json.dumps(HELPERS)]
        result = subprocess.run(command, cwd=ROOT, env=source_child_env,
                                capture_output=True, text=True, encoding='utf-8', timeout=60)
        assert result.returncode == 0, (mode, result.stdout[-12000:], result.stderr[-12000:])
        record = json.loads(output.read_bytes())
        assert record['application_origins'] == expected
        assert set(record['counts']) == set(SUITES)
        assert all(number > 0 for number in record['counts'].values())
        assert record['helper_origins'] == {
            name: str((ROOT / (name.replace('.', '/') + '.py')).resolve()) for name in HELPERS}
        records.append(record)
    assert records[0]['counts'] == records[1]['counts']
    assert records[0]['nodeids_sha256'] == records[1]['nodeids_sha256']
    if installed:
        actual = tmp_path / 'actual-installed-wrapper'
        actual.mkdir()
        command = [sys.executable, '-I', '-B', str(ROOT / 'scripts/ci_audio_check.py'),
                   '--collect-only', '-qq', '--import-mode=importlib', '-o', 'pythonpath=',
                   *[str(ROOT / name) for name in SUITES]]
        result = subprocess.run(command, cwd=actual, env=source_child_env,
                                capture_output=True, text=True, encoding='utf-8', timeout=60)
        assert result.returncode == 0, (result.stdout[-12000:], result.stderr[-12000:])
        collection = json.loads((actual / 'audio-ci-results/audio-collection.json').read_bytes())
        assert collection['collected'] == sum(records[0]['counts'].values())
        assert collection['oversized_count'] == 0
