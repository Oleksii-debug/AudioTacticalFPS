"""Read original native receipts; do not run native input or model inference."""
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).parent
REPO = ROOT.parent / 'library-routes-reconcile'
B30 = 'b30e0b680d37d4fc596bf0431b66b1594b87ec2a'
FIRST_MODEL = '215ce2472ab832bf9443faa9c63ebde521c9c23d'
NATIVE = '784c2952e36e2dc859726e1b3568bfe3fc505181'
PROBE = 'carr-library/tests/ui/native_local_research_smoke.py'


def git(*args):
    return subprocess.check_output(['git', '-C', str(REPO), *args])


def body(ref, path):
    return git('show', f'{ref}:{path}')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def check_predicates(raw):
    return Counter(ast.dump(n.args[1], include_attributes=False)
        for n in ast.walk(ast.parse(raw)) if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name) and n.func.id == 'check')


old_probe, new_probe = body(FIRST_MODEL, PROBE), body(NATIVE, PROBE)
assert git('show', '-s', '--format=%P', NATIVE).decode().split() == [FIRST_MODEL]
assert git('diff', '--name-only', FIRST_MODEL, NATIVE).decode().splitlines() == [PROBE]
assert check_predicates(old_probe) == check_predicates(new_probe)
assert sum(check_predicates(old_probe).values()) == 35
assert git('rev-parse', f'{FIRST_MODEL}:carr-library/src') == git('rev-parse', f'{NATIVE}:carr-library/src')
assert digest(new_probe) == 'ec766f8ff233b1d74953aa89a1afb272dea5ae31d7cf83e841f0eeb31bf81e29'
assert 'seconds=15' in new_probe.decode() and 'deadline = started + 90' in new_probe.decode()

