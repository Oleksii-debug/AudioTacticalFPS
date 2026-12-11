"""Full-library v5 voice recovery with saved thermal and production limits.

These are real file/SQLite backup routes and independent Python reopen checks.
Voice IDs and the GPU UUID are inert fixtures; no synthesis or hardware claim.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from carr_library.application import LibraryApp
from carr_library.backup_merge import merge_backups, preview_merge
from carr_library.library_backup import create_backup, restore_backup
from carr_library.operations import ResourceBroker, ResourceLimits
from carr_library.operations.policy_backup import FILENAME
from carr_library.operations.thermal import ThermalPolicy
from carr_library.ui.audio_studio import StudioController


SOURCE = 'Original 🌿 голос тут.\r\n\fUnchanged next source page.\f'
GPU = 'GPU-01234567-89ab-cdef-0123-456789abcdef'
REOPEN = r'''
from hashlib import sha256
import json
from pathlib import Path
import sys

import carr_library
from carr_library.application import LibraryApp
from carr_library.audio.models import ProductionPlan
from carr_library.audio.span_voices import SpanVoices
from carr_library.operations import ResourceBroker, ResourceLimits
from carr_library.ui.audio_studio import StudioController

expected = json.load(sys.stdin)
root = Path(expected['root'])
assert Path(carr_library.__file__).resolve().is_relative_to(Path(expected['source_root']))
app = LibraryApp(root)
studio = StudioController(private_root=app.root)
studio.open(root / expected['project'])
output = root / 'audio-projects' / expected['project_id'] / 'audio'
for phase in ('saved', 'recovery'):
    if phase == 'recovery':
        studio.recover()
    value = expected[phase]
    assert studio.to_dict()['version'] == 5
    assert studio.plan() == ProductionPlan.from_dict(value['plan'])
    assert studio.draft.to_dict() == value['draft']
    assert studio.span_voices == SpanVoices.from_dict(value['voices'], studio.draft)
    assert studio.output_dir == output
    assert studio.draft.source_text == expected['source']
assert ResourceBroker.for_app(root).limits == ResourceLimits.from_dict(expected['limits'])
assert {name: sha256((root / name).read_bytes()).hexdigest()
        for name in expected['files']} == expected['files']
print(json.dumps({'status': 'PASS', 'phases': ['saved', 'recovery', 'policy'],
                  'project_version': 5}))
'''


def _state(studio):
    return {'plan': studio.plan().to_dict(), 'draft': studio.draft.to_dict(),
            'voices': studio.span_voices.to_dict()}


def _files(root, names):
    return {name: (root / name).read_bytes() for name in names}


def _initial(root):
    app = LibraryApp(root)
    workspace = app.create_workspace('Source')
    app.add_text(workspace, 'Fixture', 'Exact source. Незмінний текст.')
    studio = StudioController(private_root=app.root)
    studio.new(SOURCE, source_id='independent-current-source')
    start = SOURCE.index('голос')
    assert studio.assign_span_voice(start, start + len('голос'), 'fixture:base')
    studio.save_in_library()
    return app, studio


def _complete(app, studio, side, *, maximum=78, seconds=3600):
    start = SOURCE.index('голос')
    assert studio.assign_span_voice(start, start + len('голос'), 'fixture:' + side + ':saved')
    project = studio.save_in_library()
    saved = _state(studio)
    assert studio.assign_span_voice(start, start + len('голос'), 'fixture:' + side + ':recovery')
    recovery = studio.save_recovery()
    limits = ResourceLimits(thermal=ThermalPolicy(GPU, maximum), production_seconds=seconds)
    ResourceBroker.for_app(app.root).configure(limits)
    files = {path.relative_to(app.root).as_posix(): path.read_bytes()
             for path in (project, recovery, app.root / FILENAME)}
    files.update({path.relative_to(app.root).as_posix(): path.read_bytes()
                  for path in (app.root / 'originals').rglob('*') if path.is_file()})
    assert any(name.startswith('originals/') for name in files)
    expected = {'project': project.relative_to(app.root).as_posix(),
                'project_id': studio.project_id, 'source': SOURCE,
                'saved': saved, 'recovery': _state(studio), 'limits': limits.to_dict(),
                'files': {name: sha256(raw).hexdigest() for name, raw in files.items()}}
    return expected, files


def _reopen(root, expected):
    project = Path(__file__).resolve().parents[2]
    env = dict(os.environ, PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1',
               PYTHONPATH=os.pathsep.join((str(project / 'src'), str(project))))
    value = dict(expected, root=str(root), source_root=str(project / 'src'))
    result = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', REOPEN],
        cwd=root.parent, env=env, input=json.dumps(value), text=True, encoding='utf-8',
        capture_output=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout) == {'status': 'PASS',
        'phases': ['saved', 'recovery', 'policy'], 'project_version': 5}


def test_full_library_restore_reopens_voice_recovery_and_both_resource_limits(tmp_path):
    app, studio = _initial(tmp_path / 'original Ω')
    expected, files = _complete(app, studio, 'original')
    backup = tmp_path / 'snapshot Ω'
    checksum = create_backup(app, backup)
    restored = restore_backup(backup, tmp_path / 'restored Ω', checksum)
    assert _files(restored, files) == files
    _reopen(restored, expected)
    assert _files(app.root, files) == _files(restored, files) == files


@pytest.mark.parametrize('project_side,policy_side', [('first', 'second'), ('second', 'first')])
def test_merge_keeps_explicit_voice_and_policy_choices_reopenable(tmp_path, project_side, policy_side):
    app, studio = _initial(tmp_path / 'original Ω')
    project = studio.project_path.relative_to(app.root)
    seed = tmp_path / 'seed'
    seed_checksum = create_backup(app, seed)
    values, states, before = [], {}, {}
    for side, maximum, seconds in (('first', 78, 3600), ('second', 75, 1800)):
        branch = LibraryApp(restore_backup(seed, tmp_path / side, seed_checksum))
        opened = StudioController(private_root=branch.root)
        opened.open(branch.root / project)
        expected, files = _complete(branch, opened, side, maximum=maximum, seconds=seconds)
        states[side] = (expected, files)
        backup = tmp_path / (side + '-snapshot')
        values.extend((backup, create_backup(branch, backup)))
        before[backup] = {p.relative_to(backup).as_posix(): p.read_bytes()
                          for p in backup.rglob('*') if p.is_file()}
    destination = tmp_path / 'merged Ω'
    review = preview_merge(*values, destination)
    assert review['blockers'] == []
    assert not destination.exists()
    audio = 'audio-projects/' + studio.project_id
    assert {row['label'] for row in review['conflicts']} == {audio, FILENAME}
    decisions = {row['id']: project_side if row['label'] == audio else policy_side
                 for row in review['conflicts']}
    receipt = merge_backups(*values, destination,
        review_sha256=review['review_sha256'], decisions=decisions)
    assert receipt['verified'] and not receipt['execution_resumed']
    assert not receipt['credentials_copied']
    expected = dict(states[project_side][0], limits=states[policy_side][0]['limits'])
    files = dict(states[project_side][1], **{FILENAME: states[policy_side][1][FILENAME]})
    expected['files'] = {name: sha256(raw).hexdigest() for name, raw in files.items()}
    assert _files(destination, files) == files
    _reopen(destination, expected)
    assert _files(destination, files) == files
    for backup, original in before.items():
        assert {p.relative_to(backup).as_posix(): p.read_bytes()
                for p in backup.rglob('*') if p.is_file()} == original
