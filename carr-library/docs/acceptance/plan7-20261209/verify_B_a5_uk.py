import hashlib
import json
import re
import subprocess
import zipfile
from pathlib import Path

base = Path('/workspace/scratch/7e8cb88debf3')
repo = base / 'resonance'
head = 'a5d3ada526df9b6403d79a752c354e371e3414e3'
data = (base / 'retained-graph-evidence/elected-merge-native-uk-a5d3ada.zip').read_bytes()
assert len(data) == 8346983
assert hashlib.sha256(data).hexdigest() == '5b7f27aa0b948323fd3ed64c1a4644209835159bb2bd308b4ac576ef290e257f'
z = zipfile.ZipFile(base / 'retained-graph-evidence/elected-merge-native-uk-a5d3ada.zip')
assert z.testzip() is None
r = json.loads(z.read('scenario/result.json'))
m = r['merge_journey']
stage = r['native_journeys']['merge']
a = stage['loopback_render_audio']
transcript = z.read('scenario/profile/resonance-speech.jsonl')
events = [json.loads(line) for line in transcript.splitlines() if line.strip()]
assert r['status'] == m['status'] == stage['status'] == 'PASS' and not r['failures']
assert r['source_commit'] == z.read('tested-commit.txt').decode().strip() == head
tree = z.read('source-tree.txt').decode().strip()
assert tree == subprocess.check_output(['git', 'rev-parse', head + ':carr-library/src'], cwd=repo, stderr=subprocess.PIPE).decode().strip()
assert hashlib.sha256(transcript).hexdigest() == r['transcript_sha256']
assert len(events) == r['transcript_records']
assert len(m['menus']) == 4 and len(m['directories']) == 8 and len(m['speech_assertions']) == 9
assert len(m['explicit_decisions']) == 2 and set(m['explicit_decisions'].values()) == {'first', 'second'}
assert m['result']['decisions'] == m['explicit_decisions']
for key in ('exact_source_and_citation', 'losing_note_retained', 'opposite_component_choice', 'losing_component_retained', 'input_backups_unchanged', 'authored_library_unchanged'):
    assert m['result'][key] is True
assert m['result']['selected_reading_sha256'] != m['result']['losing_reading_sha256']
assert stage['restored_library_returned'] and m['same_frame'] and m['actual_native_keys'] and m['owned_nvda']
assert m['old_root'] == m['final_root']
focus_report = m['open_focus_report']
assert 0 < focus_report['elapsed_seconds'] <= 20 and focus_report['budget_seconds'] == 20
assert focus_report['focus_moved_by_probe'] is False
focus = m['open_confirmation']['focused_hwnd']
controls = [x for x in m['open_confirmation']['controls'] if x['hwnd'] == focus]
assert len(controls) == 1 and controls[0]['text'] == 'Відкрити пізніше'
assert all(controls[0][key] for key in ('owned', 'visible', 'enabled'))
for assertion in m['speech_assertions']:
    assert assertion['events']
    for e in assertion['events']:
        assert e in events and e['kind'] == 'synth_speech' and e['synth'] == 'espeak'
        assert e['pid'] == r['nvda']['pid'] and e['focus']['process_id'] == r['product_pid']
final = [e for e in m['speech_assertions'][-1]['events'] if e['focus']['window_handle'] == focus and 'Відкрити пізніше' in e['text']]
assert final
for cap, name in [(r['loopback_render_audio'], 'synthetic-connections-output.wav'), (a, 'synthetic-merge-output.wav')]:
    wav = z.read('scenario/' + name)
    assert len(wav) == cap['wav_bytes'] and hashlib.sha256(wav).hexdigest() == cap['wav_sha256']
    assert cap['status'] == cap['binding_status'] == 'PASS'
    assert cap['actual_native'] == 'WASAPI_CAPTURED' and cap['backend'] == 'wasapi-loopback'
    assert cap['selected_endpoint'] == cap['binding_before'] == cap['binding_after']
    assert cap['cleanup'] == 'OWNED_RESOURCES_CLOSED' and not cap['capture_errors'] and cap['capture_error'] is None
    assert cap['signal_packets'] >= 10 and cap['nonzero_samples'] > 0
