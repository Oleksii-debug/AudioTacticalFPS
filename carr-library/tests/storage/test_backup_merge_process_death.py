"""Actual process death in the elected B merge's final canonical publication.

Adapted from #3683 source 92054f80bbab5a31cec0d9a34bdd7de6d4c4e462,
``test_real_process_death_cannot_publish_openable_partial_merge``. The producer,
merge, verification and restore remain real; only the final original-copy
boundary terminates the owned child, without running Python cleanup handlers.
"""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest

from carr_library.application import LibraryApp
from carr_library import backup_merge as merge
from carr_library import backup_merge_catalog, backup_merge_history, backup_merge_pending
from carr_library import library_backup as backup
from .test_backup_merge import forks, tree_bytes, args, preview, apply


def _bindings():
    return {module.__name__: sha256(Path(module.__file__).read_bytes()).hexdigest()
            for module in (merge, backup_merge_catalog, backup_merge_history,
                           backup_merge_pending, backup)}


def test_real_process_death_cannot_publish_openable_partial_merge(
        forks, tmp_path, source_child_env):
    # Reuse the elected engine's genuine fork fixture, adding one independent
    # retained source on each side before making the two reviewed input copies.
    folders, checksums, expected_hits = [], [], []
    for side, app, query in zip(('first', 'second'), forks['apps'],
                               ('FirstIndependent', 'SecondIndependent')):
        app.add_text(forks['workspace'], side + ' retained source',
                     query + ' original retained input.')
        hit, = app.search(forks['workspace'], query)
        expected_hits.append((query, hit.revision, hit.quote, hit.citation))
        folder = tmp_path / (side + '-process-death-backup')
        folders.append(folder)
        checksums.append(backup.create_backup(app, folder))
    values = dict(forks, folders=folders, checksums=checksums,
                  destination=tmp_path / 'crashed merge Ω')
    target = values['destination']
    inputs = [*folders, forks['original'].root, *(app.root for app in forks['apps'])]
    before = [tree_bytes(path) for path in inputs]
    expected_anchor = forks['original'].evidence(forks['workspace'], forks['topic'])[0].anchor
    review = preview(values)
    assert not review['blockers'] and review['conflicts']
    assert not target.exists()
    expected_bindings = _bindings()

    code = r'''
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from carr_library import backup_merge as merge
from carr_library import backup_merge_catalog, backup_merge_history, backup_merge_pending
from carr_library import library_backup as backup
first, first_hash, second, second_hash, output, expected_json = sys.argv[1:]
target = Path(output)
actual_bindings = {module.__name__: sha256(Path(module.__file__).read_bytes()).hexdigest()
    for module in (merge, backup_merge_catalog, backup_merge_history, backup_merge_pending, backup)}
assert actual_bindings == json.loads(expected_json), 'Child imported different merge source.'
original = backup._publish_verified_payload

def publish(source, destination, entry, cancelled, **options):
    if Path(destination).parent == target / 'originals':
        assert (target / backup.INCOMPLETE).is_file()
        assert sha256(Path(source).read_bytes()).hexdigest() == entry['sha256']
        print('CARR_MERGE_DEATH_BOUNDARY=' + json.dumps({
            'pid': os.getpid(), 'destination': str(destination),
            'source_sha256': entry['sha256'], 'source_bindings': actual_bindings}), flush=True)
        os._exit(73)
    return original(source, destination, entry, cancelled, **options)

backup._publish_verified_payload = publish
arguments = (first, first_hash, second, second_hash, target)
review = merge.preview_merge(*arguments)
assert not review['blockers']
merge.merge_backups(*arguments, review_sha256=review['review_sha256'],
    decisions={row['id']: 'second' for row in review['conflicts']})
'''
    result = subprocess.run([sys.executable, '-c', code,
        str(folders[0]), checksums[0], str(folders[1]), checksums[1], str(target),
        json.dumps(expected_bindings)], capture_output=True, timeout=60,
        cwd=tmp_path, env=source_child_env)
    assert result.returncode == 73, (result.stdout + result.stderr).decode(errors='replace')
    records = [line.partition('=')[2] for line in result.stdout.decode().splitlines()
               if line.startswith('CARR_MERGE_DEATH_BOUNDARY=')]
    assert len(records) == 1
    boundary = json.loads(records[0])
    assert boundary['source_bindings'] == expected_bindings
    assert Path(boundary['destination']).parent == target / 'originals'
    assert (target / backup.INCOMPLETE).is_file()
    partial = tree_bytes(target)
    with pytest.raises(ValueError, match='incomplete'):
        LibraryApp(target)
    with pytest.raises(FileExistsError):
        apply(values, review)
    assert tree_bytes(target) == partial
    assert [tree_bytes(path) for path in inputs] == before

    # B binds the destination into its authenticated review; the fresh retry
    # therefore gets its own normal preview and explicit conflict choices.
    recovered = dict(values, destination=tmp_path / 'recovered merge Ω')
    receipt = apply(recovered, preview(recovered))
    assert receipt['verified'] and not receipt['credentials_copied']
    assert not receipt['execution_resumed']
    merged = LibraryApp(receipt['root'])
    evidence, = merged.evidence(forks['workspace'], forks['topic'])
    assert evidence.anchor == expected_anchor and evidence.note == 'second note Ω'
    for query, revision, quote, citation in expected_hits:
        hit, = merged.search(forks['workspace'], query)
        assert (hit.revision, hit.quote, hit.citation) == (revision, quote, citation)
    assert tree_bytes(target) == partial
    assert [tree_bytes(path) for path in inputs] == before
    assert _bindings() == expected_bindings
