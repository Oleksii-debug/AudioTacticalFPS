"""Drive real enrollment forms/translation; inference is replaced only at its boundary."""
from contextlib import contextmanager
import sys
import threading
from types import SimpleNamespace as NS

import pytest

from carr_library.ui import kx47_named_voice_dialog as named
from carr_library.ui import kx47_omnivoice_dialog as omni


def probe(monkeypatch, tmp_path, language, *, kind='omni', cancel=None, fault=None):
    p = NS(forms=[], pickers=[], choices=[], prompts=[], jobs=[], messages=[], prepares=[], registrations=[], budgets=[])
    p.kind, p.library = kind, tmp_path / 'library'
    p.data = ['Voice {name} & Україна', 'Профіль {revision}']
    if kind == 'omni':
        p.data += ['  Original {اللغة} & text\n  ', ' UK, en_US ', ' Vulkan0 ']
    p.destination = (p.library if fault == 'overlap' else tmp_path / 'Private {voices}') / p.data[1]

    class Control:
        def __init__(self, **kwargs):
            self.value, self.name, self.label = kwargs.get('value', ''), '', kwargs.get('label', '')
        def SetName(self, value): self.name = value
        def SetLabel(self, value): self.label = value
        def SetMinSize(self, value): pass
        def SetFocus(self): pass
        def SetInsertionPoint(self, value): pass
        def GetValue(self): return self.value

    class Modal:
        def __init__(self):
            self.destroyed = False
            self.buttons = {0: Control(), 1: Control()}
        def Destroy(self): self.destroyed = True
        def FindWindow(self, identity): return self.buttons.get(identity)

    class Form(Modal):
        def __init__(self, parent, *, title, size):
            super().__init__()
            self.title, self.controls, self.labels = title, [], []
            p.forms.append(self)
        def CreateStdDialogButtonSizer(self, flags): return object()
        def SetSizer(self, value): pass
        def SetEscapeId(self, value): pass
        def ShowModal(self):
            for control, value in zip(self.controls, p.data, strict=True):
                control.value = value
            return 0 if cancel == 'fields' else 1

    def text(parent, **kwargs):
        control = Control(**kwargs)
        parent.controls.append(control)
        return control

    def label(parent, **kwargs):
        control = Control(**kwargs)
        parent.labels.append(control)
        return control

    class Picker(Modal):
        def __init__(self, parent, title, **kwargs):
            super().__init__()
            self.title = title
            p.pickers.append(self)
        def ShowModal(self): return 0 if cancel == 'folder' else 1
        def GetPath(self): return str(p.destination.parent)

    class Choices(Modal):
        def __init__(self, parent, message, title, *, choices):
            super().__init__()
            self.message, self.title, self.items = message, title, choices
            p.choices.append(self)
        def ShowModal(self): return 0 if cancel == 'carriers' else 1
        def GetSelections(self): return (0, 0) if fault == 'duplicate' else (0, 1)

    class Prompt(Modal):
        def __init__(self, parent, message, title, style):
            super().__init__()
            self.message, self.title, self.style = message, title, style
            p.prompts.append(self)
        def SetYesNoLabels(self, yes, no): self.labels = yes, no
        def ShowModal(self): return 0 if cancel == 'permission' else 2

    wx = NS(Dialog=Form, TextCtrl=text, StaticText=label, DirDialog=Picker,
        MultiChoiceDialog=Choices, MessageDialog=Prompt, ID_OK=1, ID_CANCEL=0, ID_YES=2,
        BoxSizer=lambda *args: NS(Add=lambda *args: None),
        **{name: 1 << i for i, name in enumerate(('VERTICAL', 'EXPAND', 'ALL', 'LEFT',
            'RIGHT', 'TOP', 'BOTTOM', 'ALIGN_RIGHT', 'TE_MULTILINE', 'OK', 'CANCEL',
            'DD_DIR_MUST_EXIST', 'YES_NO', 'NO_DEFAULT', 'ICON_QUESTION'))})
    monkeypatch.setitem(sys.modules, 'wx', wx)
    frame = NS(ui_language=language)
    parent = NS(GetParent=lambda: frame)
    window = NS(GetParent=lambda: parent)
    stop = threading.Event()

    @contextmanager
    def reserve(request, **kwargs):
        p.budgets.append(request)
        yield NS(cancelled=stop.is_set)

    broker = NS(reserve=reserve, limits=NS(memory_bytes=16 * 1024**2))
    carrier = NS(available=True, languages=('UK', 'en_US'), id='carrier:{id}',
                 name='Carrier {name} & original', engine='piper')
    p.registry = NS(voices=lambda **kwargs: () if fault == 'missing' else (carrier,),
                    engines={'piper': object()})

    def prepare(*args, **kwargs):
        p.prepares.append((args, kwargs))
        return args[-1] / 'manifest.json', 'a' * 64

    class Store:
        def __init__(self, root):
            assert root == p.library
            self.library_root = root
        def register(self, manifest, **kwargs):
            p.registrations.append((manifest, kwargs))
            return NS(name=p.prepares[-1][1]['name'], manifest_path=str(manifest))

    def run(title, action, finished):
        p.jobs.append(title)
        finished(action())

    module = omni if kind == 'omni' else named
    monkeypatch.setattr(module, 'EngineProfileStore', Store)
    monkeypatch.setattr(module, 'prepare_profile' if kind == 'omni' else 'prepare_named_voice', prepare)
    p.studio = NS(wx=wx, dialog=window, parent=frame, cancelled=stop, close_pending=False,
        controller=NS(private_root=p.library, _resource_broker=lambda **kwargs: broker,
                      _registry=lambda: p.registry),
        _run=run, _message=lambda text, **kwargs: p.messages.append((text, kwargs)))
    p.toolkit, p.recording, p.embedding = (tmp_path / x for x in ('KX-47 {toolkit}', 'Голос {audio}.wav', 'Voice {embedding}.npz'))
    return p


