"""Actual merge and repeat restore of canonical saved speech/reading sessions."""
from hashlib import sha256
import json
from pathlib import Path

import pytest

from carr_library.application import LibraryApp
from carr_library import library_backup as backup
from carr_library.reader.legacy_reading import (
    authorize_snapshot, decode_snapshot, snapshot_session_files,
)
from carr_library.snapshot_merge import merge_snapshots, preview_merge

from .test_legacy_reading_backup import canonical_session, imported_history
from .test_snapshot_merge import choose, inventory, snapshot


@pytest.mark.parametrize('selected', ('first', 'second'))
def test_complete_merge_keeps_disjoint_reader_sessions_and_requires_exact_conflict_choice(
        imported_history, tmp_path, selected):
    original, workspace, _, history, _, _ = imported_history
    seed = snapshot(original, tmp_path / 'session-seed')
    first_app = LibraryApp(backup.restore_backup(
        seed.folder, tmp_path / 'session-first', seed.manifest_sha256))
    second_app = LibraryApp(backup.restore_backup(
        seed.folder, tmp_path / 'session-second', seed.manifest_sha256))

    first_path, first_raw, key = canonical_session(first_app, history, slot='shared-session')
    second_path, _, second_key = canonical_session(second_app, history, slot='shared-session')
    assert key == second_key
    alternative = json.loads(first_raw)
    alternative.update(voice_id='historical-unavailable-voice', rate=-2, volume=64,
                       cursor=6, audio_seconds=23.75)
    second_raw = (json.dumps(alternative, ensure_ascii=False, indent=3) + '\r\n').encode('utf-8')
    second_path.write_bytes(second_raw)
    first_extra, first_extra_raw, _ = canonical_session(first_app, history, slot='first-only')
    second_extra, second_extra_raw, _ = canonical_session(second_app, history, slot='second-only')
    shared = first_path.relative_to(first_app.root).as_posix()
    assert shared == second_path.relative_to(second_app.root).as_posix()

    first = snapshot(first_app, tmp_path / 'first-complete')
    second = snapshot(second_app, tmp_path / 'second-complete')
    before = inventory(Path(first.folder)), inventory(Path(second.folder))
    plan = preview_merge(first, second)
    assert not plan.blocked
    conflict, = [row for row in plan.conflicts
                  if row.kind == 'component' and row.key == (shared,)]
    assert sha256(first_raw).hexdigest() in conflict.first
    assert sha256(second_raw).hexdigest() in conflict.second
    decisions = choose(plan)
    unresolved = dict(decisions)
    del unresolved[conflict.identity]
    refused = tmp_path / 'unreviewed-session'
    with pytest.raises(ValueError, match='Resolve every'):
        merge_snapshots(plan, unresolved, refused, confirmed=True)
    assert not refused.exists()

    decisions[conflict.identity] = selected
    receipt = merge_snapshots(plan, decisions, tmp_path / 'merged-sessions', confirmed=True)
    merged = LibraryApp(receipt['path'])
    chosen_raw = first_raw if selected == 'first' else second_raw
    expected = {
        shared: chosen_raw,
        first_extra.relative_to(first_app.root).as_posix(): first_extra_raw,
        second_extra.relative_to(second_app.root).as_posix(): second_extra_raw,
    }
    assert snapshot_session_files(merged.root) == expected
    assert receipt['choices'][conflict.identity] == selected
    assert receipt['automatic_execution'] is False
    recovered = decode_snapshot(chosen_raw)
    authorize_snapshot(merged, workspace, recovered)
    assert recovered.raw == chosen_raw
    assert recovered.source_anchor == history.source_anchor
    assert recovered.at(0).source_text == history.source_text
    assert recovered.at(2).text == history.source_text
    assert not (merged.root / 'state/audio/engines.json').exists()

    again = snapshot(merged, tmp_path / 'merged-session-backup')
    reopened = LibraryApp(backup.restore_backup(
        again.folder, tmp_path / 'merged-session-reopened', again.manifest_sha256))
    assert snapshot_session_files(reopened.root) == expected
    authorize_snapshot(reopened, workspace, decode_snapshot(chosen_raw))
    assert (inventory(Path(first.folder)), inventory(Path(second.folder))) == before