shutdown = r['nvda_shutdown']
assert shutdown['status'] == 'PASS' and shutdown['exit_code'] == 0 and not shutdown['forced_termination']
assert json.loads(z.read('native-process-exit.json'))['process_exit_code'] == 0
assert r['final_desktop_cleanup'] == r['local_peer_cleanup'] == 'PASS'

# Resolve every module against the exact whole product tree. The four bootstrap
# modules are deliberately outside src/ and were not present in the first
# analysis attempt's src-only mapping. This is a verifier mapping correction.
listing = subprocess.check_output(['git', 'ls-tree', '-r', head + ':carr-library'], cwd=repo, stderr=subprocess.PIPE).decode().splitlines()
paths = {line.split('\t', 1)[1]: line.split()[2] for line in listing}
chosen = {}
for mod, digest in r['product_module_sha256'].items():
    stem = ('src/' if mod.startswith('carr_library') else '') + mod.replace('.', '/')
    path = stem + '.py' if stem + '.py' in paths else stem + '/__init__.py'
    assert path in paths, (mod, path)
    chosen[mod] = (path, paths[path], digest)
proc = subprocess.run(['git', 'cat-file', '--batch'], input=('\n'.join(x[1] for x in chosen.values()) + '\n').encode(), cwd=repo, capture_output=True, check=True)
pos = 0
for mod, (path, sha, digest) in chosen.items():
    end = proc.stdout.index(b'\n', pos)
    header = proc.stdout[pos:end].decode().split()
    size = int(header[2])
    pos = end + 1
    content = proc.stdout[pos:pos + size]
    pos += size + 1
    assert header[0] == sha and header[1] == 'blob' and hashlib.sha256(content).hexdigest() == digest, (mod, path)


# Independent extension: exact helper bytes, every cited speech event and all
# retained PCM packets, not only the outer ZIP and WAV container digests.
import math
import struct

