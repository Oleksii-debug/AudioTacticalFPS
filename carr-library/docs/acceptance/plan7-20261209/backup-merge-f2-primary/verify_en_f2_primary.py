"""Read-only inspection of the original f2 B-caption native EN artifact.

No UI/provider/model/test rerun. Actual synth rows are additional retained
primary evidence; the executed name-exposure gate is preserved separately.
PCM reinspection reuses the already-reviewed 02e primary arithmetic.
Usage: python -I -B verify_en_f2_primary.py ARTIFACT_DIRECTORY GIT_WORKTREE
"""
import array, ast, json, math, struct, subprocess, sys, zipfile
from hashlib import sha1, sha256
from pathlib import Path, PureWindowsPath

COMMIT = 'f2e5ef134db99801124128bc0b93dc827ec96394'
LOCAL_COMMIT = '5a6192bd6ed031ea1472df16926fdb57467313f1'
TREE = '44771718753160deafc6f868191ff3e7981ea2a0'
SOURCE_TREE = 'b66738fd14457697f3fc5a105e892f63c9615872'
ARTIFACT_SHA = 'c12d918a15a4a49397632dc1c831de7aeabce9bb39ac64b56ba785655fdfa62c'
CAPTIONS = {
 'summary': ('Merge summary', 'EDITABLETEXT'),
 'inventory': ('Conflicts and immutable blockers', 'LIST'),
 'details': ('Conflict details', 'EDITABLETEXT'),
 'choice': ('Version to retain in the merged library', 'COMBOBOX'),
 'status': ('Merge decisions', 'EDITABLETEXT'),
}
SPEECH_NAMES = {
 'merge-unresolved-1', 'merge-source-and-topic', 'merge-first-version',
 'merge-second-version', 'merge-unresolved-2', 'merge-explicit-catalog-choice',
 'merge-saved-component', 'merge-explicit-component-choice', 'merge-open-default',
}

def require(value, message):
    if not value:
        raise AssertionError(message)


def git(worktree, *args, data=None):
    return subprocess.check_output(['git', '-C', str(worktree), *args], input=data)


def module_bytes(source, name):
    prefix = 'carr-library/src/' if name.startswith('carr_library') else 'carr-library/'
    relative = prefix + name.replace('.', '/')
    found = [source[p] for p in (relative + '.py', relative + '/__init__.py') if p in source]
    require(len(found) == 1, 'Module path not unique: ' + name)
    return found[0]


def audio_check(archive, capture, source, member):
    require(capture['status'] == capture['binding_status'] == 'PASS', 'WASAPI capture/binding failed.')
    require(capture['actual_native'] == 'WASAPI_CAPTURED' and capture['cleanup'] == 'OWNED_RESOURCES_CLOSED', 'Owned capture incomplete.')
    require(capture['maximum_seconds'] == 180 and capture['maximum_audio_bytes'] == 67108864, 'Capture bounds changed.')
    require(capture['capture_errors'] == [] and capture['capture_error'] is None, 'Capture recorded an error.')
    require(capture['binding_before'] == capture['binding_after'] == capture['selected_endpoint'], 'Selected endpoint changed.')
    for name, value in capture['source_helper_sha256'].items():
        require(sha256(source['carr-library/scripts/' + name]).hexdigest() == value, 'Capture helper differs: ' + name)
    wave = archive.read(member)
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


