"""Deterministic publication races; native OpenVoice inference is not exercised."""
import hashlib
import json
import os
import shutil
from struct import pack
from zipfile import ZipFile
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.audio import kx47_named_voice as named


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def npy(dtype, shape, raw):
    header = repr(dict(descr=dtype, fortran_order=False, shape=shape)).encode('ascii')
    header += b' ' * (-(10 + len(header) + 1) % 64) + b'\n'
    return b'\x93NUMPY\x01\x00' + pack('<H', len(header)) + header + raw

@pytest.fixture
def context(tmp_path, monkeypatch):
    toolkit = tmp_path / 'runtime'
    toolkit.mkdir()
    model = toolkit / 'encoder.bin'
    model.write_bytes(b'original model')
    voices = {}
    for lang in ('uk', 'en'):
        voices[lang] = tmp_path / (lang + '.bin')
        voices[lang].write_bytes(lang.encode())
    embedding = tmp_path / 'source.npz'
    with ZipFile(embedding, 'w') as archive:
        archive.writestr('version.npy', npy('<i4', (), pack('<i', 1)))
        archive.writestr('speaker.npy', npy('<f4', (1, 256, 1), pack('<256f', *([1.] * 256))))
    destination = tmp_path / 'profile'
    calls = []
    state = SimpleNamespace(stopped=False, fault=None, pending=None, late=None, phase=1, probes=0)

    def carrier(registry, identity, locale, cancelled):
        calls.append(('carrier', locale))
        return None, sha(voices[locale])

    def runtime(root, *, cancelled):
        calls.append(('runtime', None))
        return {'weights': {named._ENCODER: sha(model)}}

    def copy(source, target, *, maximum, cancelled):
        calls.append(('copy', None))
        data = source.read_bytes()
        target.write_bytes(data)
        return len(data), sha(target)

    def create(root, recordings, target, **kwargs):
        calls.append(('create', None))
        target.write_bytes(embedding.read_bytes())
        return {'sha256': sha(target)}

    original_write = named.atomic_json

    def write(path, data):
        # Preserve the production serialization and its intended SHA receipt.
        original_write(path, data)
        calls.append(('manifest', None))
        if state.fault == 'runtime':
            model.write_bytes(b'modified model')
        elif state.fault in voices:
            voices[state.fault].write_bytes(b'new voice')
        elif state.fault == 'embedding':
            (path.parent / named._PROFILE).write_bytes(b'modified embedding')
        elif state.fault == 'stop':
            state.stopped = True
        elif state.fault in ('name', 'license'):
            changed = json.loads(path.read_text(encoding='utf-8'))
            changed['model_id' if state.fault == 'name' else 'license'] = 'Unreviewed replacement'
            original_write(path, changed)
        elif state.fault == 'whitespace':
            path.write_bytes(path.read_bytes() + b' ')
        elif state.fault == 'extra-file':
            (path.parent / 'unreviewed.bin').write_bytes(b'extra')
        elif state.fault in ('linked-manifest', 'linked-embedding'):
            asset = path if state.fault == 'linked-manifest' else path.parent / named._PROFILE
            # Same bytes but no longer an independently owned private asset.
            os.link(asset, tmp_path / 'outside-link')

    original_publish = named.publish_noreplace

    def publish(source, target, *, cancelled, **kwargs):
        calls.append(('publish', None))
        state.pending = source
        if state.late == 'stage':
            old = source.with_name('old-profile')
            source.rename(old)
            shutil.copytree(old, source)
        return original_publish(source, target, cancelled=cancelled, **kwargs)

    def cancelled():
        if state.pending is not None:
            state.probes += 1
            if state.probes == state.phase:
                if state.late == 'manifest':
                    path = state.pending / 'manifest.json'
                    path.write_bytes(path.read_bytes() + b' ')
                elif state.late == 'embedding':
                    path = state.pending / named._PROFILE
                    path.write_bytes(b'changed embedding')
                elif state.late == 'extra':
                    (state.pending / 'unexpected.bin').write_bytes(b'extra')
                elif state.late == 'hardlink':
                    os.link(state.pending / named._PROFILE, tmp_path / 'outside-link')
                elif state.late == 'runtime':
                    data = model.read_bytes()
                    model.write_bytes(bytes([data[0] ^ 1]) + data[1:])
                elif state.late == 'cancel':
                    state.stopped = True
        return state.stopped

    for name, value in {'_carrier': carrier, 'openvoice_transfer_identity': runtime,
                        '_copy_input': copy, 'create_voice_profile': create,
                        'atomic_json': write,
                        'publish_noreplace': publish}.items():
        monkeypatch.setattr(named, name, value)

    def run(route='import', languages=('uk', 'en')):
        return named.prepare_named_voice(embedding if route == 'import' else None,
            toolkit, destination, name='Synthetic profile', registry=object(), authorized=True,
            carriers={lang: lang + ':voice' for lang in languages},
            recordings=None if route == 'import' else [embedding],
            cancelled=cancelled)

    return SimpleNamespace(run=run, state=state, destination=destination, calls=calls,
                           embedding=embedding, tmp=tmp_path)


@pytest.mark.parametrize('route', ['import', 'create'])
@pytest.mark.parametrize('fault', ['runtime', 'uk', 'en', 'embedding'])
def test_reject_changed_review_before_publication(context, route, fault):
    context.state.fault = fault
    with pytest.raises(named.EngineUnavailable):
        context.run(route)
    assert not context.destination.exists()
    assert ('publish', None) not in context.calls
    assert not list(context.tmp.glob('.kx47-named-voice-*'))


