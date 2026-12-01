"""Use actual profile/manifest admission on synthetic local files, not music inference."""
from hashlib import sha256
import json
from types import SimpleNamespace

import pytest
from carr_library.assistant import production
from carr_library.assistant.models import Plan, Scope, Step
from carr_library.assistant.service import AssistantService
from carr_library.audio.production import parse_script

ENGINES = ('musicgen', 'ace-step', 'fluidsynth')
PROFILE = 'a' * 32
REF = 'profiles/' + PROFILE + '.json'


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


def setup(tmp_path, monkeypatch, engine, form):
    root, output, runtime = (tmp_path / name for name in ('private', 'output', 'runtime'))
    for path in (root, output, runtime):
        path.mkdir()
    source = tmp_path / 'original.txt'
    source.write_bytes(b'Original material must remain unchanged.')
    original = source.read_bytes()
    names = ('state_dict.bin', 'compression_state_dict.bin') if engine == 'musicgen' else ('fixture.bin',)
    files = {}
    for name in names:
        data = ('Synthetic inventory fixture: ' + name).encode()
        (runtime / name).write_bytes(data)
        files[name] = sha256(data).hexdigest()
    manifest_path = runtime / 'manifest.json'
    manifest = {'schema_version': 1, 'engine': engine, 'model_id': 'synthetic-inventory-fixture',
        'revision': 'b' * 40, 'license': 'CC-BY-NC-4.0' if engine == 'musicgen' else 'fixture-only',
        'license_accepted': True, 'trusted_weights': True, 'personal_noncommercial': True,
        'files': files, 'settings': {}}
    write_json(manifest_path, manifest)
    registry_path = root / 'state/audio/engines.json'
    registry_path.parent.mkdir(parents=True)
    row = {'id': PROFILE, 'name': 'Synthetic inventory fixture', 'engine': engine,
        'manifest_path': str(manifest_path), 'manifest_sha256': sha256(manifest_path.read_bytes()).hexdigest(),
        'enabled': True}
    registry = {'schema': 2, 'library_root': str(root), 'profiles': [row]}
    write_json(registry_path, registry)

    def forbidden(*args, **kwargs):
        pytest.fail('A profile admission test must not render or enumerate speech.')

    monkeypatch.setattr(production, 'render_project', forbidden)
    producer = production.LocalProduction(root)
    monkeypatch.setattr(producer, '_registry', forbidden)
    service = AssistantService(SimpleNamespace(root=root), production=producer)
    scope = Scope(output_root=output, max_bytes=8 * 1024**2)
    script = '[music engine=' + engine + ' model_manifest=' + REF + ']\n[pause 0.1]'
    args = ({'text': script, 'input_kind': 'script'} if form == 'text' else
            {'script': parse_script(script).to_dict()})
    plan = Plan(scope, (Step('audio.produce', args),))
    return SimpleNamespace(service=service, plan=plan, root=root, output=output, runtime=runtime,
        source=source, original=original, registry=registry, row=row, registry_path=registry_path,
        manifest=manifest, manifest_path=manifest_path, asset=runtime / names[0])


def snapshot(c):
    return {str(p.relative_to(c.runtime)): p.read_bytes() for p in c.runtime.iterdir() if p.is_file()}


def assert_inert(c, expected_files, expected_registry):
    assert not list(c.output.iterdir())
    assert c.source.read_bytes() == c.original
    assert snapshot(c) == expected_files
    assert (c.registry_path.read_bytes() if c.registry_path.exists() else None) == expected_registry


def mutate(c, scenario):
    if scenario == 'missing-registry':
        c.registry_path.unlink()
    elif scenario == 'disabled':
        c.row['enabled'] = False
        write_json(c.registry_path, c.registry)
    elif scenario == 'wrong-engine':
        c.row['engine'] = next(engine for engine in ENGINES if engine != c.row['engine'])
        write_json(c.registry_path, c.registry)
    elif scenario == 'changed-manifest':
        c.manifest['revision'] = 'c' * 40
        write_json(c.manifest_path, c.manifest)
    elif scenario == 'changed-asset':
        c.asset.write_bytes(b'Changed fixture asset')
    elif scenario == 'extra-asset':
        (c.runtime / 'unlisted.bin').write_bytes(b'Unlisted fixture asset')
    elif scenario == 'missing-asset':
        c.asset.unlink()
    elif scenario == 'bad-registry':
        c.registry_path.write_bytes(b'{not JSON')
    elif scenario in ('unaccepted-license', 'untrusted-weights'):
        c.manifest['license_accepted' if scenario == 'unaccepted-license' else 'trusted_weights'] = False
        write_json(c.manifest_path, c.manifest)
        c.row['manifest_sha256'] = sha256(c.manifest_path.read_bytes()).hexdigest()
        write_json(c.registry_path, c.registry)
    else:
        assert scenario == 'valid'


@pytest.mark.parametrize('engine', ENGINES)
@pytest.mark.parametrize('form', ['text', 'typed'])
@pytest.mark.parametrize('scenario', ['valid', 'missing-registry', 'disabled', 'wrong-engine',
    'changed-manifest', 'changed-asset', 'extra-asset', 'missing-asset', 'bad-registry',
    'unaccepted-license', 'untrusted-weights'])
def test_real_file_authority_at_review(tmp_path, monkeypatch, engine, form, scenario):
    c = setup(tmp_path, monkeypatch, engine, form)
    mutate(c, scenario)
    expected_files = snapshot(c)
    expected_registry = c.registry_path.read_bytes() if c.registry_path.exists() else None
    if scenario == 'valid':
        reviewed = c.service.review(c.plan)
        assert c.service.store.identities() == ()
        identity = c.service.submit(reviewed)
        assert c.service.store.load(identity)['plan_sha256'] == reviewed.digest
    else:
        with pytest.raises((ValueError, FileNotFoundError)):
            c.service.review(c.plan)
        assert c.service.store.identities() == ()
    assert_inert(c, expected_files, expected_registry)


@pytest.mark.parametrize('engine', ENGINES)
@pytest.mark.parametrize('scenario', ['disabled', 'changed-asset', 'extra-asset', 'missing-registry'])
def test_real_file_authority_rechecked_after_review(tmp_path, monkeypatch, engine, scenario):
    c = setup(tmp_path, monkeypatch, engine, 'typed')
    reviewed = c.service.review(c.plan)
    mutate(c, scenario)
    expected_files = snapshot(c)
    expected_registry = c.registry_path.read_bytes() if c.registry_path.exists() else None
    with pytest.raises((ValueError, FileNotFoundError)):
        c.service.submit(reviewed)
    assert c.service.store.identities() == ()
    assert_inert(c, expected_files, expected_registry)