def read_source(worktree):
    require(git(worktree, 'rev-parse', LOCAL_COMMIT + '^{tree}').decode().strip() == TREE,
            'Local reviewed tree differs from the public f2 entire tree.')
    require(git(worktree, 'rev-parse', LOCAL_COMMIT + ':carr-library/src').decode().strip() == SOURCE_TREE,
            'Production source tree differs.')
    raw = git(worktree, 'ls-tree', '-r', '-z', LOCAL_COMMIT, 'carr-library/src',
              'carr-library/bootstrap', 'carr-library/scripts', 'carr-library/tests/ui')
    paths = {}
    for row in raw.split(b'\0'):
        if row:
            header, path = row.split(b'\t', 1)
            mode, kind, oid = header.split()
            if kind == b'blob':
                paths[path.decode()] = oid.decode()
    ids = list(dict.fromkeys(paths.values()))
    data = git(worktree, 'cat-file', '--batch', data=('\n'.join(ids) + '\n').encode())
    cursor, blobs = 0, {}
    for expected in ids:
        end = data.index(b'\n', cursor)
        oid, kind, size = data[cursor:end].split()
        start = end + 1
        content = data[start:start + int(size)]
        require(oid.decode() == expected and kind == b'blob', 'Wrong Git object.')
        require(sha1(b'blob ' + size + b'\0' + content).hexdigest() == expected, 'Git object digest differs.')
        require(data[start + int(size):start + int(size) + 1] == b'\n', 'Git batch framing differs.')
        blobs[expected] = content
        cursor = start + int(size) + 1
    require(cursor == len(data), 'Trailing Git object bytes.')
    return {path: blobs[oid] for path, oid in paths.items()}, paths


