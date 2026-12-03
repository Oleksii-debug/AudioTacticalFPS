"""Transactional live reading: exact text, owned PCM and explicit completion."""
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace
import wave
import pytest
from carr_library.audio.engines import MAX_TEXT, Voice
from carr_library.reader import live_speech as live


class Registry:
    def __init__(self, voice, locale):
        self.voice, self.locale = voice, locale
        self.calls, self.hooks, self.limit = [], {}, None

    def called(self, step):
        self.calls.append(step)
        hook = self.hooks.get(step)
        if hook is not None:
            hook()

    def voices(self, *, cancelled):
        self.called('voices')
        return (Voice(self.voice, 'Local fixture', (self.locale,), 'fixture',
                      controls=('rate', 'pitch', 'volume')),)

    def segment_limit(self, voice):
        self.called('limit')
        return self.limit

    def cache_identity(self, voice, *, cancelled):
        self.called('identity')
        return ('fixture', 'revision-1')

    def synthesize(self, text, path, *, cancelled, **settings):
        self.called('synthesize')
        self.calls.append(('text', text, settings))
        with wave.open(str(path), 'wb') as pcm:
            pcm.setnchannels(1)
            pcm.setsampwidth(2)
            pcm.setframerate(8000)
            pcm.writeframes(b'\x00\x00' * 400)


class Broker:
    limits = None
    def __init__(self):
        self.hook = None
        self.active = 0

    @contextmanager
    def reserve(self, request, *, operation_id, cancelled):
        self.active += 1
        try:
            if self.hook is not None:
                self.hook()
            yield SimpleNamespace(checkpoint=lambda: None)
        finally:
            self.active -= 1


class Prepared:
    def __init__(self):
        self.hooks = {}
        self.calls = []

    def called(self, step):
        self.calls.append(step)
        if step in self.hooks:
            self.hooks[step]()

    def pin(self, *, cancelled):
        self.called('pin')

    def ready(self):
        self.called('ready')

    def release(self):
        self.called('release')

    def close(self):
        self.called('close')


@pytest.fixture
def make_session(tmp_path, monkeypatch):
    sessions = []
    # The existing broker's admission API is outside this reader component.
    monkeypatch.setattr(live, 'plan_narration', lambda *a, **kw: object())
    monkeypatch.setattr(live, 'production_request', lambda *a, **kw: object())

    def make(text='First. Second! Third.', locale='en-US', *, mode='page',
             rate=0, voice='fixture:local', limit=None, **options):
        selection = live.select_range(text, mode, cursor=0,
                                      selection=(0, max(1, len(text)-1)))
        registry = Registry(voice, locale)
        registry.limit = limit
        broker = Broker()
        session = live.SpeechSession(tmp_path, text,
                    live.SpeechSettings(voice, locale, rate=rate), selection,
                    registry=registry, broker=broker, temporary_parent=tmp_path,
                    **options)
        sessions.append(session)
        return session, registry, broker

    yield make
    for session in sessions:
        if session._prepared_playback is not None:
            session._prepared_playback.hooks.clear()
        session.guard = lambda: None
        session.close()


@pytest.mark.parametrize('which', ['guard', 'validate_source'])
@pytest.mark.parametrize('value', [None, False, 7, 'not callable'])
def test_source_checks_required_before_temp_directory(make_session, tmp_path, which, value):
    before = set(tmp_path.iterdir())
    with pytest.raises(ValueError, match='callable source authority'):
        make_session(**{which: value})
    assert set(tmp_path.iterdir()) == before


@pytest.mark.parametrize('value', [False, 7, 'not callable'])
def test_checkpoint_source_check_must_be_callable_before_temp_directory(make_session, tmp_path, value):
    before = set(tmp_path.iterdir())
    with pytest.raises(ValueError, match='callable source authority'):
        make_session(checkpoint_source=value)
    assert set(tmp_path.iterdir()) == before


