"""The ordinary Test action reviews a real bounded operation before dispatch."""
from hashlib import sha256

import pytest

from carr_library.provider_history import ProviderHistory
from carr_library.providers import ProviderProfile
from carr_library.ui.provider_request_input import TEST_TEXT
from tests.ui.test_api_connections_locale import settings


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('approved', [False, True])
def test_text_connection_test_reviews_exact_synthetic_bytes_and_retains_one_response(settings, language, approved):
    profile = ProviderProfile('local-test', 'Owned test account', 'openai-compatible',
        'http://127.0.0.1:8123/v1', 'owned-fixture', ('llm',), local=True)
    def inspect(view):
        assert not view.transport.calls and not view.controller.preferences.path.exists()
        view.click('Test connection' if language == 'en' else 'Перевірити підключення')
        assert len(view.questions) == 1
        notice, _, flags, owner = view.questions[0]
        assert flags & view.wx.NO_DEFAULT and owner is view.dialog
        assert TEST_TEXT in notice and sha256(TEST_TEXT.encode()).hexdigest() in notice
        assert ('може бути платною' if language == 'uk' else 'may incur a charge') in notice
        assert not any(row[1] == ('Дані завдання' if language == 'uk' else 'Task data')
                       for row in view.forms)
        assert not view.controller.preferences.path.exists()
        if approved:
            call, = view.transport.calls
            assert call[0] == profile and call[1] == '/chat/completions'
            assert call[2]['messages'][0]['content'] == TEST_TEXT and not call[3]
            history = ProviderHistory(view.controller.root)
            record, = history.records()
            assert record['state'] == 'complete' and record['context']['request']['data_sha256'] == sha256(TEST_TEXT.encode()).hexdigest()
            assert history.artifact(record['context']['operation']) == view.output.read_bytes()
        else:
            assert not view.transport.calls and not view.frame.jobs and not view.output.exists()
            assert not (view.controller.root / 'api-operations.sqlite').exists()
    settings(language, inspect, profile=profile, choices=(0,), answers=('0',), approved=approved)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('provider,capability', [('openai-compatible', 'ocr'), ('openai-compatible', 'transcription')])
def test_binary_connection_test_requires_explicit_review_before_selecting_private_input(settings, language, provider, capability):
    profile = ProviderProfile('typed-test', 'Owned typed account', provider,
        'http://127.0.0.1:8123/v1', 'owned-fixture', (capability,), local=True)
    def inspect(view):
        view.click('Test connection' if language == 'en' else 'Перевірити підключення')
        assert len(view.questions) == 1 and view.questions[0][2] & view.wx.NO_DEFAULT
        assert not any(row[0] == 'file' for row in view.forms)
        assert not view.transport.calls and not view.frame.jobs
        assert not (view.controller.root / 'api-operations.sqlite').exists()
    settings(language, inspect, profile=profile, choices=(0,), approved=False)
