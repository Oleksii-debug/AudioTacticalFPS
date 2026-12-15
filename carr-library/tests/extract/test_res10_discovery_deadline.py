"""A cancelled or expired inventory cannot be returned or start the next stage."""
from types import SimpleNamespace

import pytest

from carr_library.extract import ocr_languages, ocr_runtime, ocr_model_store, managed_ocr


@pytest.mark.parametrize('stage', ['discover', 'bind', 'store', 'available-empty',
                                   'available-nonempty', 'assert', 'select'])
@pytest.mark.parametrize('stop', ['cancel', 'timeout'])
def test_discovery_checks_budget_between_stages(monkeypatch, stage, stop):
    calls = []
    clock = [0.0]
    cancelled = [False]

    def hit(name):
        calls.append(name)
        if name == stage:
            if stop == 'cancel':
                cancelled[0] = True
            else:
                clock[0] = 2.0

    def discover(**kwargs):
        hit('discover')
        return native if managed else None

    def bind(runtime, *args, **kwargs):
        hit('bind')
        return runtime

    def available(profile):
        assert profile == 'best'
        hit('available-nonempty' if nonempty else 'available-empty')
        return ('eng',) if nonempty else ()

    def select(*args, **kwargs):
        hit('select')
        return object()

    def store():
        hit('store')
        return SimpleNamespace(available=available, select=select)

    def wrap(runtime, selection):
        hit('wrap')
        return runtime

    def capture(runtime, option, remaining):
        hit('capture')
        remaining()
        raise AssertionError('No native query should run after the stop')

    managed = stage not in ('discover', 'bind')
    nonempty = stage in ('available-nonempty', 'select')
    native = SimpleNamespace(assert_unchanged=lambda remaining: hit('assert'))
    monkeypatch.setattr(ocr_languages.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(ocr_runtime, 'discover_ocr_runtime', discover)
    monkeypatch.setattr(ocr_runtime, 'bind_model_pack', bind)
    monkeypatch.setattr(ocr_model_store, 'OcrModelStore', store)
    monkeypatch.setattr(managed_ocr, 'ManagedOcrRuntime', wrap)
    monkeypatch.setattr(ocr_languages, '_capture', capture)

    expected = InterruptedError if stop == 'cancel' else TimeoutError
    with pytest.raises(expected):
        ocr_languages.discover_languages(timeout=1, cancelled=lambda: cancelled[0],
                                         model_profile='best' if managed else 'installed')
    assert calls[-1] == stage


@pytest.mark.parametrize('profile', ['installed', 'best'])
def test_discovery_empty_catalog_still_valid_when_budget_remains(monkeypatch, profile):
    checked = []
    native = SimpleNamespace(assert_unchanged=lambda remaining: checked.append(remaining()))
    monkeypatch.setattr(ocr_runtime, 'discover_ocr_runtime',
                        lambda **kwargs: native if profile == 'best' else None)
    monkeypatch.setattr(ocr_runtime, 'bind_model_pack', lambda runtime, *a, **k: runtime)
    monkeypatch.setattr(ocr_model_store, 'OcrModelStore',
                        lambda: SimpleNamespace(available=lambda selected: ()))
    catalog = ocr_languages.discover_languages(model_profile=profile)
    assert catalog.codes == ()
    assert catalog.model_profile == profile
    assert catalog.integrity == ('verified_managed_profile' if profile == 'best' else 'unavailable')
    assert len(checked) == (1 if profile == 'best' else 0)