@pytest.mark.parametrize('route', ['import', 'create'])
def test_pre_cancel_has_no_review_or_staging(context, route):
    context.state.stopped = True
    with pytest.raises(InterruptedError):
        context.run(route)
    assert not context.calls
    assert not context.destination.exists()


def test_late_cancel_never_dispatches_publication(context):
    context.state.fault = 'stop'
    with pytest.raises(InterruptedError):
        context.run()
    assert ('manifest', None) in context.calls
    assert ('publish', None) not in context.calls
    assert not context.destination.exists()


@pytest.mark.parametrize('route', ['import', 'create'])
@pytest.mark.parametrize('languages', [('uk',), ('uk', 'en')])
def test_unchanged_profile_publishes_exact_embedding(context, route, languages):
    result = context.run(route, languages)
    manifest = json.loads(result.read_text(encoding='utf-8'))
    assert manifest['files'][named._PROFILE] == sha(context.embedding)
    assert sha(result.parent / named._PROFILE) == sha(context.embedding)
    assert context.calls.count(('publish', None)) == 1
    assert manifest['settings']['owner_authorized'] is True


@pytest.mark.parametrize('route', ['import', 'create'])
@pytest.mark.parametrize('fault', ['name', 'license', 'whitespace', 'extra-file',
                                    'linked-manifest', 'linked-embedding'])
def test_direct_preparation_rejects_unreviewed_private_stage(context, route, fault):
    from carr_library.audio.model_manifest import ModelManifestError
    before = context.embedding.read_bytes()
    context.state.fault = fault
    with pytest.raises(ModelManifestError):
        context.run(route)
    assert ('publish', None) not in context.calls
    assert not context.destination.exists()
    assert context.embedding.read_bytes() == before
    assert not list(context.tmp.glob('.kx47-named-voice-*'))


@pytest.mark.parametrize('route', ['import', 'create'])
@pytest.mark.parametrize('phase', [1, 2])
@pytest.mark.parametrize('late', ['manifest', 'embedding', 'extra', 'hardlink'])
def test_private_profile_revalidated_at_each_publication_probe(context, route, phase, late):
    from carr_library.audio.model_manifest import ModelManifestError
    original = context.embedding.read_bytes()
    context.state.late, context.state.phase = late, phase
    with pytest.raises(ModelManifestError):
        context.run(route)
    assert context.state.probes == phase
    assert not context.destination.exists()
    assert context.embedding.read_bytes() == original
    assert not list(context.tmp.glob('.kx47-named-voice-*'))


@pytest.mark.parametrize('route', ['import', 'create'])
def test_private_profile_rejects_replaced_stage_directory(context, route):
    context.state.late = 'stage'
    with pytest.raises(ValueError, match='Publication stage changed'):
        context.run(route)
    assert not context.destination.exists()
    assert not list(context.tmp.glob('.kx47-named-voice-*'))


@pytest.mark.parametrize('phase', [1, 2])
def test_private_profile_cancellation_at_commit_preserves_source(context, phase):
    original = context.embedding.read_bytes()
    context.state.late, context.state.phase = 'cancel', phase
    with pytest.raises(InterruptedError):
        context.run()
    assert not context.destination.exists()
    assert context.embedding.read_bytes() == original
    assert not list(context.tmp.glob('.kx47-named-voice-*'))


@pytest.mark.parametrize('route', ['import', 'create'])
@pytest.mark.parametrize('phase', [1, 2])
def test_private_profile_rejects_runtime_mutated_by_publication_callback(context, route, phase):
    original = context.embedding.read_bytes()
    context.state.late, context.state.phase = 'runtime', phase
    with pytest.raises(named.EngineUnavailable, match='OpenVoice runtime changed'):
        context.run(route)
    assert context.state.probes == phase
    assert not context.destination.exists()
    assert context.embedding.read_bytes() == original
    assert not list(context.tmp.glob('.kx47-named-voice-*'))


@pytest.mark.parametrize('route', ['import', 'create'])
def test_named_profile_final_authority_excludes_bound_progress_observer(context, route):
    from carr_library.progress import ProgressHub, current_progress, report_progress

    outside, inside = [], []

    def clock():
        if context.state.pending is not None and context.state.pending.exists():
            inside.append(context.state.probes)
            # The real manifest verifier has already hashed manifest.json
            # when it reports the asset phase. A synchronous observer must
            # not be able to change that manifest before directory rename.
            manifest = context.state.pending / 'manifest.json'
            manifest.write_bytes(manifest.read_bytes() + b' ')
        else:
            outside.append(True)
        return float(len(outside) + len(inside))

    reporter = ProgressHub(clock=clock).start('OpenVoice reference')
    with reporter.bind():
        path = context.run(route)
        assert current_progress() is reporter
        report_progress(phase='After publication')
    assert not inside
    assert len(outside) >= 3
    assert path.is_file()
    assert context.state.probes == 2
    from carr_library.audio.model_manifest import LocalModelManifest
    LocalModelManifest.load(path, engine=named.ENGINE).verify(
        require_complete=True, require_unlinked=True, max_asset_bytes=named.MAX_PROFILE_BYTES)
