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
