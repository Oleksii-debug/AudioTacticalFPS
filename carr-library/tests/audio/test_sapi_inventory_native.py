"""Explicit Windows-only qualification of real installed SAPI voice inventory.

Run only in the Windows source/installed qualification steps. The first request
uses the ordinary engine. The second injects only a primary-transport timeout;
its fallback still starts the real isolated COM worker and validates its reply.
No voice catalogue, worker response, synthesis or elapsed time is fabricated.
"""
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sys
from time import monotonic
import traceback

from carr_library.audio import engines


def test_real_sapi_catalog_remains_available_through_native_fallback(monkeypatch):
    report = {
        'schema': 'sapi5-real-inventory/1', 'status': 'FAIL',
        'source_commit': os.environ['EXPECTED_SOURCE'],
        'phase': os.environ['SAPI_NATIVE_PHASE'],
        'python': sys.version, 'platform': platform.platform(),
        'engine_path': str(Path(engines.__file__).resolve()),
        'engine_sha256': sha256(Path(engines.__file__).read_bytes()).hexdigest(),
        'speech_synthesis': 'NOT_RUN', 'nvda': 'NOT_RUN',
        'physical_keyboard': 'NOT_RUN', 'physical_listening': 'NOT_RUN',
        'controlled_fault': 'Only the second engine primary call raises TimeoutError.',
        'cases': [],
    }
    destination = Path(os.environ['SAPI_NATIVE_RECEIPT'])
    try:
        assert os.name == 'nt', 'This required inventory probe must run on actual Windows.'
        assert report['phase'] in ('source', 'installed')
        real_ids = []
        for scenario in ('ordinary', 'primary-timeout-real-native-fallback'):
            engine = engines.SAPI5Engine()
            assert engine.timeout == 300 and engine.inventory_timeout == 10
            primary_calls = []
            if scenario != 'ordinary':
                def unavailable(request, *, cancelled=lambda: False):
                    assert request == {'operation': 'voices'} and not cancelled()
                    primary_calls.append(dict(request))
                    raise TimeoutError('Controlled primary inventory timeout.')
                monkeypatch.setattr(engine, '_call', unavailable)
            started = monotonic()
            voices = engine.voices()
            row = {'case': scenario, 'elapsed_seconds': monotonic() - started,
                   'uses_native_worker': engine._use_native,
                   'inventory_timeout_seconds': engine.inventory_timeout,
                   'synthesis_timeout_seconds': engine.timeout,
                   'voices': [asdict(voice) for voice in voices],
                   'controlled_primary_calls': primary_calls}
            report['cases'].append(row)
            assert voices, 'A settled empty or unavailable SAPI route cannot qualify.'
            ids = {voice.id for voice in voices}
            assert len(ids) == len(voices) and 'sapi5:default' not in ids
            assert set(engine._records) == ids
            assert all(voice.available and voice.engine == 'sapi5'
                       and voice.name and voice.languages for voice in voices)
            if scenario != 'ordinary':
                assert primary_calls == [{'operation': 'voices'}]
                assert engine._use_native is True
                assert all(voice.revision == 'native-comtypes/1' for voice in voices)
                assert all(record.get('native_token') for record in engine._records.values())
            real_ids.append(ids)
        common = real_ids[0] & real_ids[1]
        report['common_canonical_voice_ids'] = sorted(common)
        assert common, 'Fallback must retain at least one actual ordinary voice identity.'
        report['status'] = 'PASS'
    except BaseException:
        report['failure'] = traceback.format_exc()
        raise
    finally:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
