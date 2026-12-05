"""Exercise the real named-voice dialog boundary; no voice inference or native acceptance."""
from contextlib import contextmanager
from threading import Event
from types import SimpleNamespace as NS

import pytest

from carr_library.ui import kx47_named_voice_dialog as voice_dialog


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('approved', [False, True])
@pytest.mark.parametrize('from_recordings', [False, True])
def test_named_voice_language_preserves_values_and_permission_boundary(
        monkeypatch, tmp_path, language, approved, from_recordings):
    library, profiles = tmp_path / 'library', tmp_path / 'profiles'
    library.mkdir()
    profiles.mkdir()
    literal_name = 'Голос {name} & exact'
    literal_manifest = str(profiles / 'voice-revision' / 'voice-{path}&.json')
    carrier = NS(available=True, languages=('uk', 'en'), engine='installed-carrier',
                 id='carrier:{literal}&', name='Carrier {name} & original')
    registry = NS(engines={carrier.engine: object()}, voices=lambda **kw: (carrier,))
    dialogs, jobs, calls, messages, leases = [], [], [], [], []
    wx = NS(ID_OK=1, ID_CANCEL=2, ID_YES=3, ID_NO=4,
            DD_DIR_MUST_EXIST=8, YES_NO=16, NO_DEFAULT=32, ICON_QUESTION=64)

    class Dialog:
        def __init__(self, kind, *args, **kwargs):
            self.kind, self.args, self.kwargs = kind, args, kwargs
            self.destroyed = False
            self.buttons = {}
            dialogs.append(self)
        def FindWindow(self, identity):
            if identity not in (wx.ID_OK, wx.ID_CANCEL):
                return None
            button = self.buttons.setdefault(identity, NS(label='', name=''))
            button.SetLabel = lambda value: setattr(button, 'label', value)
            button.SetName = lambda value: setattr(button, 'name', value)
            return button
        def SetYesNoLabels(self, yes, no):
            self.yes, self.no = yes, no
        def ShowModal(self):
            return ((wx.ID_YES if approved else wx.ID_NO)
                    if self.kind == 'permission' else wx.ID_OK)
        def GetSelections(self):
            return [0, 1]
        def GetPath(self):
            return str(profiles)
        def Destroy(self):
            self.destroyed = True

    wx.MultiChoiceDialog = lambda *a, **kw: Dialog('carriers', *a, **kw)
    wx.DirDialog = lambda *a, **kw: Dialog('folder', *a, **kw)
    wx.MessageDialog = lambda *a, **kw: Dialog('permission', *a, **kw)
    fields_seen = []
    def fields(parent, title, rows, *, interface_language):
        assert interface_language == language
        fields_seen.append((title, rows))
        return {'name': literal_name, 'folder': 'voice-revision'}
    monkeypatch.setattr(voice_dialog, 'NativeDialogs', lambda: NS(fields=fields))

    class Store:
        def __init__(self, root):
            assert root == library
            self.library_root = library
        def register(self, manifest, **kwargs):
            calls.append(('register', manifest, kwargs))
            return NS(name=literal_name, manifest_path=literal_manifest)
    monkeypatch.setattr(voice_dialog, 'EngineProfileStore', Store)

    @contextmanager
    def reserve(request, **kwargs):
        leases.append(('enter', request, kwargs))
        try:
            yield NS(cancelled=lambda: False)
        finally:
            leases.append(('exit',))
    broker = NS(limits=NS(memory_bytes=4 * 1024**3), reserve=reserve)
    def prepare(embedding, toolkit, destination, **kwargs):
        calls.append(('prepare', embedding, toolkit, destination, kwargs))
        return literal_manifest, 'a' * 64
    monkeypatch.setattr(voice_dialog, 'prepare_named_voice', prepare)

    studio = NS(wx=wx, dialog=object(), parent=NS(ui_language=language),
                controller=NS(private_root=library, _registry=lambda: registry,
                              _resource_broker=lambda **kw: broker),
                cancelled=Event(), close_pending=False,
                _message=lambda value, **kw: messages.append(value))
    def run(title, work, finished):
        jobs.append(title)
        result = work()
        if len(jobs) == 1:
            # A queued scan must not change this registration's captured language.
            studio.parent.ui_language = 'uk' if language == 'en' else 'en'
        finished(result)
    studio._run = run
    toolkit = tmp_path / 'toolkit-{literal}&'
    recordings = (tmp_path / 'reference-{literal}&.wav',) if from_recordings else None
    embedding = None if from_recordings else tmp_path / 'embedding-{literal}&.pth'
    voice_dialog.show_named_voice(studio, toolkit, embedding, recordings=recordings)

    assert all(item.destroyed for item in dialogs)
    assert dialogs[0].kwargs['choices'] == [
        'uk — Carrier {name} & original', 'en — Carrier {name} & original']
    assert dialogs[0].args[2] == (
        'Voice carriers by language' if language == 'en' else 'Базові голоси за мовами')
    assert fields_seen[0][0] == (
        'Name the local OpenVoice voice' if language == 'en' else 'Назва локального голосу OpenVoice')
    assert fields_seen[0][1][1][2] == 'openvoice-profile'
    permission = dialogs[-1]
    assert permission.args[2] == (
        'Local voice permission' if language == 'en' else 'Дозвіл на локальний голос')
    assert permission.yes == ('&Yes' if language == 'en' else 'Так (&Y)')
    assert permission.no == ('&No' if language == 'en' else 'Ні (&N)')
    expected_source = (('these recordings' if language == 'en' else 'ці записи')
                       if from_recordings else
                       ('this voice embedding' if language == 'en' else 'цей голосовий вектор'))
    assert expected_source in permission.args[1]
    assert permission.args[3] & wx.NO_DEFAULT
    for picker in dialogs[:2]:
        assert picker.buttons[wx.ID_OK].name
        assert '&' not in picker.buttons[wx.ID_OK].name
    if not approved:
        assert not calls and not messages and not leases and len(jobs) == 1
        return
    assert len(calls) == 2 and len(jobs) == 2
    prepared = calls[0]
    assert prepared[:4] == ('prepare', embedding, toolkit, profiles / 'voice-revision')
    assert prepared[4]['name'] == literal_name and prepared[4]['recordings'] == recordings
    assert prepared[4]['carriers'] == {'uk': carrier.id, 'en': carrier.id}
    assert prepared[4]['authorized'] is True and prepared[4]['registry'] is registry
    assert calls[1][1] == literal_manifest and calls[1][2]['expected_sha256'] == 'a' * 64
    assert [row[0] for row in leases] == ['enter', 'exit']
    assert literal_name in messages[0] and literal_manifest in messages[0]
    assert 'en, uk' in messages[0]