def enroll(p):
    if p.kind == 'omni':
        return omni.show_omnivoice(p.studio, p.toolkit, p.recording)
    if p.kind == 'recordings':
        return named.show_named_voice(p.studio, p.toolkit, recordings=(p.recording,))
    return named.show_named_voice(p.studio, p.toolkit, p.embedding)


def cleaned(p):
    assert all(x.destroyed for x in p.forms + p.pickers + p.choices + p.prompts)


@pytest.mark.parametrize('language', ('uk', 'en'))
@pytest.mark.parametrize('kind', ('omni', 'embedding', 'recordings'))
def test_enrollment_localizes_native_forms_and_keeps_exact_private_inputs(monkeypatch, tmp_path, language, kind):
    p = probe(monkeypatch, tmp_path, language, kind=kind)
    enroll(p)
    uk = language == 'uk'
    expected = (['Назва голосу в списку голосів', 'Нова папка для цієї версії голосу'] if uk else
                ['Voice name in the voice list', 'New folder for this voice revision'])
    if kind == 'omni':
        expected += (['Точний транскрипт мовою референсу', 'Коди мов озвучення, розділені комами',
                      'Локальний пристрій: CPU або конкретний пристрій Vulkan'] if uk else
                     ['Exact transcript in the reference language', 'Target language codes, separated by commas',
                      'Local device, CPU or explicit Vulkan device'])
    form = p.forms[0]
    assert [c.name for c in form.controls] == expected
    assert [c.label for c in form.labels] == expected
    assert form.buttons[0].name == ('Скасувати' if uk else 'Cancel')
    prompt = p.prompts[0]
    assert prompt.title == ('Дозвіл на локальний голос' if uk else 'Local voice permission')
    assert prompt.labels == (('Так (&Y)', 'Ні (&N)') if uk else ('&Yes', '&No'))
    assert prompt.style & p.studio.wx.NO_DEFAULT
    args, kwargs = p.prepares[0]
    assert kwargs['name'] == p.data[0]
    assert kwargs['authorized'] is True and kwargs['return_manifest_sha'] is True
    assert args[-1] == p.destination
    assert p.registrations[0][1]['expected_sha256'] == 'a' * 64
    message, options = p.messages[0]
    assert options == {'focus': True}
    assert p.data[0] in message and str(p.destination / 'manifest.json') in message
    if kind == 'omni':
        assert form.title == ('Реєстрація локального голосу OmniVoice GGUF' if uk else 'Register a local OmniVoice GGUF voice')
        assert p.pickers[0].title == ('Виберіть приватну батьківську папку окремо від бібліотеки' if uk else 'Choose a private parent folder separate from the library')
        assert prompt.message == ('Підтвердьте дозвіл на цей референс мовця та особисте некомерційне використання локальних ваг GGUF.' if uk else 'Confirm permission for this speaker reference and personal noncommercial use of the local GGUF weights.')
        assert args == (p.recording, p.data[2], p.toolkit, p.destination)
        assert kwargs['languages'] == ('UK', 'en_US') and kwargs['device'] == 'Vulkan0'
        assert p.budgets[0].disk_bytes == 4 * 1024**2
        assert p.jobs == [('Перевірка й реєстрація локального профілю OmniVoice GGUF' if uk else 'Checking and registering the local OmniVoice GGUF profile')]
        assert message.startswith('Голос OmniVoice зареєстровано.' if uk else 'OmniVoice voice registered.')
    else:
        assert form.title == ('Назва локального голосу OpenVoice' if uk else 'Name the local OpenVoice voice')
        assert p.pickers[0].title == ('Виберіть папку окремо від бібліотеки для нового профілю' if uk else 'Choose a folder separate from the library to hold the new profile')
        assert p.choices[0].items == ['UK — Carrier {name} & original', 'en_US — Carrier {name} & original']
        assert p.choices[0].title == ('Голоси-носії за мовами' if uk else 'Voice carriers by language')
        assert p.choices[0].buttons[0].name == ('Скасувати' if uk else 'Cancel')
        assert args == (None if kind == 'recordings' else p.embedding, p.toolkit, p.destination)
        assert kwargs['recordings'] == ((p.recording,) if kind == 'recordings' else None)
        assert kwargs['carriers'] == {'uk': 'carrier:{id}', 'en-us': 'carrier:{id}'}
        assert kwargs['registry'] is p.registry
        assert p.jobs == (['Пошук встановлених голосів-носіїв', 'Реєстрація локального профілю OpenVoice'] if uk else
                          ['Finding installed carrier voices', 'Registering the local OpenVoice profile'])
        assert message.startswith('Голос OpenVoice зареєстровано.' if uk else 'OpenVoice voice registered.')
        assert 'en-us, uk' in message
        if kind == 'recordings':
            assert prompt.message == ('Підтвердьте, що маєте право використовувати ці записи для клонування голосу мовця й локального синтезу.' if uk else 'Confirm that you may use these recordings to clone the speaker’s voice for local synthesis.')
            assert p.budgets[0].disk_bytes == 384 * 1024**2
        else:
            assert prompt.message == ('Підтвердьте, що маєте право використовувати цей голосовий ембединг для локального синтезу.' if uk else 'Confirm that you may use this voice embedding for local synthesis.')
    cleaned(p)


