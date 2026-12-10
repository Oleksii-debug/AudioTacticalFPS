"""Read-only primary-artifact audit; does not execute a UI, provider or model.

Usage: python -I -B verify_02e_ocr_primary.py ARTIFACT_DIRECTORY GIT_WORKTREE OUTPUT_JSON
The exact public source-tree binding is read beside this script. Historical
temporary history/review/ledger files were not included in the native ZIPs;
their runtime assertions are attributed to the immutable executed oracle.
"""
from __future__ import annotations

import array
import ast
import base64
from hashlib import sha1, sha256
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import sys
import zipfile

COMMIT = '02e3e830cd7efaa2677f0e7910cf9d400432ccb0'
LOCAL_COMMIT = '49e9056c8cc982f03068cb3b9b17fed579e90edc'
SOURCE_TREE = 'a094c948d9354675c4d192a889132d9d907fc84d'
OCR_SHA = '888861ede523e0399b16e4da382fdbd7603f09518248464d19193936969525b3'
ARTIFACTS = {
    'en': (16311406702, 17201612, 'e233be9b33243e15faf98668662955a6c0a7303104324e5ad9b71a16d5ff69d6'),
    'uk': (16311152411, 17209238, 'a65abc73dfcce3f69acc880c6bbc6d869bb7983ff4569e55f6f009f55c4e4f46'),
}
IMAGE = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAAAAADhZOFXAAAAE0lEQVR4nGP4zwCBDAz/0SBJIgB8BB/hqRvM5AAAAABJRU5ErkJggg==')
RESULTS = ('Controlled image derivative.\nУкраїнський рядок.\n', '')
NAMES = ('ocr-rights-no-rights', 'ocr-data-no-rights', 'ocr-data-no-data',
         'ocr-output-cancel-rights', 'ocr-approved-0-rights', 'ocr-approved-0-data',
         'ocr-approved-1-rights', 'ocr-approved-1-data')


def require(value, message):
    if not value:
        raise AssertionError(message)


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                            separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def constants(source):
    result = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                result[node.targets[0].id] = ast.literal_eval(node.value)
            except (ValueError, TypeError):
                pass
    return result


def git(worktree, *args, data=None):
    return subprocess.check_output(['git', '-C', str(worktree), *args], input=data)


def read_source(worktree, binding):
    require(binding['commit']['sha'] == COMMIT, 'Public source commit differs.')
    root = binding['root_tree']
    library = binding['library_tree']
    require(root['sha'] == binding['commit']['tree']['sha'], 'Public root tree differs.')
    require(next(x['sha'] for x in root['tree'] if x['path'] == 'carr-library') == library['sha'], 'Public library tree differs.')
    for path in ('src', 'bootstrap', 'scripts'):
        actual = git(worktree, 'rev-parse', LOCAL_COMMIT + ':carr-library/' + path).decode().strip()
        require(actual == next(x['sha'] for x in library['tree'] if x['path'] == path), 'Immutable source projection differs: ' + path)
    require(next(x['sha'] for x in library['tree'] if x['path'] == 'src') == SOURCE_TREE, 'Production source tree differs.')
    listing = git(worktree, 'ls-tree', '-r', '-z', LOCAL_COMMIT, 'carr-library/src', 'carr-library/bootstrap', 'carr-library/scripts')
    names = {}
    for line in listing.split(b'\0'):
        if line:
            header, name = line.split(b'\t', 1)
            mode, kind, oid = header.split()
            if kind == b'blob':
                names[name.decode()] = oid.decode()
    unique = list(dict.fromkeys(names.values()))
    raw = git(worktree, 'cat-file', '--batch', data=('\n'.join(unique) + '\n').encode())
    cursor, blobs = 0, {}
    for expected in unique:
        end = raw.index(b'\n', cursor)
        oid, kind, size = raw[cursor:end].split()
        start = end + 1
        data = raw[start:start + int(size)]
        require(oid.decode() == expected and kind == b'blob', 'Git batch object differs.')
        require(sha1(b'blob ' + size + b'\0' + data).hexdigest() == expected, 'Git object digest differs.')
        require(raw[start + int(size):start + int(size) + 1] == b'\n', 'Git framing differs.')
        blobs[expected] = data
        cursor = start + int(size) + 1
    require(cursor == len(raw), 'Trailing Git object data.')
    return {path: blobs[oid] for path, oid in names.items()}


