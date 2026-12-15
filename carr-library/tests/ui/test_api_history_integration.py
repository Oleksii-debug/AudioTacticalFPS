"""Completed requests remain usable when the separate history volume fails."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest

from carr_library.provider_history import ProviderHistory
from carr_library.providers import ProviderProfile, ProviderRequest
from carr_library.ui.api_connections import ConnectionsController, ProviderHistorySaveError, provider_history_notice
from carr_library.ui.api_connection_labels import UK


@pytest.mark.parametrize('failure', ['retain', 'mark', 'none'])
def test_completed_selected_output_survives_history_failure_without_second_call(tmp_path, monkeypatch, failure):
    root = tmp_path / 'private'
    root.mkdir()
    raw = b'{"choices":[{"message":{"content":"Retained public synthetic result"}}]}'
    class Transport:
        calls = 0
        def post(self, *args, **kwargs):
            self.calls += 1
            return raw
    transport = Transport()
    controller = ConnectionsController(root, transport=transport)
    profile = ProviderProfile('local', 'Exact account', 'openai-compatible',
        'http://127.0.0.1:19091/v1', 'exact-model', ('llm',), local=True)
    controller.store.save(profile)
    if failure != 'none':
        def fail(*args, **kwargs):
            raise OSError('synthetic unavailable private history volume')
        monkeypatch.setattr(ProviderHistory, 'retain_response' if failure == 'retain' else 'mark_published', fail)
    output = tmp_path / 'reviewed-result.txt'
    def perform():
        return controller.run(profile, ProviderRequest('llm', 'Exact reviewed synthetic input'), output,
                              approved=True, estimate_micros=0,
                              task_policy=controller.preferences.task('llm', override=profile, mode='LOCAL_ONLY')[1])
    if failure == 'none':
        receipt = perform()
        rows = ProviderHistory(root).records()
        assert len(rows) == 1 and rows[0]['state'] == 'complete'
        assert rows[0]['published'] == str(output)
        assert ProviderHistory(root).artifact(receipt['operation']) == output.read_bytes()
    else:
        with pytest.raises(ProviderHistorySaveError) as caught:
            perform()
        error = caught.value
        assert error.output == str(output) and error.operation
        assert 'was saved' in str(error) and 'Do not repeat' in str(error)
        localized = provider_history_notice(error, lambda key, **values: UK.get(key, key).format(**values))
        assert 'збережено' in localized and str(output) in localized and 'Не повторюйте' in localized
        if failure == 'retain':
            assert Path(error.recovery_path).read_bytes() == raw
        else:
            assert ProviderHistory(root).artifact(error.operation) == output.read_bytes()
    assert transport.calls == 1 and output.read_text() == 'Retained public synthetic result'
    with closing(sqlite3.connect(root / 'api-operations.sqlite')) as db:
        assert db.execute('SELECT state,estimate_micros FROM operation').fetchall() == [('complete', 0)]
