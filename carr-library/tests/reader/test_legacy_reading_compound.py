"""Released v3 compound histories on the canonical passive legacy reader."""
from copy import deepcopy
from hashlib import sha256
import json
import shutil

import pytest

from carr_library.reader import legacy_reading as legacy
from carr_library.reader.narration import NarrationStore, source_spans


def raw(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\r\n').encode()


def payload(source='A 12 middle 😀 34 Z', anchor=None):
    changes = []
    for before, after in (('12', 'twelve'), ('34', 'thirty-four')):
        start = source.index(before)
        changes.append(dict(start=start, end=start + len(before), before=before, after=after))
    expected = source.replace('12', 'twelve').replace('34', 'thirty-four')
    return dict(schema='carr.reading-copy.v3', title='Released compound copy',
        source_text=source, source_sha256=sha256(source.encode()).hexdigest(),
        source_anchor=anchor, revision=1, edits=[
            dict(changes=changes, label='One reviewed preparation',
                 before_sha256=sha256(source.encode()).hexdigest(),
                 after_sha256=sha256(expected.encode()).hexdigest()),
            dict(start=len(expected), end=len(expected), replacement='!', label='Retained redo'),
        ])


def test_released_compound_is_one_revision_and_keeps_exact_interior_map_and_redo():
    value = payload()
    data = raw(value)
    snapshot = legacy.decode_snapshot(data)
    assert snapshot.raw == data and snapshot.archive_sha256 == sha256(data).hexdigest()
    assert snapshot.saved_revision == snapshot.selected_revision == 1
    assert snapshot.at(0).text == value['source_text']
    assert snapshot.text == 'A twelve middle 😀 thirty-four Z'
    assert snapshot.at(2).text == snapshot.text + '!'
    assert len(snapshot.edits) == 2 and len(snapshot.revision_labels) == 3
    exact = next(run for run in snapshot.runs if run.text == ' middle 😀 ')
    assert exact.exact
    assert value['source_text'][exact.source_start:exact.source_end] == exact.text
    assert 'Exact snapshot offsets' in legacy.history_description(snapshot)


def test_released_byte_equal_compound_stays_an_explicit_derivative():
    value = dict(schema='carr.reading-copy.v3', title='Same bytes after two explicit edits',
        source_text='ab', source_sha256=sha256(b'ab').hexdigest(), source_anchor=None, revision=1,
        edits=[dict(changes=[dict(start=0, end=1, before='a', after='ab'),
                             dict(start=1, end=2, before='b', after='')],
                    label='Intentional rewrite', before_sha256=sha256(b'ab').hexdigest(),
                    after_sha256=sha256(b'ab').hexdigest())])
    snapshot = legacy.decode_snapshot(raw(value))
    assert snapshot.text == 'ab'
    assert snapshot.selected_revision == 1
    assert all(not run.exact for run in snapshot.runs)
    project = legacy.project_from_snapshot(snapshot, title='Explicit current derivative')
    assert all(kind == 'derived' for kind, *_ in source_spans(project))


@pytest.mark.parametrize('damage', [
    'input-hash', 'output-hash', 'before', 'after', 'overlap', 'bool-range',
    'zero-range', 'missing-field', 'extra-field', 'no-compound', 'v2-compound',
    'old-anchor', 'unknown-top', 'late-redo',
])
def test_malformed_compound_cannot_be_retained_or_grant_a_source_map(tmp_path, damage):
    value = payload()
    edit = value['edits'][0]
    if damage == 'input-hash':
        edit['before_sha256'] = '0' * 64
    elif damage == 'output-hash':
        edit['after_sha256'] = '0' * 64
    elif damage == 'before':
        edit['changes'][0]['before'] = '99'
    elif damage == 'after':
        edit['changes'][0]['after'] = 'different'
    elif damage == 'overlap':
        edit['changes'][1]['start'] = edit['changes'][0]['start']
    elif damage == 'bool-range':
        edit['changes'][0]['start'] = True
    elif damage == 'zero-range':
        edit['changes'][0]['end'] = edit['changes'][0]['start']
    elif damage == 'missing-field':
        del edit['changes'][0]['before']
    elif damage == 'extra-field':
        edit['changes'][0]['authority'] = True
    elif damage == 'no-compound':
        value['edits'] = [dict(start=0, end=1, replacement='B', label='Flat only')]
    elif damage == 'v2-compound':
        value['schema'] = 'carr.reading-copy.v2'
    elif damage == 'old-anchor':
        value['source_anchor'] = dict(schema='not-current')
    elif damage == 'unknown-top':
        value['runtime'] = 'must-not-load'
    else:
        value['edits'][1]['start'] += 1000
    with pytest.raises(ValueError):
        legacy.LegacyReadingStore(tmp_path).retain(raw(value))
    directory = tmp_path / legacy.DIRECTORY
    assert not directory.exists() or not tuple(directory.iterdir())


def test_actual_compound_replay_cancellation_keeps_no_partial_archive(tmp_path):
    calls = [0]
    def cancelled():
        calls[0] += 1
        return calls[0] >= 7
    with pytest.raises(InterruptedError):
        legacy.LegacyReadingStore(tmp_path).retain(raw(payload()), cancelled=cancelled)
    assert calls[0] >= 7
    directory = tmp_path / legacy.DIRECTORY
    assert not directory.exists() or not tuple(directory.iterdir())


def test_real_current_source_v3_archive_and_session_restore_without_activation(tmp_path, monkeypatch):
    from carr_library.application import LibraryApp
    from carr_library.library_backup import restore_backup, verify_backup
    from carr_library.reader.reading_desk import ReadingDesk

    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Recovered source')
    book = app.add_text(workspace, 'Retained original', 'A 12 middle 😀 34 Z')
    desk = ReadingDesk(app, workspace, book['edition'])
    page = desk.page(1)
    anchor = dict(workspace=workspace, edition=book['edition'], revision=desk.revision,
        asset_sha256=desk.identity.asset_sha256, quotation_authority=False,
        positions=[dict(ordinal=page.ordinal, kind=page.location.kind, index=page.location.index,
            start=0, end=len(page.raw_text), text_sha256=page.location.text_sha256,
            text_verified_at_capture=page.verified)])
    document = payload(page.raw_text, anchor)
    envelope = dict(schema='carr.reader-session.v1', document=document,
        voice_id='historical:never-activate', rate=-2, volume=63, cursor=5, audio_seconds=1.25)
    data = raw(envelope)
    snapshot = legacy.decode_snapshot(data)
    legacy.authorize_snapshot(app, workspace, snapshot)
    legacy.LegacyReadingStore(app.root).retain(data)
    project = legacy.project_from_snapshot(snapshot, title='Recovered compound selection')
    NarrationStore(app.root).save(project)
    session = app.root / legacy.SESSION_DIRECTORY / (sha256(b'compound-session').hexdigest() + '.reader.json')
    session.parent.mkdir(parents=True, exist_ok=True)
    session.write_bytes(data)
    folder = tmp_path / 'backup'
    pin = app.backup(folder)
    verify_backup(folder, pin)
    shutil.rmtree(app.root)
    def forbidden(*args, **kwargs):
        raise AssertionError('Historical data must not activate a voice or player.')
    with monkeypatch.context() as scope:
        scope.setattr('carr_library.audio.player.WavePlayer', forbidden)
        scope.setattr('carr_library.reader.live_speech.SpeechSession', forbidden)
        restored = restore_backup(folder, tmp_path / 'restored', pin)
        reopened = legacy.LegacyReadingStore(restored).load(snapshot.archive_sha256)
        saved = NarrationStore(restored).load(project.id)[0]
    assert reopened.raw == data and reopened.runs == snapshot.runs and reopened.session == snapshot.session
    assert reopened.at(2).text == snapshot.text + '!'
    assert (restored / legacy.SESSION_DIRECTORY / session.name).read_bytes() == data
    assert saved == project
    current = LibraryApp(restored)
    legacy.authorize_snapshot(current, workspace, reopened)
    assert ReadingDesk(current, workspace, book['edition']).page(1).raw_text == page.raw_text


def test_released_three_full_compounds_keep_more_than_old_flat_run_limit():
    source = '0 1 2 ' * 5000
    current, edits = source, []
    for offset, before, after in ((0, '0', 'a'), (2, '1', 'b'), (4, '2', 'c')):
        changes = [dict(start=index * 6 + offset, end=index * 6 + offset + 1,
                        before=before, after=after) for index in range(5000)]
        following = current.replace(before, after)
        edits.append(dict(changes=changes, label='Released full compound ' + after,
            before_sha256=sha256(current.encode()).hexdigest(),
            after_sha256=sha256(following.encode()).hexdigest()))
        current = following
    edits.append(dict(start=len(current), end=len(current), replacement='!', label='Flat redo'))
    value = dict(schema='carr.reading-copy.v3', title='Large finite released map',
        source_text=source, source_sha256=sha256(source.encode()).hexdigest(),
        source_anchor=None, edits=edits, revision=3)
    data = raw(value)
    assert len(data) < legacy.MAX_ARCHIVE_BYTES
    snapshot = legacy.decode_snapshot(data)
    assert snapshot.raw == data and snapshot.text == 'a b c ' * 5000
    assert len(snapshot.runs) == 30000 > 21000
    assert sum(run.exact for run in snapshot.runs) == 15000
    for run in snapshot.runs:
        if run.exact:
            assert source[run.source_start:run.source_end] == run.text == ' '
    assert snapshot.at(4).text == current + '!'
