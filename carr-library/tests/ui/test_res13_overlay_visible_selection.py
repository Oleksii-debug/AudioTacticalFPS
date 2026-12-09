"""Bounded native selection contract; no native Windows/NVDA claim."""
from types import SimpleNamespace

import pytest

from carr_library.ui.media_overlay_dialog import MediaOverlayDialog


class Choice:
    def __init__(self, value=0, callback=None):
        self.value, self.callback, self.calls = value, callback, 0

    def GetSelection(self):
        self.calls += 1
        if self.callback is not None:
            self.callback()
        return self.value


def reader(kind, start=0, value=0):
    owner = MediaOverlayDialog.__new__(MediaOverlayDialog)
    owner.closed = owner.close_pending = owner.stop_pending = False
    owner.future = None
    owner.serial = 0
    rows = tuple({'first_interval': i * 2} for i in range(401))
    owner.session = SimpleNamespace(document=SimpleNamespace(chapters=rows, intervals=rows), index=start)
    owner.chapter_start = owner.interval_start = start
    owner.chapter = Choice(value)
    owner.interval = Choice(value)
    calls = []
    owner._navigate = calls.append
    return owner, getattr(owner, kind), getattr(owner, 'select_' + kind), calls


@pytest.mark.parametrize('kind', ['chapter', 'interval'])
@pytest.mark.parametrize('start,value,valid', [(0, 0, True), (0, 199, True), (200, 199, True), (400, 0, True), (0, 200, False), (200, 200, False), (400, 1, False), (0, -1, False), (0, True, False), (0, 999, False)])
def test_visible_window(kind, start, value, valid):
    owner, choice, select, calls = reader(kind, start, value)
    select()
    assert calls == ([(start + value) * (2 if kind == 'chapter' else 1)] if valid else [])
    assert choice.calls == 1


@pytest.mark.parametrize('kind', ['chapter', 'interval'])
@pytest.mark.parametrize('mutation', ['closed', 'close_pending', 'stop_pending', 'future', 'session', 'document', 'index', 'serial', 'control', 'start'])
def test_selection_revoked_during_native_read(kind, mutation):
    owner, choice, select, calls = reader(kind)
    def revoke():
        if mutation in ('closed', 'close_pending', 'stop_pending'):
            setattr(owner, mutation, True)
        elif mutation == 'future':
            owner.future = object()
        elif mutation == 'session':
            owner.session = SimpleNamespace(document=owner.session.document, index=0)
        elif mutation == 'document':
            owner.session.document = SimpleNamespace(chapters=owner.session.document.chapters, intervals=owner.session.document.intervals)
        elif mutation == 'index':
            owner.session.index = 1
        elif mutation == 'serial':
            owner.serial += 1
        elif mutation == 'control':
            setattr(owner, kind, Choice())
        elif mutation == 'start':
            setattr(owner, kind + '_start', 200)
    choice.callback = revoke
    select()
    assert not calls
    assert choice.calls == 1


@pytest.mark.parametrize('kind', ['chapter', 'interval'])
def test_no_session_no_native_read(kind):
    owner, choice, select, calls = reader(kind)
    owner.session = None
    select()
    assert not calls and choice.calls == 0


@pytest.mark.parametrize('kind', ['chapter', 'interval'])
def test_destroyed_native_choice(kind):
    owner, choice, select, calls = reader(kind)
    def destroyed():
        raise RuntimeError('Native choice was destroyed')
    choice.callback = destroyed
    select()
    assert not calls and choice.calls == 1