def main():
    folder, worktree = map(Path, sys.argv[1:])
    public = json.loads((folder / 'f2-public-commit.json').read_text())
    require(public['sha'] == COMMIT and public['tree']['sha'] == TREE, 'Public source binding differs.')
    source, paths = read_source(worktree)
    archive_path = folder / 'en-original.zip'
    archive_bytes = archive_path.read_bytes()
    require(len(archive_bytes) == 8306309 and sha256(archive_bytes).hexdigest() == ARTIFACT_SHA,
            'Original EN artifact identity differs.')
    with zipfile.ZipFile(archive_path) as z:
        require(len(z.infolist()) == 38 and z.testzip() is None, 'Original ZIP membership/CRC differs.')
        report_bytes = z.read('scenario/result.json')
        report = json.loads(report_bytes)
        require(report['status'] == 'PASS' and report['failures'] == [], 'Native result is not PASS.')
        require(report['source_commit'] == COMMIT and report['language'] == 'en', 'Wrong run source/locale.')
        require(z.read('tested-commit.txt').decode().strip() == COMMIT, 'Artifact checkout differs.')
        require(z.read('source-tree.txt').decode().strip() == SOURCE_TREE, 'Artifact product tree differs.')
        outcomes = json.loads(z.read('outcomes.json'))
        for key in ('identity', 'dependencies', 'contracts', 'native_contracts', 'preparation', 'native', 'cleanup'):
            require(outcomes[key] == 'success', 'Failed original step: ' + key)
        for field in ('initial_product_module_sha256', 'product_module_sha256'):
            for name, value in report[field].items():
                require(sha256(module_bytes(source, name)).hexdigest() == value, 'Loaded module differs: ' + name)
        require(len(report['product_module_sha256']) == 302, 'Loaded source inventory changed.')
        merge = report['merge_journey']
        stage = report['native_journeys']['merge']
        require(report['requested_journeys'] == ['merge'] and set(report['native_journeys']) == {'merge'}, 'Wrong stage selection.')
        require(stage['result'] == merge and stage['status'] == merge['status'] == 'PASS', 'Merge stage/result mismatch.')
        require(report['gui_budget_seconds'] == 330 and 0 < report['gui_elapsed_seconds'] <= 330,
                'Aggregate bounds changed/exceeded.')
        require(stage['timing']['limit_seconds'] == 165 and 0 < stage['timing']['seconds'] <= 165,
                'Merge bounds changed/exceeded.')
        require(0 < report['original_budget_remaining_seconds'] <= 165 and
                0 < stage['timing']['original_remaining_seconds'] <= 165, 'Original stage exceeded its165s allocation.')
        require(len(report['checks']) == 607 and report['original_checks'] == 232 and stage['checks_added'] == 375,
                'Original native check accounting differs.')
        for name, value in merge['helper_sha256'].items():
            require(sha256(source['carr-library/tests/ui/' + name]).hexdigest() == value, 'Journey helper differs: ' + name)
        require(merge['probe_sha256'] == stage['helper_sha256'] == merge['helper_sha256']['native_res12_merge_journey.py'],
                'Executed merge helper is not the reviewed helper.')
        for name, value in merge['product_sha256'].items():
            require(report['product_module_sha256'][name] == value, 'Merge product binding differs: ' + name)
        for artifact_member, source_path, receipt_hash in (
            ('scenario/profile/scratchpad/globalPlugins/resonanceAcceptance.py', 'carr-library/tests/ui/nvda_capture_plugin.py', report['observer_sha256']),
            ('scenario/profile/scratchpad/nvda_pcm_observer.py', 'carr-library/scripts/nvda_pcm_observer.py', report['nvda']['native_feed']['helper_sha256']),
        ):
            require(z.read(artifact_member) == source[source_path] and sha256(z.read(artifact_member)).hexdigest() == receipt_hash,
                    'Archived observer differs: ' + source_path)
        raw_events = z.read('scenario/profile/resonance-speech.jsonl')
        require(sha256(raw_events).hexdigest() == report['transcript_sha256'], 'Raw event feed digest differs.')
        events = [json.loads(row) for row in raw_events.decode().splitlines()]
        require(len(events) == report['transcript_records'] and len({row['sequence'] for row in events}) == len(events),
                'Event inventory differs or sequences repeat.')
        window = stage['capture_window']
        nvda_pid, product_pid = report['nvda']['pid'], report['product_pid']

        def owned(row, target=None):
            focus = row if row['kind'] == 'focus' else row.get('focus', {})
            return (row.get('pid') == nvda_pid and focus.get('process_id') == product_pid
                    and 'FOCUSED' in focus.get('states', [])
                    and window['start_perf_counter_ns'] <= row['perf_counter_ns'] <= window['end_perf_counter_ns']
                    and (target is None or focus.get('window_handle') == target['hwnd']))

        reviews = merge['native_control_names']
        require(len(reviews) == 2 and reviews[0]['event_end'] <= reviews[1]['event_start'], 'Review windows overlap/change.')
        caption_rows, caption_summary = [], []
        for index, preview in enumerate(reviews, 1):
            require(0 <= preview['event_start'] < preview['event_end'] <= len(events), 'Review feed boundary differs.')
            require(set(preview['controls']) == set(preview['observations']) == set(CAPTIONS), 'Missing native name target.')
            require(len({x['hwnd'] for x in preview['controls'].values()}) == 5, 'Native targets are not distinct.')
            scope = events[preview['event_start']:preview['event_end']]
            selected = {}
            for key, (caption, role) in CAPTIONS.items():
                target = preview['controls'][key]
                require(target['caption'] == caption and target['role'] == role, 'Caption/role mismatch: ' + key)
                recorded = preview['observations'][key]
                row = recorded['event']
                require(row in scope and owned(row, target), 'Recorded native name is not fresh and owned.')
                focus = row if row['kind'] == 'focus' else row['focus']
                if recorded['observation'] == 'native_focus_name':
                    require(row['kind'] in ('focus', 'synth_speech') and focus['name'] == caption and focus['role'] == role,
                            'Recorded native focus name differs.')
                else:
                    require(key == 'inventory' and recorded['observation'] == 'native_parent_list_caption'
                            and row['kind'] in ('generated_speech', 'synth_speech') and row['synth'] == 'espeak'
                            and focus['role'] == 'LISTITEM' and ' '.join(row['text'].split()).startswith(caption + ' '),
                            'Recorded parent list caption differs.')
                actual = [row for row in scope if owned(row, target) and row['kind'] == 'synth_speech'
                          and row.get('synth') == 'espeak'
                          and ' '.join(row.get('text', '').split()).startswith(caption + ' ')
                          and row['focus']['role'] == ('LISTITEM' if key == 'inventory' else role)
                          and (key == 'inventory' or row['focus']['name'] == caption)]
                require(actual, 'No actual retained caption synth: review%d %s' % (index, key))
                selected[key] = {'caption': caption, 'hwnd': target['hwnd'],
                                 'name_gate_kind': recorded['event']['kind'],
                                 'name_gate_sequence': recorded['event']['sequence'],
                                 'actual_synth_sequences': [row['sequence'] for row in actual]}
                caption_rows.append({'review': index, 'control': key, 'caption': caption, 'events': actual})
            caption_summary.append({'review': index, 'dialog_hwnd': preview['dialog_hwnd'],
                                    'event_start': preview['event_start'], 'event_end': preview['event_end'], 'controls': selected})
        speech = merge['speech_assertions']
        require(len(speech) == 9 and {x['name'] for x in speech} == SPEECH_NAMES, 'Original nine content guards changed.')
        for assertion in speech:
            require(assertion in report['speech_assertions'] and assertion['events'], 'Original speech assertion missing.')
            for row in assertion['events']:
                # Preserve the original content predicate. The completion
                # sequence also contains the owned parent PANE/DIALOG speech;
                # FOCUSED belongs to the five explicit caption controls above.
                require(row in events and row['pid'] == nvda_pid and row['focus']['process_id'] == product_pid
                        and window['start_perf_counter_ns'] <= row['perf_counter_ns'] <= window['end_perf_counter_ns']
                        and row['kind'] == 'synth_speech' and row['synth'] == 'espeak',
                        'Content speech is not actual fresh owned eSpeak.')
            spoken = ' '.join(row['text'] for row in assertion['events']).casefold()
            require(all(part.casefold() in spoken for part in assertion['required_parts']), 'Original content speech missing.')
        require(len(merge['menus']) == 4 and len(merge['directories']) == 8 and len(merge['previews']) == 2,
                'Original route inventory differs.')
        for preview in merge['previews']:
            require(sha256(preview['summary'].encode()).hexdigest() == preview['summary_sha256'], 'Displayed preview digest differs.')
            require(all(x in preview['summary'] for x in [*merge['fixture']['input_sha256'],
                    *merge['fixture']['input_backups'], merge['fixture']['destination']]), 'Displayed source/destination differs.')
            require(len(preview['conflicts']) == 2 and {x['kind'] for x in preview['conflicts']} == {'catalog', 'component'},
                    'Original conflict scope differs.')
        for directory in merge['directories']:
            require(directory['exact_address_observed'] and directory['address_edit_closed'] and directory['shell_address']
                    and directory['provider_observations'], 'Native folder selection incomplete.')
            require(all(PureWindowsPath(x['current_path']) == PureWindowsPath(directory['requested_path'])
                        for x in directory['shell_address']), 'Native folder destination differs.')
        require(merge['checks'].count('native Cancel is the default') == 2 and
                'Cancel publishes nothing' in merge['checks'], 'Original default-Cancel route missing.')
        completion = merge['open_confirmation']
        focused = [x for x in completion['controls'] if x['hwnd'] == completion['focused_hwnd']]
        require(len(focused) == 1 and focused[0]['text'] == 'Open later' and
                all(focused[0][x] for x in ('owned', 'visible', 'enabled')) and
                completion['focus_moved_by_probe'] is False, 'Original default-No completion changed.')
        result = merge['result']
        require(result['decisions'] == merge['explicit_decisions'] and len(result['decisions']) == 2
                and set(result['decisions'].values()) == {'first', 'second'}, 'Original explicit opposite choices differ.')
        for field in ('exact_source_and_citation', 'losing_note_retained', 'opposite_component_choice',
                      'losing_component_retained', 'input_backups_unchanged', 'authored_library_unchanged'):
            require(result[field] is True, 'Executed merge data invariant failed: ' + field)
        # These are complete NarrationStore project hashes, not plaintext
        # hashes. Their original bytes were checked by verify_result on the
        # Windows runner and are not present in the published native ZIP.
        require(result['selected_reading_sha256'] != result['losing_reading_sha256'] and
                all(len(result[key]) == 64 for key in ('selected_reading_sha256', 'losing_reading_sha256')),
                'Recorded opposite complete project identities differ from the original guard.')
        require(merge['same_frame'] and merge['old_root'] == merge['final_root'] and
                len(merge['opened_libraries']) == 2 and stage['restored_library_returned'], 'Original reopen/current frame changed.')
        for row in merge['opened_libraries']:
            require(row['frame_hwnd'] == merge['frame_hwnd'], 'Reopen replaced the owning frame.')
        require(report['nvda_shutdown']['status'] == 'PASS' and report['nvda_shutdown']['exit_code'] == 0
                and report['nvda_shutdown']['forced_termination'] is False, 'NVDA did not exit normally.')
        require(report['final_desktop_cleanup'] == report['local_peer_cleanup'] == 'PASS', 'Cleanup incomplete.')
        require(json.loads(z.read('native-process-exit.json'))['process_exit_code'] == 0, 'Owning process did not exit normally.')
        for key in ('source_desktop_retirement', 'restored_desktop_retirement'):
            require(all(report[key][x] for x in ('source_destroyed', 'progress_closed', 'progress_timer_stopped', 'main_loop_running')),
                    'Owning desktop/progress cleanup incomplete.')
        audio = {
            'core': audio_check(z, report['loopback_render_audio'], source, 'scenario/synthetic-connections-output.wav'),
            'merge': audio_check(z, stage['loopback_render_audio'], source, 'scenario/synthetic-merge-output.wav'),
        }
        receipt = {
            'status': 'PASS', 'scope': 'Independent read-only original EN native artifact inspection',
            'source_commit': COMMIT, 'root_tree': TREE, 'production_tree': SOURCE_TREE,
            'local_immutable_tree_equivalent': LOCAL_COMMIT, 'run_id': 48364701460, 'job_id': 148520408191,
            'artifact': {'id': 16312833696, 'bytes': len(archive_bytes), 'sha256': ARTIFACT_SHA, 'members': 38, 'crc': 'PASS'},
            'result_sha256': sha256(report_bytes).hexdigest(), 'transcript_sha256': report['transcript_sha256'],
            'transcript_records': len(events), 'product_pid': product_pid, 'nvda_pid': nvda_pid,
            'loaded_modules': report['product_module_sha256'], 'initial_loaded_modules': report['initial_product_module_sha256'],
            'loaded_module_count': 302, 'helper_sha256': merge['helper_sha256'],
            'checks': 607, 'original_core_checks': 232, 'native_keyboard_events': len(report['keyboard_events']),
            'aggregate_seconds': report['gui_elapsed_seconds'], 'aggregate_cap_seconds': 330,
            'merge_timing': stage['timing'], 'original_remaining_seconds': report['original_budget_remaining_seconds'],
            'caption_reviews': caption_summary,
            'actual_caption_synth_scopes': 10,
            'original_content_assertions': [{'name': x['name'], 'required_parts': x['required_parts'],
                'actual_sequences': [row['sequence'] for row in x['events']]} for x in speech],
            'native_menus': 4, 'native_folder_selections': 8, 'original_default_cancel_reviews': 2,
            'ordinary_open_confirmation': {'native_button': focused[0], 'focus_moved_by_probe': False},
            'runtime_verified_merge_result': result, 'same_frame_reopened_libraries': merge['opened_libraries'],
            'audio': audio, 'nvda_shutdown': report['nvda_shutdown'], 'process_exit_code': 0,
            'cleanup': 'PASS',
            'scope_limits': [
                'The executed helper accepts native name exposure; ten actual caption-synth scopes are independently attested from unchanged original events.',
                'Synth API output and captured owned endpoint PCM are observed; no physical listening or process-specific acoustic identity claim.',
                'Temporary merged-library/catalog/history/project bytes are not archived. Exact source, complete project hashes, losing records and unchanged inputs are executed immutable-oracle assertions; visible preview and speech receipts are independently checked.',
                'Source mode, emulated foreground keyboard. No application installer/build, real provider account, additional model inference or new native execution.',
            ],
        }
        (folder / 'en-caption-synth-rows.json').write_text(json.dumps(caption_rows, ensure_ascii=False, indent=2) + '\n')
        (folder / 'en-primary-review.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps({key: receipt[key] for key in ('status', 'source_commit', 'loaded_module_count',
              'actual_caption_synth_scopes', 'aggregate_seconds', 'merge_timing', 'audio', 'cleanup')}, indent=2))


if __name__ == '__main__':
    main()