def git_blob(path):
    blob = paths[path]
    content = subprocess.run(['git', 'cat-file', 'blob', blob], cwd=repo,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout
    assert hashlib.sha1(b'blob ' + str(len(content)).encode() + b'\0' + content).hexdigest() == blob
    return content

helpers = {
    'tests/ui/native_res14_connections_smoke.py': r['probe_sha256'],
    'tests/ui/native_res14_provider_translation_smoke.py': r['consent_observer_sha256'],
    'scripts/windows_nvda_reader_smoke.py': r['owned_support_sha256'],
    'tests/ui/nvda_capture_plugin.py': r['observer_sha256'],
    'scripts/nvda_pcm_observer.py': r['nvda']['native_feed']['helper_sha256'],
}
helpers.update({'tests/ui/' + name: value for name, value in m['helper_sha256'].items()})
for cap in (r['loopback_render_audio'], a):
    for name, value in cap['source_helper_sha256'].items():
        path = 'scripts/' + name
        assert path not in helpers or helpers[path] == value
        helpers[path] = value
for path, value in helpers.items():
    assert hashlib.sha256(git_blob(path)).hexdigest() == value, path
assert hashlib.sha256(z.read('scenario/profile/scratchpad/globalPlugins/resonanceAcceptance.py')).hexdigest() == r['observer_sha256']
assert hashlib.sha256(z.read('scenario/profile/scratchpad/nvda_pcm_observer.py')).hexdigest() == helpers['scripts/nvda_pcm_observer.py']
assert r['language'] == 'uk' and r['nvda']['synth'] == 'espeak' and r['nvda']['voice_language'] == 'uk'
assert r['requested_journeys'] == ['merge'] and set(r['native_journeys']) == {'merge'}
assert r['original_checks'] == 215 and len(r['checks']) == 586 and len(m['checks']) == 45
assert stage['checks_added'] == 371 and r['original_checks'] + stage['checks_added'] == len(r['checks'])
assert r['gui_budget_seconds'] == 330 and 0 < r['gui_elapsed_seconds'] <= 330
assert stage['timing']['limit_seconds'] == 165 and 0 < stage['timing']['seconds'] <= 165
assert 0 < r['original_budget_remaining_seconds'] <= 165

by_sequence = {row['sequence']: row for row in events}
assert len(by_sequence) == len(events) == 1168
fold = lambda text: ' '.join(text.split()).casefold()
speech_rows = []
for assertion in r['speech_assertions']:
    selected = assertion['events']
    assert selected
    window = stage['capture_window'] if assertion['name'].startswith('merge-') else r['capture_window']
    for event in selected:
        assert event == by_sequence[event['sequence']]
        assert event['kind'] == 'synth_speech' and event['synth'] == 'espeak'
        assert event['pid'] == r['nvda']['pid'] and event['focus']['process_id'] == r['product_pid']
        assert event['focus']['window_handle'] > 0
        assert window['start_perf_counter_ns'] <= event['perf_counter_ns'] <= window['end_perf_counter_ns']
    spoken = fold(' '.join(event['text'] for event in selected))
    required = assertion.get('required_parts') or ([assertion['required_text']] if assertion.get('required_text') else [])
    if assertion['name'] == 'provider-result':
        required = ['Результат постачальника збережено']
    assert required and all(fold(part) in spoken for part in required), assertion['name']
    speech_rows.append({'name': assertion['name'], 'required_parts': required,
                        'sequences': [event['sequence'] for event in selected],
                        'focus_hwnds': sorted({event['focus']['window_handle'] for event in selected})})
assert len(speech_rows) == 17 and len(m['speech_assertions']) == 9
assert m['open_confirmation']['focus_moved_by_probe'] is False
assert all(event['focus']['window_handle'] == focus for event in final)

for preview in m['previews']:
    assert hashlib.sha256(preview['summary'].encode()).hexdigest() == preview['summary_sha256']
    assert all(value in preview['summary'] for value in [*m['fixture']['input_sha256'],
        *m['fixture']['input_backups'], m['fixture']['destination']])
    assert {row['kind'] for row in preview['conflicts']} == {'catalog', 'component'}
assert m['previews'][0]['conflicts'] == m['previews'][1]['conflicts']
conflicts = {row['kind']: row for row in m['previews'][1]['conflicts']}
assert m['explicit_decisions'] == {conflicts['catalog']['id']: 'second', conflicts['component']['id']: 'first'}
assert m['result']['inputs'] == m['fixture']['input_sha256'] and m['result']['nonconflicting_topics'] == 3
assert m['result']['root'] == m['fixture']['destination']
assert m['opened_libraries'][0]['root'] == m['fixture']['destination']
assert m['opened_libraries'][1]['root'] == m['old_root'] == m['final_root']
assert all(row['frame_hwnd'] == m['frame_hwnd'] == stage['same_desktop_hwnd'] for row in m['opened_libraries'])
assert all(row['route'] == 'ordinary Library/Open existing library folder' for row in m['opened_libraries'])
for directory in m['directories']:
    assert directory['exact_address_observed'] and directory['address_edit_closed']
    assert directory['input'] == 'native emulated foreground keyboard'
    assert {row['layer'] for row in directory['shell_address']} == {'uia', 'msaa'}
    assert all(row['current_path'].casefold() == directory['requested_path'].casefold()
               for row in directory['shell_address'])
for menu in m['menus']:
    assert menu['complete_menu_ids'] in menu['observed']['menus']
    assert menu['observed']['highlights'][-1] == menu['selected_id']
    assert menu['selected_id'] in menu['complete_menu_ids']

contracts = z.read('probe-contracts.txt').decode('utf-8-sig')
parsed = re.findall(r'^PASS: (.+?): junit_passed=(\d+), failed=0, skipped=0, pytest_exit=0,', contracts, re.M)
assert dict(parsed) == {'tests/ui/test_res14_connections_native_probe.py': '63',
    'tests/ui/test_native_res12_merge_journey.py': '31',
    'tests/ui/test_res14_provider_probe_receipt.py': '100'}
assert 'Required suites complete: 3; passed=3; failed=0' in contracts
assert 'passed: 16 checks' in z.read('devcon-contracts.txt').decode('utf-8-sig')
outcomes = json.loads(z.read('outcomes.json').decode('utf-8-sig'))
for key in ('identity', 'dependencies', 'contracts', 'native_contracts', 'preparation', 'native', 'cleanup'):
    assert outcomes[key] == 'success'
setup = json.loads(z.read('nvda-audio.json').decode('utf-8-sig'))
assert setup['status'] == setup['cleanup'] == 'PASS'
for key in ('source_desktop_retirement', 'restored_desktop_retirement'):
    value = r[key]
    assert value['source_destroyed'] and value['source_hwnd'] > 0
    assert value['progress_closed'] and value['progress_timer_stopped']
    assert value['initiation'] == 'production_close_handler'
assert r['nvda_shutdown_dispatch'] == 'native_main_loop'
assert len(r['provider_receipt']['peer_requests']) == 1 and r['provider_receipt']['ledger_text_absent']
assert r['restored_offline_route']['additional_requests'] == 0
assert r['restored_offline_route']['profiles_copied'] is False and r['restored_offline_route']['approvals_copied'] is False

pcm_reviews = {}
for label, cap, wav_name in [('connections', r['loopback_render_audio'], 'synthetic-connections-output.wav'),
                           ('merge', a, 'synthetic-merge-output.wav')]:
    raw = z.read('scenario/' + wav_name)
    assert raw[:4] == b'RIFF' and raw[8:12] == b'WAVE'
    assert struct.unpack_from('<I', raw, 4)[0] + 8 == len(raw)
    chunks = {}
    cursor = 12
    while cursor < len(raw):
        kind, length = struct.unpack_from('<4sI', raw, cursor)
        assert kind not in chunks
        chunks[kind] = raw[cursor + 8:cursor + 8 + length]
        assert len(chunks[kind]) == length
        cursor += 8 + length + (length % 2)
    assert cursor == len(raw)
    fmt, pcm = chunks[b'fmt '], chunks[b'data']
    assert fmt == bytes.fromhex(cap['format']['waveformat_hex'])
    assert hashlib.sha256(fmt).hexdigest() == cap['format']['waveformat_sha256']
    assert cap['format']['kind'] == 'float' and cap['format']['container_bits'] == 32
    assert cap['format']['channels'] == 2 and cap['format']['block_align'] == 8
    assert hashlib.sha256(pcm).hexdigest() == cap['audio_sha256']
    assert len(pcm) == cap['audio_bytes'] == cap['captured_bytes']
    assert cap['maximum_seconds'] == 180.0 and cap['maximum_audio_bytes'] == 64 * 1024**2
    assert cap['selected_endpoint'] == cap['binding_before'] == cap['binding_after'] == r['selected_render_endpoint']
    assert cap['ended_by'] == 'owner_stop'
    position = frames = nonzero = signal = nonzero_packets = discontinuities = errors = silent = 0
    peak = 0.0
    for packet in cap['packets']:
        length = packet['frames'] * 8
        block = pcm[position:position + length]
        assert len(block) == length and hashlib.sha256(block).hexdigest() == packet['payload_sha256']
        values = [value[0] for value in struct.iter_unpack('<f', block)]
        assert all(math.isfinite(value) for value in values)
        count = sum(value != 0 for value in values)
        amplitude = max(map(abs, values), default=0.0)
        assert count == packet['nonzero_samples'] and amplitude == packet['peak_normalized']
        position += length
        frames += packet['frames']
        nonzero += count
        signal += amplitude >= 1e-5
        nonzero_packets += count > 0
        discontinuities += bool(packet['flags'] & 1)
        silent += bool(packet['flags'] & 2)
        errors += bool(packet['flags'] & 4)
        peak = max(peak, amplitude)
    assert position == len(pcm) and frames == cap['frames']
    assert len(cap['packets']) == cap['packet_count']
    assert (nonzero, signal, nonzero_packets, discontinuities, silent, errors, peak) == (
        cap['nonzero_samples'], cap['signal_packets'], cap['nonzero_packets'],
        cap['discontinuities'], cap['silent_packets'], cap['timestamp_errors'], cap['peak_normalized'])
    pcm_reviews[label] = {'packets_rehashed': len(cap['packets']), 'frames': frames,
        'pcm_bytes': len(pcm), 'pcm_sha256': cap['audio_sha256'], 'wav_sha256': cap['wav_sha256'],
        'nonzero_samples_recomputed': nonzero, 'signal_packets_recomputed': signal,
        'format_sha256': cap['format']['waveformat_sha256'], 'owned_cleanup': cap['cleanup']}


receipt = {
    'schema': 'independent-plan7-merge-native-readback/1', 'status': 'PASS', 'locale': 'uk',
    'source_commit': head, 'source_tree': tree, 'run': 48339781479, 'job': 148430702535,
    'artifact': 16304046377, 'zip_bytes': len(data), 'zip_sha256': hashlib.sha256(data).hexdigest(),
    'checks': len(r['checks']), 'merge_checks': len(m['checks']), 'speech_assertions': len(m['speech_assertions']),
    'actual_loaded_modules_git_verified': len(chosen),
    'final_default_button_synth_sequences': [e['sequence'] for e in final],
    'focus_report_seconds': focus_report['elapsed_seconds'],
    'native_emulated_keys': True, 'physical_keyboard': 'NOT_RUN', 'manual_listening': 'NOT_RUN',
    'source_and_citation_exact': True, 'opposite_decisions_and_losing_versions': True,
    'inputs_unchanged': True, 'ordinary_reopen_and_return': True,
    'audio': {'status': 'PASS', 'wav_sha256': a['wav_sha256'], 'wav_bytes': a['wav_bytes'], 'signal_packets': a['signal_packets'], 'nonzero_samples': a['nonzero_samples']},
    'nvda_normal_exit': True, 'product_normal_exit': True, 'transcript_sha256': r['transcript_sha256'],
    'source_reexecution': 'NONE',
    'limits': 'Exact a5 native scope only; later data/history/preferences/OCR composition requires its own compatible proof. Both earlier native FAILs retained.',
}
receipt.update(source_contracts=194, devcon_prerequisite_contracts=16, all_speech_assertions=17, transcript_records=len(events), speech_readback=speech_rows, pcm_readback=pcm_reviews, helpers_git_verified=helpers, loaded_module_source={name: {'path': row[0], 'git_blob': row[1], 'sha256': row[2]} for name, row in chosen.items()}, data_readback_scope='The original ZIP contains source-bound runtime assertions, not the ephemeral library catalogs/history payload. Their verified native helper performs the exact catalog/bytes/history readback; this review does not claim a second local restoration of those ephemeral libraries.')
out = base / 'B-a5-native-uk-independent.json'
out.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(receipt, ensure_ascii=False, indent=2))
print('receipt_sha256', hashlib.sha256(out.read_bytes()).hexdigest())
print('source_preflight', re.findall(r'[^\r\n]*[0-9]+ passed[^\r\n]*', z.read('probe-contracts.txt').decode()))
