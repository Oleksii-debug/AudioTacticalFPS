"""Headless dialog-to-registry tests with synthetic model pins and real WAV files."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.audio.models import digest
from carr_library.runtime_settings import EngineProfileStore
from carr_library.ui import kx47_omnivoice_dialog as dialog


def wav(path, amplitude=1000):
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        audio.writeframes(amplitude.to_bytes(2, 'little', signed=True) * 72000)


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    root = tmp_path / 'toolkit'
    pins = {}
    for component in omni._ASSETS:
        path = root / component
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = (b'language_id\tname\nja\tJapanese\npl\tPolish\nuk\tUkrainian\nen\tEnglish\n'
               if component == omni._CATALOG else b'synthetic fixture')
        path.write_bytes(raw)
        pins[component] = sha256(raw).hexdigest()
    monkeypatch.setattr(omni, '_ASSETS', pins)
    monkeypatch.setattr(omni, '_interpreter', lambda root: Path(sys.executable).resolve())
    source = tmp_path / 'reference.wav'
    wav(source)
    library = tmp_path / 'library'
    library.mkdir()
    return root, source, library


class Modal:
    def __init__(self, result, path=None):
        self.result, self.path = result, path
    def ShowModal(self):
        return self.result
    def GetPath(self):
        return str(self.path)
    def Destroy(self):
        pass


class Broker:
    @contextmanager
    def reserve(self, request, *, operation_id, cancelled):
        assert request.cpu_slots == 1 and operation_id.startswith('register-omnivoice:')
        yield SimpleNamespace(cancelled=cancelled)


def studio_for(tmp_path, library):
    messages = []
    wx = SimpleNamespace(ID_OK=1, ID_YES=2, DD_DIR_MUST_EXIST=4, YES_NO=8, NO_DEFAULT=16, ICON_QUESTION=32,
        DirDialog=lambda *args, **kwargs: Modal(1, tmp_path), MessageDialog=lambda *args, **kwargs: Modal(2))
    def run(label, work, finished):
        finished(work())
    return SimpleNamespace(wx=wx, dialog=object(), cancelled=Event(),
        controller=SimpleNamespace(private_root=library, _resource_broker=lambda **kwargs: Broker()),
        _run=run, _message=lambda value, **kwargs: messages.append(value)), messages


def substitute(path, fault):
    data = json.loads(path.read_text(encoding='utf-8'))
    if fault == 'name':
        data['model_id'] = 'Unreviewed replacement'
    elif fault == 'license':
        data['license'] += ' changed'
    elif fault == 'reference':
        wav(path.parent / 'sample.wav', amplitude=2000)
        data['files']['sample.wav'] = sha256((path.parent / 'sample.wav').read_bytes()).hexdigest()
    elif fault == 'transcript':
        (path.parent / 'sample.txt').write_text('Different reviewed-looking transcript.', encoding='utf-8')
        data['files']['sample.txt'] = sha256((path.parent / 'sample.txt').read_bytes()).hexdigest()
    elif fault == 'languages':
        data['settings']['languages'].reverse()
    elif fault == 'device':
        data['settings']['device'] = 'Vulkan7'
    if fault in ('reference', 'transcript', 'languages', 'device'):
        data['revision'] = digest({'files': data['files'], 'settings': data['settings']})
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + ('\n' if fault == 'whitespace' else ''),
                    encoding='utf-8')


@pytest.mark.parametrize('languages', [('ja','pl'), ('uk','en'), ('pl','en'), ('en','ja')])
@pytest.mark.parametrize('fault', [None, 'name', 'license', 'reference', 'transcript', 'languages', 'device', 'whitespace'])
@pytest.mark.parametrize('timing', ['before-publication', 'after-publication'])
def test_dialog_registration_binds_prepared_bytes(tmp_path, inputs, monkeypatch, languages, fault, timing):
    root, source, library = inputs
    before = source.read_bytes()
    fields = {'name': 'Reviewed voice', 'folder': 'profile', 'transcript': 'Authorized reference text.',
              'languages': ', '.join(languages), 'device': 'CPU'}
    monkeypatch.setattr(dialog, 'NativeDialogs', lambda: SimpleNamespace(fields=lambda *args: fields))
    original_publish = omni.publish_noreplace
    def publish(stage, destination, *, cancelled, expected_parent_identity, expected_stage_identity):
        parent = tmp_path.stat()
        assert expected_parent_identity == (parent.st_dev, parent.st_ino)
        assert expected_stage_identity == omni._replacement_identity(stage.lstat())
        if fault and timing == 'before-publication':
            substitute(stage / 'manifest.json', fault)
        original_publish(stage, destination, cancelled=cancelled,
                         expected_parent_identity=expected_parent_identity,
                         expected_stage_identity=expected_stage_identity)
        if fault and timing == 'after-publication':
            substitute(destination / 'manifest.json', fault)
    monkeypatch.setattr(omni, 'publish_noreplace', publish)
    studio, messages = studio_for(tmp_path, library)
    if fault:
        with pytest.raises(ModelManifestError):
            dialog.show_omnivoice(studio, root, source)
        assert not EngineProfileStore(library).snapshot().profiles
        assert not messages
        if timing == 'before-publication':
            assert not (tmp_path / 'profile').exists()
    else:
        dialog.show_omnivoice(studio, root, source)
        profile, = EngineProfileStore(library).snapshot().profiles
        assert profile.manifest_sha256 == sha256(Path(profile.manifest_path).read_bytes()).hexdigest()
        assert profile.name == fields['name'] and len(messages) == 1
    assert source.read_bytes() == before
    assert not list(tmp_path.glob('.omnivoice-profile-*'))


@pytest.mark.parametrize('receipt', [False, True])
@pytest.mark.parametrize('languages', [('ja','pl'), ('uk','en')])
def test_legacy_path_and_opt_in_receipt(tmp_path, inputs, languages, receipt):
    root, source, _ = inputs
    result = omni.prepare_profile(source, 'Text.', root, tmp_path/'profile', name='Voice',
                                  languages=languages, device='CPU', authorized=True, return_manifest_sha=receipt)
    if receipt:
        path, expected = result
        assert expected == sha256(path.read_bytes()).hexdigest()
    else:
        assert isinstance(result, Path)
        path = result
    assert path.is_file()



# Keep the original 68 legacy authority cases above unchanged. These cases add
# the fixed-family dialog over actual preparation, registration and admission.
import os
from unittest.mock import Mock

from carr_library.audio import omnivoice_avx2 as avx2
from carr_library.audio import omnivoice_avx2_contract as native
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.operations import ResourceBroker, ResourceLimits
from tests.audio.test_omnivoice_avx2_handoff import local_toolkit


@pytest.fixture
def avx2_inputs(local_toolkit, tmp_path):
    toolkit, python, reference = local_toolkit
    library = tmp_path / 'dialog-library'
    library.mkdir()
    return toolkit, reference, library, python


def enrollment_view(tmp_path, library, monkeypatch, *, language='en', mode=0, stop_at=None):
    broker = ResourceBroker.for_app(library, limits=ResourceLimits(
        cpu_slots=2, memory_bytes=64 * 1024**2, min_free_disk_bytes=0))
    choices = SimpleNamespace(folder='dialog-profile', parent=tmp_path, subset='uk, en')
    dialogs, captions, queued, messages = [], [], [], []
    buttons = {identity: SimpleNamespace(SetLabel=Mock(), SetName=Mock()) for identity in (0, 1)}
    picker_buttons = {identity: SimpleNamespace(SetLabel=Mock(), SetName=Mock()) for identity in (0, 1)}
    def modal(kind, result, path=''):
        item = SimpleNamespace(ShowModal=Mock(return_value=result),
            GetPath=Mock(return_value=str(path)), Destroy=Mock())
        dialogs.append((kind, item))
        return item
    def choose(parent, message, title, options):
        captions.append(('mode', message, title, options))
        item = modal('mode', 0 if stop_at == 'mode' else 1)
        item.SetSelection = Mock()
        item.GetSelection = Mock(return_value=mode)
        item.FindWindow = Mock(side_effect=lambda identity: buttons.get(identity))
        return item
    def fields(parent, title, rows, explanation=''):
        captions.append(('fields', title, rows, explanation))
        if stop_at == 'fields':
            return None
        values = {key: value for key, _, value, _ in rows}
        values.update(name='Prepared source voice', folder=choices.folder,
                      transcript='Authorized reference text.')
        if 'languages' in values:
            values['languages'] = choices.subset
        return values
    def directory(parent, title, **options):
        captions.append(('parent', title, options))
        item = modal('parent', 0 if stop_at == 'parent' else 1, choices.parent)
        item.FindWindow = Mock(side_effect=lambda identity: picker_buttons.get(identity))
        return item
    def consent(parent, question, title, style):
        captions.append(('consent', question, title, style))
        return modal('consent', 0 if stop_at == 'consent' else 2)
    wx = SimpleNamespace(ID_OK=1, ID_CANCEL=0, ID_YES=2, DD_DIR_MUST_EXIST=4,
        YES_NO=8, NO_DEFAULT=16, ICON_QUESTION=32,
        SingleChoiceDialog=Mock(side_effect=choose), DirDialog=Mock(side_effect=directory),
        MessageDialog=Mock(side_effect=consent))
    studio = SimpleNamespace(busy=False, closed=False, wx=wx, dialog=object(),
        parent=SimpleNamespace(ui_language=language), cancelled=Event(),
        controller=SimpleNamespace(private_root=library,
            _resource_broker=Mock(return_value=broker)))
    def run(label, work, finished):
        queued.append(SimpleNamespace(label=label, work=work, finished=finished))
        return True
    studio._run = run
    studio._message = lambda message, focus=False: messages.append((message, focus))
    monkeypatch.setattr(dialog.NativeDialogs, 'fields', lambda self, *a, **k: fields(*a, **k))
    return SimpleNamespace(studio=studio, broker=broker, choices=choices,
        dialogs=dialogs, captions=captions, queued=queued, messages=messages,
        buttons=buttons, picker_buttons=picker_buttons)


def enrollment_dialogs_closed(view):
    for _, item in view.dialogs:
        item.Destroy.assert_called_once()


@pytest.mark.parametrize('ui_language', ['en', 'uk'])
@pytest.mark.parametrize('mode', [0, 1])
def test_avx2_dialog_registers_actual_profile_with_all_or_explicit_languages_under_real_lease(
        avx2_inputs, tmp_path, monkeypatch, ui_language, mode):
    toolkit, reference, library, _ = avx2_inputs
    before = reference.read_bytes()
    view = enrollment_view(tmp_path, library, monkeypatch, language=ui_language, mode=mode)
    expected_languages = native.LANGUAGES if mode == 0 else ('uk', 'en')
    observed, prepare = [], dialog.prepare_profile
    def admitted_prepare(*args, **options):
        assert options['device'] == 'CPU-AVX2'
        assert options['languages'] == expected_languages
        assert options['authorized'] is options['return_manifest_sha'] is True
        assert options['cancelled']() is False
        held, = view.broker.snapshot()['leases']
        assert held['request']['cpu_slots'] == 1
        assert held['request']['disk_path'] == str(tmp_path)
        assert held['request']['disk_bytes'] == 4 * 1024**2
        result = prepare(*args, **options)
        path, intended = result
        assert intended == sha256(path.read_bytes()).hexdigest()
        observed.append((result, held['id']))
        return result
    monkeypatch.setattr(dialog, 'prepare_profile', admitted_prepare)
    with monkeypatch.context() as foreground:
        def heavy(*args, **kwargs):
            pytest.fail('The UI thread attempted model inventory verification or runtime admission.')
        foreground.setattr(LocalModelManifest, 'verify', heavy)
        foreground.setattr(avx2, 'runtime', heavy)
        assert dialog.show_omnivoice(view.studio, toolkit, reference) is True
    assert observed == [] and len(view.queued) == 1
    assert not (tmp_path / view.choices.folder).exists()
    chooser = next(item for kind, item in view.dialogs if kind == 'mode')
    chooser.SetSelection.assert_called_once_with(0)
    field_rows = next(row[2] for row in view.captions if row[0] == 'fields')
    defaults = {key: value for key, _, value, _ in field_rows}
    assert 'device' not in defaults
    if mode == 0:
        assert 'languages' not in defaults
    else:
        assert defaults['languages'] == 'uk, en'
    assert all(len(str(value)) < 128 for value in defaults.values())
    profile = view.queued[0].work()
    assert len(observed) == 1
    assert profile.manifest_sha256 == observed[0][0][1]
    registered, = EngineProfileStore(library).snapshot().profiles
    assert registered == profile
    manifest = EngineProfileStore(library).admit(profile.id, engine=omni.ENGINE).manifest
    assert omni.profile_parameters(manifest) == expected_languages
    assert manifest.settings['runtime_family'] == native.FAMILY
    assert not os.path.samefile(reference, manifest.asset(avx2.WAV))
    assert reference.read_bytes() == before == manifest.asset(avx2.WAV).read_bytes()
    assert view.broker.snapshot()['leases'] == []
    view.queued[0].finished(profile)
    assert len(view.messages) == 1 and view.messages[0][1] is True
    assert profile.name in view.messages[0][0] and profile.manifest_path in view.messages[0][0]
    if ui_language == 'uk':
        assert view.captions[0][1] == 'Виберіть мови, які пропонуватиме цей голос.'
        assert view.captions[0][3][0] == 'Усі мови, оголошені цим рушієм (646)'
        assert view.messages[0][0].startswith('Голос OmniVoice зареєстровано.')
        # AudioStudio localizes the presentation while retaining this job ID.
        assert view.queued[0].label == 'Checking and registering the local OmniVoice GGUF profile'
        view.buttons[1].SetName.assert_called_once_with('Гаразд')
        view.buttons[0].SetName.assert_called_once_with('Скасувати')
        view.picker_buttons[1].SetName.assert_called_once_with('Гаразд')
        view.picker_buttons[0].SetName.assert_called_once_with('Скасувати')
    else:
        assert view.captions[0][1] == 'Choose which languages this voice will offer.'
        assert view.captions[0][3][0] == 'All languages declared by this engine (646)'
        assert view.messages[0][0].startswith('OmniVoice voice registered.')
        view.buttons[1].SetName.assert_called_once_with('OK')
        view.buttons[0].SetName.assert_called_once_with('Cancel')
        view.picker_buttons[1].SetName.assert_called_once_with('OK')
        view.picker_buttons[0].SetName.assert_called_once_with('Cancel')
    assert view.studio.wx.MessageDialog.call_args.args[-1] & view.studio.wx.NO_DEFAULT
    enrollment_dialogs_closed(view)


@pytest.mark.parametrize('stage', ['mode', 'fields', 'parent', 'consent'])
def test_avx2_dialog_modal_cancel_never_dispatches_preparation_or_registration(
        avx2_inputs, tmp_path, monkeypatch, stage):
    toolkit, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch, stop_at=stage)
    prepare = Mock(side_effect=AssertionError('Cancelled enrollment dispatched preparation.'))
    monkeypatch.setattr(dialog, 'prepare_profile', prepare)
    dialog.show_omnivoice(view.studio, toolkit, reference)
    assert view.queued == view.messages == []
    prepare.assert_not_called()
    view.studio.controller._resource_broker.assert_not_called()
    assert EngineProfileStore(library).snapshot().profiles == ()
    assert not (tmp_path / view.choices.folder).exists()
    enrollment_dialogs_closed(view)


@pytest.mark.parametrize('stage', ['mode', 'mode-destroy'])
@pytest.mark.parametrize('change', ['cancelled', 'close_pending', 'closed', 'busy',
                                  'job', 'window', 'controller', 'library'])
def test_avx2_language_picker_keeps_the_captured_studio_owner(
        avx2_inputs, tmp_path, monkeypatch, stage, change):
    toolkit, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch)
    choose = view.studio.wx.SingleChoiceDialog.side_effect

    def abandon():
        if change == 'cancelled':
            view.studio.cancelled.set()
        elif change == 'job':
            view.studio._job_token = object()
        elif change == 'window':
            view.studio.dialog = object()
        elif change == 'controller':
            view.studio.controller = SimpleNamespace(private_root=library)
        elif change == 'library':
            view.studio.controller.private_root = tmp_path / 'other-library'
        else:
            setattr(view.studio, change, True)
        return 1

    def interrupted_choice(*args):
        modal = choose(*args)
        if stage == 'mode':
            modal.ShowModal.side_effect = abandon
        else:
            modal.Destroy.side_effect = abandon
        return modal

    view.studio.wx.SingleChoiceDialog.side_effect = interrupted_choice
    broker = view.studio.controller._resource_broker
    dialog.show_omnivoice(view.studio, toolkit, reference)
    assert [row[0] for row in view.captions] == ['mode']
    assert view.queued == view.messages == []
    broker.assert_not_called()
    assert not (tmp_path / view.choices.folder).exists()
    assert EngineProfileStore(library).snapshot().profiles == ()
    enrollment_dialogs_closed(view)


@pytest.mark.parametrize('state', ['busy', 'closed'])
def test_enrollment_busy_or_closed_returns_before_toolkit_read_or_native_dialogs(
        avx2_inputs, tmp_path, monkeypatch, state):
    _, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch)
    setattr(view.studio, state, True)
    dialog.show_omnivoice(view.studio, tmp_path / 'not-an-installation', reference)
    assert view.dialogs == view.captions == view.queued == []
    view.studio.controller._resource_broker.assert_not_called()


@pytest.mark.parametrize('ui_language', ['en', 'uk'])
def test_legacy_enrollment_keeps_cpu_and_small_explicit_subset_defaults(
        inputs, tmp_path, monkeypatch, ui_language):
    toolkit, reference, library = inputs
    view = enrollment_view(tmp_path, library, monkeypatch, language=ui_language, stop_at='fields')
    dialog.show_omnivoice(view.studio, toolkit, reference)
    view.studio.wx.SingleChoiceDialog.assert_not_called()
    rows = view.captions[0][2]
    defaults = {key: value for key, _, value, _ in rows}
    assert defaults['device'] == 'CPU' and defaults['languages'] == 'uk, en'
    assert view.captions[0][1] == ('Зареєструвати локальний голос OmniVoice GGUF'
        if ui_language == 'uk' else 'Register a local OmniVoice GGUF voice')
    assert view.queued == view.messages == []



@pytest.mark.parametrize('change', ['selection', 'directory'])
def test_enrollment_rechecks_captured_library_before_queued_background_work(
        avx2_inputs, tmp_path, monkeypatch, change):
    toolkit, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch)
    dialog.show_omnivoice(view.studio, toolkit, reference)
    if change == 'selection':
        other = tmp_path / 'other-library'
        other.mkdir()
        view.studio.controller.private_root = other
    else:
        library.rename(tmp_path / 'original-library')
        library.mkdir()
    prepare = Mock(side_effect=AssertionError('A changed library dispatched preparation.'))
    monkeypatch.setattr(dialog, 'prepare_profile', prepare)
    with pytest.raises(ValueError, match='library.*changed'):
        view.queued[0].work()
    prepare.assert_not_called()
    view.studio.controller._resource_broker.assert_not_called()
    assert not (tmp_path / view.choices.folder).exists()
    assert EngineProfileStore(library).snapshot().profiles == ()
    enrollment_dialogs_closed(view)


def test_library_selection_change_during_actual_reference_copy_cannot_publish_or_register(
        avx2_inputs, tmp_path, monkeypatch):
    toolkit, reference, library, _ = avx2_inputs
    before = reference.read_bytes()
    view = enrollment_view(tmp_path, library, monkeypatch)
    other = tmp_path / 'other-library'
    other.mkdir()
    original_copy = avx2._copy_input
    def change_after_copy(*args, **options):
        result = original_copy(*args, **options)
        assert len(view.broker.snapshot()['leases']) == 1
        view.studio.controller.private_root = other
        return result
    monkeypatch.setattr(avx2, '_copy_input', change_after_copy)
    dialog.show_omnivoice(view.studio, toolkit, reference)
    with pytest.raises(ValueError, match='selected library changed'):
        view.queued[0].work()
    assert reference.read_bytes() == before
    assert EngineProfileStore(library).snapshot().profiles == ()
    assert EngineProfileStore(other).snapshot().profiles == ()
    assert not (tmp_path / view.choices.folder).exists()
    assert not list(tmp_path.glob('.omnivoice-avx2-profile-*'))
    assert view.broker.snapshot()['leases'] == [] and view.messages == []


def test_stop_during_actual_reference_copy_cleans_stage_and_releases_real_lease(
        avx2_inputs, tmp_path, monkeypatch):
    toolkit, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch)
    original_copy = avx2._copy_input
    def cancel_after_copy(*args, **options):
        result = original_copy(*args, **options)
        assert len(view.broker.snapshot()['leases']) == 1
        view.studio.cancelled.set()
        return result
    monkeypatch.setattr(avx2, '_copy_input', cancel_after_copy)
    dialog.show_omnivoice(view.studio, toolkit, reference)
    with pytest.raises(InterruptedError):
        view.queued[0].work()
    assert EngineProfileStore(library).snapshot().profiles == ()
    assert not (tmp_path / view.choices.folder).exists()
    assert not list(tmp_path.glob('.omnivoice-avx2-profile-*'))
    assert view.broker.snapshot()['leases'] == [] and view.messages == []


@pytest.mark.parametrize('fault', ['family', 'asset-pin', 'oversized', 'trust'])
def test_toolkit_header_refuses_an_invalid_fixed_family_before_language_dialog(
        avx2_inputs, tmp_path, monkeypatch, fault):
    toolkit, reference, library, _ = avx2_inputs
    manifest = toolkit / native.TOOLKIT_MANIFEST
    if fault == 'oversized':
        manifest.write_bytes(b'x' * 65537)
    else:
        value = json.loads(manifest.read_text('utf-8'))
        if fault == 'family':
            value['model_id'] = 'unrecognized-family'
        elif fault == 'asset-pin':
            value['files']['native/libomnivoice.dll'] = '0' * 64
        else:
            value['trusted_weights'] = False
        manifest.write_text(json.dumps(value), encoding='utf-8')
    view = enrollment_view(tmp_path, library, monkeypatch)
    with pytest.raises(ModelManifestError):
        dialog.show_omnivoice(view.studio, toolkit, reference)
    assert view.dialogs == view.captions == view.queued == []
    view.studio.controller._resource_broker.assert_not_called()
    assert EngineProfileStore(library).snapshot().profiles == ()


def test_toolkit_header_identity_is_rechecked_before_real_background_preparation(
        avx2_inputs, tmp_path, monkeypatch):
    toolkit, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch)
    dialog.show_omnivoice(view.studio, toolkit, reference)
    header = toolkit / native.TOOLKIT_MANIFEST
    header.write_bytes(header.read_bytes() + b'\n')
    prepare = Mock(side_effect=AssertionError('A changed toolkit header reached preparation.'))
    monkeypatch.setattr(dialog, 'prepare_profile', prepare)
    with pytest.raises(ModelManifestError, match='manifest has changed'):
        view.queued[0].work()
    prepare.assert_not_called()
    assert view.broker.snapshot()['leases'] == []
    assert EngineProfileStore(library).snapshot().profiles == ()
    assert not (tmp_path / view.choices.folder).exists()


@pytest.mark.parametrize('selection', [True, -1, 2])
def test_language_choice_requires_a_real_in_range_native_selection(
        avx2_inputs, tmp_path, monkeypatch, selection):
    toolkit, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch, mode=selection)
    with pytest.raises(ValueError, match='one language option'):
        dialog.show_omnivoice(view.studio, toolkit, reference)
    assert [row[0] for row in view.captions] == ['mode']
    assert view.queued == [] and view.messages == []
    enrollment_dialogs_closed(view)


@pytest.mark.parametrize('subset', ['uk, zzz', 'en, en', '', 'uk-UA'])
def test_explicit_subset_rejects_unknown_duplicate_empty_or_unmapped_regional_codes(
        avx2_inputs, tmp_path, monkeypatch, subset):
    toolkit, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch, mode=1)
    view.choices.subset = subset
    with pytest.raises(ValueError):
        dialog.show_omnivoice(view.studio, toolkit, reference)
    assert view.queued == [] and view.messages == []
    view.studio.wx.DirDialog.assert_not_called()
    view.studio.wx.MessageDialog.assert_not_called()
    assert EngineProfileStore(library).snapshot().profiles == ()
    enrollment_dialogs_closed(view)


@pytest.mark.parametrize('subset,expected', [('en', ('en',)), ('kbt, aom', ('kbt', 'aom'))])
def test_explicit_subset_registration_preserves_only_the_selected_native_codes(
        avx2_inputs, tmp_path, monkeypatch, subset, expected):
    toolkit, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch, mode=1)
    view.choices.subset = subset
    dialog.show_omnivoice(view.studio, toolkit, reference)
    profile = view.queued[0].work()
    engine = omni.OmniVoiceEngine(EngineProfileStore(library), profile)
    assert engine.voices()[0].languages == expected
    assert view.broker.snapshot()['leases'] == []


@pytest.mark.parametrize('folder', ['../escape', 'bad:name'])
def test_private_profile_folder_name_is_validated_before_parent_or_consent_dialog(
        avx2_inputs, tmp_path, monkeypatch, folder):
    toolkit, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch)
    view.choices.folder = folder
    with pytest.raises(ValueError):
        dialog.show_omnivoice(view.studio, toolkit, reference)
    view.studio.wx.DirDialog.assert_not_called()
    view.studio.wx.MessageDialog.assert_not_called()
    assert view.queued == [] and view.messages == []
    enrollment_dialogs_closed(view)


def test_private_profile_destination_rejects_a_network_share_before_background_work(
        avx2_inputs, tmp_path, monkeypatch):
    toolkit, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch)
    view.choices.parent = Path('//unavailable-host/share')
    with pytest.raises(ModelManifestError, match='local path'):
        dialog.show_omnivoice(view.studio, toolkit, reference)
    view.studio.wx.MessageDialog.assert_not_called()
    assert view.queued == [] and view.messages == []
    enrollment_dialogs_closed(view)


@pytest.mark.parametrize('relationship', ['same', 'inside', 'ancestor'])
def test_private_profile_destination_cannot_overlap_the_selected_library(
        avx2_inputs, tmp_path, monkeypatch, relationship):
    toolkit, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch)
    target = (library if relationship == 'same' else
        library / 'profile' if relationship == 'inside' else library.parent)
    view.choices.folder, view.choices.parent = target.name, target.parent
    with pytest.raises(ValueError, match='separate from the library'):
        dialog.show_omnivoice(view.studio, toolkit, reference)
    assert view.queued == [] and view.messages == []
    view.studio.wx.MessageDialog.assert_not_called()
    assert EngineProfileStore(library).snapshot().profiles == ()
    enrollment_dialogs_closed(view)


def test_private_profile_destination_does_not_replace_an_existing_folder(
        avx2_inputs, tmp_path, monkeypatch):
    toolkit, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch)
    destination = tmp_path / view.choices.folder
    destination.mkdir()
    marker = destination / 'existing.txt'
    marker.write_text('Existing private data.', encoding='utf-8')
    with pytest.raises(FileExistsError, match='new folder'):
        dialog.show_omnivoice(view.studio, toolkit, reference)
    assert marker.read_text('utf-8') == 'Existing private data.'
    assert view.queued == [] and view.messages == []
    view.studio.wx.MessageDialog.assert_not_called()
    enrollment_dialogs_closed(view)


def test_existing_four_mib_enrollment_reservation_covers_the_actual_maximum_reference_geometry(
        avx2_inputs, tmp_path, monkeypatch):
    toolkit, reference, library, _ = avx2_inputs
    with wave.open(str(reference), 'wb') as audio:
        audio.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        audio.writeframes(b'\xe8\x03' * (30 * 24000))
    original = sha256(reference.read_bytes()).hexdigest()
    assert reference.stat().st_size <= avx2.MAX_REFERENCE_BYTES == 2 * 1024**2
    view = enrollment_view(tmp_path, library, monkeypatch)
    dialog.show_omnivoice(view.studio, toolkit, reference)
    profile = view.queued[0].work()
    manifest = EngineProfileStore(library).admit(profile.id).manifest
    with wave.open(str(manifest.asset(avx2.WAV)), 'rb') as audio:
        assert (audio.getnframes(), audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) == (
            30 * 24000, 24000, 1, 2)
    assert sum(path.stat().st_size for path in manifest.root.iterdir()) < 4 * 1024**2
    assert sha256(reference.read_bytes()).hexdigest() == original
    assert view.broker.snapshot()['leases'] == []


def test_completed_registration_is_not_presented_as_current_after_library_selection_changes(
        avx2_inputs, tmp_path, monkeypatch):
    toolkit, reference, library, _ = avx2_inputs
    view = enrollment_view(tmp_path, library, monkeypatch)
    dialog.show_omnivoice(view.studio, toolkit, reference)
    profile = view.queued[0].work()
    assert EngineProfileStore(library).snapshot().profiles == (profile,)
    other = tmp_path / 'another-library'
    other.mkdir()
    view.studio.controller.private_root = other
    with pytest.raises(ValueError, match='selected library changed'):
        view.queued[0].finished(profile)
    assert view.messages == []
    assert EngineProfileStore(other).snapshot().profiles == ()



@pytest.mark.parametrize('change', ['grow', 'replace'])
def test_foreground_manifest_snapshot_keeps_64k_bound_after_real_file_change(
        avx2_inputs, tmp_path, monkeypatch, change):
    toolkit, reference, library, _ = avx2_inputs
    header = toolkit / native.TOOLKIT_MANIFEST
    original = header.read_bytes()
    payload = original + b' ' * (65537 - len(original))
    assert len(original) < 65536 and len(payload) == 65537
    view = enrollment_view(tmp_path, library, monkeypatch)
    regular = dialog.regular_file
    changed = []
    def change_after_metadata(path):
        before = regular(path)
        if Path(path) == header and not changed:
            if change == 'grow':
                header.write_bytes(payload)
            else:
                replacement = toolkit / 'replacement.json'
                replacement.write_bytes(payload)
                replacement.replace(header)
            changed.append(before.st_size)
        return before
    monkeypatch.setattr(dialog, 'regular_file', change_after_metadata)
    with pytest.raises(ModelManifestError, match='bounded regular file'):
        dialog.show_omnivoice(view.studio, toolkit, reference)
    assert changed == [len(original)] and header.stat().st_size == 65537
    assert view.dialogs == view.captions == view.queued == []
    view.studio.controller._resource_broker.assert_not_called()
    assert EngineProfileStore(library).snapshot().profiles == ()


@pytest.mark.parametrize('budget', [True, False, None, 0, -1, 1.5, '65536', 16 * 1024**2 + 1],
    ids=['true', 'false', 'none', 'zero', 'negative', 'fraction', 'string', 'above-supported-maximum'])
def test_manifest_caller_limit_requires_a_positive_supported_integer_before_snapshot(
        avx2_inputs, monkeypatch, budget):
    from carr_library.audio import model_manifest
    toolkit, _, _, _ = avx2_inputs
    snapshot = Mock(side_effect=AssertionError('An invalid byte budget reached the file reader.'))
    monkeypatch.setattr(model_manifest, '_read_json_snapshot', snapshot)
    with pytest.raises(ModelManifestError, match='byte budget'):
        LocalModelManifest.load(toolkit / native.TOOLKIT_MANIFEST, max_bytes=budget)
    snapshot.assert_not_called()


def test_manifest_snapshot_admits_exact_caller_limit_and_refuses_one_byte_less(avx2_inputs):
    toolkit, _, _, _ = avx2_inputs
    header = toolkit / native.TOOLKIT_MANIFEST
    raw = header.read_bytes()
    selected = LocalModelManifest.load(header, max_bytes=len(raw))
    assert selected.manifest_sha256 == sha256(raw).hexdigest()
    with pytest.raises(ModelManifestError, match='bounded regular file'):
        LocalModelManifest.load(header, max_bytes=len(raw) - 1)


def test_shared_manifest_loader_preserves_the_existing_larger_default_for_other_callers(avx2_inputs):
    from carr_library.audio.model_manifest import MAX_MODEL_MANIFEST_BYTES
    toolkit, _, _, _ = avx2_inputs
    header = toolkit / native.TOOLKIT_MANIFEST
    raw = header.read_bytes()
    extended = raw + b' ' * (65537 - len(raw))
    header.write_bytes(extended)
    assert MAX_MODEL_MANIFEST_BYTES == 16 * 1024**2
    selected = LocalModelManifest.load(header)
    assert selected.manifest_sha256 == sha256(extended).hexdigest()
    assert selected.model_id == native.FAMILY
    with pytest.raises(ModelManifestError, match='bounded regular file'):
        LocalModelManifest.load(header, max_bytes=65536)