@pytest.mark.parametrize('phase', ['validate', 'voices', 'limit', 'identity', 'plan', 'request', 'reserve'])
@pytest.mark.parametrize('text', ['First. Second!', 'Український текст без змін. Далі.'])
def test_cancelled_callback_never_starts_another_expensive_stage(make_session, monkeypatch, phase, text):
    session, registry, broker = make_session(text)
    calls = []
    def cancel():
        calls.append('cancel')
        session.cancel.set()
    if phase == 'validate':
        session.validate_source = cancel
    elif phase in ('voices', 'limit', 'identity'):
        registry.hooks[phase] = cancel
    elif phase == 'plan':
        def plan(*a, **kw):
            cancel()
            return object()
        monkeypatch.setattr(live, 'plan_narration', plan)
        def must_not_admit(*a, **kw):
            pytest.fail('Cancelled plan reached resource admission')
        monkeypatch.setattr(live, 'production_request', must_not_admit)
    elif phase == 'request':
        def request(*a, **kw):
            cancel()
            return object()
        monkeypatch.setattr(live, 'production_request', request)
    else:
        broker.hook = cancel
    with pytest.raises(InterruptedError):
        session.render_next()
    assert calls == ['cancel']
    assert 'synthesize' not in registry.calls
    forbidden = {'validate': 'voices', 'voices': 'limit', 'limit': 'identity'}
    if phase in forbidden:
        assert forbidden[phase] not in registry.calls
    assert session.current is None and session.cursor == session.selection.start
    assert broker.active == 0 and not list(session.directory.iterdir())


@pytest.mark.parametrize('limit', [0, False, True, -1, 3.5, '64', float('inf'), MAX_TEXT + 1, [], {}])
@pytest.mark.parametrize('length', [8, 160])
def test_malformed_engine_limits_are_rejected_before_render(make_session, limit, length):
    session, registry, broker = make_session('x' * length, limit=limit)
    with pytest.raises(ValueError, match='invalid .*segment limit'):
        session.render_next()
    assert 'synthesize' not in registry.calls and session.current is None
    assert not list(session.directory.iterdir()) and broker.active == 0


@pytest.mark.parametrize('limit', [1, 2, 31])
def test_current_engine_contract_keeps_positive_limits_below_32(make_session, limit):
    # Current speech_segment_limit admits every positive bound up to MAX_TEXT.
    # Preserve that shared contract instead of restoring the donor's old floor.
    text = 'abcdefghijklmnopqrstuvwxyz' * 2
    session, registry, _ = make_session(text, limit=limit)
    pieces = []
    while (rendered := session.render_next()) is not None:
        value = text[rendered.selection.start:rendered.selection.end]
        assert 0 < len(value) <= limit
        pieces.append(value)
        session.pin_playback()
        session.release(completed=True)
    assert ''.join(pieces) == text and session.cursor == len(text)


@pytest.mark.parametrize('locale,voice,source', [
    ('uk-UA', 'fixture:uk', 'Перша частина з цифрами 42 і наголосом за́мок. '),
    ('en-US', 'fixture:en', 'One bounded utterance with punctuation, next sentence! '),
    ('sk-SK', 'fixture:sk', 'Žltý kôň, ďalšia veta. '),
    ('ja-JP', 'fixture:ja', '最初の文。次の文！ '),
])
@pytest.mark.parametrize('limit', [32, 64, 1200, 8000, None])
@pytest.mark.parametrize('rate', [-5, 0, 5])
@pytest.mark.parametrize('mode', ['page', 'selection'])
def test_exact_text_voice_and_completion_across_bounded_renderings(make_session, locale, voice, source, limit, rate, mode):
    text = source * 4
    session, registry, broker = make_session(text, locale, voice=voice, limit=limit, rate=rate, mode=mode)
    start, end = session.selection.start, session.selection.end
    previous = start
    assembled = []
    while True:
        rendered = session.render_next()
        if rendered is None:
            break
        span = rendered.selection
        assert previous <= span.start < span.end <= end
        assert not text[previous:span.start].strip()
        assert span.end - span.start <= min(limit or 1200, 1200)
        assert rendered.text_sha256 == live.text_hash(text[span.start:span.end])
        # Identity may be checked after synthesis; find the exact latest request.
        sent = next(call for call in reversed(registry.calls) if isinstance(call, tuple))
        assert sent[1] == text[span.start:span.end]
        assert sent[2]['voice'] == voice and sent[2]['language'] == locale
        assert sent[2]['rate'] == rate and rendered.language == locale
        assert (rendered.frames, rendered.sample_rate) == (400, 8000)
        assert session.cursor == previous and rendered.path.is_file()
        session.pin_playback()
        session.check_playback()
        session.release(completed=True)
        assert session.current is None and not rendered.path.exists()
        assert session.cursor == span.end and broker.active == 0
        assembled.append(sent[1])
        previous = span.end
    assert session.cursor == end
    assert ''.join(''.join(assembled).split()) == ''.join(text[start:end].split())
    assert session.text == text and not list(session.directory.iterdir())