paths = {
    'probe_sha256': PROBE,
    'provider_observer_sha256': 'carr-library/tests/ui/probe_literature_matrix_providers.py',
    'provider_validator_sha256': 'carr-library/tests/ui/native_federated_provider_smoke.py',
}
source_paths = {
    'carr_library.research.local_answers': 'carr-library/src/carr_library/research/local_answers.py',
    'carr_library.ui.research_answers': 'carr-library/src/carr_library/ui/research_answers.py',
}
records = []
for revision, ref, run, job, artifact, expected_digest in (
    ('b30', B30, 48332468959, 148404397559, 16300562146,
     'd8e2a1e6b9312917f49a8e75e2c0632cc34a6765ff9746cc69debc722f76fa26'),
    ('784', NATIVE, 48334677165, 148412296628, 16298374974,
     '7b5ce2675efe06604baa1fdf321d365dae2455d6ebafdd6ca170d5fc8bc1d125'),
):
    archive_path = ROOT / f'grounded-{revision}-native-{run}.zip'
    archive = archive_path.read_bytes()
    assert digest(archive) == expected_digest
    primary_log = (ROOT / f'{revision}-native-primary.log').read_text()
    log_reports = []
    for line in primary_log.splitlines():
        if '{"status": ' in line and '"language": ' in line and '"native_menus": ' in line:
            log_reports.append(json.loads(line[line.index('{"status": '):]))
    with zipfile.ZipFile(archive_path) as z:
        assert z.read('source-commit.txt').decode('utf-8-sig').strip() == ref
        assert z.read('product-tree.txt').decode('utf-8-sig').strip() == git(
            'rev-parse', f'{ref}:carr-library').decode().strip()
        runtime = json.loads(z.read('source-runtime.json').decode('utf-8-sig'))
        assert runtime['application_installed'] is False
        assert 'wxWidgets 3.2.8' in runtime['wx']
        languages = ('en',) if revision == 'b30' else ('en', 'uk')
        assert ('native-uk.json' in z.namelist()) is (revision == '784')
        assert len(log_reports) == len(languages)
        results = []
        for language in languages:
            raw = z.read(f'native-{language}.json')
            report = json.loads(raw)
            assert report in log_reports
            assert report['language'] == language and report['platform'] == 'Windows'
            for key, path in paths.items():
                assert report[key] == digest(body(ref, path)), key
            assert report['source_sha256'] == {key: digest(body(ref, path))
                for key, path in source_paths.items()}
            assert report['model_transport'] == 'SYNTHETIC_NO_NETWORK'
            assert report['actual_model'] == 'NOT_RUN_BY_THIS_PROBE'
            assert report['physical_keyboard'] == report['nvda'] == 'NOT_RUN'
            result = dict(language=language, status=report['status'],
                report_sha256=digest(raw), elapsed_seconds=report['native_scenario_seconds'],
                check_count=len(report['checks']), keyboard_events=report['keyboard_events'])
            if revision == 'b30':
                assert report['status'] == 'FAIL' and len(report['checks']) == 5
                assert report['keyboard_events'] == [dict(key=65, modifiers=1, owner_hwnd=196928)]
                assert 'Waiting for native Academic menu opening' in report['errors'][0]
                assert report['errors'][1] == 'Native research route exceeded 90 seconds.'
                menu, = report['native_menus']
                before, after = menu['native_observations']
                assert before['foreground_hwnd'] == 196928 and after['foreground_hwnd'] == 66330
                assert all(row['thread'] == row['calling_thread'] == 8060 and row['process'] == 1524
                    and row['flags'] == 1 and row['menu_owner_hwnd'] == 0
                    and row['in_menu'] is False and row['highlighted'] == []
                    for row in (before, after))
                assert menu['opened'] is False and menu['selected'] is None
                assert report['native_providers'] == report['button_key_activations'] == report['wx_menu_events'] == []
                result.update(errors=report['errors'], menu_observations=[before, after],
                    uk='NOT_RUN', raw_windows_native_field=report['windows_native'],
                    unexpected_window_identity='UNRESOLVED; same owned GUI thread observed, no dialog name recorded',
                    next_source='The later784 successor changes the actual keys; this first b30 outcome remains FAIL.')
            else:
                assert report['status'] == report['windows_native'] == 'PASS' and report['errors'] == []
                assert len(report['checks']) == 113 and len(report['keyboard_events']) == 106
                assert report['native_scenario_seconds'] < 90
                assert len(report['native_menus']) == 4
                assert [m['epoch'] for m in report['native_menus']] == [1, 2, 3, 4]
                events = report['keyboard_events']
                entry_indices = [i for i, e in enumerate(events) if e['key'] == 349]
                assert len(entry_indices) == 4
                menu_summaries = []
                for menu, entry in zip(report['native_menus'], entry_indices):
                    assert menu['entry_keys'] == 'F10/Home/Right by actual top-menu index/Down'
                    assert menu['opened'] and menu['closed'] and menu['selected'] == menu['target']
                    assert menu['native_target'] == menu['target'] & 0xffff
                    assert menu['highlights'][-1] == menu['target']
                    position = menu['top_index']
                    expected_keys = [349, 313, *([316] * position), 317, 313,
                        *([317] * (len(menu['highlights']) - 1)), 13]
                    actual = events[entry:entry + len(expected_keys)]
                    assert [e['key'] for e in actual] == expected_keys
                    owner = menu['native_observations'][0]['owner_hwnd']
                    assert all(e['modifiers'] == 0 and e['owner_hwnd'] == owner for e in actual)
                    history = menu['native_observations']
                    assert len(history) == 15
                    assert all(h['menu_bar'] == menu['menu_bar'] and h['menu'] == menu['hmenu'] for h in history)
                    focused_positions = {tuple(h['bar_highlighted']) for h in history if h['bar_focused']}
                    assert all((i,) in focused_positions for i in range(position + 1))
                    active = [h for h in history if h['popup_hwnd']]
                    assert active and any(h['highlighted'] == [menu['native_target']] for h in active)
                    assert all(h['popup_thread'] == h['thread'] == h['calling_thread']
                        and h['popup_process'] == h['process'] and h['foreground_hwnd'] == owner
                        and h['menu_owner_hwnd'] == owner and h['in_menu'] for h in active)
                    menu_summaries.append(dict(epoch=menu['epoch'], top_index=position,
                        target=menu['target'], native_target=menu['native_target'], selected=menu['selected'],
                        opened=True, closed=True, raw_entry_keys=expected_keys,
                        owner_hwnd=owner, observations=len(history), highlighted_commands=len(menu['highlights'])))
                assert len(report['button_key_activations']) == 11
                assert all(row['observed'] for row in report['button_key_activations'])
                assert len(report['native_providers']) == 11
                for provider in report['native_providers']:
                    assert provider['status'] == 'PASS'
                    target, = provider['targets']; row, = provider['rows']
                    assert row['control'] == target['control'] and row['hwnd'] == target['hwnd']
                    uia, msaa = row['uia'], row['msaa']
                    assert uia['result'] == msaa['result'] == 'OBSERVED'
                    assert uia['name'] == msaa['name'] == target['expected_name']
                    assert uia['role'] == target['expected_uia_role'] and msaa['role'] == target['expected_msaa_role']
                    assert uia['enabled'] and uia['focusable'] and uia['has_focus'] == target['expected_focus']
                    assert bool(msaa['state'] & 4) == target['expected_focus']
                    if 'expected_value' in target:
                        normalize = lambda s: s.replace('\r\n', '\n').replace('\r', '\n')
                        for observed in (uia['value_observation'], msaa['value_observation']):
                            assert observed['result'] == 'OBSERVED' and observed['complete']
                            assert normalize(observed['value']) == normalize(target['expected_value'])
                assert report['native_menu_cleanup'] == []
                result.update(menus=menu_summaries, native_provider_checks=11,
                    observed_button_events=11, forced_menu_cleanup=False,
                    source_hashes=report['source_sha256'])
            results.append(result)
        records.append(dict(revision=ref, run_id=run, native_job_id=job, artifact_id=artifact,
            artifact_sha256=expected_digest, artifact_bytes=len(archive),
            artifact_entries={name: digest(z.read(name)) for name in z.namelist()},
            native_results=results))

