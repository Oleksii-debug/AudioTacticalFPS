"""Read-only qualification receipt verification; no native execution or model calls.

Run with the already prepared source-test Python environment and an exact source
checkout. Original ZIP files are required; the public text archive excludes PCM,
bytecode, plugin code and the unrelated NVDA addon-store caches.
"""
from argparse import ArgumentParser
import ast
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
import wave
import zipfile

HEAD = 'ea2f389cb2f5f4acbd9e1f51832f5e5e84eaed5f'
TREE = 'b89fa393383181c35da2a265444a7b443ba76f86'
BASE = '220a3e8d5467832c6686bc1697914eedb3322d9f'
FAVORITES = ('favorite save action', 'favorite rights field', 'favorite source field',
             'favorite use action', 'favorite rights review', 'favorite explicit use',
             'favorite remove action', 'favorite remove choice')
RIGHTS = 'Synthetic original fixture; acceptance only.'
PROVENANCE = 'Owned native test creates this PCM fixture.'
NAME = 'NVDA synthetic motif'
CONTROLS = dict(start=0, trim_start=.125, duration=.25, gain_db=-12, pan=.25,
                fade_in=.03125, fade_out=.03125, track='music', title='Synthetic motif')


def digest(raw):
    return sha256(raw).hexdigest()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--repository', required=True, type=Path)
    parser.add_argument('--source-checkout', required=True, type=Path)
    parser.add_argument('--previous-text-archive', required=True, type=Path)
    parser.add_argument('--directory', type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    directory = args.directory.resolve()
    origin = json.loads((directory / 'origin.json').read_bytes())
    def git(*parts, checkout=None):
        return subprocess.check_output(['git', *parts], cwd=checkout or args.repository)
    def ref(*parts):
        return git(*parts).decode().strip()
    assert ref('rev-parse', HEAD + '^{tree}') == TREE
    assert git('rev-parse', 'HEAD^{tree}', checkout=args.source_checkout).decode().strip() == TREE
    assert not git('status', '--porcelain', checkout=args.source_checkout).strip()
    source_tree, test_tree = (ref('rev-parse', HEAD + ':' + name)
                              for name in ('carr-library/src', 'carr-library/tests'))
    files = set(ref('ls-tree', '-r', '--name-only', HEAD).splitlines())
    cache = {}
    def committed(path):
        if path not in cache:
            cache[path] = git('show', HEAD + ':' + path)
        return cache[path]
    def module_path(name):
        assert name == 'bootstrap' or name.startswith(('bootstrap.', 'carr_library.')) or name == 'carr_library'
        stem = ('carr-library/' if name.startswith('bootstrap') else 'carr-library/src/') + name.replace('.', '/')
        return stem + '/__init__.py' if stem + '/__init__.py' in files else stem + '.py'
    source = args.source_checkout / 'carr-library'
    sys.path[:0] = [str(source / 'src'), str(source)]
    from carr_library.audio.production import parse_script
    from carr_library.reader.narration_text import NarrationDraft
    from carr_library.audio.studio_document import document_output_settings
    pin = json.loads(committed('carr-library/scripts/nvda-runtime.json'))

    archives, entry_tables = {}, {}
    archive_specs = {}
    for locale in ('en', 'uk'):
        item, = [a for a in origin['native_artifacts'] if a['name'] == f'res06-director-nvda-{locale}-1']
        archive_specs[locale] = (directory / f'{locale}-original.zip', item)
    for os_name, runner in (('linux', 'ubuntu-24.04'), ('windows', 'windows-2022')):
        item, = [a for a in origin['source_artifacts'] if a['name'].startswith('res05-favorites-source-' + runner + '-')]
        archive_specs[os_name] = (directory / f'{os_name}-original.zip', item)
    for label, (path, meta) in archive_specs.items():
        raw = path.read_bytes()
        assert len(raw) == meta['size_in_bytes'] and 'sha256:' + digest(raw) == meta['digest']
        assert meta['workflow_run']['head_sha'] == HEAD
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            assert archive.testzip() is None
            names = archive.namelist()
            assert len(names) == len(set(names))
            archives[label] = {i.filename: archive.read(i) for i in archive.infolist() if not i.is_dir()}
            entry_tables[label] = {i.filename: i for i in archive.infolist() if not i.is_dir()}
    for run_name in ('native_run', 'source_run'):
        run = origin[run_name]
        assert run['head_sha'] == HEAD and run['status'] == 'completed' and run['conclusion'] == 'success'
        assert run['event'] == 'pull_request' and run['run_attempt'] == 1

    source_results = {}
    for os_name in ('linux', 'windows'):
        entries = archives[os_name]
        assert not any(name.endswith('.xml') for name in entries)
        for name, expected in (('tested-commit.txt', HEAD), ('source-tree.txt', source_tree), ('test-tree.txt', test_tree)):
            assert entries[name].decode('utf-8-sig').strip() == expected
        log = entries['source-tests.txt'].decode('utf-8-sig')
        rows = re.findall(r'^PASS: (tests/[^:]+): junit_passed=(\d+), failed=0, skipped=0, pytest_exit=0, elapsed_seconds=([\d.]+)', log, re.M)
        assert len(rows) == 11 and sum(int(row[1]) for row in rows) == 514
        cases = re.findall(r'^(tests/.*) PASSED +\[', log, re.M)
        assert len(cases) == len(set(cases)) == 514
        assert 'Required suites complete: 11; passed=11; failed=0' in log
        assert not re.search(r'^tests/.* (FAILED|ERROR|SKIPPED) ', log, re.M)
        source_results[os_name] = dict(tested_commit=HEAD, source_tree=source_tree, test_tree=test_tree,
            cases=514, distinct_printed_case_ids=514, modules={name: int(n) for name, n, _ in rows},
            strict_summary='11 required suites; 11 passed; 0 failed', failures=0, skipped=0,
            original_log_sha256=digest(entries['source-tests.txt']), xml='NOT_RETAINED',
            count_basis='Exact printed case IDs and strict per-module JUnit-derived summaries; no archived XML claim.',
            processor=json.loads(entries['processor.json'].decode('utf-8-sig')),
            runtime=json.loads(entries['runtime.json'].decode('utf-8-sig')))
    assert source_results['linux']['modules'] == source_results['windows']['modules']

    previous_raw = args.previous_text_archive.read_bytes()
    assert digest(previous_raw) == 'bcddbf449f9b9f161ab3b960d4f1482d02f844f9de2323345ce0f105fa734be5'
    with zipfile.ZipFile(BytesIO(previous_raw)) as previous_zip:
        assert previous_zip.testzip() is None
        previous_reports = {locale: json.loads(previous_zip.read(f'{locale}/director-{locale}/result.json'))
                            for locale in ('en', 'uk')}
    native_results = {}
    for locale in ('en', 'uk'):
        entries, prefix = archives[locale], f'director-{locale}/'
        report = json.loads(entries[prefix + 'result.json'])
        runtime = json.loads(entries['nvda-runtime.json'].decode('utf-8-sig'))
        assert report['owned_source_runtime'] == runtime
        assert runtime['source_commit'] == HEAD and runtime['run_id'] == str(origin['native_run']['id'])
        assert runtime['run_attempt'] == '1' and runtime['existing_nvda'] == 'ABSENT'
        assert runtime['version'] == pin['version'] and runtime['download_sha256'] == pin['sha256']
        assert runtime['download_bytes'] == pin['bytes']
        assert runtime['portable_preparation']['receipt_sha256'] == digest(entries['nvda-portable-setup.log'])
        assert report['status'] == 'PASS' and not report['failures'] and report['source_commit'] == HEAD
        assert report['mode'] == 'source' and report['application_installed'] is False
        assert report['ui_language'] == locale and report['requested_synth'] == report['nvda']['synth'] == 'espeak'
        assert report['owned_source_contract'] is True and report['director_plan_only'] is True
        assert report['model_inference'] == report['production_synthesis'] == 'NOT_RUN'
        assert report['nvda']['voice'] == locale
        assert report['nvda_shutdown']['status'] == 'PASS' and report['nvda_shutdown']['exit_code'] == 0
        assert report['nvda_shutdown']['owned_pid'] == report['nvda']['pid']
        assert report['nvda_shutdown']['forced_termination'] is False
        assert report['nvda_shutdown_dispatch'] == 'native_main_loop'
        outcome = json.loads(entries['director-outcomes.json'].decode('utf-8-sig'))
        assert outcome['exit_code'] == 0 and outcome['exception'] is None
        outcomes = json.loads(entries['outcomes.json'].decode('utf-8-sig'))
        for name in ('source_identity', 'dependency_runtime', 'source_contracts', 'native_devcon_contracts',
                     'signed_prerequisites', 'actual_director_nvda', 'owned_audio_cleanup'):
            assert outcomes[name] == 'success'
        for field, path in (('probe_sha256', 'tests/ui/native_nvda_research_smoke.py'),
                            ('owned_support_sha256', 'scripts/windows_nvda_reader_smoke.py'),
                            ('observer_sha256', 'tests/ui/nvda_capture_plugin.py')):
            assert report[field] == digest(committed('carr-library/' + path))
        assert set(previous_reports[locale]['product_module_sha256']) <= set(report['product_module_sha256'])
        for name, expected in report['product_module_sha256'].items():
            assert digest(committed(module_path(name))) == expected, name
        for name, expected in report['initial_product_module_sha256'].items():
            assert digest(committed(module_path(name))) == expected, name
        assert digest(entries[prefix + 'profile/scratchpad/globalPlugins/resonanceAcceptance.py']) == report['observer_sha256']
        assert digest(entries[prefix + 'profile/nvda.ini']) == report['nvda_profile_sha256']

        transcript = entries[prefix + 'profile/resonance-speech.jsonl']
        events = [json.loads(line) for line in transcript.decode('utf-8-sig').splitlines() if line.strip()]
        by_sequence = {row['sequence']: row for row in events}
        assert digest(transcript) == report['transcript_sha256']
        assert len(events) == len(by_sequence) == report['transcript_records']
        assert report['nvda'] == next(row for row in events if row['kind'] == 'ready')
        assertions = report['speech_assertions']
        assert len(assertions) == len({row['name'] for row in assertions}) == 27
        assert [(a['name'],a['required_text']) for a in assertions] == [(a['name'],a['required_text']) for a in previous_reports[locale]['speech_assertions']]
        assert tuple(row['name'] for row in assertions if row['name'].startswith('favorite ')) == FAVORITES
        previous, speech = 0, []
        for assertion in assertions:
            sequences = assertion['sequences']
            assert sequences and min(sequences) > previous and sequences == sorted(sequences)
            previous = max(sequences)
            rows = [by_sequence[seq] for seq in sequences]
            assert all(row['kind'] == 'synth_speech' and row['synth'] == 'espeak'
                       and row['pid'] == report['nvda']['pid']
                       and row['focus']['process_id'] == report['product_pid'] for row in rows)
            assert [row['text'] for row in rows] == assertion['actual_text']
            joined = ' '.join(row['text'] for row in rows).casefold()
            assert all(part.casefold() in joined for part in assertion['required_text'])
            if assertion['name'] == 'favorite rights review' or assertion['name'].startswith('Studio read-only plan '):
                assert all(row['focus']['window_handle'] == assertion['focus_handle']
                           and row['focus']['name'] == assertion['focus_name']
                           and 'READONLY' in row['focus']['states'] for row in rows)
            if assertion['name'] in FAVORITES:
                speech.append(dict(name=assertion['name'], required_text=assertion['required_text'],
                    sequences=sequences, source_kind='synth_speech', exact_pid_and_current_product_focus=True,
                    chronological_freshness=True))
        checks = report['checks']
        start = checks.index('favorite Studio opened by native accelerator')
        end = checks.index('original research source and evidence unchanged')
        previous_checks = previous_reports[locale]['checks']
        def semantic_checks(values):
            return [value for value in values if not value.endswith((' Tab', ' fresh focus'))]
        assert semantic_checks(previous_checks) == semantic_checks(checks)
        navigation_delta = dict(previous_check_events=len(previous_checks), current_check_events=len(checks),
            fewer=dict(Counter(previous_checks)-Counter(checks)),
            additional=dict(Counter(checks)-Counter(previous_checks)),
            ordered_non_navigation_checks_identical=True)
        added_modules=sorted(set(report['product_module_sha256'])-set(previous_reports[locale]['product_module_sha256']))

        favorite = report['studio_favorites']
        assert favorite['status'] == 'PASS' and favorite['routes'] == ['save', 'reuse', 'remove', 'reopen']
        assert favorite['source_preserved'] is True and favorite['reopened_by_keyboard'] is True
        assert len(favorite['artifacts']) == 7
        blobs = {name: entries[prefix + name] for name in favorite['artifacts']}
        assert all(digest(blobs[name]) == expected for name, expected in favorite['artifacts'].items())
        assert blobs['favorite-original.wav'] == blobs['favorite-retained.wav']
        with wave.open(BytesIO(blobs['favorite-original.wav']), 'rb') as wav:
            assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()) == (1, 2, 8000, 8000)
        pcm_hash, recipe = digest(blobs['favorite-original.wav']), blobs['favorite-recipe.json'].decode('utf-8')
        assert json.loads(recipe)['sha256'] == pcm_hash and json.loads(recipe)['rights'] == RIGHTS
        projects, scripts, clips = {}, {}, {}
        for stage in ('baseline', 'saved', 'reused', 'removed'):
            project = json.loads(blobs['favorite-' + stage + '.json'])
            document_output_settings(project, invalid_message='Invalid retained native document')
            assert project['project_id'] == favorite['project_id'] and project['input_kind'] == 'script'
            draft = NarrationDraft.from_dict(project['draft'])
            assert draft.source_text == '# Favorite fixture\n[duration 1]\n'
            plan = parse_script(draft.text)
            assert len(plan.scenes) == 1
            projects[stage], scripts[stage], clips[stage] = project, draft.text, [asdict(c) for c in plan.scenes[0].clips]
        assert [projects[s]['version'] for s in projects] == [2, 4, 4, 2]
        assert scripts['baseline'] == scripts['saved'] and scripts['reused'] == scripts['removed']
        assert [len(clips[s]) for s in clips] == [1, 1, 2, 2]
        original, = clips['baseline']
        assert {k: original[k] for k in CONTROLS} == CONTROLS
        assert all(clips[s][0] == original for s in ('saved', 'reused', 'removed'))
        saved, = projects['saved']['asset_favorites']
        assert saved['name'] == NAME and saved['rights'] == RIGHTS and saved['provenance'] == PROVENANCE
        assert saved['recipe'] == recipe and saved['sha256'] == pcm_hash
        assert saved['clip'] == {**original, 'start': 0, 'title': NAME}
        assert projects['reused']['asset_favorites'] == [saved]
        reused = clips['reused'][1]
        assert reused['id'] != original['id'] and reused == {**saved['clip'], 'id': reused['id'], 'start': .5}
        assert clips['removed'] == clips['reused'] and not projects['removed'].get('asset_favorites')
        assert [choice['choice'] for choice in report['studio_close_choices']] == ['cancel', 'discard', 'save']
        for key in ('studio_saved_copy', 'studio_discarded_copy'):
            copy = report[key]
            assert digest(entries[prefix + copy['artifact']]) == copy['sha256']
        assert report['studio_discarded_copy']['sha256'] == report['studio_discarded_copy']['baseline_sha256']
        assert report['studio_saved_copy']['source_preserved'] and report['studio_saved_copy']['edited_copy_reopened']

        contracts = json.loads(entries['source-contracts.json'].decode('utf-8-sig'))
        contract_log = entries['source-contracts.txt'].decode('utf-8-sig')
        case_headers = re.findall(r'^(test_\S+ \([^\r\n]+?\))', contract_log, re.M)
        assert contracts['tests'] == len(case_headers) == len(set(case_headers)) == 509
        assert all(contracts[key] == 0 for key in ('failures', 'errors', 'skipped', 'expected_failures', 'unexpected_successes'))
        for name, expected in contracts['diagnostic_inputs_sha256'].items():
            assert digest(committed(name)) == expected
        audio = report['loopback_render_audio']; endpoint = runtime['render_capture']['endpoint']
        assert audio['status'] == audio['binding_status'] == 'PASS'
        assert audio['selected_endpoint'] == audio['binding_before'] == audio['binding_after'] == endpoint == report['selected_render_endpoint']
        assert audio['cleanup'] == 'OWNED_RESOURCES_CLOSED' and audio['ended_by'] == 'owner_stop'
        assert audio['capture_error'] is None and not audio['capture_errors']
        assert audio['signal_packets'] >= 10 and audio['nonzero_samples'] > 0
        assert audio['packet_count'] == len(audio['packets']) >= 10
        assert audio['speaker_or_process_identity'] == 'NOT_ESTABLISHED'
        assert len(entries[prefix + 'synthetic-research-output.wav']) == audio['wav_bytes']
        assert digest(entries[prefix + 'synthetic-research-output.wav']) == audio['wav_sha256']
        for name, expected in audio['source_helper_sha256'].items():
            assert digest(committed('carr-library/scripts/' + name)) == expected
        audio_cleanup = json.loads(entries['nvda-audio.json'].decode('utf-8-sig'))
        assert audio_cleanup['status'] == audio_cleanup['cleanup'] == audio_cleanup['held_inputs_unchanged'] == 'PASS'
        sampler = report['audio_session_sampler']
        assert digest(entries[prefix + sampler['report_file']]) == sampler['report_sha256']
        console = entries[f'director-{locale}-console.txt'].decode('utf-8-sig')
        exceptions = Counter(re.findall(r'Windows fatal exception: code (0x[0-9a-f]+)', console))
        log = entries[prefix + 'nvda.log'].decode('utf-8-sig')
        warnings = Counter(level + ' ' + component.strip() for level, component in re.findall(
            r'^(DEBUGWARNING|WARNING|ERROR|CRITICAL) - ([^(]+)', log, re.M))
        native_results[locale] = dict(status='PASS', source_commit=HEAD, product_modules_verified=len(report['product_module_sha256']), added_modules=added_modules,
            probe_sha256=report['probe_sha256'], owned_support_sha256=report['owned_support_sha256'],
            observer_sha256=report['observer_sha256'], runtime_version=runtime['version'],
            runtime_installer_sha256=runtime['download_sha256'], runtime_executable_sha256=runtime['executable_sha256'],
            product_ui_language=locale, nvda_ui_language=report['nvda_ui_language'], synth_voice=report['nvda']['voice'],
            check_events=len(checks), distinct_check_labels=len(set(checks)), director_check_events=start+len(checks)-end,
            favorite_check_events=end-start, navigation_delta=navigation_delta, speech_assertions=27, retained_director_speech_assertions=19,
            favorite_speech_assertions=speech, event_kind_counts=dict(Counter(row['kind'] for row in events)),
            transcript_sha256=digest(transcript), transcript_records=len(events), keyboard_events=len(report['keyboard_events']),
            favorite_artifact_hashes=favorite['artifacts'], retained_fixture_semantics='PASS',
            favorite_pcm_format=dict(channels=1,sample_width_bytes=2,sample_rate=8000,frames=8000),
            native_contract_cases=contracts['tests'], native_contract_modules=len(contracts['modules'])+len(contracts['external_modules']),
            nvda_shutdown=report['nvda_shutdown'], actual_probe_exit_code=outcome['exit_code'],
            owned_endpoint_cleanup='PASS', loopback_wav_sha256=audio['wav_sha256'],
            loopback_signal_packets=audio['signal_packets'], loopback_discontinuities=audio['discontinuities'],
            loopback_timestamp_errors=audio['timestamp_errors'], audio_process_identity='NOT_ESTABLISHED',
            console_windows_exception_diagnostics=dict(exceptions), nvda_warning_groups=dict(warnings),
            native_result_sha256=digest(entries[prefix+'result.json']))

    workflow = '.github/workflows/res06-nvda-director-source.yml'
    assert committed(workflow) == git('show', BASE + ':' + workflow)
    probe_path = 'carr-library/tests/ui/native_nvda_research_smoke.py'
    before, after = ast.parse(git('show', BASE + ':' + probe_path)), ast.parse(committed(probe_path))
    preserved = ['director_voice_discovery_snapshot','director_modal_to_close','director_unwind_step','fail',
                 'close_choice','retire_director_nvda','speech_since','spoken','speech','walk']
    for name in preserved:
        old = [ast.dump(n, include_attributes=False) for n in ast.walk(before) if isinstance(n,ast.FunctionDef) and n.name == name]
        new = [ast.dump(n, include_attributes=False) for n in ast.walk(after) if isinstance(n,ast.FunctionDef) and n.name == name]
        assert old and old == new, name

    old_steps=[ast.dump(n,include_attributes=False) for n in ast.walk(before) if isinstance(n,ast.FunctionDef) and n.name=='step']
    step_delta=0
    for node in ast.walk(after):
        if isinstance(node,ast.FunctionDef) and node.name=='step':
            for call in ast.walk(node):
                if isinstance(call,ast.Call) and isinstance(call.func,ast.Name) and call.func.id=='director_voice_discovery_snapshot':
                    for kw in call.keywords:
                        if kw.arg=='waiting_control':
                            value=kw.value
                            assert isinstance(value,ast.Call) and isinstance(value.func,ast.Attribute)
                            assert isinstance(value.func.value,ast.Name) and value.func.value.id=='state' and value.func.attr=='get'
                            assert len(value.args)==2 and isinstance(value.args[0],ast.Constant) and value.args[0].value=='director_voice_discovery_control'
                            kw.value=value.args[1]
                            step_delta+=1
    new_steps=[ast.dump(n,include_attributes=False) for n in ast.walk(after) if isinstance(n,ast.FunctionDef) and n.name=='step']
    assert step_delta==1 and old_steps==new_steps

    selected, manifest, excluded = {}, [], []
    for locale in ('en','uk'):
        meta = archive_specs[locale][1]
        for name, raw in sorted(archives[locale].items()):
            if '/scratchpad/' in name or '/addonStore/' in name or Path(name).suffix.lower() not in ('.json','.jsonl','.txt','.log','.stderr','.ini'):
                excluded.append(dict(locale=locale, original_entry=name, bytes=len(raw), sha256=digest(raw)))
                continue
            raw.decode('utf-8-sig')
            public = locale + '/' + name
            assert not Path(public).is_absolute() and '..' not in Path(public).parts
            selected[public] = raw
            manifest.append(dict(path=public, artifact_id=meta['id'], original_archive_sha256=meta['digest'][7:],
                original_entry=name, bytes=len(raw), crc32=f'{entry_tables[locale][name].CRC:08x}', sha256=digest(raw)))
    def build_archive():
        output = BytesIO()
        with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
            for name, raw in sorted(selected.items()):
                info=zipfile.ZipInfo(name,(1980,1,1,0,0,0)); info.create_system=3; info.external_attr=0o100644<<16
                info.compress_type=zipfile.ZIP_DEFLATED
                archive.writestr(info,raw,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
        return output.getvalue()
    bundle=build_archive()
    assert bundle==build_archive()
    with zipfile.ZipFile(BytesIO(bundle)) as archive:
        assert archive.testzip() is None and set(archive.namelist()) == set(selected)
        assert all(archive.read(name)==raw for name,raw in selected.items())
    (directory/'native-text-evidence.zip').write_bytes(bundle)
    manifest_doc=dict(schema=1, native_run_id=origin['native_run']['id'], source_commit=HEAD,
        archive_sha256=digest(bundle), archive_bytes=len(bundle), entries=manifest, excluded_entries=excluded,
        policy='Byte-exact UTF-8 logs/receipts only; no WAV/PCM, bytecode, copied plugin source, or addon-store cache.',
        deterministic='Sorted entries, fixed 1980 ZIP timestamps, fixed Unix 0644 mode, DEFLATE level9; two builds byte-identical.')
    (directory/'native-text-manifest.json').write_text(json.dumps(manifest_doc,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    result=dict(schema=1, reviewer='independent plan6_closure agent',
        decision='ACCEPT_SCOPED_ACTUAL_SOURCE_AND_FAVORITES_NVDA_QUALIFICATION', blocking_findings=[],
        source_commit=HEAD, tree=TREE, source_tree=source_tree, test_tree=test_tree,
        approved_local_donor='583b929782594ec028e8cbedeb87309b03087a56', exact_reviewed_tree_preserved=True,
        native_run=origin['native_run'], source_run=origin['source_run'], source_results=source_results,
        native_results=native_results, preserved_required_gates=dict(native_workflow_byte_identical_to=BASE,
          native_workflow_blob=ref('rev-parse',HEAD+':'+workflow), preserved_function_asts=preserved,
          step_change='Only timeout-diagnostic waiting_control now takes the explicit Cancel control with the original predicate fallback; all other step AST nodes identical.',
          current_discovery_wait='Script is immediately editable/enabled; wait still requires script enabled AND Cancel disabled at the unchanged30-second bound.',
          speech_timeout_seconds=12, discovery_timeout_seconds=30, director_outer_timeout_seconds=300),
        public_evidence=dict(archive='native-text-evidence.zip',sha256=digest(bundle),entries=len(manifest),
          excluded_entries=len(excluded),manifest='native-text-manifest.json',
          manifest_sha256=digest((directory/'native-text-manifest.json').read_bytes())),
        diagnostics_note='Successful explicit gates and normal owned exit do not make logs warning-free. All observed Windows exception diagnostics, NVDA DEBUGWARNING entries and loopback discontinuities remain intact; audio speaker/process identity remains NOT_ESTABLISHED.',
        previous_exact_primary_proof=dict(commit=BASE,run_id=48429049457,public_text_archive_sha256=digest(previous_raw),retained=True),
        prior_failures='Initial source failures, both 475-check native speech failures and secondary shutdown timeouts at 05dc2340 remain preserved FAIL in the earlier ci-correction evidence; this successor does not rewrite them.',
        scope_limits=['Automated native keyboard and NVDA synthesizer-input qualification on uninstalled source.',
          'Product UI EN and UK are tested; NVDA UI remains English and its selected voice is en or uk respectively.',
          '514 source cases are counted independently per OS; 509 native contract cases independently per locale. Operational check counts vary with focus traversal; repeated executions are not unique-product-test totals.',
          'Favorites native fixture covers same-project save/use/remove/reopen. Cross-project reuse, rights/recipe retention and backups are covered by source suites.',
          'Physical keyboard, physical listening, installed application, application build, production synthesis and model inference remain NOT_RUN.',
          'No whole Plan 3 closure or merge/control update is asserted.'],
        reviewer_execution='Verified original ZIP CRC/digests, exact Git bytes, all source contracts, transcript sequence and owner bindings, all retained fixture semantics, immutable gates, and deterministic byte-exact public archive. No native run, test suite, model, remote mutation or merge was performed.')
    (directory/'independent-review.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(decision=result['decision'],review_sha256=digest((directory/'independent-review.json').read_bytes()),
        archive_sha256=digest(bundle),archive_bytes=len(bundle),public_entries=len(manifest),excluded_entries=len(excluded)),indent=2))


if __name__ == '__main__':
    main()