def corrupt(rendered):
    with rendered.path.open('r+b') as out:
        out.seek(-2, 2)
        out.write(b'\x11\x00')


@pytest.mark.parametrize('failed_phase', ['digest', 'identity', 'source', 'prepared'])
def test_failed_pin_cannot_be_acknowledged_as_completed(make_session, failed_phase):
    session, _, _ = make_session()
    rendered = session.render_next()
    if failed_phase == 'digest':
        corrupt(rendered)
        session.current = replace(rendered, identity=live.file_identity(live.regular_file(rendered.path)))
    elif failed_phase == 'identity':
        session.current = replace(rendered, identity=())
    elif failed_phase == 'source':
        def denied():
            raise PermissionError('source revoked')
        session.validate_source = denied
    else:
        prepared = Prepared()
        def failure():
            raise ValueError('prepared invalid')
        prepared.hooks['pin'] = failure
        session._prepared_playback = prepared
    with pytest.raises((OSError, RuntimeError, ValueError)):
        session.pin_playback()
    assert session.invalid_audio and session.cursor == 0
    session.validate_source = lambda: None
    with pytest.raises(ValueError, match='cannot advance'):
        session.release(completed=True)
    assert session.current is not None and session.cursor == 0
    session.release()
    assert session.current is None and not rendered.path.exists()


@pytest.mark.parametrize('phase', ['identity', 'prepared'])
def test_handoff_failure_remains_invalid_after_transient_condition_recovers(make_session, monkeypatch, phase):
    session, _, _ = make_session()
    rendered = session.render_next()
    session.pin_playback()
    if phase == 'identity':
        with monkeypatch.context() as patch:
            patch.setattr(live, 'file_identity', lambda st: ())
            with pytest.raises(ValueError, match='changed'):
                session.check_playback()
    else:
        prepared = Prepared()
        def failure():
            raise ValueError('prepared invalid')
        prepared.hooks['ready'] = failure
        session._prepared_playback = prepared
        with pytest.raises(ValueError, match='prepared invalid'):
            session.check_playback()
        prepared.hooks.clear()
    assert session.invalid_audio and session._playback_reader is not None
    with pytest.raises(ValueError, match='cannot advance'):
        session.release(completed=True)
    session.release()
    assert session.cursor == 0 and not rendered.path.exists()


@pytest.mark.parametrize('repeated', [False, True])
@pytest.mark.parametrize('phase', ['pin', 'ready'])
def test_cancelled_prepared_handoff_does_not_report_success(make_session, repeated, phase):
    session, _, _ = make_session()
    rendered = session.render_next()
    if repeated:
        session.pin_playback()
    owner = session._playback_reader
    prepared = Prepared()
    prepared.hooks[phase] = session.cancel.set
    session._prepared_playback = prepared
    with pytest.raises(InterruptedError):
        session.pin_playback()
    assert session.invalid_audio and session.cursor == 0
    assert session._playback_reader is owner
    assert rendered.path.exists()
    session.release()
    assert not rendered.path.exists()


@pytest.mark.parametrize('phase', ['before', 'release', 'close'])
@pytest.mark.parametrize('reason', ['cancel', 'guard'])
def test_completion_checks_authority_before_advancing_cursor(make_session, phase, reason):
    session, _, _ = make_session()
    rendered = session.render_next()
    session.pin_playback()
    def revoke():
        if reason == 'cancel':
            session.cancel.set()
        else:
            def denied():
                raise PermissionError('source revoked')
            session.guard = denied
    if phase == 'before':
        revoke()
    else:
        prepared = Prepared()
        prepared.hooks[phase] = revoke
        session._prepared_playback = prepared
    with pytest.raises((InterruptedError, PermissionError)):
        session.release(completed=True)
    assert session.cursor == 0
    session.release()
    assert session.current is None and not rendered.path.exists()


