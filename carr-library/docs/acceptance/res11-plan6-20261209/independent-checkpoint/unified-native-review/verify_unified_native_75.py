"""Read-only qualification of the actual unified 13-speech candidate."""
from collections import Counter
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import tarfile
import zipfile

ROOT = Path(__file__).parent
REPO = ROOT.parent / 'repository'
HEAD = '75d16b4b60802ec6ea1677b7e7f8aceea1c0963e'
FINAL = HEAD
RUN = 48321914949
METADATA = json.loads((ROOT / 'native75-artifact-metadata.json').read_text())
ARTIFACTS = {row['language']: (row['artifact_id'], row['job_id'], row['archive_sha256']) for row in METADATA}
assert set(ARTIFACTS) == {'en', 'uk'}
SPEECH = {'dialog and search input', 'selected source library', 'unchecked source state',
    'checked source state', 'source result identity', 'read-only details name',
    'exact quotation in native details', 'original context window',
    'source-page continuation', 'original English and Ukrainian source text', 'result after context dismissal',
    'result after copying source', 'original unsaved research note'}


def archive(ref):
    data = subprocess.check_output(['git', 'archive', ref, 'carr-library/src',
        'carr-library/bootstrap', 'carr-library/tests/ui', 'carr-library/scripts',
        '.github/workflows', '.github/scripts'], cwd=REPO)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        return {member.name: tar.extractfile(member).read()
                for member in tar.getmembers() if member.isfile()}


