"""Synthetic local classifier startup contracts; no real LangID inference."""
import builtins
import sys
from types import ModuleType, SimpleNamespace

import pytest
from carr_library.reader import language_routing as routing

SAMPLE = 'Українське озвучення: за́мок, замо́к. New York 42.'


@pytest.fixture(autouse=True)
def reset_ranker():
    routing._ranker.cache_clear()
    yield
    routing._ranker.cache_clear()


def install(monkeypatch, factory):
    package = ModuleType('langid')
    package.__path__ = []
    module = ModuleType('langid.langid')
    module.LanguageIdentifier = SimpleNamespace(from_modelstring=factory)
    module.model = object()
    monkeypatch.setitem(sys.modules, 'langid', package)
    monkeypatch.setitem(sys.modules, 'langid.langid', module)
    return module.model


def fail_with(error):
    def fail(_):
        raise error
    return fail


@pytest.mark.parametrize('error', [OSError('private/model/path'), RuntimeError('native ABI'),
                                  ValueError('bad model'), TypeError('unexpected format'),
                                  ImportError('backend dependency'), MemoryError('allocation')])
def test_model_initialization_failure_stops_route(monkeypatch, error):
    install(monkeypatch, fail_with(error))
    with pytest.raises(ValueError, match='could not initialize.*explicitly selected voice') as exc:
        routing.resolve_language(SAMPLE, 'en-US', {'uk': object()})
    assert exc.value.__cause__ is error
    assert routing._ranker.cache_info().currsize == 0


@pytest.mark.parametrize('error', [OSError('DLL'), RuntimeError('ABI'), ValueError('broken dependency')])
def test_component_import_failure_stops_route(monkeypatch, error):
    original = builtins.__import__
    def fake_import(name, *args, **kwargs):
        if name == 'langid.langid':
            raise error
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', fake_import)
    with pytest.raises(ValueError, match='could not initialize.*explicitly selected voice') as exc:
        routing.detect_language(SAMPLE)
    assert exc.value.__cause__ is error


@pytest.mark.parametrize('model_result', [None, object(), SimpleNamespace(rank=None), SimpleNamespace(rank=42)])
def test_broken_rank_binding_not_cached(monkeypatch, model_result):
    install(monkeypatch, lambda _: model_result)
    with pytest.raises(ValueError, match='could not initialize.*explicitly selected voice'):
        routing.detect_language(SAMPLE)
    assert routing._ranker.cache_info().currsize == 0


def test_missing_component_preserves_specific_status(monkeypatch):
    original = builtins.__import__
    error = ModuleNotFoundError('langid')
    def fake_import(name, *args, **kwargs):
        if name == 'langid.langid':
            raise error
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', fake_import)
    with pytest.raises(ValueError, match='needs the local LangID component') as exc:
        routing.detect_language(SAMPLE)
    assert exc.value.__cause__ is error


def test_successful_retry_after_broken_binding(monkeypatch):
    attempts = []
    def factory(model):
        attempts.append(model)
        if len(attempts) == 1:
            return SimpleNamespace(rank=None)
        return SimpleNamespace(rank=lambda text: [('uk', -1.), ('en', -21.)])
    model = install(monkeypatch, factory)
    with pytest.raises(ValueError):
        routing.detect_language(SAMPLE)
    assert routing.resolve_language(SAMPLE, 'en-US', {'uk': object()}) == 'uk'
    assert routing.resolve_language(SAMPLE, 'uk-UA', {}) is None
    assert attempts == [model, model]


def test_short_sample_does_not_initialize(monkeypatch):
    install(monkeypatch, lambda _: pytest.fail('unexpected initialization'))
    assert routing.detect_language('за́мок 42') is None


