"""Exercise the acceptance probe's language gate, not native model inference."""
import importlib.util
import itertools
import json
from contextlib import contextmanager
from pathlib import Path
import re
import sys
from types import ModuleType, SimpleNamespace
import wave

import pytest


spec = importlib.util.spec_from_file_location(
    'res01_language_probe', Path(__file__).resolve().parents[2] / 'scripts' / 'res01_omnivoice_acceptance.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


@pytest.fixture
def preflight(tmp_path, monkeypatch):
    """Use actual run() and file/receipt I/O; replace only external runtime and platform."""
    def module(name, package=False, **attrs):
        obj = ModuleType(name)
        if package:
            obj.__path__ = []
        vars(obj).update(attrs)
        monkeypatch.setitem(sys.modules, name, obj)
        if '.' in name:
            parent, child = name.rsplit('.', 1)
            setattr(sys.modules[parent], child, obj)
        return obj

    module('carr_library', package=True)
    module('carr_library.audio', package=True)
    module('carr_library.ui', package=True)
    declared = set(probe.CASES) | {'sk'}
    admitted = []

    @contextmanager
    def runtime(root, cancelled, **kwargs):
        yield root, None, 'a' * 64, declared

    module('carr_library.audio.kx47_omnivoice',
           __file__=str(Path(probe.__file__).resolve().parents[2] / 'carr-library/src/carr_library/audio/kx47_omnivoice.py'),
           _DEVICE=re.compile('CPU|Vulkan[0-9]{1,2}'), _ASSETS={'test-model': 'b' * 64},
           _CPU_NATIVE='fixture-cpu',
           _runtime=runtime, _reference=admitted.append,
           _runtime_spec=lambda *args, **kwargs: ('fixture', {'test-model': 'b' * 64}),
           digest=lambda assets: 'd' * 64,
           text=lambda value, label, maximum: value)
    module('carr_library.audio.jobs', RenderCancelled=InterruptedError)
    module('carr_library.audio.production', render_project=None, speech_segments=None)
    module('carr_library.operations', ResourceBroker=None)
    module('carr_library.runtime_settings', EngineProfileStore=None, configured_voice_registry=None)
    module('carr_library.ui.audio_studio', StudioController=None)
    monkeypatch.setattr(probe, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(probe, 'clean_source', lambda repo: 'c' * 40)
    toolkit = tmp_path / 'toolkit'
    toolkit.mkdir()
    ref = tmp_path / 'reference.wav'
    with wave.open(str(ref), 'wb') as wav:
        wav.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        wav.writeframes(b'\x11\x00' * 72000)
    transcript = tmp_path / 'transcript.txt'
    transcript.write_text('Synthetic fixture.', encoding='utf-8')
    ffmpeg = tmp_path / 'ffmpeg.exe'
    ffmpeg.write_bytes(b'not executed')
    args = SimpleNamespace(toolkit=toolkit, reference=ref, transcript=transcript,
        ffmpeg=ffmpeg, output=tmp_path / 'output', device='CPU', authorized=True,
        personal_noncommercial=True, reference_is_monolingual=True, preflight_only=True,
        reference_language='sk', languages=('uk', 'en'))
    return args, declared, admitted


@pytest.mark.parametrize('languages', list(itertools.permutations(probe.CASES, 2)))
def test_preflight_names_requested_and_attested_languages(preflight, languages):
    args, declared, admitted = preflight
    args.languages = languages
    # Include references in a requested language, as well as a separate language.
    args.reference_language = languages[0] if languages[0] in ('uk', 'ja') else 'sk'
    probe.run(args)
    receipt = json.loads((args.output / 'preflight.json').read_text(encoding='utf-8'))
    assert receipt['reference_language_attested'] == args.reference_language
    assert receipt['requested_languages'] == list(languages)
    assert receipt['declared_languages'] == sorted(declared)
    assert receipt['rendered_languages'] == []
    assert receipt['inference'] == 'NOT_RUN'
    assert receipt['runtime_pack'] == 'fixture'
    assert receipt['runtime_sha256'] == 'd' * 64
    assert admitted == [args.reference]


@pytest.mark.parametrize('reference', ['zz', 'en-us'])
def test_preflight_rejects_undeclared_reference(preflight, reference):
    args, _, admitted = preflight
    args.reference_language = reference
    with pytest.raises(ValueError, match='Reference language absent'):
        probe.run(args)
    assert not admitted
    assert not (args.output / 'preflight.json').exists()


@pytest.mark.parametrize('languages, message', [
    (('uk', 'en', 'uk'), 'two different target'),
    (('uk', 'sk'), 'qualification fixture'),
    (('uk', 'uk'), 'two different target'),
])
def test_invalid_target_selection_never_publishes_preflight(preflight, languages, message):
    args, _, admitted = preflight
    args.languages = languages
    with pytest.raises(ValueError, match=message):
        probe.run(args)
    assert not admitted
    assert not (args.output / 'preflight.json').exists()


def test_missing_declared_target_never_publishes_preflight(preflight):
    args, declared, admitted = preflight
    declared.remove('en')
    with pytest.raises(ValueError, match='Target language absent'):
        probe.run(args)
    assert not admitted
    assert not (args.output / 'preflight.json').exists()


@pytest.mark.parametrize('device,installed,required,accepted', [
    ('CPU', False, True, False),
    ('CPU', True, True, True),
    ('Vulkan0', False, True, False),
    ('Vulkan0', True, True, False),
])
def test_preflight_dedicated_cpu_pack_gate(preflight, monkeypatch, device, installed, required, accepted):
    args, _, admitted = preflight
    args.device = device
    args.require_cpu_pack = required
    omni = sys.modules['carr_library.audio.kx47_omnivoice']
    native = 'fixture-cpu' if installed and device == 'CPU' else 'fixture'
    assets = {native + '/libomnivoice.dll': 'e' * 64}
    monkeypatch.setattr(omni, '_runtime_spec', lambda *args, **kwargs: (native, assets))
    if not accepted:
        with pytest.raises(ValueError, match='dedicated.*CPU pack'):
            probe.run(args)
        assert not admitted
        assert not args.output.exists()
        return
    probe.run(args)
    receipt = json.loads((args.output / 'preflight.json').read_text(encoding='utf-8'))
    assert receipt['runtime_pack'] == 'fixture-cpu'
    assert receipt['runtime_sha256'] == 'd' * 64
    assert receipt['runtime_hashes'] == assets
    assert receipt['rendered_languages'] == []
    assert receipt['inference'] == 'NOT_RUN'
    assert admitted == [args.reference]
