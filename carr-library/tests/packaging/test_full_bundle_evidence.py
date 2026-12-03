"""Run the actual CI metadata capture over sealed, nonexecuted synthetic files.

This verifies the reconstruction evidence boundary, not Windows installation or
the rights to distribute any runtime. The workflow retains its existing native
and installed acceptance gates and its existing first-party wheel publication.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import textwrap

import pytest


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT.parent / '.github/workflows/carr-windows.yml'
METADATA = (
    'application-source.json', 'install.lock', 'runtime-sbom.cdx.json',
    'python-provenance.json', 'native-launcher-build.json', 'spelling-component.json',
    'models/minilm-manifest.json', 'ocr/ocr-manifest.json',
    'native-runtime/native-manifest.json', 'audio-runtime/ffmpeg-runtime.json',
    'notices/wheels/SOURCES.json', 'notices/spelling/spellcheck-sbom.json',
)


def encoded(value):
    # Windows-generated metadata must survive byte-for-byte, including CRLF.
    return (json.dumps(value, indent=2, ensure_ascii=False) + '\n').replace('\n', '\r\n').encode()


@pytest.fixture
def capture():
    workflow = WORKFLOW.read_text(encoding='utf-8')
    match = re.search(r"\$captureBundleMetadata = @'\n(.*?)\n          '@", workflow, re.S)
    assert match, 'The actual complete-bundle workflow must retain its sealed metadata.'
    namespace = {'__name__': 'tested_workflow_metadata'}
    exec(compile(textwrap.dedent(match.group(1)), str(WORKFLOW), 'exec'), namespace)
    return namespace['capture_bundle_metadata']


@pytest.fixture
def bundle(tmp_path, request):
    audio = getattr(request, 'param', True)
    root = tmp_path / 'bundle Ω'
    root.mkdir()
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT.parent, text=True).strip()
    tree = subprocess.check_output(['git', 'rev-parse', 'HEAD^{tree}'], cwd=ROOT.parent, text=True).strip()
    wheel = 'wheelhouse/universal_research_library-1.0-py3-none-any.whl'
    payload = {name: encoded({'synthetic': True, 'label': 'Український текст'}) for name in METADATA
               if audio or name != 'audio-runtime/ffmpeg-runtime.json'}
    payload['install.lock'] = b'fixture==1.0 --hash=sha256:' + b'0' * 64 + b'\n'
    payload[wheel] = b'Synthetic first-party wheel identity; never executed.\n'
    payload['application-source.json'] = encoded({
        'source_commit': commit, 'source_tree': tree,
        'wheel_sha256': hashlib.sha256(payload[wheel]).hexdigest(),
    })
    for name, content in payload.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    manifest = dict(schema=1, target='Windows x64 / CPython 3.11', source_commit=commit,
                    source_tree=tree, bundled_python=True, bundled_model=True,
                    bundled_ocr=True, bundled_native_runtime=True,
                    bundled_launcher=True, bundled_audio_runtime=audio,
                    files={name: hashlib.sha256(content).hexdigest() for name, content in payload.items()})
    (root / 'bundle-manifest.json').write_bytes(encoded(manifest))
    return root, tmp_path / 'evidence', commit


@pytest.mark.parametrize('bundle', [True, False], indirect=True, ids=['bundled-audio', 'owner-local-audio'])
def test_original_metadata_retained_without_binary_or_unlisted_capture(capture, bundle):
    root, output, commit = bundle
    # Even adjacent JSON and binary files must not become public artifacts.
    for name in ('private-recording.wav', 'private-settings.json', 'ResearchLibrary.exe', '.venv/private.json'):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'Not authorized for this metadata artifact.')
    before = {path.relative_to(root).as_posix(): path.read_bytes()
              for path in root.rglob('*') if path.is_file()}

    result = capture(root, output, commit, project=ROOT)

    included_audio = json.loads(before['bundle-manifest.json'])['bundled_audio_runtime']
    expected = {'bundle-manifest.json', *(name for name in METADATA
                if included_audio or name != 'audio-runtime/ffmpeg-runtime.json')}
    actual = {path.relative_to(output).as_posix(): path.read_bytes()
              for path in output.rglob('*') if path.is_file()}
    assert set(actual) == expected
    assert actual == {name: before[name] for name in expected}
    assert before == {path.relative_to(root).as_posix(): path.read_bytes()
                      for path in root.rglob('*') if path.is_file()}
    assert result['status'] == 'SEALED_NOT_INSTALLED'
    assert result['manifest_sha256'] == hashlib.sha256(before['bundle-manifest.json']).hexdigest()
    assert result['source_commit'] == commit
    assert result['metadata_files'] == len(expected)
    assert result['bundled_audio_runtime'] is included_audio
    assert not list(output.parent.glob('bundle-metadata-*'))


def test_false_audio_flag_cannot_hide_sealed_audio_payload(capture, bundle):
    root, output, commit = bundle
    path = root / 'bundle-manifest.json'
    manifest = json.loads(path.read_bytes())
    manifest['bundled_audio_runtime'] = False
    path.write_bytes(encoded(manifest))
    with pytest.raises(ValueError, match='declared owner-local audio profile'):
        capture(root, output, commit, project=ROOT)
    assert not output.exists()


@pytest.mark.parametrize('name', ['ocr/ocr-manifest.json', 'native-runtime/native-manifest.json',
                                'audio-runtime/ffmpeg-runtime.json', 'application-source.json'])
def test_changed_sealed_metadata_refuses_publication(capture, bundle, name):
    root, output, commit = bundle
    (root / name).write_bytes(b'{"changed":true}\n')
    with pytest.raises(ValueError, match='checksum'):
        capture(root, output, commit, project=ROOT)
    assert not output.exists()


@pytest.mark.parametrize('field', ['source_commit', 'source_tree'])
def test_exact_source_identity_required_before_publication(capture, bundle, field):
    root, output, commit = bundle
    path = root / 'bundle-manifest.json'
    manifest = json.loads(path.read_bytes())
    manifest[field] = '0' * 40
    path.write_bytes(encoded(manifest))
    with pytest.raises(ValueError, match='exact selected source and tree'):
        capture(root, output, commit, project=ROOT)
    assert not output.exists()


def test_changed_wheel_refuses_metadata_publication(capture, bundle):
    root, output, commit = bundle
    wheel = next((root / 'wheelhouse').glob('*.whl'))
    wheel.write_bytes(b'Different first-party wheel, even with the same filename.')
    with pytest.raises(ValueError, match='wheel identity'):
        capture(root, output, commit, project=ROOT)
    assert not output.exists()


def test_resealed_wrong_application_proof_is_not_accepted(capture, bundle):
    root, output, commit = bundle
    path = root / 'application-source.json'
    proof = json.loads(path.read_bytes())
    proof['wheel_sha256'] = '0' * 64
    path.write_bytes(encoded(proof))
    manifest_path = root / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    manifest['files']['application-source.json'] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest_path.write_bytes(encoded(manifest))
    with pytest.raises(ValueError, match='wheel identity'):
        capture(root, output, commit, project=ROOT)
    assert not output.exists()


def test_existing_evidence_is_never_replaced(capture, bundle):
    root, output, commit = bundle
    output.mkdir()
    (output / 'previous.txt').write_bytes(b'Keep this prior receipt unchanged.')
    with pytest.raises(FileExistsError):
        capture(root, output, commit, project=ROOT)
    assert [path.name for path in output.iterdir()] == ['previous.txt']
    assert (output / 'previous.txt').read_bytes() == b'Keep this prior receipt unchanged.'
    assert not list(output.parent.glob('bundle-metadata-*'))


def test_failed_capture_does_not_publish_partial_evidence(capture, bundle, monkeypatch):
    root, output, commit = bundle
    write = Path.write_bytes

    def fail_write(path, data):
        if path.name == 'native-manifest.json' and path.is_relative_to(output.parent) and not path.is_relative_to(root):
            raise OSError('synthetic full evidence disk')
        return write(path, data)

    monkeypatch.setattr(Path, 'write_bytes', fail_write)
    with pytest.raises(OSError, match='full evidence disk'):
        capture(root, output, commit, project=ROOT)
    assert not output.exists()
    assert not list(output.parent.glob('bundle-metadata-*'))


def test_workflow_captures_after_final_native_bundle_and_before_installation():
    workflow = WORKFLOW.read_text(encoding='utf-8')
    final_bundle = workflow.index('& $corePython -I -B -X utf8 $nativeSetup --download --output $bundle')
    capture = workflow.index("$captureBundleMetadata | & $env:CARR_PYTHON")
    install = workflow.index("& $bundledPython -I -B (Join-Path $bundle 'install_windows.py')")
    assert final_bundle < capture < install
    # The final successful wheel proof still has to match this earlier seal.
    assert "assert proof == json.loads((retained / 'application-source.json').read_bytes())" in workflow
    assert "(retained / 'bundle-manifest.json').read_bytes()" in workflow
    assert "scripts/windows_standard_installer_smoke.py --setup" in workflow
    assert 'test_research_search_cli.py::test_legacy_pipe_json_preserves_unicode_library_and_exact_source' in workflow
    assert "'tests/packaging/test_full_bundle_evidence.py'" in workflow