def module_bytes(source, name):
    prefix = 'carr-library/src/' if name.startswith('carr_library') else 'carr-library/'
    relative = prefix + name.replace('.', '/')
    found = [source[p] for p in (relative + '.py', relative + '/__init__.py') if p in source]
    require(len(found) == 1, 'Module path not unique: ' + name)
    return found[0]


def audio_check(archive, capture, source):
    require(capture['status'] == capture['binding_status'] == 'PASS', 'WASAPI capture/binding failed.')
    require(capture['actual_native'] == 'WASAPI_CAPTURED' and capture['cleanup'] == 'OWNED_RESOURCES_CLOSED', 'Owned capture incomplete.')
    require(capture['maximum_seconds'] == 180 and capture['maximum_audio_bytes'] == 67108864, 'Capture bounds changed.')
    require(capture['capture_errors'] == [] and capture['capture_error'] is None, 'Capture recorded an error.')
    require(capture['binding_before'] == capture['binding_after'] == capture['selected_endpoint'], 'Selected endpoint changed.')
    for name, value in capture['source_helper_sha256'].items():
        require(sha256(source['carr-library/scripts/' + name]).hexdigest() == value, 'Capture helper differs: ' + name)
    wave = archive.read('scenario/synthetic-ocr-output.wav')
    require(len(wave) == capture['wav_bytes'] and sha256(wave).hexdigest() == capture['wav_sha256'], 'WAV container differs.')
    require(wave[:4] == b'RIFF' and wave[8:12] == b'WAVE' and struct.unpack_from('<I', wave, 4)[0] == len(wave) - 8, 'Invalid RIFF envelope.')
    position, chunks = 12, {}
    while position < len(wave):
        kind, size = struct.unpack_from('<4sI', wave, position)
        require(kind not in chunks and position + 8 + size <= len(wave), 'Invalid WAV chunk bounds.')
        chunks[kind] = wave[position + 8:position + 8 + size]
        position += 8 + size + (size & 1)
    require(position == len(wave) and set(chunks) == {b'fmt ', b'fact', b'data'}, 'Unexpected WAV members.')
    fmt, pcm = capture['format'], chunks[b'data']
    require(chunks[b'fmt '] == bytes.fromhex(fmt['waveformat_hex']), 'WAV format differs.')
    require(sha256(chunks[b'fmt ']).hexdigest() == fmt['waveformat_sha256'], 'WAV format hash differs.')
    require(fmt['kind'] == 'float' and fmt['container_bits'] == 32 and fmt['block_align'] == 8, 'Unexpected bounded format.')
    require(len(pcm) == capture['audio_bytes'] == capture['captured_bytes'] and sha256(pcm).hexdigest() == capture['audio_sha256'], 'Captured PCM differs.')
    position, nonzero, peak, frames, signal, nonzero_packets = 0, 0, 0.0, 0, 0, 0
    for packet in capture['packets']:
        size = packet['frames'] * fmt['block_align']
        data = pcm[position:position + size]
        require(len(data) == size and sha256(data).hexdigest() == packet['payload_sha256'], 'Captured packet hash differs.')
        samples = array.array('f', data)
        if sys.byteorder != 'little':
            samples.byteswap()
        require(all(math.isfinite(x) for x in samples), 'Non-finite PCM sample.')
        count = sum(x != 0 for x in samples)
        amplitude = max(map(abs, samples), default=0.0)
        require(count == packet['nonzero_samples'] and amplitude == packet['peak_normalized'], 'Captured packet sample statistics differ.')
        position += size
        frames += packet['frames']
        nonzero += count
        peak = max(peak, amplitude)
        signal += amplitude > 1e-5
        nonzero_packets += count > 0
    require(position == len(pcm) and frames == capture['frames'], 'PCM packet totals differ.')
    require(nonzero == capture['nonzero_samples'] and peak == capture['peak_normalized'], 'PCM signal totals differ.')
    require(signal == capture['signal_packets'] and nonzero_packets == capture['nonzero_packets'], 'PCM signal packet totals differ.')
    require(len(capture['packets']) == capture['packet_count'] and nonzero > 0, 'No actual PCM signal.')
    return {k: capture[k] for k in ('packet_count', 'audio_bytes', 'nonzero_samples', 'wav_sha256', 'audio_sha256', 'capture_seconds')}


