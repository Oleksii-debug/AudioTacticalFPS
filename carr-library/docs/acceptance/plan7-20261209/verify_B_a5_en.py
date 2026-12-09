import hashlib
import json
import re
import subprocess
import zipfile
from pathlib import Path

base = Path('/workspace/scratch/7e8cb88debf3')
repo = base / 'resonance'
head = 'a5d3ada526df9b6403d79a752c354e371e3414e3'
data = (base / 'B-a5-native-en.zip').read_bytes()
assert len(data) == 7919959
assert hashlib.sha256(data).hexdigest() == 'b2afdc48bcb2995c705713f8712c6fb58bea856db175e40c581ffbbd9be92671'
z = zipfile.ZipFile(base / 'B-a5-native-en.zip')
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
assert len(controls) == 1 and controls[0]['text'] == 'Open later'
assert all(controls[0][key] for key in ('owned', 'visible', 'enabled'))
for assertion in m['speech_assertions']:
    assert assertion['events']
    for e in assertion['events']:
        assert e in events and e['kind'] == 'synth_speech' and e['synth'] == 'espeak'
        assert e['pid'] == r['nvda']['pid'] and e['focus']['process_id'] == r['product_pid']
final = [e for e in m['speech_assertions'][-1]['events'] if e['focus']['window_handle'] == focus and 'Open later' in e['text']]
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

receipt = {
    'schema': 'independent-plan7-merge-native-readback/1', 'status': 'PASS', 'locale': 'en',
    'source_commit': head, 'source_tree': tree, 'run': 48339781479, 'job': 148430701830,
    'artifact': 16301653993, 'zip_bytes': len(data), 'zip_sha256': hashlib.sha256(data).hexdigest(),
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
    'analysis_mapping_correction': 'Initial src-only lookup did not include bootstrap modules. Exact full carr-library tree resolves all modules; no product execution failure or source change.',
    'limits': 'Exact a5 native scope only; later data/history/preferences/OCR composition requires its own compatible proof. Both earlier native FAILs retained.',
}
out = base / 'B-a5-native-en-independent.json'
out.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(receipt, ensure_ascii=False, indent=2))
print('receipt_sha256', hashlib.sha256(out.read_bytes()).hexdigest())
print('source_preflight', re.findall(r'[^\r\n]*[0-9]+ passed[^\r\n]*', z.read('probe-contracts.txt').decode()))
