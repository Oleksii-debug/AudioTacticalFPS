"""Read existing 067 artifacts; never execute the Windows acceptance probe."""
import json
from hashlib import sha256, sha1
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent / 'plan7-final'
COMMIT = '067dc4ce6fbf5a32a96ae34c2bbcb7e034054e7b'
RUN = 48337760872
ARTIFACTS = {
    'en': (148424286870, 16300189789, '6ef6fe427d3ef50b3a1da1a038ffff20dd82b97269c2148f17cd07bd83480f4a'),
    'uk': (148424287640, 16302981308, '560f915a12bd427f3b03af435b7985c633ac60c04a18ff71a3300fa1d6a0be36'),
}


def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO)


def source(path):
    return git('show', COMMIT + ':' + path)


source_cache = {}
proof = {'run': RUN, 'source_commit': COMMIT,
    'source_tree': git('rev-parse', COMMIT + '^{tree}').decode().strip(),
    'review_kind': 'independent primary logs, exact artifact ZIP bytes, raw NVDA event and Git source identity comparison',
    'local_rerun': False, 'languages': {}}
probe = source('carr-library/tests/ui/native_res14_provider_translation_smoke.py')
pin = json.loads(source('carr-library/scripts/nvda-runtime.json'))
for language, (job, artifact, expected_zip) in ARTIFACTS.items():
    path = ROOT / (language + '.zip')
    assert sha256(path.read_bytes()).hexdigest() == expected_zip
    with zipfile.ZipFile(path) as archive:
        report = json.loads(archive.read('result.json'))
        assert report == json.loads((ROOT / ('primary-' + language + '.json')).read_bytes())
        assert archive.read('source-commit.txt').decode('utf-8-sig').strip() == COMMIT
        assert report['source_commit'] == COMMIT and report['source_tree'] == proof['source_tree']
        assert report['probe_sha256'] == sha256(probe).hexdigest()
        assert report['status'] == 'PASS' and report['language'] == language and report['failures'] == []
        assert len(report['checks']) == 225 and len(report['keyboard_events']) == 148
        assert 'failure_confirmation_cleanup' not in report
        assert report['nvda'] == 'GENERATED_TEXT_PASS'
        assert all(report[k] == 'NOT_RUN' for k in ('model_inference', 'language_quality',
            'audio_synthesis', 'physical_keyboard', 'human_listening', 'application_build', 'application_install'))
        loaded = report['source_modules']
        assert len(loaded) == 305
        python_sources = 0
        for module, row in loaded.items():
            name = 'carr-library/' + row['path']
            if row['kind'] == 'namespace-package':
                assert git('cat-file', '-t', COMMIT + ':' + name).strip() == b'tree'
                continue
            assert row['kind'] == 'python-source'
            if name not in source_cache:
                source_cache[name] = source(name)
            raw = source_cache[name]
            assert sha256(raw).hexdigest() == row['sha256'], module
            assert sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == row['git_blob'], module
            python_sources += 1
        portable = json.loads(archive.read('portable.json'))
        assert portable['source_commit'] == COMMIT and portable['owned_family'] == 'SETTLED'
        assert portable['installer_sha256'] == pin['sha256'] and portable['installer_bytes'] == pin['bytes']
        for key in ('version', 'executable_sha256', 'manifest_sha256', 'files', 'total_bytes'):
            assert portable[key] == report['nvda_distribution'][key]
        events = [json.loads(line) for line in archive.read('result-nvda/profile/resonance-speech.jsonl').decode().splitlines()]
        sequences = [row['sequence'] for row in events]
        assert sequences == sorted(set(sequences))
        by_sequence = {row['sequence']: row for row in events}
        identity = report['nvda_identity']
        assert identity == by_sequence[identity['sequence']]
        assert identity['synth'] == 'silence' and identity['nvda_version'] == portable['version']
        assert identity['native_feed']['render_audio_acceptance'] == 'NOT_ESTABLISHED'
        assert all(row['pid'] == identity['pid'] for row in events)
        observer = archive.read('result-nvda/profile/scratchpad/globalPlugins/resonanceAcceptance.py')
        assert all(x not in observer for x in (b'Second selected local translator', b'CONTROLLED LOCAL DERIVATIVE', b'The archive keeps this exact text.'))
        observations = report['nvda_observations']
        assert len(observations) == 4
        for observation in observations:
            assert observation['events']
            for projected in observation['events']:
                raw = by_sequence[projected['sequence']]
                assert {key: raw[key] for key in projected} == projected
                assert raw['kind'] == 'generated_speech' and raw['synth'] == 'silence'
                assert raw['focus']['process_id'] == report['process_id']
            # Exact source spoken_text_contains normalizes native visual-wrap
            # spaces/case only; all original observed rows remain compared above.
            observed = ' '.join(' '.join(row['text'] for row in observation['events']).split()).casefold()
            assert all(' '.join(text.split()).casefold() in observed for text in observation['required'])
        decisions = report['consent_decisions']
        assert [row['accepted'] for row in decisions] == [False, True, False, True]
        for decision in decisions:
            evidence = decision['accessibility_evidence']
            boundary = evidence['boundary']
            assert evidence['source'] == 'owned NVDA generated_speech'
            assert evidence['dialog_hwnd'] == decision['owned_handle'] and evidence['dialog_thread_id'] > 0
            assert evidence['observed_content'] == decision['observed_content']
            assert all(text in evidence['observed_content'] for text in [decision['title'], *decision['required_content']])
            assert decision['button_caption'] == ('&Yes' if decision['accepted'] else '&No')
            for projected in evidence['events']:
                raw = by_sequence[projected['sequence']]
                assert {key: raw[key] for key in projected} == projected
                assert events.index(raw) >= boundary['event_index']
                assert raw['sequence'] > boundary['sequence'] and raw['perf_counter_ns'] > boundary['perf_counter_ns']
                assert raw['pid'] == identity['pid'] and raw['kind'] == 'generated_speech' and raw['synth'] == 'silence'
                assert raw['focus']['process_id'] == report['process_id']
        calls = report['http_calls']
        assert calls['unused_profile'] == []
        assert [(row['method'], row['path']) for row in calls['selected_profile']] == [('GET', '/languages'), ('POST', '/translate')]
        assert all(row['client'] == '127.0.0.1' for row in calls['selected_profile'])
        assert calls['selected_profile'][1]['body'] == {'format': 'text', 'q': 'The archive keeps this exact text.', 'source': 'en', 'target': 'uk'}
        assert report['http_errors'] == [] and all(value == [] for value in report['http_errors_by_profile'].values())
        assert report['task']['ledger']['state'] == 'complete' and report['task']['ledger']['estimate_micros'] == 0
        restored = report['restore']
        assert restored['status'] == 'PASS' and restored['source_detached'] is True
        assert restored['live_profile_authority_transferred'] is False and restored['queued_resume'] == 'REFUSED'
        assert restored['backup_operation'] == 'production service API' and restored['reopen_operation'] == 'native keyboard'
        before, after = restored['export']['before'], restored['export']['after']
        assert set(before) == set(after) and len(before) == 7
        assert [name for name in before if before[name] != after[name]] == ['translation-provenance.json']
        assert restored['export']['provenance_transition'] == {'decoded_receipt_evidence': {'before': ['ledger-bound'], 'after': ['checkpoint-only']}}
        assert restored['original_sha256'] == report['task']['source_sha256'] == before['original.txt']
        for label in ('original_desktop_retirement', 'restored_desktop_retirement'):
            retirement = report[label]
            assert all(retirement[key] is True for key in ('destroyed', 'close_requested', 'frame_closing', 'progress_closed', 'progress_timer_stopped', 'main_loop_running'))
            assert retirement['source_process_id'] == report['process_id'] and retirement['exit_on_frame_delete'] is False
        assert report['nvda_process_stopped'] is True
        proof['languages'][language] = {'status': 'PASS', 'job_id': job, 'artifact_id': artifact,
            'artifact_sha256': expected_zip, 'checks': 225, 'keyboard_events': 148,
            'imported_python_sources_verified': python_sources, 'namespace_packages_verified': len(loaded)-python_sources,
            'raw_nvda_events': len(events), 'nvda_pid': identity['pid'], 'application_pid': report['process_id'],
            'nvda_observations_verified': 4, 'default_no_confirmations': 4,
            'decisions': [False, True, False, True], 'selected_http_calls': 2, 'unused_http_calls': 0,
            'ledger': report['task']['ledger'], 'source_sha256': report['task']['source_sha256'],
            'derivative_sha256': report['task']['derivative_sha256'], 'restored_payloads_unchanged': 6,
            'restored_provenance': restored['export']['provenance_transition'],
            'queued_resume': 'REFUSED', 'both_desktops_retired': True, 'nvda_stopped': True,
            'observer_sha256': sha256(observer).hexdigest()}
proof['probe_sha256'] = sha256(probe).hexdigest()
proof['limits'] = ['Owned Windows keyboard simulation, not physical keyboard.',
    'NVDA generated text with silence synth; no eSpeak/WASAPI audio or listening claim.',
    'Controlled owned local HTTP translation fixture; no real inference, quality or paid-provider claim.',
    'Backup/restore setup uses the production service API; restored reopening uses actual native keyboard.',
    'Exact 067 source only; later changed UI requires its elected successor gate.']
(ROOT / 'verification.json').write_text(json.dumps(proof, ensure_ascii=False, indent=2)+'\n')
print(json.dumps(proof, ensure_ascii=False, indent=2))
