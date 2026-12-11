"""Actual current audio-state backup/restore composition; no runtime inference.

Derived from the accepted file/SQLite routes in PR3870. Literal span voices and
structured music remain two distinct projects, as required by their APIs.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

import carr_library
from carr_library.application import LibraryApp
from carr_library.audio.production import replace_music_description, replace_role_stem_layout
from carr_library.backup_merge import merge_backups, preview_merge
from carr_library.library_backup import create_backup, restore_backup
from carr_library.operations import ResourceBroker, ResourceLimits
from carr_library.operations.policy_backup import FILENAME
from carr_library.operations.thermal import ThermalPolicy
from carr_library.ui.audio_studio import StudioController


SOURCE = 'Original English.\r\n\fУкраїнський голос тут.\fUnchanged ending. 🌿'
SCRIPT = ('[role Narrator voice=fixture:narrator language=en stem_layout=mono]\r\n'
          '[role Guest voice=fixture:guest language=uk stem_layout=stereo]\r\n'
          '# Arrival\r\n'
          '[music engine=ace-step model_manifest=profiles/fixture.json '
          'description="Original instrumental scene." gain=0.1]\r\n'
          'Narrator: The unchanged first line.\r\n'
          'Guest: Незмінна відповідь. 🎵\r\n')
GPU = 'GPU-01234567-89ab-cdef-0123-456789abcdef'
EXPECTED = '0f8f3e72bad852411a9adeb2e49f4655f7fe8a8a'
PROJECT = Path(carr_library.__file__).resolve().parents[2]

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
from carr_library.reader.narration_text import NarrationDraft
from carr_library.ui.audio_studio import StudioController
expected = json.load(sys.stdin)
root = Path(expected['root'])
assert Path(carr_library.__file__).resolve().is_relative_to(Path(expected['source_root']))
app = LibraryApp(root)
for project in expected['projects']:
    studio = StudioController(private_root=app.root)
    studio.open(root / project['path'])
    for phase in ('saved', 'recovery'):
        if phase == 'recovery':
            studio.recover()
        value = project[phase]
        assert studio.plan() == ProductionPlan.from_dict(value['plan'])
        # JSON transport turns NarrationEdit.substitutions tuples into lists;
        # compare both sides through the same existing typed replay contract.
        assert studio.draft.to_dict() == NarrationDraft.from_dict(value['draft']).to_dict()
        assert studio.to_dict()['version'] == value['version']
        assert studio.draft.source_text == project['source']
        assert studio.output_dir == root / 'audio-projects' / project['id'] / 'audio'
        if value['voices'] is not None:
            assert studio.span_voices == SpanVoices.from_dict(value['voices'], studio.draft)
            assert value['version'] == 5 and value['voices']['version'] == 2
            assert value['voices']['selections'][0]['language'] == ('uk-UA' if phase == 'saved' else 'sk-SK')
        else:
            assert studio.span_voices is None
            plan = studio.plan()
            assert plan.schema_version == 4
            assert [role.stem_layout for role in plan.roles] == (['mono', 'stereo'] if phase == 'saved' else ['stereo', 'mono'])
            assert plan.scenes[0].music.description == project[phase]['description']
assert ResourceBroker.for_app(root).limits == ResourceLimits.from_dict(expected['limits'])
assert {name: sha256((root / name).read_bytes()).hexdigest()
        for name in expected['files']} == expected['files']
print(json.dumps({'status': 'PASS', 'projects': len(expected['projects']),
                  'phases': ['saved', 'recovery', 'policy', 'exact-originals']}))
'''


def state(studio):
    return {'plan': studio.plan().to_dict(), 'draft': studio.draft.to_dict(),
            'version': studio.to_dict()['version'],
            'voices': studio.span_voices.to_dict() if studio.span_voices is not None else None}


def tree_hashes(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def initial(root):
    app = LibraryApp(root)
    workspace = app.create_workspace('Source')
    app.add_text(workspace, 'Fixture', 'Exact source. Незмінний текст.')
    narration = StudioController(private_root=app.root)
    narration.new(SOURCE, source_id='independent-current-source')
    begin = SOURCE.index('Український')
    narration.assign_span_voice(begin, begin + len('Український'), 'fixture:base', language='uk-UA')
    narration.save_in_library()
    music = StudioController(private_root=app.root)
    music.new(SCRIPT, source_id='independent-authored-script', input_kind='script')
    music.save_in_library()
    return app, (narration, music)


def complete(app, studios, side, *, maximum=78, seconds=3600):
    result, files = [], {}
    for index, studio in enumerate(studios):
        if index == 0:
            start = SOURCE.index('Український')
            assert studio.assign_span_voice(start, start + len('Український'),
                                           'fixture:' + side + ':saved', language='uk-UA')
        else:
            changed = replace_music_description(studio.script, 'scene-000001', side + ' saved music 🎵')
            assert studio.edit_script(changed)
        saved_path = studio.save_in_library()
        saved = state(studio)
        if index == 0:
            assert studio.assign_span_voice(start, start + len('Український'),
                                           'fixture:' + side + ':recovery', language='sk-SK')
        else:
            saved['description'] = studio.plan().scenes[0].music.description
            changed = replace_music_description(studio.script, 'scene-000001', side + ' recovery music 🌿')
            changed = replace_role_stem_layout(changed, 'Narrator', 'stereo')
            changed = replace_role_stem_layout(changed, 'Guest', 'mono')
            assert studio.edit_script(changed)
        recovery_path = studio.save_recovery()
        recovery = state(studio)
        if index:
            recovery['description'] = studio.plan().scenes[0].music.description
        result.append({'path': saved_path.relative_to(app.root).as_posix(),
                       'id': studio.project_id, 'source': SOURCE if index == 0 else SCRIPT,
                       'saved': saved, 'recovery': recovery})
        files.update({p.relative_to(app.root).as_posix(): p.read_bytes()
                      for p in (saved_path, recovery_path)})
    limits = ResourceLimits(thermal=ThermalPolicy(GPU, maximum), production_seconds=seconds)
    ResourceBroker.for_app(app.root).configure(limits)
    files[FILENAME] = (app.root / FILENAME).read_bytes()
    files.update({p.relative_to(app.root).as_posix(): p.read_bytes()
                  for p in (app.root / 'originals').rglob('*') if p.is_file()})
    assert any(p.startswith('originals/') for p in files)
    return {'projects': result, 'limits': limits.to_dict(),
            'files': {name: sha256(raw).hexdigest() for name, raw in files.items()}}, files


def reopen(root, expected):
    env = dict(os.environ, PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1',
               PYTHONPATH=os.pathsep.join((str(PROJECT / 'src'), str(PROJECT))))
    value = dict(expected, root=str(root), source_root=str(PROJECT / 'src'))
    result = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', REOPEN],
        cwd=root.parent, env=env, input=json.dumps(value), text=True, encoding='utf-8',
        capture_output=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)['status'] == 'PASS'


def full_restore(root):
    app, studios = initial(root / 'original Ω')
    expected, files = complete(app, studios, 'original')
    backup = root / 'snapshot Ω'
    checksum = create_backup(app, backup)
    before = tree_hashes(backup)
    shutil.rmtree(app.root)
    assert not app.root.exists()
    restored = restore_backup(backup, root / 'restored Ω', checksum)
    assert {name: (restored / name).read_bytes() for name in files} == files
    reopen(restored, expected)
    assert tree_hashes(backup) == before


def merge_choices(root, narration_side, music_side, policy_side):
    app, studios = initial(root / 'original Ω')
    paths = [s.project_path.relative_to(app.root) for s in studios]
    seed = root / 'seed'
    seed_checksum = create_backup(app, seed)
    values, states, before = [], {}, {}
    for side, maximum, seconds in (('first', 78, 3600), ('second', 75, 1800)):
        branch = LibraryApp(restore_backup(seed, root / side, seed_checksum))
        opened = tuple(StudioController(private_root=branch.root).open(branch.root / path) for path in paths)
        states[side] = complete(branch, opened, side, maximum=maximum, seconds=seconds)
        backup = root / (side + '-snapshot')
        values.extend((backup, create_backup(branch, backup)))
        before[backup] = tree_hashes(backup)
    destination = root / 'merged Ω'
    review = preview_merge(*values, destination)
    assert not review['blockers'] and not destination.exists()
    project_choices = {'audio-projects/' + studios[0].project_id: narration_side,
                       'audio-projects/' + studios[1].project_id: music_side,
                       FILENAME: policy_side}
    assert {row['label'] for row in review['conflicts']} == set(project_choices)
    decisions = {row['id']: project_choices[row['label']] for row in review['conflicts']}
    receipt = merge_backups(*values, destination, review_sha256=review['review_sha256'], decisions=decisions)
    assert receipt['verified'] and not receipt['execution_resumed'] and not receipt['credentials_copied']
    projects = [states[narration_side][0]['projects'][0], states[music_side][0]['projects'][1]]
    files = {FILENAME: states[policy_side][1][FILENAME]}
    for index, side in enumerate((narration_side, music_side)):
        prefix = 'audio-projects/' + studios[index].project_id + '/'
        files.update({name: raw for name, raw in states[side][1].items()
                      if name.startswith(prefix) or name.startswith('originals/')})
    expected = {'projects': projects, 'limits': states[policy_side][0]['limits'],
                'files': {name: sha256(raw).hexdigest() for name, raw in files.items()}}
    assert {name: (destination / name).read_bytes() for name in files} == files
    reopen(destination, expected)
    for backup, prior in before.items():
        assert tree_hashes(backup) == prior


def main():
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=PROJECT, text=True).strip()
    assert head == EXPECTED
    assert not subprocess.check_output(['git', 'diff', '--name-only', 'HEAD'], cwd=PROJECT, text=True).strip()
    started, rows = monotonic(), []
    for name, callback in (
            ('full-backup-delete-restore', full_restore),
            ('merge-narration-first-music-second-policy-first', lambda root: merge_choices(root, 'first', 'second', 'first')),
            ('merge-narration-second-music-first-policy-second', lambda root: merge_choices(root, 'second', 'first', 'second'))):
        with TemporaryDirectory(prefix='res03-composed-', dir=Path(__file__).parent) as temporary:
            callback(Path(temporary))
        rows.append({'case': name, 'status': 'PASS'})
        print(json.dumps(rows[-1]), flush=True)
    assert not subprocess.check_output(['git', 'diff', '--name-only', 'HEAD'], cwd=PROJECT, text=True).strip()
    print(json.dumps({'status': 'PASS', 'source_commit': head,
        'source_tree': subprocess.check_output(['git', 'rev-parse', 'HEAD:carr-library/src'], cwd=PROJECT, text=True).strip(),
        'probe_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
        'seconds': round(monotonic() - started, 6), 'cases': rows,
        'neural_inference': 'NOT_RUN', 'windows_native': 'NOT_RUN'}), flush=True)


if __name__ == '__main__':
    main()
