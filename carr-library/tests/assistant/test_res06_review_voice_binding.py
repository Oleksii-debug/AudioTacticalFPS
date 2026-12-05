"""Review/dispatch boundaries with a controlled catalogue and production plans."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest
from carr_library.assistant.models import Plan, Scope, Step
from carr_library.assistant.service import AssistantService
from carr_library.assistant import production as p
from carr_library.audio.engines import Voice, VoiceRegistry
from carr_library.audio.models import Role


MIB = 1024 ** 2
VOICE = 'fixture:voice'


def voice(identity=VOICE, languages=('uk', 'en'), available=True):
    return Voice(id=identity, name='Fixture voice', languages=languages,
                 engine='fixture', available=available)


class Catalogue:
    id = 'fixture'

    def __init__(self, rows):
        self.rows = rows
        self.reads = 0

    def voices(self, *, cancelled=lambda: False):
        self.reads += 1
        return tuple(self.rows)


class ReviewService(AssistantService):
    def __init__(self, production):
        self.production = production
        self.validation_cancelled = lambda: False
        self.validated = []

    def validate(self, plan):
        self.validated.append(plan.digest)

    def submit(self, *args, **kwargs):
        pytest.fail('A review must not submit or render a job.')


def fixture_plan(*, selected=VOICE, events=(), clips=(), speech=True, role_controls=None):
    return SimpleNamespace(roles=(Role('Narrator', selected, **(role_controls or {})),
                                  Role('Unused', 'fixture:unused', pitch=2)),
        synthesis_roles=frozenset({'Narrator'} if speech else ()),
        scenes=(SimpleNamespace(events=events, clips=clips),),
        source_sha256='f' * 64, input_kind='script')


def setup(tmp_path, monkeypatch, rows, *, selected=VOICE, events=(), clips=(), speech=True,
          role_controls=None):
    private = tmp_path / 'private'
    private.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    engine = Catalogue(rows)
    registry = VoiceRegistry([engine])
    def forbidden(*args, **kwargs):
        pytest.fail('Review or rejected dispatch must not render.')
    adapter = p.LocalProduction(private, registry=registry, renderer=forbidden)
    calls = []
    def planner(arguments, **kwargs):
        calls.append(dict(arguments))
        return fixture_plan(selected=selected, events=events, clips=clips, speech=speech,
                            role_controls=role_controls)
    monkeypatch.setattr(adapter, 'plan', planner)
    monkeypatch.setattr(p, 'resolve_ffmpeg', lambda _: Path('fixture-ffmpeg'))
    return adapter, engine, registry, output, calls


def review(adapter, output, tool, args):
    service = ReviewService(adapter)
    draft = Plan(Scope(output_root=output, max_bytes=2*MIB), (Step(tool, args),), 'Separate review')
    return service, draft, service.review(draft)


@pytest.mark.parametrize('tool', ['audio.plan', 'audio.produce'])
def test_implicit_language_becomes_part_of_reviewed_digest(tmp_path, monkeypatch, tool):
    adapter, engine, registry, output, calls = setup(tmp_path, monkeypatch, [voice()])
    args = {'text': 'Привіт. Hello.', 'voice_ids': [VOICE]}
    service, original, approved = review(adapter, output, tool, args)
    assert approved.scope is original.scope and approved.summary == original.summary
    assert approved.steps[0].arguments == {**args, 'language': 'uk'}
    assert original.steps[0].arguments == args and approved.digest != original.digest
    assert service.validated == [original.digest, approved.digest]
    engine.rows = [voice(languages=('en', 'uk'))]
    registry.voices(refresh=True)
    assert service.review(approved).digest == approved.digest
    assert approved.steps[0].arguments['language'] == 'uk'
    assert not list(output.iterdir())


@pytest.mark.parametrize('rows', [[], [voice(available=False)], [voice(), voice()]])
def test_direct_production_rejects_missing_unavailable_or_ambiguous_voice(tmp_path, monkeypatch, rows):
    adapter, _, _, output, _ = setup(tmp_path, monkeypatch, rows)
    with pytest.raises(ValueError, match='available, unambiguous local voice'):
        review(adapter, output, 'audio.produce', {'text': 'Text', 'language': 'en', 'voice_ids': [VOICE]})
    assert not list(output.iterdir())


@pytest.mark.parametrize('languages', [(), 'uk', None])
def test_no_invented_language_for_explicit_voice(tmp_path, monkeypatch, languages):
    adapter, engine, registry, output, calls = setup(
        tmp_path, monkeypatch, [voice(languages=languages)])
    # The canonical registry now rejects a malformed available voice before
    # assistant review can interpret its advertised language list.
    assert registry.voices() == ()
    with pytest.raises(ValueError, match='available, unambiguous local voice'):
        review(adapter, output, 'audio.plan', {'text': 'Text', 'voice_ids': [VOICE]})
    assert engine.reads == 2 and not calls and not list(output.iterdir())


@pytest.mark.parametrize('languages', [(), 'uk', None])
def test_legacy_catalogue_cannot_invent_language_for_explicit_voice(tmp_path, monkeypatch, languages):
    adapter, _, _, output, calls = setup(tmp_path, monkeypatch, [])
    # Retain independent coverage of the lower-level review guard for custom
    # catalogues that do not pass through the canonical inventory validator.
    monkeypatch.setattr(adapter, 'voices', lambda **kwargs: (voice(languages=languages),))
    with pytest.raises(ValueError, match='explicit language'):
        review(adapter, output, 'audio.plan', {'text': 'Text', 'voice_ids': [VOICE]})
    assert not calls and not list(output.iterdir())


def test_detached_explicit_plan_can_be_edited_without_installed_voice(tmp_path, monkeypatch):
    adapter, engine, _, output, _ = setup(tmp_path, monkeypatch, [])
    args = {'text': 'Text', 'voice_ids': [VOICE], 'language': 'uk'}
    _, draft, approved = review(adapter, output, 'audio.plan', args)
    assert approved is draft and engine.reads == 0
    assert not list(output.iterdir())


def test_invented_role_in_structured_direct_production_rejected(tmp_path, monkeypatch):
    adapter, _, _, output, _ = setup(tmp_path, monkeypatch, [voice()], selected='fixture:invented')
    with pytest.raises(ValueError, match='fixture:invented'):
        review(adapter, output, 'audio.produce', {'script': {'synthetic': True}})


@pytest.mark.parametrize('kind', ['sound', 'clip', 'take'])
def test_unstaged_asset_requires_studio_instead_of_direct_render(tmp_path, monkeypatch, kind):
    asset = SimpleNamespace(asset='missing.wav') if kind != 'take' else SimpleNamespace(selected_take='missing.wav')
    adapter, engine, _, output, _ = setup(tmp_path, monkeypatch, [],
        events=() if kind == 'clip' else (asset,), clips=(asset,) if kind == 'clip' else ())
    args = {'script': {'synthetic': True}}
    with pytest.raises(ValueError, match='import its local assets'):
        review(adapter, output, 'audio.produce', args)
    _, draft, approved = review(adapter, output, 'audio.plan', args)
    assert approved is draft and engine.reads == 0 and not list(output.iterdir())


def test_unused_role_and_voice_free_review_do_not_require_voice(tmp_path, monkeypatch):
    adapter, engine, _, output, _ = setup(tmp_path, monkeypatch, [], speech=False)
    _, draft, approved = review(adapter, output, 'audio.produce', {'script': {'synthetic': True}})
    assert approved is draft and engine.reads == 0


def test_direct_review_checks_used_roles_not_unused_declarations(tmp_path, monkeypatch):
    adapter, _, _, output, _ = setup(tmp_path, monkeypatch, [voice()])
    _, draft, approved = review(adapter, output, 'audio.produce', {'script': {'synthetic': True}})
    assert approved is draft


def test_cancelled_review_does_not_read_catalogue(tmp_path, monkeypatch):
    adapter, engine, _, output, _ = setup(tmp_path, monkeypatch, [voice()])
    service = ReviewService(adapter)
    plan = Plan(Scope(output_root=output), (Step('audio.plan', {'text': 'Text', 'voice_ids': [VOICE]}),))
    with pytest.raises(InterruptedError):
        service.review(plan, cancelled=lambda: True)
    assert engine.reads == 0 and service.validated == []


def test_cancellation_during_legacy_catalogue_iteration(tmp_path, monkeypatch):
    adapter, _, _, output, _ = setup(tmp_path, monkeypatch, [])
    stopped = False
    def rows(*, cancelled=None):
        nonlocal stopped
        yield voice()
        stopped = True
        yield voice('fixture:other')
        pytest.fail('Cancelled catalogue enumeration continued.')
    monkeypatch.setattr(adapter, 'voices', rows)
    service = ReviewService(adapter)
    plan = Plan(Scope(output_root=output), (Step('audio.plan', {'text': 'Text', 'voice_ids': [VOICE]}),))
    with pytest.raises(InterruptedError):
        service.review(plan, cancelled=lambda: stopped)
    assert not list(output.iterdir())


@pytest.mark.parametrize('rows', [[], [voice(available=False)], [voice(), voice()]])
def test_dispatch_rechecks_actual_registry_not_stale_cache(tmp_path, monkeypatch, rows):
    adapter, engine, registry, output, _ = setup(tmp_path, monkeypatch, [voice()])
    registry.voices()  # approval catalogue was populated
    engine.rows = rows
    args = {'operation_id': 'a'*32, '_artifact_budget_bytes': 2*MIB}
    with pytest.raises(ValueError, match='available, unambiguous local voice'):
        adapter(args, output, lambda: False, lambda _: None)
    assert engine.reads == 2 and not list(output.iterdir())


@pytest.mark.parametrize('speech', [True, False])
def test_valid_dispatch_preserves_existing_renderer_and_voice_free_path(tmp_path, monkeypatch, speech):
    adapter, engine, registry, output, calls = setup(tmp_path, monkeypatch, [voice()], speech=speech)
    def renderer(plan, destination, **kwargs):
        destination.mkdir()
        path = destination / 'master.wav'
        with wave.open(str(path), 'wb') as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(8000)
            stream.writeframes(b'\x00\x00' * 80)
        data = path.read_bytes()
        return {'status': 'complete', 'output': str(path), 'files': [
            {'name': path.name, 'size': len(data), 'sha256': sha256(data).hexdigest()}]}
    monkeypatch.setattr(adapter, 'renderer', renderer)
    args = {'operation_id': 'a'*32, '_artifact_budget_bytes': 2*MIB, 'language': 'uk'}
    result = adapter(args, output, lambda: False, lambda _: None)
    assert Path(result['output']).is_file() and calls[0]['language'] == 'uk'
    assert engine.reads == int(speech)


@pytest.mark.parametrize('bad', [
    SimpleNamespace(id=VOICE, languages=('uk',), available=True),
    Voice(VOICE, 'Wrong engine', ('uk',), 'other'),
    Voice('other:voice', 'Wrong identity', ('uk',), 'fixture'),
])
def test_invalid_engine_inventory_is_not_review_authority(tmp_path, monkeypatch, bad):
    adapter, engine, registry, output, _ = setup(tmp_path, monkeypatch, [voice(), bad])
    assert registry.voices() == ()  # Reject the entire malformed inventory, not only the bad row.
    assert engine.reads == 1
    with pytest.raises(ValueError, match='available, unambiguous local voice'):
        review(adapter, output, 'audio.plan', {'text': 'Text', 'voice_ids': [VOICE]})
    assert not list(output.iterdir())


@pytest.mark.parametrize('boundary', ['review', 'submit', 'dispatch'])
def test_unsupported_native_pitch_is_rejected_before_publication(tmp_path, monkeypatch, boundary):
    adapter, _, _, output, _ = setup(tmp_path, monkeypatch, [voice()],
                                     role_controls={'pitch': 2})
    args = {'script': {'synthetic': True}}
    with pytest.raises(ValueError, match='native control: fixture:voice / pitch'):
        if boundary == 'review':
            review(adapter, output, 'audio.produce', args)
        elif boundary == 'submit':
            adapter.require_render_authority(args, max_bytes=2*MIB, cancelled=lambda: False)
        else:
            adapter({**args, 'operation_id': 'a'*32, '_artifact_budget_bytes': 2*MIB},
                    output, lambda: False, lambda _: None)
    assert not list(output.iterdir())


@pytest.mark.parametrize('role_controls', [{'rate': 2}, {'volume': 0.5}, {'rate': -2, 'volume': 0.8}])
def test_supported_native_controls_survive_review_and_submit(tmp_path, monkeypatch, role_controls):
    adapter, _, _, output, _ = setup(tmp_path, monkeypatch, [voice()],
                                     role_controls=role_controls)
    args = {'script': {'synthetic': True}}
    _, original, approved = review(adapter, output, 'audio.produce', args)
    assert approved is original
    plan = adapter.require_render_authority(args, max_bytes=2*MIB, cancelled=lambda: False)
    assert all(getattr(plan.roles[0], k) == v for k, v in role_controls.items())
    assert not list(output.iterdir())



@pytest.mark.parametrize('boundary', ['receipt', 'production'])
@pytest.mark.parametrize('kind,when', [
    ('replace', 1), ('replace', 2), ('rewrite', 1), ('rewrite', 2),
    ('remove', 1), ('remove', 2), ('stop', 2), ('none', 2),
])
def test_final_receipt_callback_cannot_invalidate_earlier_artifact(tmp_path, monkeypatch, boundary, kind, when):
    from carr_library.assistant import render_receipt as receipt
    from carr_library.audio.jobs import RenderCancelled

    adapter, _, _, output, _ = setup(tmp_path, monkeypatch, [], speech=False)
    paths = [output / 'audio-' / name for name in ('master.wav', 'stem.wav')]
    settled = False
    reads = 0
    fired = False

    def rows():
        return [dict(path=str(path), size=3, sha256=sha256(b'old').hexdigest())
                for path in paths]

    def prepare(directory):
        # Receipt-only synthetic bytes; neither engine nor decoder is exercised.
        directory.mkdir()
        for path in paths:
            path.write_bytes(b'old')

    def cancelled():
        nonlocal fired
        if settled and reads == when and not fired:
            fired = True
            if kind == 'replace':
                replacement = paths[0].with_name('replacement')
                replacement.write_bytes(b'new')
                replacement.replace(paths[0])
            elif kind == 'rewrite':
                paths[0].write_bytes(b'new-longer')
            elif kind == 'remove':
                paths[0].unlink()
            elif kind == 'stop':
                return True
        return False

    owner = receipt if boundary == 'receipt' else p
    real_regular = owner.regular_file

    def regular(path):
        nonlocal reads
        info = real_regular(path)
        if settled:
            reads += 1
        return info

    monkeypatch.setattr(owner, 'regular_file', regular)

    if boundary == 'receipt':
        prepare(paths[0].parent)
        expected = rows()
        result = {'artifacts': [row['path'] for row in expected]}

        def collect(*args):
            nonlocal settled
            settled = True
            return [dict(row) for row in expected]

        def run():
            return receipt.bind_render_receipts(result, expected, Scope(output_root=output),
                                                cancelled, collect)
    else:
        def renderer(plan, directory, **kwargs):
            paths[:] = [directory / path.name for path in paths]
            prepare(directory)
            return {'status': 'complete', 'output': str(paths[0]), 'files': [
                {'name': Path(row['path']).name, 'size': row['size'], 'sha256': row['sha256']}
                for row in rows()]}

        monkeypatch.setattr(adapter, 'renderer', renderer)
        real_hash = p.sha256_file
        hashes = 0

        def hash_file(*args, **kwargs):
            nonlocal hashes, settled
            value = real_hash(*args, **kwargs)
            hashes += 1
            if hashes == 2:
                settled = True
            return value

        monkeypatch.setattr(p, 'sha256_file', hash_file)

        def run():
            return adapter({'operation_id': 'a'*32, '_artifact_budget_bytes': 2*MIB},
                           output, cancelled, lambda _: None)

    if kind == 'none':
        assert run()
        assert all(path.read_bytes() == b'old' for path in paths)
    else:
        error = (InterruptedError, RenderCancelled) if kind == 'stop' else (
            FileNotFoundError, PermissionError, RuntimeError)
        with pytest.raises(error):
            run()
    assert fired


@pytest.mark.parametrize('when', ['next', 'final'])
@pytest.mark.parametrize('kind', ['replace', 'rewrite', 'remove', 'stop', 'none'])
def test_generic_artifact_receipt_rechecks_earlier_files(tmp_path, monkeypatch, when, kind):
    from carr_library.audio import jobs

    private = tmp_path / 'private'
    private.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    paths = [output / name for name in ('master.wav', 'stem.wav')]
    for path in paths:
        path.write_bytes(b'old')
    scope = Scope(output_root=output)
    service = object.__new__(AssistantService)
    service.app = SimpleNamespace(root=private)
    hashes = 0
    fired = False
    real_hash = jobs.sha256_file

    def hash_file(*args, **kwargs):
        nonlocal hashes
        digest = real_hash(*args, **kwargs)
        hashes += 1
        return digest

    def cancelled():
        nonlocal fired
        if not fired and hashes == (1 if when == 'next' else 2):
            fired = True
            if kind == 'replace':
                replacement = output / 'replacement'
                replacement.write_bytes(b'new')
                replacement.replace(paths[0])
            elif kind == 'rewrite':
                paths[0].write_bytes(b'new-longer')
            elif kind == 'remove':
                paths[0].unlink()
            elif kind == 'stop':
                return True
        return False

    monkeypatch.setattr(jobs, 'sha256_file', hash_file)

    def run():
        return service._artifacts({'artifacts': list(paths)}, scope, cancelled)

    if kind == 'none':
        assert run() == [dict(path=str(path), size=3, sha256=sha256(b'old').hexdigest())
                         for path in paths]
    elif kind == 'stop':
        with pytest.raises(InterruptedError):
            run()
    else:
        with pytest.raises((PermissionError, FileNotFoundError)):
            run()
    assert fired
