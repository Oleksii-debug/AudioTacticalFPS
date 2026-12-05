"""Synthetic native-wrapper lifetime checks, not physical Windows/NVDA tests."""
from types import SimpleNamespace

import pytest

from carr_library.ui.job_control_state import JobControlState


class Control:
    def __init__(self, enabled):
        self.enabled = enabled
        self.on_disable = lambda: None
        self.dead = False

    def IsEnabled(self):
        return self.enabled

    def IsThisEnabled(self):
        return self.enabled

    def Enable(self):
        if self.dead:
            raise RuntimeError('native control destroyed')
        self.enabled = True

    def Disable(self):
        if self.dead:
            raise RuntimeError('native control destroyed')
        self.enabled = False
        self.on_disable()


class Bar:
    def __init__(self, menus, enabled):
        self.menus = list(menus)
        self.enabled = dict(zip(menus, enabled))
        self.fail_count = False
        self.fail_get = None
        self.fail_enable = None

    def GetMenuCount(self):
        if self.fail_count:
            raise RuntimeError('native bar destroyed')
        return len(self.menus)

    def GetMenu(self, index):
        if index == self.fail_get:
            raise RuntimeError('native menu destroyed')
        return self.menus[index]

    def IsEnabledTop(self, index):
        return self.enabled[self.menus[index]]

    def EnableTop(self, index, enabled):
        if index == self.fail_enable:
            raise RuntimeError('native menu destroyed')
        self.enabled[self.menus[index]] = enabled


def setup(mask=(True, True, True, False)):
    menus = tuple(object() for _ in range(4))
    owner = SimpleNamespace(menu_bar=Bar(menus, mask), choice=Control(True),
                            book=Control(True), cancel_button=Control(False),
                            _canonical_menu_labels=tuple((m, title, ()) for m, title in
                                zip(menus, ('&Library', '&Help', '&Research', '&Audio'))))
    return owner, menus, JobControlState(owner)


@pytest.mark.parametrize('order', [(1, 0, 2, 3), (3, 2, 0, 1), (2, 3, 1, 0)])
@pytest.mark.parametrize('when', ['before', 'control-event'])
def test_lock_follows_live_help_identity(order, when):
    owner, menus, snapshot = setup()
    def reorder():
        owner.menu_bar.menus = [menus[i] for i in order]
    if when == 'before':
        reorder()
    else:
        owner.choice.on_disable = reorder
    snapshot.lock(owner, keep_help=True)
    assert owner.menu_bar.enabled == {m: i == 1 for i, m in enumerate(menus)}
    snapshot.restore(owner)
    assert owner.menu_bar.enabled == dict(zip(menus, (True, True, True, False)))


@pytest.mark.parametrize('when', ['before', 'control-event'])
def test_lock_rejects_replaced_bar(when):
    owner, menus, snapshot = setup()
    original = owner.menu_bar
    replacement = Bar(menus, (False, True, True, False))
    def replace():
        owner.menu_bar = replacement
    if when == 'before':
        replace()
    else:
        owner.choice.on_disable = replace
    with pytest.raises(RuntimeError, match='menu changed'):
        snapshot.lock(owner, keep_help=True)
    snapshot.restore(owner)
    assert original.enabled == dict(zip(menus, (True, True, True, False)))
    assert replacement.enabled == dict(zip(menus, (False, True, True, False)))
    assert owner.choice.enabled and owner.book.enabled and not owner.cancel_button.enabled


@pytest.mark.parametrize('mode', ['replace', 'append', 'duplicate'])
def test_lock_rejects_unowned_or_ambiguous_menu(mode):
    owner, menus, snapshot = setup()
    bar = owner.menu_bar
    foreign = object()
    if mode == 'replace':
        bar.menus[0] = foreign
        bar.enabled[foreign] = True
    elif mode == 'append':
        bar.menus.append(foreign)
        bar.enabled[foreign] = True
    else:
        snapshot.menus += ((menus[0], False),)
    initial = bar.enabled.copy()
    with pytest.raises(RuntimeError, match='menu changed'):
        snapshot.lock(owner, keep_help=True)
    snapshot.restore(owner)
    assert bar.enabled == initial
    assert owner.choice.enabled and owner.book.enabled and not owner.cancel_button.enabled


def test_lock_rejects_replaced_control():
    owner, _, snapshot = setup()
    old = owner.book
    owner.book = Control(False)
    with pytest.raises(RuntimeError, match='control changed'):
        snapshot.lock(owner, keep_help=True)
    snapshot.restore(owner)
    assert old.enabled and not owner.book.enabled and owner.choice.enabled


@pytest.mark.parametrize('mode', ['get', 'enable'])
@pytest.mark.parametrize('index', [0, 1, 2])
def test_restore_continues_after_one_dead_menu(mode, index):
    owner, menus, snapshot = setup()
    snapshot.lock(owner, keep_help=False)
    setattr(owner.menu_bar, 'fail_' + mode, index)
    snapshot.restore(owner)
    assert owner.menu_bar.enabled == {m: i < 3 and i != index for i, m in enumerate(menus)}
    assert owner.choice.enabled and owner.book.enabled and not owner.cancel_button.enabled


def test_restore_destroyed_bar_still_recovers_live_controls():
    owner, _, snapshot = setup()
    snapshot.lock(owner, keep_help=False)
    owner.menu_bar.fail_count = True
    snapshot.restore(owner)
    assert owner.choice.enabled and owner.book.enabled and not owner.cancel_button.enabled


def test_restore_dead_control_does_not_skip_other_controls_or_menu():
    owner, menus, snapshot = setup()
    snapshot.lock(owner, keep_help=False)
    owner.choice.dead = True
    snapshot.restore(owner)
    assert owner.book.enabled and not owner.cancel_button.enabled
    assert owner.menu_bar.enabled == dict(zip(menus, (True, True, True, False)))
