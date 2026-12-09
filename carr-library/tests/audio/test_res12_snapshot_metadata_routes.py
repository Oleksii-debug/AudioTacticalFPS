"""Stop from actual Studio backup/restore metadata streams, not a mock controller."""
from contextlib import contextmanager
from pathlib import Path

import pytest

from carr_library.audio import backup, jobs
from carr_library.ui.audio_studio import StudioController


@pytest.mark.parametrize('route', ['backup', 'restore'])
@pytest.mark.parametrize('member', ['project.json', 'project.json.recovery.json'])
@pytest.mark.parametrize('block', [4096, 16384])
@pytest.mark.parametrize('stop_after', [1, 2])
def test_normal_snapshot_route_stops_inside_metadata(tmp_path, monkeypatch, route, member, block, stop_after):
    audio = tmp_path / 'audio'
    audio.mkdir()
    project = tmp_path / 'project.json'
    controller = StudioController(private_root=tmp_path / 'private')
    controller.new('Початок. ' + 'Український текст. ' * 6000, title='Metadata Stop')
    controller.configure(output_dir=audio)
    controller.save(project)
    controller.draft.replace_literal('Початок', 'Відновлення')
    recovery = Path(controller.save_recovery())
    original = {project: project.read_bytes(), recovery: recovery.read_bytes()}
    assert min(map(len, original.values())) > 2 * block
    snapshot = tmp_path / 'snapshot.zip'
    target = tmp_path / ('cancelled.zip' if route == 'backup' else 'restored')
    if route == 'restore':
        backup.backup_project(project, snapshot, project_dir=audio)
        original[snapshot] = snapshot.read_bytes()

    monkeypatch.setattr(backup, 'BLOCK', block)
    actual = backup.verified_reader
    reads = []

    @contextmanager
    def monitored(path, *args, **kwargs):
        with actual(path, *args, **kwargs) as stream:
            if Path(path).name != member:
                yield stream
                return

            class Reader:
                def __getattr__(self, name):
                    return getattr(stream, name)

                def read(self, size=-1):
                    data = stream.read(size)
                    reads.append((size, len(data)))
                    return data

            yield Reader()

    monkeypatch.setattr(backup, 'verified_reader', monitored)

    def cancelled():
        return len(reads) >= stop_after

    with pytest.raises(jobs.RenderCancelled):
        if route == 'backup':
            backup.backup_project(project, target, project_dir=audio, cancelled=cancelled)
        else:
            backup.restore_project(snapshot, target, cancelled=cancelled)
    assert len(reads) == stop_after
    assert all(0 < requested <= block and 0 < actual <= requested for requested, actual in reads)
    assert not target.exists()
    assert not list(tmp_path.glob('.audio-snapshot-*'))
    assert not list(tmp_path.glob('.audio-restore-*'))
    assert all(path.read_bytes() == raw for path, raw in original.items())