def test_process_control_exception_not_swallowed(monkeypatch):
    install(monkeypatch, fail_with(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        routing.detect_language(SAMPLE)


@pytest.mark.parametrize('error', [RuntimeError('backend state'), OSError('native state'),
                                  ValueError('invalid model state'), MemoryError('allocation')])
def test_failed_rank_instance_evicted_and_next_request_recovers(monkeypatch, error):
    attempts, calls = [], []
    def factory(model):
        attempts.append(model)
        instance = len(attempts)
        def rank(text):
            calls.append((instance, text))
            if instance == 1:
                raise error
            return [('uk', -1.), ('en', -21.)]
        return SimpleNamespace(rank=rank)
    install(monkeypatch, factory)
    with pytest.raises(ValueError, match='could not analyze.*explicitly selected voice') as exc:
        routing.resolve_language(SAMPLE, 'en-US', {'uk': object()})
    assert exc.value.__cause__ is error
    assert len(attempts) == 1  # no hidden retry in a reading request
    assert routing._ranker.cache_info().currsize == 0
    assert routing.resolve_language(SAMPLE, 'en-US', {'uk': object()}) == 'uk'
    assert routing.resolve_language(SAMPLE, 'uk-UA', {}) is None
    assert len(attempts) == 2
    assert calls == [(1, SAMPLE), (2, SAMPLE), (2, SAMPLE)]
    assert routing._ranker.cache_info().currsize == 1


def test_unassigned_route_does_not_evict_healthy_classifier(monkeypatch):
    attempts = []
    def factory(model):
        attempts.append(model)
        return SimpleNamespace(rank=lambda text: [('uk', -1.), ('en', -21.)])
    install(monkeypatch, factory)
    with pytest.raises(ValueError, match='No automatic reading voice'):
        routing.resolve_language(SAMPLE, 'en-US', {})
    assert routing.resolve_language(SAMPLE, 'en-US', {'uk': object()}) == 'uk'
    assert len(attempts) == 1


def test_rank_process_control_exception_not_swallowed(monkeypatch):
    def rank(text):
        raise KeyboardInterrupt()
    install(monkeypatch, lambda model: SimpleNamespace(rank=rank))
    with pytest.raises(KeyboardInterrupt):
        routing.detect_language(SAMPLE)


@pytest.mark.parametrize('bad', [None, [], [('uk', -1.), ('uk', -21.)],
    [('uk', -1.), ('en', -21.), ('de', -2.)],
    [('uk', float('nan')), ('en', -21.)],
    [('uk', -1.), ('en', -21.), ('de', True)]])
def test_invalid_rank_instance_evicted_and_next_request_recovers(monkeypatch, bad):
    attempts, calls = [], []
    def factory(model):
        attempts.append(model)
        instance = len(attempts)
        def rank(text):
            calls.append((instance, text))
            return bad if instance == 1 else [('uk', -1.), ('en', -21.)]
        return SimpleNamespace(rank=rank)
    install(monkeypatch, factory)
    with pytest.raises(ValueError, match='invalid ranking.*explicitly selected voice'):
        routing.resolve_language(SAMPLE, 'en-US', {'uk': object()})
    assert len(attempts) == 1  # no retry in the failed request
    assert routing._ranker.cache_info().currsize == 0
    assert routing.resolve_language(SAMPLE, 'en-US', {'uk': object()}) == 'uk'
    assert routing.resolve_language(SAMPLE, 'uk-UA', {}) is None
    assert len(attempts) == 2
    assert calls == [(1, SAMPLE), (2, SAMPLE), (2, SAMPLE)]
    assert routing._ranker.cache_info().currsize == 1


def test_valid_ambiguous_rank_retains_healthy_instance(monkeypatch):
    attempts = []
    def factory(model):
        attempts.append(model)
        return SimpleNamespace(rank=lambda text: [('uk', -1.), ('en', -2.)])
    install(monkeypatch, factory)
    assert routing.resolve_language(SAMPLE, 'en-US', {}) is None
    assert routing.resolve_language(SAMPLE, 'uk-UA', {}) is None
    assert len(attempts) == 1
    assert routing._ranker.cache_info().currsize == 1


def test_persistent_malformed_rank_does_not_retry_in_same_request(monkeypatch):
    attempts = []
    def factory(model):
        attempts.append(model)
        return SimpleNamespace(rank=lambda text: [])
    install(monkeypatch, factory)
    for count in (1, 2):
        with pytest.raises(ValueError, match='invalid ranking'):
            routing.detect_language(SAMPLE)
        assert len(attempts) == count
        assert routing._ranker.cache_info().currsize == 0


def missing_legacy(monkeypatch, name='langid'):
    original = builtins.__import__
    error = ModuleNotFoundError('missing classifier dependency', name=name)
    def fake_import(module, *args, **kwargs):
        if module == 'langid.langid':
            raise error
        return original(module, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', fake_import)
    return error


def test_full_fallback_used_only_when_legacy_absent(monkeypatch):
    from carr_library.extract import language_detection as lid
    missing_legacy(monkeypatch)
    calls = []
    def factory():
        calls.append('new')
        return lambda text: [('uk', -1.), ('en', -21.)]
    monkeypatch.setattr(lid, 'reader_raw_ranker', factory)
    assert routing.resolve_language(SAMPLE, 'en-US', {'uk': object()}) == 'uk'
    assert routing.resolve_language(SAMPLE, 'uk-UA', {}) is None
    assert calls == ['new']


@pytest.mark.parametrize('name', ['numpy', 'langid.langid'])
def test_broken_legacy_import_never_falls_back(monkeypatch, name):
    from carr_library.extract import language_detection as lid
    error = missing_legacy(monkeypatch, name)
    monkeypatch.setattr(lid, 'reader_raw_ranker', lambda: pytest.fail('unexpected fallback'))
    with pytest.raises(ValueError, match='could not initialize') as exc:
        routing.detect_language(SAMPLE)
    assert exc.value.__cause__ is error


def test_missing_both_classifiers_preserves_explicit_voice_status(monkeypatch):
    from importlib.metadata import PackageNotFoundError
    from carr_library.extract import language_detection as lid
    missing_legacy(monkeypatch)
    def absent():
        raise lid.DetectorUnavailable('unavailable') from PackageNotFoundError('py3langid')
    monkeypatch.setattr(lid, 'reader_raw_ranker', absent)
    with pytest.raises(ValueError, match='needs the local LangID component.*explicitly selected voice'):
        routing.detect_language(SAMPLE)
    assert routing._ranker.cache_info().currsize == 0


@pytest.mark.parametrize('failure', [RuntimeError('ABI'), ValueError('pin mismatch'), OSError('asset')])
def test_broken_full_fallback_preserves_initialization_status(monkeypatch, failure):
    from carr_library.extract import language_detection as lid
    missing_legacy(monkeypatch)
    def broken():
        raise failure
    monkeypatch.setattr(lid, 'reader_raw_ranker', broken)
    with pytest.raises(ValueError, match='could not initialize.*explicitly selected voice') as exc:
        routing.detect_language(SAMPLE)
    assert exc.value.__cause__ is failure
    assert routing._ranker.cache_info().currsize == 0


def test_full_fallback_reconstructed_after_failed_ranking(monkeypatch):
    from carr_library.extract import language_detection as lid
    missing_legacy(monkeypatch)
    attempts = []
    def factory():
        attempts.append(1)
        if len(attempts) == 1:
            return lambda text: []
        return lambda text: [('uk', -1.), ('en', -21.)]
    monkeypatch.setattr(lid, 'reader_raw_ranker', factory)
    with pytest.raises(ValueError, match='invalid ranking'):
        routing.detect_language(SAMPLE)
    assert attempts == [1]
    assert routing.detect_language(SAMPLE) == 'uk'
    assert attempts == [1, 1]


def test_raw_loader_reuses_pins_but_not_ocr_classifier_instance(monkeypatch):
    from carr_library.extract import language_detection as lid
    events = []
    def verify(remaining):
        remaining()
        events.append('verified')
        return {}, {'model': b'pinned'}
    def construct(captured, *, norm_probs):
        assert captured == (('model', b'pinned'),)
        assert norm_probs is False
        events.append('raw')
        return SimpleNamespace(rank=lambda text: [('uk', -1.), ('en', -21.)])
    monkeypatch.setattr(lid, '_verified', verify)
    monkeypatch.setattr(lid, '_construct_identifier', construct)
    monkeypatch.setattr(lid, '_loaded_identifier', lambda *args: pytest.fail('OCR cache used'))
    a, b = lid.reader_raw_ranker(), lid.reader_raw_ranker()
    assert a is not b
    assert events == ['verified', 'raw', 'verified'] * 2