@pytest.mark.parametrize('phase', ['before', 'release', 'close', 'unlink'])
def test_source_changed_after_pin_never_advances_completed_cursor(make_session, monkeypatch, phase):
    session, _, _ = make_session()
    rendered = session.render_next()
    session.pin_playback()
    revoked = phase == 'before'

    def validate_source():
        if revoked:
            raise PermissionError('The selected source revision was revoked.')

    def revoke():
        nonlocal revoked
        revoked = True

    session.validate_source = validate_source
    if phase in ('release', 'close'):
        prepared = Prepared()
        prepared.hooks[phase] = revoke
        session._prepared_playback = prepared
    elif phase == 'unlink':
        unlink = Path.unlink

        def discard(path, *args, **kwargs):
            result = unlink(path, *args, **kwargs)
            if path == rendered.path:
                revoke()
            return result

        monkeypatch.setattr(Path, 'unlink', discard)
    with pytest.raises(PermissionError, match='source revision'):
        session.release(completed=True)
    assert revoked and session.cursor == 0
    # Revocation must not take away the existing Stop/Close cleanup owner.
    session.release(completed=False)
    assert session.current is None and not rendered.path.exists()


def test_checkpoint_revalidates_source_before_publishing_new_cursor(make_session):
    denied = False

    def validate_source():
        if denied:
            raise PermissionError('The selected source revision was revoked.')

    session, _, _ = make_session(validate_source=validate_source)
    session.checkpoint()
    store = live.SpeechPositionStore(session.root)
    before = store.path.read_bytes()
    session.render_next()
    session.pin_playback()
    session.release(completed=True)

    denied = True
    with pytest.raises(PermissionError, match='source revision'):
        session.checkpoint()
    assert store.path.read_bytes() == before and store.load(session.text)['cursor'] == 0


@pytest.mark.parametrize('revoked', [False, True])
def test_stopped_checkpoint_uses_current_source_authority_without_resuming_work(make_session, revoked):
    state = {'stopped': False, 'revoked': False}
    checks = []

    def validate_source():
        if state['stopped']:
            raise InterruptedError('Reading stopped.')
        checkpoint_source()

    def checkpoint_source():
        checks.append(True)
        if state['revoked']:
            raise PermissionError('The selected source revision was revoked.')

    session, registry, _ = make_session(validate_source=validate_source,
                                       checkpoint_source=checkpoint_source)
    session.checkpoint()
    store = live.SpeechPositionStore(session.root)
    before = store.path.read_bytes()
    rendered = session.render_next()
    session.pin_playback()
    session.release(completed=True)
    state.update(stopped=True, revoked=revoked)
    session.cancel.set()
    calls = len(registry.calls)
    checks.clear()
    if revoked:
        with pytest.raises(PermissionError, match='source revision'):
            session.checkpoint()
        assert store.path.read_bytes() == before
    else:
        session.checkpoint()
        assert store.load(session.text)['cursor'] == rendered.selection.end
    assert checks and len(registry.calls) == calls
    assert session.cancel.is_set() and session.current is None


@pytest.mark.parametrize('phase', ['render', 'pin'])
@pytest.mark.parametrize('completed', [False, True])
def test_release_cannot_race_an_inflight_worker(make_session, phase, completed):
    session, registry, _ = make_session()
    if phase == 'pin':
        session.render_next()
    entered, finish = Event(), Event()
    errors = []
    def barrier():
        entered.set()
        assert finish.wait(5)
    def worker():
        try:
            (session.render_next if phase == 'render' else session.pin_playback)()
        except BaseException as exc:
            errors.append(exc)
    if phase == 'render':
        registry.hooks['voices'] = barrier
    else:
        session.validate_source = barrier
    thread = Thread(target=worker)
    thread.start()
    try:
        assert entered.wait(5)
        with pytest.raises(RuntimeError, match='current speech operation'):
            session.release(completed=completed)
        assert session.cursor == 0
        if phase == 'pin':
            assert session.current.path.exists()
    finally:
        finish.set()
        thread.join(5)
    assert not thread.is_alive() and not errors
    session.validate_source = lambda: None
    session.release(completed=False)
    assert session.cursor == 0 and session.current is None


