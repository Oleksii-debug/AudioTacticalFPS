"""Exercise the language refresh commit boundary with controlled profile/transport peers."""
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import re
from types import SimpleNamespace

import pytest
from carr_library.assistant import translation as service_module, translation_state as state


@dataclass(frozen=True)
class Profile:
    id: str = 'translator'
    provider: str = 'libretranslate-local'
    endpoint: str = 'http://127.0.0.1:5000'
    model: str = 'local-model'
    local: bool = True

    @property
    def fingerprint(self):
        return sha256(repr(self).encode()).hexdigest()


class Request:
    def fingerprint(self, profile):
        return sha256(('languages:' + profile.fingerprint).encode()).hexdigest()


@dataclass(frozen=True)
class Approval:
    profile_fingerprint: str
    request_hashes: tuple
    job_id: str = 'a' * 32
    max_calls: int = 1
    budget_micros: int = 0
    currency: str = 'USD'
    mode: str = 'LOCAL_ONLY'
    allow_loopback: bool = True


@pytest.fixture
def rig(tmp_path, monkeypatch):
    p = Profile()
    r = SimpleNamespace(current=p, stopped=False, calls=0, reads=0, writes=0,
                        locked=False, on_scan=lambda: None, on_send=lambda: None,
                        on_decode=lambda: None, on_profile=lambda: None)
    store = object.__new__(state.TranslationStore)
    store.root = tmp_path
    store.directory = tmp_path / 'state' / 'translation'
    store.directory.mkdir(parents=True)
    service = object.__new__(service_module.TranslationService)
    service.jobs = store
    canonical = lambda obj: json.dumps(obj, sort_keys=True, ensure_ascii=False)
    digest = lambda value: sha256(value.encode()).hexdigest()
    schemas = {'libretranslate-local': 'local', 'google-translation-v2': 'basic',
               'google-translation-v3': 'advanced', state.QWEN_TRANSLATION_PROVIDER: 'qwen'}
    schema = lambda profile: schemas[profile.provider]
    def request(profile, *, operation):
        assert operation == 'languages'
        return Request()
    def current(profile):
        r.reads += 1
        r.on_profile()
        if r.current != profile:
            raise PermissionError('Profile changed')
        return profile
    def perform(profile, req, **kwargs):
        assert kwargs['estimated_micros'] == 0
        assert kwargs['approval'].request_hashes == (req.fingerprint(profile),)
        r.calls += 1
        r.on_send()
        return b'{}'
    def decode(*args, **kwargs):
        r.on_decode()
        return {'languages': [{'language': 'uk'}, {'language': 'en'}]}
    @contextmanager
    def writer(root):
        assert root == tmp_path and not r.locked
        r.locked = True
        try:
            yield
        finally:
            r.locked = False
    @contextmanager
    def state_guard(folder):
        assert folder == store.directory and r.locked
        yield
    def scan(root):
        assert r.locked
        r.on_scan()
        return tuple(store.directory.glob('*.json'))
    def publish(path, value):
        assert r.locked
        r.writes += 1
        stage = path.with_suffix('.tmp')
        stage.write_text(canonical(value), encoding='utf-8')
        stage.replace(path)
    def validate(value, *, profile_id):
        # Shape validation is a controlled peer; these tests target binding.
        if value['profile_id'] != profile_id:
            raise ValueError('Profile identifier mismatch')
    service._current_profile = current
    service.gateway = SimpleNamespace(perform=perform)
    for module, values in ((service_module, dict(JobApproval=Approval, re=re, sha256=sha256,
             translation_request=request, decode_translation_response=decode, _cache_schema=schema,
             now=lambda: '2026-11-30T00:00:00+00:00', text_hash=digest, canonical=canonical)),
        (state, dict(ProviderProfile=Profile, TRANSLATION_PROVIDERS=tuple(schemas),
             LOCAL_TRANSLATION_PROVIDER='libretranslate-local', LOCAL_CACHE_SCHEMA='local',
             ADVANCED_CACHE_SCHEMA='advanced', CACHE_SCHEMA='basic', QWEN_CACHE_SCHEMA='qwen',
             translation_request=request,
             validate_language_cache=validate, canonical=canonical, state_limit=lambda relative: 1_000_000,
             exclusive_writer=writer, state_write_guard=state_guard, state_paths=scan,
             _JOB=re.compile(r'[0-9a-f]{32}\.json'), _CACHE=re.compile(r'languages-.*\.json'),
             MAX_SNAPSHOT_BYTES=64_000_000, MAX_JOBS=1000, MAX_CACHES=100, atomic_json=publish))):
        for name, value in values.items():
            monkeypatch.setattr(module, name, value, raising=False)
    def approval(profile):
        return Approval(profile.fingerprint, (Request().fingerprint(profile),),
                        mode='LOCAL_ONLY' if profile.local else 'APPROVED_REMOTE',
                        allow_loopback=profile.local)
    def record(profile):
        return {'schema': schema(profile), 'profile_id': profile.id,
                'profile_fingerprint': profile.fingerprint, 'endpoint': profile.endpoint,
                'model': profile.model, 'request_hash': Request().fingerprint(profile),
                'languages': [{'language': 'uk'}]}
    r.profile, r.store, r.service, r.approval, r.record = p, store, service, approval, record
    r.refresh = lambda profile=p: service.refresh_languages(profile, approval=approval(profile),
                                                             cancelled=lambda: r.stopped)
    r.path = store.cache_path(p)
    r.path.write_bytes(b'old cache')
    return r