def locale_check(locale, path, source, helper, helper_data, host_data, observer_data):
    artifact_id, size, expected_sha = ARTIFACTS[locale]
    raw_archive = path.read_bytes()
    require(len(raw_archive) == size and sha256(raw_archive).hexdigest() == expected_sha, 'Original GitHub artifact differs: ' + locale)
    with zipfile.ZipFile(path) as archive:
        require(len(archive.infolist()) == len(set(archive.namelist())) == 40 and archive.testzip() is None, 'Artifact ZIP integrity failed.')
        report = json.loads(archive.read('scenario/result.json'))
        outcomes = json.loads(archive.read('outcomes.json'))
        require(report['status'] == 'PASS' and report['failures'] == [], 'Native result was not PASS.')
        require(report['source_commit'] == COMMIT == archive.read('tested-commit.txt').decode().strip(), 'Executed commit differs.')
        require(archive.read('source-tree.txt').decode().strip() == SOURCE_TREE and report['language'] == locale, 'Executed source/locale differs.')
        require(all(outcomes[k] == 'success' for k in ('identity', 'dependencies', 'contracts', 'native_contracts', 'preparation', 'native', 'cleanup')), 'A real job stage failed.')
        require(json.loads(archive.read('native-process-exit.json'))['process_exit_code'] == 0, 'Native process did not exit normally.')
        require(report['nvda_shutdown']['status'] == 'PASS' and report['nvda_shutdown']['exit_code'] == 0 and report['nvda_shutdown']['forced_termination'] is False, 'Owned NVDA did not exit normally.')
        require(report['final_desktop_cleanup'] == report['local_peer_cleanup'] == 'PASS', 'Native resource cleanup failed.')
        require(report['requested_journeys'] == ['preferences', 'preferences_restore', 'ocr'], 'Finite native route differs.')
        require(report['original_checks'] == 232 and len(report['checks']) == 1405, 'Original/common checks differ.')
        require(len(report['keyboard_events']) == 1229 and len(report['speech_assertions']) == 56, 'Actual key/speech counts differ.')
        require(report['probe_sha256'] == sha256(host_data).hexdigest() and report['consent_observer_sha256'] == sha256(observer_data).hexdigest(), 'Executed host/causal observer differs.')
        for mapping in ('initial_product_module_sha256', 'product_module_sha256'):
            for name, value in report[mapping].items():
                require(sha256(module_bytes(source, name)).hexdigest() == value, 'Loaded module differs: ' + name)
        require(len(report['product_module_sha256']) == 304, 'Final loaded product module count differs.')
        transcript_bytes = archive.read('scenario/profile/resonance-speech.jsonl')
        require(sha256(transcript_bytes).hexdigest() == report['transcript_sha256'], 'Original speech transcript hash differs.')
        transcript = [json.loads(row) for row in transcript_bytes.splitlines()]
        require(len(transcript) == report['transcript_records'], 'Speech transcript count differs.')
        sequences = [row['sequence'] for row in transcript]
        require(sequences == sorted(set(sequences)), 'Speech sequence is not unique and ordered.')
        records = {row['sequence']: row for row in transcript}
        ocr = report['provider_ocr_journey']
        stage = report['native_journeys']['ocr']
        require(stage['result'] == ocr and stage['status'] == ocr['status'] == 'PASS', 'OCR stage/result differs.')
        require(stage['helper_sha256'] == ocr['helper_sha256'] == OCR_SHA == sha256(helper_data).hexdigest(), 'Executed OCR helper differs.')
        require(stage['timing']['limit_seconds'] == 165 and 0 < stage['timing']['seconds'] < 165, 'Original OCR time bound exceeded.')
        require(ocr['checks_added'] == 329 and stage['checks_added'] == 331 and ocr['native_actions_added'] == 263, 'OCR check/key counts differ.')
        require(all(ocr[k] is True for k in ('actual_native_keys', 'owned_nvda', 'default_no', 'rights_no', 'data_no', 'output_file_cancel', 'empty_result', 'source_unchanged')), 'A required OCR branch was not accepted.')
        require(all(ocr[k] == 'NOT_RUN' for k in ('real_model_inference', 'external_provider', 'manual_listening')), 'Unexpected qualification scope.')
        require(ocr['source_sha256'] == sha256(IMAGE).hexdigest() and ocr['source_bytes'] == len(IMAGE) == 76, 'Selected immutable PNG differs.')
        require([c['name'] for c in ocr['consents']] == list(NAMES), 'OCR consent route differs.')
        require([c['accepted'] for c in ocr['consents']] == [False, True, False, True, True, True, True, True], 'OCR actual decisions differ.')
        uk = constants(source['carr-library/src/carr_library/ui/provider_ocr_labels.py'])['UK']
        translate = (lambda text: uk.get(text, text)) if locale == 'uk' else (lambda text: text)
        data_notice = ocr['consents'][2]['observation']['observed_content']
        endpoints = re.findall(r'http://127\.0\.0\.1:[0-9]+/v1', data_notice)
        require(len(endpoints) == 1, 'Exact numeric-loopback endpoint missing.')
        profile = dict(id=ocr['profile_id'], name=helper['PROFILE'], provider='openai-compatible', endpoint=endpoints[0], model=helper['MODEL'], capabilities=['ocr'], credential_ref=None, local=True)
        require(digest(profile) == ocr['profile_fingerprint'], 'Canonical selected-profile fingerprint differs.')
        request_hash = digest(dict(schema='carr-image-text-request/1', profile=digest(profile), capability='ocr', image=dict(filename=helper['IMAGE_NAME'], media_type='image/png', size_bytes=len(IMAGE), sha256=sha256(IMAGE).hexdigest()), detail='auto', instruction=helper['INSTRUCTION'], stream=False))
        require(helper['INSTRUCTION'] == constants(source['carr-library/src/carr_library/provider_ocr.py'])['OCR_INSTRUCTION'], 'Canonical image instruction differs.')
        window = stage['capture_window']
        generated_count = synth_count = 0
        for consent in ocr['consents']:
            observation = consent['observation']
            require(consent['default_no'] is True and consent['owned_hwnd'] == observation['dialog_hwnd'] and consent['focused_button'] > 0, 'Native default-No/owned dialog proof differs.')
            generated = {r['sequence']: r for r in observation['events']}
            audible = {r['sequence']: r for r in observation['audible_events']}
            require(generated and audible and observation['bindings'], 'Missing generated/actual synth pair.')
            for rows, kind in ((generated, 'generated_speech'), (audible, 'synth_speech')):
                for sequence, row in rows.items():
                    require(records[sequence] == row and row['kind'] == kind and row['synth'] == 'espeak', 'Embedded speech row differs from original feed.')
                    require(row['pid'] == report['nvda']['pid'] and row['focus']['process_id'] == report['product_pid'] and row['focus']['window_handle'] == consent['owned_hwnd'], 'Speech observer ownership differs.')
                    require(sequence > observation['boundary']['sequence'] and observation['boundary']['perf_counter_ns'] < row['perf_counter_ns'], 'Consent speech is stale.')
                    require(window['start_perf_counter_ns'] < row['perf_counter_ns'] < window['end_perf_counter_ns'], 'Speech falls outside actual OCR capture.')
            for link in observation['bindings']:
                require(link['schema'] == 'nvda-generated-synth-link/1', 'Unversioned causal speech binding.')
                g, a = generated[link['generated_sequence']], audible[link['synth_sequence']]
                expected_link = {k: link[k] for k in ('schema', 'generated_sequence', 'utterance_index')}
                require(a['speech_link'] == expected_link and link['utterance_index'] in a['speech_indices'] and a['sequence'] > g['sequence'], 'Causal speech event linkage differs.')
            combined = '\n'.join(r['text'] for r in generated.values())
            if consent['name'].endswith('-rights'):
                required = [translate(helper['RIGHTS'])]
            else:
                output_label = 'Результат: ' if locale == 'uk' else 'Output: '
                output = next(line[len(output_label):] for line in observation['observed_content'].splitlines() if line.startswith(output_label))
                expected_name = 'ocr-data-no.txt' if consent['name'] == 'ocr-data-no-data' else ('nonempty.txt' if consent['name'] == 'ocr-approved-0-data' else 'empty.txt')
                require(output.endswith('\\owned-native-ocr\\' + expected_name), 'Selected output name differs.')
                required = translate(helper['NOTICE']).format(name=profile['name'], endpoint=profile['endpoint'], model=profile['model'], mode='LOCAL_ONLY', source=helper['IMAGE_NAME'], format='image/png', size=len(IMAGE), sha256=sha256(IMAGE).hexdigest(), detail='auto', value='0', output=output).splitlines()
                require(len(required) == 13, 'Original full disclosure line count differs.')
            require(all(part in combined and part in observation['observed_content'] for part in required), 'Full actual generated disclosure incomplete.')
            generated_count += len(generated)
            synth_count += len(audible)
        cancelled = ocr['output_cancellation']
        require(cancelled['native_escape'] is True and cancelled['closed'] is True, 'Output picker was not normally cancelled.')
        require(sum(row.get('key') == 27 and row.get('foreground') == cancelled['owned_hwnd'] for row in report['keyboard_events']) == 1, 'Actual owned output Escape not found exactly once.')
        for label in ('ocr-rights-no', 'ocr-data-no', 'ocr-output-cancel'):
            require('provider OCR: ' + label + ' retains exact approvals/history without HTTP' in report['checks'], 'Missing executed no-effect snapshot assertion: ' + label)
        require(len(ocr['wire']) == len(ocr['results']) == ocr['additional_requests'] == 2, 'OCR actual call count differs.')
        expected_body = dict(model=helper['MODEL'], stream=False, messages=[dict(role='user', content=[dict(type='text', text=helper['INSTRUCTION']), dict(type='image_url', image_url=dict(url='data:image/png;base64,' + base64.b64encode(IMAGE).decode(), detail='auto'))])])
        for index, (wire, result) in enumerate(zip(ocr['wire'], ocr['results'])):
            raw_request = wire['request_utf8'].encode()
            require(json.loads(raw_request) == expected_body and len(raw_request) == wire['bytes'] == 731 and sha256(raw_request).hexdigest() == wire['request_sha256'], 'Actual selected-image wire bytes differ.')
            require(wire['path'] == '/v1/chat/completions' and wire['credential_headers'] is False and wire['image_sha256'] == sha256(IMAGE).hexdigest(), 'OCR route/credential/image proof differs.')
            raw_response = json.dumps({'choices': [{'message': {'content': RESULTS[index]}, 'finish_reason': 'stop'}]}, ensure_ascii=False, separators=(',', ':')).encode()
            require(wire['response_utf8'].encode() == raw_response and sha256(raw_response).hexdigest() == wire['response_sha256'] == result['raw_sha256'], 'Original raw OCR response differs.')
            output = RESULTS[index].encode()
            require(result['output_utf8'].encode() == output and len(output) == result['output_bytes'] and sha256(output).hexdigest() == result['output_sha256'], 'Separate UTF-8 output differs.')
            require(result['request_sha256'] == request_hash and result['billed_cost'] == 'unknown', 'Canonical approved request/unknown cost differs.')
            require(all(re.fullmatch('[0-9a-f]{32}', result[k]) for k in ('operation_id', 'job_id')), 'Runtime job/operation identity missing.')
            require('provider OCR: raw response and UTF-8 derivative remain separate: ' + str(index) in report['checks'], 'Executed retained-output oracle missing.')
            speech = next(r for r in report['speech_assertions'] if r['name'] == 'ocr-result-' + str(index))
            text = ' '.join(r['text'] for r in speech['events'])
            require(all(part in text for part in speech['required_text']), 'Actual completion result speech incomplete.')
            for row in speech['events']:
                require(records[row['sequence']] == row and row['kind'] == 'synth_speech' and row['pid'] == report['nvda']['pid'] and row['focus']['process_id'] == report['product_pid'], 'Completion synth source/ownership differs.')
        require(len({r['operation_id'] for r in ocr['results']}) == len({r['job_id'] for r in ocr['results']}) == 2, 'Approved jobs/operations were reused.')
        audio = audio_check(archive, stage['loopback_render_audio'], source)
        return dict(status='PASS', artifact_id=artifact_id, original_bytes=size, original_sha256=expected_sha, zip_members=40,
            source_commit=COMMIT, source_tree=SOURCE_TREE, loaded_module_hashes=304, initial_module_hashes=len(report['initial_product_module_sha256']),
            whole_route_checks=1405, original_core_checks=232, native_keys=1229, speech_assertions=56,
            ocr_semantic_checks=329, ocr_host_checks=331, ocr_native_keys=263, ocr_seconds=stage['timing']['seconds'], limit_seconds=165,
            decisions=[c['accepted'] for c in ocr['consents']], actual_output_escape=True, generated_disclosures=generated_count,
            causally_bound_synth_disclosures=synth_count, full_final_notice_lines=13, actual_requests=2, profile_fingerprint=digest(profile),
            approved_request_fingerprint=request_hash, results=ocr['results'], audio=audio, transcript_sha256=report['transcript_sha256'],
            normal_nvda_exit=report['nvda_shutdown'], temporary_history_payload_archived=False,
            history_scope='Exact root/output/published/full approval and retained raw/artifact were checked at runtime by immutable helper 580/89086923; full temporary history/review/ledger files are not retained in this ZIP.')


