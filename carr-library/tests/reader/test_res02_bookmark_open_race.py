"""Real local sidecar and native cooperative lock; no personal records."""
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from carr_library.reader import reading_state as rs


def location(index=1, workspace='w', edition='book', revision='r1'):
    return rs.ReadingLocation(workspace, edition, revision, 'logical_segment',
                              index, 'a' * 64, 'b' * 64)


@pytest.mark.parametrize('action', ['resume', 'bookmarks', 'snapshot', 'export',
                                   'remember', 'add', 'rename', 'delete', 'import'])
@pytest.mark.parametrize('kind', ['fifo', 'symlink', 'hardlink', 'replacement'])
def test_path_swap_during_bookmark_read(tmp_path, action, kind):
    if os.name != 'posix' or (kind == 'fifo' and not hasattr(os, 'mkfifo')):
        pytest.skip('POSIX pathname-race fixture')
    child = r'''
import os, sys
from pathlib import Path
from dataclasses import replace
from carr_library.reader import reading_state as rs
root, action, kind = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
s = rs.ReadingState(root)
loc = rs.ReadingLocation('w','book','r1','logical_segment',1,'a'*64,'b'*64)
s.remember(loc); bookmark=s.add_bookmark(loc,'За́мок')
export=s.export_state('w'); original=s.path.read_bytes()
other=root/'other'; other.write_bytes(b'other'); held=root/'held'
real=os.open; swapped=False
def opening(path, flags, *args, **kwargs):
    global swapped
    if Path(path)==s.path and not swapped:
        swapped=True; s.path.rename(held)
        if kind=='fifo': os.mkfifo(s.path)
        elif kind=='symlink': s.path.symlink_to(other)
        elif kind=='hardlink': os.link(other,s.path)
        elif kind=='replacement': s.path.write_bytes(b'other')
    return real(path,flags,*args,**kwargs)
os.open=opening
ops={'resume':lambda:s.resume('w','book'), 'bookmarks':lambda:s.bookmarks('w','book'),
     'snapshot':s.snapshot_bytes, 'export':lambda:s.export_state('w'),
     'remember':lambda:s.remember(replace(loc,index=2)), 'add':lambda:s.add_bookmark(loc,'new'),
     'rename':lambda:s.rename_bookmark('w','book',bookmark.id,'new'),
     'delete':lambda:s.delete_bookmark('w','book',bookmark.id),
     'import':lambda:s.import_state('w',export,lambda x:None)}
try:
    ops[action]()
except (ValueError,OSError):
    assert swapped and held.read_bytes()==original and other.read_bytes()==b'other'
    assert not list(root.glob('.reading-state-*.tmp'))
    sys.exit(0)
sys.exit(9)
'''
    proc = subprocess.run([sys.executable, '-c', child, str(tmp_path), action, kind],
                          capture_output=True, timeout=3)
    assert proc.returncode == 0, proc.stderr.decode(errors='replace')


def test_snapshot_wrap_failure_closes_descriptor(tmp_path, monkeypatch):
    state = rs.ReadingState(tmp_path)
    state.remember(location())
    descriptors = []
    def fail(descriptor, *args, **kwargs):
        descriptors.append(descriptor)
        raise MemoryError('synthetic stream allocation failure')
    monkeypatch.setattr(rs.os, 'fdopen', fail)
    with pytest.raises(MemoryError):
        state.snapshot_bytes()
    assert len(descriptors) == 1
    try:
        with pytest.raises(OSError):
            os.fstat(descriptors[0])
    finally:
        # Clean up the deliberately failing baseline too.
        try:
            os.close(descriptors[0])
        except OSError:
            pass


def test_snapshot_requests_only_admitted_bytes_plus_one(tmp_path, monkeypatch):
    state = rs.ReadingState(tmp_path)
    state.remember(location())
    expected = state.path.read_bytes()
    real = os.fdopen
    sizes = []
    class Stream:
        def __init__(self, stream):
            self.stream = stream
        def __enter__(self):
            self.stream.__enter__()
            return self
        def __exit__(self, *args):
            return self.stream.__exit__(*args)
        def fileno(self):
            return self.stream.fileno()
        def read(self, size):
            sizes.append(size)
            return self.stream.read(size)
    monkeypatch.setattr(rs.os, 'fdopen', lambda *a, **k: Stream(real(*a, **k)))
    assert state.snapshot_bytes() == expected
    assert sizes == [len(expected) + 1]


@pytest.mark.parametrize('label', ['За́мок', 'Zámok', 'New York 42', 'Книга 😀'])
def test_bookmark_and_resume_restart_roundtrip(tmp_path, label):
    state = rs.ReadingState(tmp_path)
    first, second = location(), location(2)
    state.remember(first)
    b = state.add_bookmark(first, label)
    state.remember(second)
    reopened = rs.ReadingState(tmp_path)
    assert reopened.resume('w', 'book') == second
    assert reopened.bookmarks('w', 'book') == (b,)
    renamed = reopened.rename_bookmark('w', 'book', b.id, label + ' 2')
    assert renamed.id == b.id and renamed.location == first
    assert renamed.created_at == b.created_at
    assert rs.ReadingState(tmp_path).bookmarks('w', 'book') == (renamed,)
    reopened.delete_bookmark('w', 'book', b.id)
    assert reopened.bookmarks('w', 'book') == ()
    assert reopened.resume('w', 'book') == second


def test_import_keeps_current_resume_and_exact_historical_bookmark(tmp_path):
    source_root = tmp_path / 'source'; source_root.mkdir()
    target_root = tmp_path / 'target'; target_root.mkdir()
    source, target = rs.ReadingState(source_root), rs.ReadingState(target_root)
    old, current = location(), location(2, revision='r2')
    source.remember(old)
    b = source.add_bookmark(old, 'За́мок')
    source.add_bookmark(location(workspace='other'), 'Other')
    target.remember(current)
    checked = []
    export = source.export_state('w')
    assert target.import_state('w', export, checked.append) == 1
    assert checked == [old]
    assert target.resume('w', 'book') == current
    assert target.bookmarks('w', 'book') == (b,)
    assert target.bookmarks('other', 'book') == ()
    before = target.snapshot_bytes()
    assert target.import_state('w', export, checked.append) == 0
    assert target.snapshot_bytes() == before
    assert set(rs.snapshot_locations(before)) == {old, current}


def test_invalid_import_never_replaces_saved_state(tmp_path):
    state = rs.ReadingState(tmp_path)
    state.remember(location())
    before = state.snapshot_bytes()
    incoming = json.loads(state.export_state('w'))
    incoming['positions'][0]['location']['text_sha256'] = 'bad'
    with pytest.raises(ValueError):
        state.import_state('w', json.dumps(incoming), lambda _: None)
    assert state.snapshot_bytes() == before
