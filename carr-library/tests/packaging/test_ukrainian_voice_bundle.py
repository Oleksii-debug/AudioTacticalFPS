"""The owner voice entrypoint must ship its complete sealed source closure."""
import hashlib
import importlib.util
import json
from pathlib import Path
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'packaging' / (name + '.py'))
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def wheel(folder, name, *, requires=(), application=False):
    path = folder / (name + '-1.0-py3-none-any.whl')
    metadata = 'Metadata-Version: 2.3\nName: ' + name + '\nVersion: 1.0\n'
    metadata += ''.join('Requires-Dist: ' + requirement + '\n' for requirement in requires)
    with ZipFile(path, 'w') as archive:
        archive.writestr(name + '-1.0.dist-info/METADATA', metadata)
        if application:
            archive.writestr('carr_library/__main__.py', 'raise SystemExit("synthetic wheel")\n')
    return path


def test_transferable_bundle_seals_complete_voice_setup_without_voice_payload(tmp_path):
    builder, installer = module('build_windows_bundle'), module('install_windows')
    wheelhouse = tmp_path / 'wheelhouse'
    wheelhouse.mkdir()
    dependency = wheel(wheelhouse, 'fixture')
    app = wheel(tmp_path, 'universal_research_library', requires=['fixture==1.0'], application=True)
    lock = tmp_path / 'windows.lock'
    lock.write_text('fixture==1.0 --hash=sha256:' + builder.sha256(dependency) + '\n')
    output = tmp_path / 'complete'
    builder.build_bundle(app, wheelhouse, lock, output)
    expected = {
        'SetupUkrainianVoices.cmd': ROOT / 'packaging/SetupUkrainianVoices.cmd',
        'UKRAINIAN_VOICES.txt': ROOT / 'docs/UKRAINIAN_VOICES.md',
        **{'tools/ukrainian-voices/' + name: ROOT / 'packaging' / name
           for name in ('setup_ukrainian_voices.py', 'prepare_piper_voice.py', 'piper-windows.lock.json')},
    }
    sealed = json.loads((output / 'bundle-manifest.json').read_bytes())
    for name, source in expected.items():
        raw = (output / name).read_bytes()
        assert raw == source.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == sealed['files'][name]
    actual = {path.name for path in (output / 'tools/ukrainian-voices').iterdir()}
    assert actual == {'setup_ukrainian_voices.py', 'prepare_piper_voice.py', 'piper-windows.lock.json'}
    assert not any(name.endswith(('.onnx', 'piper.exe', 'piper_windows_amd64.zip'))
                   for name in sealed['files'])
    launcher = (output / 'SetupUkrainianVoices.cmd').read_bytes()
    assert b'\r\n' in launcher and b'\n' not in launcher.replace(b'\r\n', b'')
    installer.verify(output)
    (output / 'tools/ukrainian-voices/prepare_piper_voice.py').write_bytes(b'changed')
    with pytest.raises(ValueError, match='checksum'):
        installer.verify(output)
