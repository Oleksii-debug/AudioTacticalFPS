"""Stop while validating retained historical reading-copy source positions."""
from hashlib import sha256
import json

import pytest
from carr_library.reader import legacy_reading as legacy


def history(dialect):
    pages = ('First.', 'Київ — čítanie.', 'Last page.')
    source = '\n\n'.join(pages)
    positions, start = [], 0
    for ordinal, text in enumerate(pages, 1):
        end = start + len(text)
        positions.append(dict(ordinal=ordinal, kind='physical_page', index=ordinal + 4,
            start=start, end=end, text_sha256=sha256(text.encode()).hexdigest(),
            text_verified_at_capture=False))
        start = end + 2
    anchor = dict(workspace='library-A', edition='edition-A', revision='sealed-old',
        asset_sha256='a' * 64, positions=positions, quotation_authority=False)
    value = dict(schema='carr.reading-copy.v2', title='Збережена історія',
        source_text=source, source_sha256=sha256(source.encode()).hexdigest(),
        edits=[dict(start=0, end=5, replacement='Changed', label='First change')], revision=1)
    if dialect != 'current':
        flag = 'text_verified_at_read' if dialect == 'source_anchor' else 'text_verified'
        for row in positions:
            row[flag] = row.pop('text_verified_at_capture')
        anchor.update(schema='carr.narration-source.v1', derived_separators=[
            dict(start=a['end'], end=b['start']) for a, b in zip(positions, positions[1:])])
    value['source_origin' if dialect == 'source_origin' else 'source_anchor'] = anchor
    return value


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


@pytest.mark.parametrize('dialect', ['current', 'source_anchor', 'source_origin'])
@pytest.mark.parametrize('operation', ['load', 'retain', 'bad-hash'])
def test_stop_at_first_historical_position_preserves_archive_and_retry(tmp_path, monkeypatch, dialect, operation):
    value = history(dialect)
    raw = encoded(value)
    store = legacy.LegacyReadingStore(tmp_path)
    identity = store.retain(raw)
    path = tmp_path / legacy.DIRECTORY / (identity + '.json')
    saved = store.load(identity)
    stopped, visited = False, []
    actual = legacy.ReadingLocation

    def location(*args, **kwargs):
        nonlocal stopped
        result = actual(*args, **kwargs)
        visited.append(result.index)
        stopped = True
        return result

    if operation == 'bad-hash':
        key = 'source_origin' if dialect == 'source_origin' else 'source_anchor'
        value[key]['positions'][0]['text_sha256'] = '0' * 64
    with monkeypatch.context() as patch:
        patch.setattr(legacy, 'ReadingLocation', location)
        with pytest.raises(InterruptedError, match='cancelled'):
            if operation == 'load':
                store.load(identity, cancelled=lambda: stopped)
            elif operation == 'retain':
                store.retain(raw, cancelled=lambda: stopped)
            else:
                store.retain(encoded(value), cancelled=lambda: stopped)
    assert visited == [5]
    assert path.read_bytes() == raw
    assert list(path.parent.iterdir()) == [path]
    assert store.load(identity) == saved
    assert store.retain(raw) == identity
    assert store.load(identity, revision=0).text == saved.source_text
    if operation == 'bad-hash':
        with pytest.raises(ValueError, match='checksum mismatch'):
            store.retain(encoded(value))
    assert path.read_bytes() == raw and list(path.parent.iterdir()) == [path]
