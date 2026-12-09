"""Independent original-artifact recheck; does not execute the app or dispatch CI."""
import array
import ast
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
REPO = Path('/workspace/scratch/7d77b6777852/resonance')
SOURCE = '313c411cf4fc9e2498a16626a5f8e4909d4c57eb'
CARRY = '8653d1569a5212acfcd52d392084509d90760e7e'
ARTIFACTS = {
    'en': (16343485808, '87798c44bad34f0b4314f23741b9d6442a276bd941acd294c808cc35129b2c1e'),
    'uk': (16341917193, '0c6ec818fc4eb741d67523c1417f3f275a663a89bd46e2f83fec1753df4d5a9c'),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO)


def source_bytes(path, commit=SOURCE):
    return git('show', commit + ':' + path)


def decode_wav(path, receipt):
    raw = path.read_bytes()
    assert len(raw) == receipt['wav_bytes'] and sha(raw) == receipt['wav_sha256']
    assert raw[:4] == b'RIFF' and raw[8:12] == b'WAVE'
    assert struct.unpack_from('<I', raw, 4)[0] + 8 == len(raw)
    offset, chunks = 12, {}
    while offset < len(raw):
        kind, size = struct.unpack_from('<4sI', raw, offset)
        assert kind not in chunks
        chunks[kind] = raw[offset + 8:offset + 8 + size]
        assert len(chunks[kind]) == size
        offset += 8 + size + size % 2
    assert offset == len(raw)
    fmt, data = chunks[b'fmt '], chunks[b'data']
    assert fmt.hex() == receipt['format']['waveformat_hex']
    assert sha(fmt) == receipt['format']['waveformat_sha256']
    tag, channels, rate, byte_rate, align, bits = struct.unpack_from('<HHIIHH', fmt)
    assert (tag, channels, rate, align, bits) == (65534, 2, 48000, 8, 32)
    assert fmt[24:] == bytes.fromhex('0300000000001000800000aa00389b71')
    assert byte_rate == rate * align
    assert len(data) == receipt['audio_bytes'] == receipt['captured_bytes']
    assert sha(data) == receipt['audio_sha256']
    frame_count = nonzero = nonzero_packets = 0
    peak = 0.0
    previous_qpc = None
    packets = receipt['packets']
    for row in packets:
        assert row['device_position'] == frame_count
        assert previous_qpc is None or row['qpc_100ns'] > previous_qpc
        previous_qpc = row['qpc_100ns']
        packet = data[frame_count * align:(frame_count + row['frames']) * align]
        assert len(packet) == row['frames'] * align
        assert sha(packet) == row['payload_sha256']
        samples = array.array('f')
        samples.frombytes(packet)
        if sys.byteorder != 'little':
            samples.byteswap()
        assert all(math.isfinite(v) for v in samples)
        nz = sum(v != 0 for v in samples)
        pkt_peak = max(abs(v) for v in samples)
        assert nz == row['nonzero_samples']
        assert pkt_peak == row['peak_normalized']
        nonzero += nz
        nonzero_packets += bool(nz)
        peak = max(peak, pkt_peak)
        frame_count += row['frames']
    assert frame_count == receipt['frames'] and frame_count * align == len(data)
    assert nonzero == receipt['nonzero_samples']
    assert nonzero_packets == receipt['nonzero_packets']
    assert len(packets) == receipt['packet_count']
    assert peak == receipt['peak_normalized']
    assert receipt['timestamp_errors'] == 0
    assert sum(bool(p['flags'] & 1) for p in packets) == receipt['discontinuities'] == 1
    return dict(wav_sha256=sha(raw), frames=frame_count, packets=len(packets),
                nonzero_packets=nonzero_packets, nonzero_samples=nonzero,
                decoded_seconds=frame_count / rate, peak=peak,
                all_packet_sha256_and_sample_statistics_verified=True,
                finite_float32_stereo_48000=True, discontinuities=1)


probe_path = 'carr-library/tests/ui/native_nvda_research_smoke.py'
probe = source_bytes(probe_path).decode()
tree = ast.parse(probe)
settlement = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
              and isinstance(n.func, ast.Name) and n.func.id == 'wait'
              and len(n.args) > 1 and isinstance(n.args[1], ast.Constant)
              and n.args[1].value == 'Studio voice discovery settled']
assert len(settlement) == 1
assert ast.dump(settlement[0].args[0], include_attributes=False) == ast.dump(
    ast.parse('lambda: script.IsEnabled() and not discovery_cancel.IsEnabled()', mode='eval').body,
    include_attributes=False)
assert ast.literal_eval(settlement[0].args[2]) == 30
assert source_bytes('carr-library/src/carr_library/ui/audio_studio.py') == source_bytes(
    'carr-library/src/carr_library/ui/audio_studio.py', CARRY)
paths = set(git('ls-tree', '-r', '--name-only', SOURCE, 'carr-library').decode().splitlines())
output = {'source': SOURCE, 'carry_target': CARRY,
          'actual_studio_settlement_predicate_verified': True,
          'studio_discovery_deadline_seconds': 30, 'locales': {}}