tested, final = archive(HEAD), archive(FINAL)
results, module_maps = [], []
for language, (artifact_id, job_id, digest) in ARTIFACTS.items():
    path = ROOT / (language + '-' + str(RUN) + '.zip')
    assert sha256(path.read_bytes()).hexdigest() == digest
    with zipfile.ZipFile(path) as z:
        def obj(name):
            return json.loads(z.read(name).decode('utf-8-sig'))
        prefix = 'research-' + language + '/'
        raw_result = z.read(prefix + 'result.json')
        report = json.loads(raw_result)
        contracts, outcomes = obj('source-contracts.json'), obj('outcomes.json')
        assert z.read('tested-commit.txt').decode('utf-8-sig').strip() == HEAD
        assert z.read('source-tree.txt').decode('utf-8-sig').strip() == '0df488029401030c486d7b8987610c010e8b9d7c'
        assert report['source_commit'] == HEAD and report['status'] == 'PASS' and not report['failures']
        assert report['ui_language'] == language and report['mode'] == 'source'
        assert report['application_installed'] is False and report['source_uninstalled_required'] is True
        assert report['owned_source_contract'] is True
        assert report['requested_synth'] == report['nvda']['synth'] == report['speech_output'] == 'espeak'
        baseline = json.loads((ROOT / (language + '-44a-result.json')).read_text())
        assert Counter(baseline['checks']) <= Counter(report['checks'])
        baseline642 = json.loads((ROOT / (language + '-642-result.json')).read_text())
        assert Counter(baseline642['checks']) <= Counter(report['checks'])
        assert set(baseline642['product_module_sha256']) <= set(report['product_module_sha256'])
        assert report['journey'] == 'research'
        assert 'native keyboard reaches the enabled next source page' in report['checks']
        assert contracts['tests'] == 452
        for diagnostic_path, expected_sha in contracts['diagnostic_inputs_sha256'].items():
            assert sha256(tested[diagnostic_path]).hexdigest() == expected_sha
        assert all(contracts[k] == 0 for k in ('failures', 'errors', 'skipped', 'expected_failures', 'unexpected_successes'))
        assert all(outcomes[k] == 'success' for k in ('source_identity', 'dependency_runtime',
            'source_contracts', 'native_devcon_contracts', 'actual_restored_research_nvda',
            'signed_prerequisites', 'owned_audio_cleanup'))
        assert all(outcomes[k] == 'NOT_RUN' for k in ('application_build', 'application_install',
            'installed_application_nvda', 'manual_nvda', 'physical_keyboard', 'physical_hearing', 'language_quality'))
        pages = report['source_search_pages']
        assert [p['results'] for p in pages] == [0, 1]
        assert [p['next_enabled'] for p in pages] == [True, False]
        assert all(not p['working'] and p['operation'] != p['previous_operation'] for p in pages)
        assert pages[1]['previous_operation'] == pages[0]['operation']
        assert report['native_source_search'] == dict(empty_first_page=True, first_page_results=0,
            native_next_page_key='Alt+P', result_count=1, result_focus=True, shared_deadline_seconds=20)
        keys = report['keyboard_events']
        enter = next(i for i, row in enumerate(keys) if row == {'key': 13, 'modifiers': 0})
        continuation = next(i for i in range(enter + 1, len(keys)) if keys[i] == {'key': 80, 'modifiers': 1})
        reverse_tabs = keys[enter + 1:continuation]
        assert 1 <= len(reverse_tabs) <= 24
        assert all(key == {'key': 9, 'modifiers': 4} for key in reverse_tabs)
        restored = report['restored_library']
        assert restored['status'] == restored['native_postcheck'] == 'PASS'
        assert restored['editions'] == restored['originals'] == 520 and restored['sqlite_integrity'] == 'ok'
        assert all(restored[k] is True for k in ('original_root_removed', 'source_hashes_equal',
            'archive_unchanged', 'evidence_equal', 'result_equal', 'distinct_ephemeral_refs', 'context_equal', 'copy_equal'))
        quote = 'Railway libraries support academic research.'
        assert report['clipboard'] == dict(expected_text=quote, actual_text=quote, data_loaded=True)
        for key, relative in [('probe_sha256', 'tests/ui/native_nvda_research_smoke.py'),
                              ('owned_support_sha256', 'scripts/windows_nvda_reader_smoke.py'),
                              ('observer_sha256', 'tests/ui/nvda_capture_plugin.py')]:
            assert report[key] == sha256(tested['carr-library/' + relative]).hexdigest()
        transcript = z.read(prefix + 'profile/resonance-speech.jsonl')
        assert sha256(transcript).hexdigest() == report['transcript_sha256']
        events = [json.loads(row) for row in transcript.decode().splitlines()]
        by_sequence = {row['sequence']: row for row in events}
        assert len(by_sequence) == len(events)
        assert {a['name'] for a in report['speech_assertions']} == SPEECH
        assert 'source-page continuation' in SPEECH
        continuation_assertion, = [a for a in report['speech_assertions'] if a['name'] == 'source-page continuation']
        assert continuation_assertion['required_text'] == ['Next source page' if language == 'en' else 'Наступна сторінка джерел']
        assert any(by_sequence[seq].get('focus', {}).get('role') == 'BUTTON'
                   and continuation_assertion['required_text'][0].casefold() in by_sequence[seq]['text'].casefold()
                   for seq in continuation_assertion['sequences'])
        for assertion in report['speech_assertions']:
            rows = [by_sequence[seq] for seq in assertion['sequences']]
            assert rows and all(row['kind'] == 'synth_speech' and row['pid'] == report['nvda']['pid']
                and row['synth'] == 'espeak' and row.get('focus', {}).get('process_id') == report['product_pid'] for row in rows)
            assert [row['text'] for row in rows] == assertion['actual_text']
            joined = ' '.join(assertion['actual_text']).casefold()
            assert all(part.casefold() in joined for part in assertion['required_text'])
        runtime = report['owned_source_runtime']
        assert str(runtime['run_id']) == str(RUN) and str(runtime['run_attempt']) == '1'
        assert runtime['source_commit'] == HEAD
        endpoint = runtime['render_capture']['endpoint']
        assert report['selected_render_endpoint'] == endpoint
        assert endpoint['adapter_instance_id'] == runtime['audio_endpoint']['device_ids'][0]
        audio = report['loopback_render_audio']
        assert audio['status'] == audio['binding_status'] == 'PASS'
        assert audio['backend'] == 'wasapi-loopback' and audio['actual_native'] == 'WASAPI_CAPTURED'
        assert audio['selected_endpoint'] == audio['binding_before'] == audio['binding_after'] == endpoint
        assert audio['cleanup'] == 'OWNED_RESOURCES_CLOSED' and audio['ended_by'] == 'owner_stop'
        assert audio['capture_error'] is None and not audio['capture_errors']
        assert audio['signal_packets'] >= 10 and audio['nonzero_samples'] > 0
        assert audio['packet_count'] == len(audio['packets']) >= 10
        assert audio['physical_hearing'] == 'NOT_RUN' and audio['speaker_or_process_identity'] == 'NOT_ESTABLISHED'
        for name, value in audio['source_helper_sha256'].items():
            assert sha256(tested['carr-library/scripts/' + name]).hexdigest() == value
        wave = z.read(prefix + 'synthetic-research-output.wav')
        assert len(wave) == audio['wav_bytes'] and sha256(wave).hexdigest() == audio['wav_sha256']
        assert report['nvda']['configured_output_device'] == endpoint['endpoint_id']
        assert events[-1]['configured_output_device'] == endpoint['endpoint_id']
        shutdown = report['nvda_shutdown']
        assert shutdown['status'] == 'PASS' and shutdown['forced_termination'] is False
        assert shutdown['owned_pid'] == report['nvda']['pid'] and shutdown['exit_code'] == 0
        module_map = []
        for name, expected in report['product_module_sha256'].items():
            parts = name.split('.')
            root = 'carr-library/bootstrap' if parts[0] == 'bootstrap' else 'carr-library/src/carr_library'
            stem = root + ('/' + '/'.join(parts[1:]) if len(parts) > 1 else '')
            module_path = stem + '/__init__.py' if stem + '/__init__.py' in tested else stem + '.py'
            assert sha256(tested[module_path]).hexdigest() == expected
            module_map.append(dict(module=name, path=module_path, tested_sha256=expected,
                final_sha256=sha256(final[module_path]).hexdigest(), identical=tested[module_path] == final[module_path]))
        assert len(module_map) == 288 and sum(row['identical'] for row in module_map) == 288
        assert [row['module'] for row in module_map if not row['identical']] == []
        module_maps.append(module_map)
        (ROOT / (language + '-75-result.json')).write_bytes(raw_result)
        results.append(dict(language=language, artifact_id=artifact_id, job_id=job_id,
            archive_sha256=digest, result_sha256=sha256(raw_result).hexdigest(),
            transcript_sha256=report['transcript_sha256'], wav_sha256=audio['wav_sha256'],
            wav_bytes=len(wave), source_cases=452, native_checkpoints=len(report['checks']), speech_assertions=13,
            native_reverse_tabs=len(reverse_tabs), all_original47_checkpoints_retained=True,
            all_qualified642_checkpoints_retained=True,
            continuation_speech='QUALIFIED_NATIVE_BUTTON_SPEECH', loaded_modules=288,
            native_source_search=report['native_source_search'], pages=pages,
            signal_packets=audio['signal_packets'], nonzero_samples=audio['nonzero_samples'],
            independent_receipt_check='PASS_FOR_THIRTEEN_SPEECH_SCOPE'))