def test_duplicate_acknowledgement_does_not_advance_a_second_time(make_session):
    session, _, _ = make_session()
    first = session.render_next()
    session.pin_playback()
    session.release(completed=True)
    session.release(completed=True)
    assert session.cursor == first.selection.end
    session.render_next()
    session.release()
    assert session.cursor == first.selection.end


@pytest.mark.parametrize('phase', ['ready', 'source'])
def test_cancelled_ui_handoff_latches_failure(make_session, phase):
    session, _, _ = make_session()
    rendered = session.render_next()
    session.pin_playback()
    if phase == 'ready':
        prepared = Prepared()
        prepared.hooks['ready'] = session.cancel.set
        session._prepared_playback = prepared
    else:
        session.cancel.set()
    with pytest.raises(InterruptedError):
        session.check_playback()
    assert session.invalid_audio and session.cursor == 0
    assert session._playback_reader is not None and rendered.path.exists()
    session.release()
    assert not rendered.path.exists()


@pytest.mark.parametrize('mark', ['\u0301', '\u0300', '\u0308', '\u0483'])
@pytest.mark.parametrize('limit', [32, 64, 1200])
def test_engine_segment_boundary_keeps_combining_mark_with_original_base(make_session, mark, limit):
    text = 'x' * (limit - 1) + 'а' + mark + 'z' * 40
    session, registry, _ = make_session(text, 'uk-UA', limit=limit)
    rendered = session.render_next()
    assert rendered.selection == live.SpeechSelection(0, limit - 1)
    session.pin_playback()
    session.release(completed=True)
    second = session.render_next()
    assert text[second.selection.start:second.selection.end].startswith('а' + mark)
    session.release()


@pytest.mark.parametrize('cancelled', [False, True])
@pytest.mark.parametrize('locale', ['uk-UA', 'sk-SK', 'ja-JP'])
def test_explicit_automatic_language_route_uses_only_declared_voice(make_session, monkeypatch, locale, cancelled):
    language = locale.split('-')[0]
    text = 'Тест без заміни голосу. Second.'
    route = live.SpeechSettings('fixture:other', locale)
    session, registry, _ = make_session(text, language_voices=(route,))
    def classifier(*args):
        if cancelled:
            session.cancel.set()
        return language
    for name in ('detect_language', 'resolve_language'):
        if hasattr(live, name):
            monkeypatch.setattr(live, name, classifier)
    def voices(*, cancelled):
        registry.called('voices')
        return (Voice('fixture:local', 'English', ('en-US',), 'fixture'),
                Voice('fixture:other', 'Explicit route', (locale,), 'fixture'))
    monkeypatch.setattr(registry, 'voices', voices)
    if cancelled:
        with pytest.raises(InterruptedError):
            session.render_next()
        assert registry.calls == [] and session.current is None
    else:
        rendered = session.render_next()
        sent = next(call for call in registry.calls if isinstance(call, tuple))
        assert sent[2]['voice'] == route.voice and sent[2]['language'] == locale
        assert rendered.language == locale and sent[1] == text[:rendered.selection.end]
        session.pin_playback()
        session.release(completed=True)


@pytest.mark.parametrize('limit', [1, 31])
def test_current_engine_small_positive_limits_preserve_exact_cursor(make_session, limit):
    # The shared engine contract accepts every positive bound up to MAX_TEXT.
    # Reader hardening must not restore the older, arbitrary 32-character floor.
    text = 'First sentence with many words. The short tail stays readable.'
    session, registry, broker = make_session(text, limit=limit)
    cursor, spoken = 0, []
    while (rendered := session.render_next()) is not None:
        span = rendered.selection
        assert cursor <= span.start < span.end <= len(text)
        assert not text[cursor:span.start].strip()
        assert span.end - span.start <= limit
        spoken.append(text[span.start:span.end])
        session.pin_playback()
        session.release(completed=True)
        cursor = span.end
        assert session.cursor == cursor and broker.active == 0
    assert session.cursor == len(text)
    assert ''.join(''.join(spoken).split()) == ''.join(text.split())
    assert not list(session.directory.iterdir())