log = (ROOT / '784-native-primary.log').read_text()
assert '222 passed in 1.74s' in log
assert 'junit_passed=222, failed=0, skipped=0, pytest_exit=0' in log
proof = dict(schema=1, verdict='EXACT784_NATIVE_ACCEPTED_B30_FAILURE_RETAINED',
    primary=records,
    source_review=dict(native_commit=NATIVE, parent=FIRST_MODEL,
        changed_paths=[PROBE], native_blob='ede63f08270c9bbaee6272b44297be45923a1e02',
        native_sha256=digest(new_probe), original_check_predicates=35, current_check_predicates=35,
        all_original_check_predicates_identical=True,
        assertion_label_change='Alt+A opened... renamed native keyboard opened...; predicate unchanged.',
        retained_menu_contract='Exact observed menu bar/popup/PID/thread, fresh epoch/highlight, exact target before Return, original owned keyboard and UIA/MSAA guards.',
        sequence='F10/Home/Right by actual top-menu index/Down, then existing submenu Home/Down/exact-target/Return',
        wait_seconds=15, scenario_seconds=90,
        microsoft_contracts=['https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getmenubarinfo',
            'https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-menubarinfo']),
    first_actual_model_authority=dict(source=FIRST_MODEL, run_id=48333768624, job_id=148409054303,
        actual_model_outputs_read_by_this_review=False, inference_started_by_this_review=False,
        native_success_does_not_replace_semantic_review=True,
        all_other_paths_identical_between215_and784=True,
        runtime_tree=git('rev-parse', f'{NATIVE}:carr-library/src').decode().strip(),
        service_sha256='2d6fa91fc8d7f91fa6ada826ab4b76163676f2c4506cba555b75e20a10680c31',
        coupled784_model_job=148412295559, coupled784_model_result='NOT_USED; not an independent qualification or replacement first output'),
    dynamic_menu_source=dict(module='tests/ui/test_res13_dynamic_menu_registration.py',
        passed=222, failed=0, skipped=0, seconds=1.74, evidence='Exact784 primary native-job decoded log'),
    limitations=['Actual F10 traversal is qualified; Alt+A success is not claimed.',
        'The exact unexpected b30 dialog identity remains unobserved.',
        'Synthetic transport only; no model quality claim from this native probe.',
        'No physical keyboard, NVDA speech, paid provider request or final application installation.'],
    whole_plan6_status='NOT_CLAIMED')
(ROOT / 'b30-784-native-review.json').write_text(
    json.dumps(proof, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(dict(verdict=proof['verdict'], artifacts=[dict(run=r['run_id'], job=r['native_job_id'],
    artifact=r['artifact_id'], sha256=r['artifact_sha256'], results=[dict(language=n['language'],
    status=n['status'], checks=n['check_count']) for n in r['native_results']]) for r in records],
    original_check_predicates=35, dynamic_menu_cases=222), ensure_ascii=False, indent=2))