def main():
    artifacts, worktree, output = map(Path, sys.argv[1:])
    here = Path(__file__).parent
    binding = json.loads((here / '02e-public-source-binding.json').read_text())
    source = read_source(worktree, binding)
    helper_data = (here / 'primary-source-02e/native_provider_ocr_journey.py').read_bytes()
    host_data = (here / 'primary-source-02e/native_res14_connections_smoke.py').read_bytes()
    observer_data = (here / 'primary-source-02e/native_res14_provider_translation_smoke.py').read_bytes()
    for data, item in zip((helper_data, observer_data, host_data), binding['files']):
        require(sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest() == item['git_blob'], 'Public postimage differs.')
    helper = constants(helper_data)
    prohibited = []
    def offline(event, args):
        if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn'):
            prohibited.append(event)
            raise RuntimeError('No network/process permitted after immutable source intake: ' + event)
    sys.addaudithook(offline)
    locales = {locale: locale_check(locale, artifacts / (locale + '.zip'), source, helper, helper_data, host_data, observer_data) for locale in ARTIFACTS}
    result = dict(schema='resonance.ocr-native-primary-review/1', status='PASS', run_id=48356398720,
        source_commit=COMMIT, public_source_binding_sha256=sha256((here / '02e-public-source-binding.json').read_bytes()).hexdigest(),
        verifier_sha256=sha256(Path(__file__).read_bytes()).hexdigest(), helper_sha256=OCR_SHA,
        subprocess_or_network_attempts_after_intake=prohibited, locales=locales,
        limits=['Controlled numeric-loopback protocol and ordinary native UI acceptance; no model recognition quality or real remote account qualification.',
                'Actual owned endpoint PCM capture and causal NVDA event linkage; no physical listening or process-specific acoustic identity claim.',
                'Full history destination/approval/raw binding is the executed immutable runtime oracle, not an independent replay of unarchived temporary history files.',
                'Earlier ba9 prerequisite failure remains FAIL and OCR NOT_RUN for that earlier source/run.'])
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: result[k] for k in ('status', 'run_id', 'source_commit', 'verifier_sha256')}))
    print(json.dumps({locale: {'ocr_seconds': value['ocr_seconds'], 'actual_requests': value['actual_requests'], 'packet_count': value['audio']['packet_count']} for locale, value in locales.items()}))


if __name__ == '__main__':
    main()
