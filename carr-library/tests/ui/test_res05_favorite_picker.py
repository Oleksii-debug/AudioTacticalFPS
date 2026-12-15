"""Ordinary native-dialog boundary contracts; no native/NVDA execution claim."""
from dataclasses import asdict
from types import SimpleNamespace

import pytest

from carr_library.audio.asset_favorites import SavedFavorite, favorite_encoding
from carr_library.audio.models import Clip
from carr_library.ui.audio_clips import choose_saved_favorite
from carr_library.ui.research_actions import NativeDialogs


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('decision', [0, 1, None])
def test_picker_discloses_exact_notices_and_requires_explicit_use(monkeypatch, language, decision):
    owner = SimpleNamespace(ui_language=language)
    value = {'id': 'a' * 32, 'name': 'Motif & 1', 'clip': asdict(Clip('c1', 'kept.wav', track='music')),
             'sha256': 'b' * 64, 'rights': 'Original test PCM; test use only',
             'provenance': 'Synthetic original recording', 'recipe': None}
    selected = SavedFavorite('c' * 32, 'Saved project', 'd' * 64, favorite_encoding(value))
    calls, decisions = [], iter([0, decision])
    def choose(self, parent, title, label, options):
        calls.append(('choose', title, label, options))
        return next(decisions)
    def show(self, parent, title, details):
        calls.append(('show', title, details))
    monkeypatch.setattr(NativeDialogs, 'choose', choose)
    monkeypatch.setattr(NativeDialogs, 'show', show)
    result = choose_saved_favorite(owner, (selected,))
    assert result is (selected if decision == 0 else None)
    assert [row[0] for row in calls] == ['choose', 'show', 'choose']
    for detail in (value['name'], value['rights'], value['provenance'], value['sha256']):
        assert detail in calls[1][2]
    if language == 'uk':
        assert calls[0][1] == 'Збережена музика та звукові ефекти'
        assert 'Використати це збережене аудіо' in calls[2][3]


def test_empty_library_and_initial_cancel_never_request_audio_use(monkeypatch):
    owner = SimpleNamespace(ui_language='en')
    calls = []
    monkeypatch.setattr(NativeDialogs, 'choose', lambda *args: calls.append('choose'))
    monkeypatch.setattr(NativeDialogs, 'show', lambda *args: calls.append('show'))
    assert choose_saved_favorite(owner, ()) is None
    assert calls == ['show']
    choice = SimpleNamespace(value={'name': 'Saved'}, project_title='Project')
    assert choose_saved_favorite(owner, (choice,)) is None
    assert calls == ['show', 'choose']