module_baseline = None
for language, (artifact_id, expected_zip_sha) in ARTIFACTS.items():
    zip_path = ROOT / ('artifact-' + language + '.zip')
    assert sha(zip_path.read_bytes()) == expected_zip_sha
    with zipfile.ZipFile(zip_path) as archive:
        assert archive.testzip() is None
        archive_entries = {i.filename: {'bytes': i.file_size, 'sha256': sha(archive.read(i))}
                           for i in archive.infolist() if not i.is_dir()}
    base = ROOT / language
    folder = base / ('director-' + language)
    report = read_json(folder / 'result.json')
    contracts = read_json(base / 'source-contracts.json')
    assert contracts['tests'] == 491
    assert all(contracts[k] == 0 for k in ('failures', 'errors', 'skipped',
                                          'expected_failures', 'unexpected_successes'))
    assert (base / 'tested-commit.txt').read_text(encoding='utf-8-sig').strip() == SOURCE
    assert (base / 'source-tree.txt').read_text(encoding='utf-8-sig').strip() == git(
        'rev-parse', SOURCE + ':carr-library/src').decode().strip()
    assert report['source_commit'] == SOURCE and report['status'] == 'PASS' and not report['failures']
    assert report['journey'] == 'director' and report['ui_language'] == language
    assert report['mode'] == 'source' and report['application_installed'] is False
    assert report['probe_sha256'] == sha(probe.encode())
    assert report['owned_support_sha256'] == sha(source_bytes('carr-library/scripts/windows_nvda_reader_smoke.py'))
    assert report['observer_sha256'] == sha(source_bytes('carr-library/tests/ui/nvda_capture_plugin.py'))
    assert len(report['checks']) == 288 and len(report['keyboard_events']) == 191
    assert report['checks'].count('Studio voice discovery settled') == 2
    assert report['checks'].count('actual editable detached script') == 2
    assert report['director_plan_only'] is True
    assert report['model_inference'] == report['production_synthesis'] == 'NOT_RUN'
    assert report['physical_keyboard'] == report['manual_listening'] == report['physical_audio'] == 'NOT_RUN'
    assert [r['choice'] for r in report['studio_close_choices']] == ['cancel', 'discard', 'save']
    saved_copies = {}
    for key in ('studio_discarded_copy', 'studio_saved_copy'):
        row = report[key]
        raw = (folder / row['artifact']).read_bytes()
        assert sha(raw) == row['sha256']
        project = json.loads(raw)
        assert project['project_id'] == row['project_id']
        draft = project['draft']
        current = draft['source_text']
        assert sha(current.encode('utf-8')) == draft['source_sha256']
        for edit in draft['edits']:
            assert current[edit['start']:edit['end']] == edit['before']
            current = current[:edit['start']] + edit['after'] + current[edit['end']:]
        assert sha(current.encode('utf-8')) == draft['reading_sha256']
        assert draft['source_text'] == 'NVDA synthetic narration.'
        assert current == ('NVDA synthetic narration.' if key == 'studio_discarded_copy'
                           else 'NVDA synthetic retained narration.')
        saved_copies[key] = {'sha256': sha(raw), 'project_id': project['project_id'], 'draft': project['draft']}
        if key == 'studio_discarded_copy':
            assert row['sha256'] == row['baseline_sha256']
    assert saved_copies['studio_discarded_copy']['project_id'] != saved_copies['studio_saved_copy']['project_id']
    transcript_path = folder / 'profile/resonance-speech.jsonl'
    assert sha(transcript_path.read_bytes()) == report['transcript_sha256']
    events = [json.loads(line) for line in transcript_path.read_text(encoding='utf-8').splitlines()]
    assert len(events) == report['transcript_records']
    sequences = [r['sequence'] for r in events]
    assert sequences == list(range(1, len(events) + 1))
    by_sequence = {r['sequence']: r for r in events}
    assert all(r['pid'] == report['nvda']['pid'] for r in events)
    synth = [r for r in events if r['kind'] == 'synth_speech']
    assert len(synth) == report['speech_event_count']
    assert all(r['synth'] == 'espeak' for r in synth)
    assertions = report['speech_assertions']
    assert len(assertions) == len({r['name'] for r in assertions}) == 19
    previous_sequence, asserted_events = 0, 0
    for assertion in assertions:
        assert min(assertion['sequences']) > previous_sequence
        previous_sequence = max(assertion['sequences'])
        rows = [by_sequence[s] for s in assertion['sequences']]
        asserted_events += len(rows)
        assert all(r['kind'] == 'synth_speech' and r['synth'] == 'espeak'
                   and r['focus']['process_id'] == report['product_pid']
                   and r['focus']['window_handle'] > 0 for r in rows)
        assert [r['text'] for r in rows] == assertion['actual_text']
        joined = ' '.join(assertion['actual_text']).casefold()
        assert all(part.casefold() in joined for part in assertion['required_text'])
        if assertion['name'].startswith('Studio read-only plan '):
            assert all(r['focus']['window_handle'] == assertion['focus_handle']
                       and r['focus']['name'] == assertion['focus_name']
                       and 'READONLY' in r['focus']['states'] for r in rows)
    assert events[-1]['kind'] == 'observer_stopped'
    feed = events[-1]['native_feed']
    assert feed['helper_sha256'] == sha(source_bytes('carr-library/scripts/nvda_pcm_observer.py'))
    assert feed['retired'] is True and not feed['hook_owned'] and not feed['install_conflict']
    assert feed['native_returned_calls'] == feed['observed_calls'] > 0
    assert not feed['in_flight_calls'] and not feed['native_raised_calls'] and not feed['observer_errors']
    assert feed['nonzero_prefix_calls'] > 0
    assert sha((folder / 'profile/scratchpad/nvda_pcm_observer.py').read_bytes()) == feed['helper_sha256']
    audio = report['loopback_render_audio']
    endpoint = report['owned_source_runtime']['render_capture']['endpoint']
    assert audio['status'] == 'PASS' and audio['actual_native'] == 'WASAPI_CAPTURED'
    assert audio['selected_endpoint'] == audio['binding_before'] == audio['binding_after'] == endpoint
    assert audio['binding_status'] == 'PASS' and audio['endpoint_id'] == endpoint['endpoint_id']
    assert report['nvda']['configured_output_device'] == events[-1]['configured_output_device'] == endpoint['endpoint_id']
    assert audio['speaker_or_process_identity'] == 'NOT_ESTABLISHED'
    assert audio['cleanup'] == 'OWNED_RESOURCES_CLOSED' and audio['ended_by'] == 'owner_stop'
    assert not audio['capture_error'] and not audio['capture_errors']
    pcm = decode_wav(folder / 'synthetic-research-output.wav', audio)
    shutdown = report['nvda_shutdown']
    assert shutdown['status'] == 'PASS' and shutdown['forced_termination'] is False
    assert shutdown['owned_pid'] == report['nvda']['pid'] and shutdown['exit_code'] == 0
    assert report['nvda_shutdown_dispatch'] == 'native_main_loop'
    endpoint_cleanup = read_json(base / 'nvda-audio.json')
    assert endpoint_cleanup['cleanup'] == endpoint_cleanup['held_inputs_unchanged'] == 'PASS'
    assert endpoint_cleanup['device_ids'] == [endpoint['adapter_instance_id']]
    sampler = report['audio_session_sampler']
    assert sampler['family_quiescent'] is True and sampler['returncode'] == 0
    assert sha((folder / sampler['report_file']).read_bytes()) == sampler['report_sha256']
    modules = report['product_module_sha256']
    assert len(modules) == 316
    if module_baseline is not None:
        assert modules == module_baseline
    module_baseline = modules
    changed = []
    for name, digest in modules.items():
        stem = 'carr-library/' + ('' if name.startswith('bootstrap') else 'src/') + name.replace('.', '/')
        options = [p for p in (stem + '.py', stem + '/__init__.py') if p in paths]
        assert len(options) == 1
        path = options[0]
        assert sha(source_bytes(path)) == digest
        carried = sha(source_bytes(path, CARRY))
        if carried != digest:
            changed.append({'module': name, 'path': path, 'tested_sha256': digest, 'carry_sha256': carried})
    output['locales'][language] = {
        'artifact_id': artifact_id, 'artifact_sha256': expected_zip_sha,
        'artifact_bytes': zip_path.stat().st_size, 'artifact_members': len(archive_entries),
        'artifact_files': archive_entries,
        'source_contract_tests': 491, 'native_checks': 288, 'keyboard_events': 191,
        'genuine_studio_discovery_settlements': 2, 'speech_assertions': 19,
        'assertion_bound_synth_events': asserted_events,
        'all_synth_events': len(synth), 'journal_records': len(events),
        'journal_kinds': dict(Counter(r['kind'] for r in events)),
        'transcript_sha256': report['transcript_sha256'],
        'nvda_voice': report['nvda']['voice'], 'nvda_version': report['nvda']['nvda_version'],
        'native_feed_closing': {k: feed[k] for k in ('observed_calls', 'native_returned_calls', 'nonzero_prefix_calls',
            'prefix_observed_bytes', 'byte_budget_exhausted', 'truncated_prefix_calls', 'retired', 'observer_errors')},
        'pcm_independently_decoded': pcm,
        'native_save_discard_cancel': report['studio_close_choices'],
        'saved_copy_sha256': report['studio_saved_copy']['sha256'],
        'discarded_copy_sha256': report['studio_discarded_copy']['sha256'],
        'saved_and_discarded_edits_replayed_against_immutable_original': True,
        'discarded_copy_recovery_sidecar_present': report['studio_discarded_copy']['recovery_sidecar_present'],
        'owned_nvda_shutdown': shutdown, 'owned_endpoint_cleanup': 'PASS',
        'diagnostic_sampler_family_quiescent': True,
        'source_modules_exact': len(modules), 'carry_modules_unchanged': len(modules) - len(changed),
        'carry_modules_changed': changed,
    }
(ROOT / 'independent-validation.json').write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({k: {n: v for n, v in row.items() if n not in ('artifact_files', 'carry_modules_changed')}
                  for k, row in output['locales'].items()}, ensure_ascii=False, indent=2))