@pytest.mark.parametrize('language', ('uk', 'en'))
@pytest.mark.parametrize('kind,cancel', (
    ('omni', 'fields'), ('omni', 'folder'), ('omni', 'permission'),
    ('embedding', 'carriers'), ('embedding', 'folder'), ('embedding', 'fields'),
    ('embedding', 'permission'), ('recordings', 'permission')))
def test_cancel_or_denied_consent_never_enrolls(monkeypatch, tmp_path, language, kind, cancel):
    p = probe(monkeypatch, tmp_path, language, kind=kind, cancel=cancel)
    enroll(p)
    assert not p.prepares and not p.registrations and not p.messages and not p.budgets
    cleaned(p)


@pytest.mark.parametrize('language', ('uk', 'en'))
@pytest.mark.parametrize('kind,fault', (('omni', 'overlap'), ('embedding', 'overlap'),
                                        ('embedding', 'missing'), ('embedding', 'duplicate')))
def test_localized_guard_keeps_existing_refusal_before_mutation(monkeypatch, tmp_path, language, kind, fault):
    p = probe(monkeypatch, tmp_path, language, kind=kind, fault=fault)
    with pytest.raises(ValueError) as error:
        enroll(p)
    messages = {
        'overlap': ('Зберігайте приватний голосовий профіль у папці окремо від бібліотеки.',
                    'Keep the private voice profile in a folder separate from the library.'),
        'missing': ('Перед підготовкою голосу OpenVoice виберіть або зареєструйте локальний голос-носій.',
                    'Choose or register a local carrier voice before preparing an OpenVoice voice.'),
        'duplicate': ('Виберіть рівно один голос-носій для кожної мови, яку хочете зареєструвати.',
                      'Select exactly one carrier voice for each language you want to register.'),
    }
    assert str(error.value) == messages[fault][0 if language == 'uk' else 1]
    assert not p.prompts and not p.prepares and not p.registrations
    cleaned(p)