@pytest.mark.parametrize('field,value', [('schema','basic'), ('profile_fingerprint','0'*64),
    ('endpoint','http://127.0.0.1:5001'), ('model','new-model'), ('request_hash','1'*64)])
def test_invalid_binding_cannot_replace_cache(rig, field, value):
    record = rig.record(rig.profile)
    record[field] = value
    with pytest.raises(ValueError):
        rig.store.save_cache(rig.profile, record)
    assert rig.path.read_bytes() == b'old cache' and rig.writes == 0


@pytest.mark.parametrize('boundary', ['initial','profile','send','decode','scan'])
def test_cancelled_refresh_never_publishes(rig, boundary):
    def stop():
        rig.stopped = True
    if boundary == 'initial':
        stop()
    else:
        setattr(rig, 'on_' + boundary, stop)
    with pytest.raises(InterruptedError):
        rig.refresh()
    assert rig.writes == 0 and rig.path.read_bytes() == b'old cache'
    assert rig.calls == (0 if boundary in ('initial','profile') else 1)
    if boundary == 'initial':
        assert rig.reads == 0


@pytest.mark.parametrize('boundary', ['send','decode','scan'])
@pytest.mark.parametrize('field,value', [('endpoint','http://127.0.0.1:5001'), ('model','replacement')])
def test_profile_replacement_during_refresh_preserves_cache(rig,boundary,field,value):
    def change():
        rig.current = replace(rig.profile, **{field:value})
    setattr(rig, 'on_' + boundary, change)
    with pytest.raises(PermissionError):
        rig.refresh()
    assert rig.calls == 1 and rig.writes == 0 and rig.path.read_bytes() == b'old cache'


@pytest.mark.parametrize('provider', ['libretranslate-local','google-translation-v2',
                                      'google-translation-v3', state.QWEN_TRANSLATION_PROVIDER])
def test_valid_refresh_all_adapters(rig, provider):
    p = replace(rig.profile, provider=provider,
                local=provider in ('libretranslate-local', state.QWEN_TRANSLATION_PROVIDER))
    rig.current = p
    rows = rig.refresh(p)
    saved = json.loads(rig.path.read_text())
    assert tuple(saved['languages']) == rows
    assert saved['schema'] == rig.record(p)['schema']
    assert saved['profile_fingerprint'] == p.fingerprint
    assert saved['request_hash'] == Request().fingerprint(p)
    assert rig.calls == rig.writes == 1


def test_live_profile_read_inside_writer_guard(rig):
    seen = []
    rig.on_profile = lambda: seen.append(rig.locked)
    rig.refresh()
    assert seen[-1] is True and not any(seen[:-1])


@pytest.mark.parametrize('field,value', [('schema','local'), ('profile_fingerprint','0'*64),
    ('endpoint','http://127.0.0.1:5001'), ('model','new-model'), ('request_hash','1'*64)])
def test_qwen_cache_rejects_wrong_binding(rig, field, value):
    p = replace(rig.profile, provider=state.QWEN_TRANSLATION_PROVIDER)
    record = rig.record(p)
    record[field] = value
    with pytest.raises(ValueError):
        rig.store.save_cache(p, record)
    assert rig.path.read_bytes() == b'old cache' and rig.writes == 0


@pytest.mark.parametrize('boundary', ['send','decode','scan'])
@pytest.mark.parametrize('mutation', ['cancel','model','endpoint'])
def test_qwen_refresh_admission_retains_existing_cache(rig, boundary, mutation):
    p = replace(rig.profile, provider=state.QWEN_TRANSLATION_PROVIDER)
    rig.current = p
    def change():
        if mutation == 'cancel':
            rig.stopped = True
        else:
            rig.current = replace(p, **{mutation: ('replacement' if mutation == 'model'
                                                 else 'http://127.0.0.1:5001')})
    setattr(rig, 'on_' + boundary, change)
    with pytest.raises(InterruptedError if mutation == 'cancel' else PermissionError):
        rig.refresh(p)
    assert rig.calls == 1 and rig.writes == 0 and rig.path.read_bytes() == b'old cache'