assert module_maps[0] == module_maps[1]
terminal = json.loads((ROOT/'native75-terminal-api.json').read_text())
assert terminal['run']['id'] == RUN and terminal['run']['head_sha'] == HEAD
assert terminal['run']['status'] == 'completed' and terminal['run']['conclusion'] == 'success'
assert len(terminal['jobs']) == 2 and all(job['status'] == 'completed' and job['conclusion'] == 'success' for job in terminal['jobs'])
review = dict(schema=1, verdict='QUALIFIED_NATIVE_RESTORED_RESEARCH_WITH_CONTINUATION_SPEECH',
    pr=3649, tested_head=HEAD, tested_tree='22308ad39ad47cfef51499e3c66f0dbf9ba75c2e',
    runtime_tree='0df488029401030c486d7b8987610c010e8b9d7c', run_id=RUN, run_conclusion='success', primary=results,
    terminal_api_observation=terminal,
    primary_logs_normalization='CRLF/CR normalized to LF when saving decoded GitHub job logs',
    primary_log_sha256={lang: sha256((ROOT / (lang + '-75-primary.log')).read_bytes()).hexdigest() for lang in ('en', 'uk')},
    source_identity=json.loads((ROOT/'published-75-source-identity.json').read_text()),
    source_probe_sha256=sha256(tested['carr-library/tests/ui/native_nvda_research_smoke.py']).hexdigest(),
    speech_assertions=sorted(SPEECH), loaded_module_comparison=module_maps[0],
    bounds=dict(shared_search_seconds=20, individual_speech_seconds=12,
        reverse_tab_wait_seconds=2, maximum_native_reverse_tabs=24, whole_journey_seconds=180),
    source_continuation='Actual native keyboard focus and MSAA caption speech precede the same Alt+P route; all steps share the original remaining search budget.',
    retained_baseline='44a primary47 checkpoints are retained per locale. All 53 qualified642 checks are retained; all13 assertions are independently measured on exact75 source after receiver reconciliation.',
    boundaries=['Source application and synthetic520 TXT corpus on actual hosted NVDA/eSpeak/WASAPI.',
        'No application build/install, manual NVDA, physical keyboard/hearing, OCR route or language-quality acceptance.',
        'No whole Plan6 acceptance or inferred receiver merge.'])
(ROOT/'unified-native-75-review.json').write_text(json.dumps(review,indent=2,ensure_ascii=False)+'\n')
print(json.dumps(dict(verdict=review['verdict'], run=RUN, primary=results,
    receipt=str(ROOT/'unified-native-75-review.json')),indent=2,ensure_ascii=False))
