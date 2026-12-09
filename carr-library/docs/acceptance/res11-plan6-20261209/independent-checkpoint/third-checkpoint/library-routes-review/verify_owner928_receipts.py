"""Independent exact-source review of the successful owner928 primary artifacts."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).parent
REPO = ROOT.parent / 'library-routes-reconcile'
HEAD = '928c953ff5dc0547807423381952cc70c276b66d'
RUNTIME = '6548d20f6a3aeb4b0dca2483c3d6eb212ebf00b5'
BASELINE = json.loads((ROOT / 'observer-intake-baseline.json').read_text())
archive = subprocess.check_output(['git', 'archive', HEAD, 'carr-library/src',
    'carr-library/bootstrap', 'carr-library/tests', 'carr-library/pyproject.toml',
    'carr-library/scripts/res15_check_junit.py'], cwd=REPO)
with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
    source = {member.name.removeprefix('carr-library/'): tar.extractfile(member).read()
              for member in tar.getmembers() if member.isfile()}


def require_xml(raw, count, subtests=0):
    xml = ET.fromstring(raw)
    cases = xml.findall('.//testcase')
    assert len(cases) == count
    assert sum(int(s.attrib['tests']) for s in xml) == count + subtests
    assert all(int(s.attrib[key]) == 0 for s in xml for key in ('failures', 'errors', 'skipped'))
    assert not any(n.tag in ('failure', 'error', 'skipped') for n in xml.iter())
    return cases


primary = []
profile_observations = []
for os_name, job, artifact, digest in (
    ('windows', 148399505797, 16298677244, '9897ed7325b73f1df5095e8beeed2349cd1d5e710c41bc6def28a8c66e58fa16'),
    ('linux', 148399506541, 16298179541, '590493db56680ac590dfc83dc7cc13ea6677bc02157a57143e7aab9e3c408eb6'),
):
    path = ROOT / (os_name + '-928-48331101456.zip')
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    with zipfile.ZipFile(path) as z:
        before, after = (json.loads(z.read('source-' + phase + '.json')) for phase in ('before', 'after'))
        assert before['source_sha'] == HEAD and before['runtime_tree'] == RUNTIME
        assert before['application_installed'] is False
        assert set(before['source_files']) == set(source) and len(source) == 2514
        for name, expected in before['source_files'].items():
            assert hashlib.sha256(source[name]).hexdigest() == expected, name
        assert after == dict(status='PASS', files=2514, unchanged=True)
        require_xml(z.read('source.xml'), 2060, 56)
        assert '2060 passed, 56 subtests passed' in z.read('source.log').decode('utf-8')
        assert before['dependencies']['pypdf'] == '7.1.1'
        entry = dict(os=os_name, job_id=job, artifact_id=artifact, archive_sha256=digest,
            source_cases=2060, passing_subtests=56, source_modules=48,
            source_files_verified=2514, source_unchanged=True, pypdf='7.1.1',
            source_xml_sha256=hashlib.sha256(z.read('source.xml')).hexdigest(),
            source_before_sha256=hashlib.sha256(z.read('source-before.json')).hexdigest())
        if os_name == 'linux':
            entry['native'] = dict(status='NOT_RUN', reason='Windows-only scope')
            primary.append(entry)
            continue
        cases = require_xml(z.read('native.xml'), 30)
        assert {(c.get('classname'), c.get('name')) for c in cases} == {
            (row['classname'], row['name']) for row in BASELINE['native_cases']}
        scope = json.loads(z.read('native-scope.json'))
        assert scope == dict(status='PASS', source_sha=HEAD, actual_native_scenarios=12,
            owned_key_dispatch_controls=18, native_nvda='NOT_RUN', physical_keyboard='NOT_RUN',
            final_installation='NOT_RUN')
        entry['native'] = dict(status='PASS', passed=30, failures=0, errors=0, skipped=0,
            actual_scenarios=12, ownership_guards=18, seconds=27.79,
            native_xml_sha256=hashlib.sha256(z.read('native.xml')).hexdigest(),
            original_30_case_identities_preserved=True)
        retained = None
        selected_source = None
        for index, (decision, language) in enumerate((decision, language)
                for decision in ('file_cancel', 'decline', 'confirm') for language in ('en', 'uk')):
            prefix = f'owned-native-cases/test_native_profile_import_kee{index}/'
            receipt = json.loads(z.read(prefix + 'native-profile-restore-receipt.json'))
            assert receipt == dict(status='PASS', language=language, decision=decision,
                                  provider_requests=0, task_approval_inherited=False)
            raw_journal = z.read(prefix + 'native-profile-restore-progress.jsonl')
            rows = [json.loads(line) for line in raw_journal.decode().splitlines()]
            output = z.read(prefix + 'owned-child-output.txt').decode().splitlines()
            grant, = [json.loads(line) for line in output if line.strip()
                      and json.loads(line).get('event') == 'launcher-foreground-permission']
            child, launcher = grant['child_pid'], grant['launcher_pid']
            assert child != launcher and child > 0 and launcher > 0
            assert grant['allowed'] is False  # Actual observation; not inferred success.
            keys = [row for row in rows if row['event'] == 'key-before']
            assert [r['key'] for r in keys] == {
                'file_cancel': [73, 27, 27], 'decline': [73, 13, 13, 27],
                'confirm': [73, 13, 9, 13, 27]}[decision]
            assert keys[0]['modifiers'] == 1
            assert all(row['native']['pid'] == child
                and row['native']['foreground'] == row['expected_handle']
                and row['native']['focus_inside'] for row in keys)
            returned, = [r for r in rows if r['event'] == 'parent-foreground-permission']
            assert returned['allowed'] is True and returned['parent_pid'] == launcher
            assert returned['native']['pid'] == child and not returned['native']['held_keys']
            assert rows[-2]['event'] == 'settings-returned' and rows[-2]['phase'] == 'closed'
            assert max(row['elapsed_ms'] for row in rows) < 25000
            original = z.read(prefix + 'reviewed-profiles.json')
            if selected_source is None:
                selected_source = original
            assert original == selected_source
            source_profiles = json.loads(original)['profiles']
            profiles = json.loads(z.read(prefix + 'owned-application-profile/api-connections.json'))['profiles']
            if retained is None:
                retained = profiles[0]
            assert profiles[0] == retained
            assert len(profiles) == (3 if decision == 'confirm' else 1)
            if decision == 'confirm':
                assert len({p['id'] for p in profiles}) == 3
                assert {p['id'] for p in profiles[1:]}.isdisjoint({p['id'] for p in source_profiles} | {'retained'})
                for imported, original_profile in zip(profiles[1:], source_profiles):
                    assert imported == dict(original_profile, id=imported['id'])
                    assert imported['credential_ref'] is None
            observations = [row for row in rows if row['event'] == 'review-accessible-text']
            details = None
            if decision == 'file_cancel':
                assert observations == []
            else:
                observation, = observations
                observed = observation['receipt']
                ready, = [r for r in rows if r['event'] == 'review-ready']
                native_text, = [r for r in rows if r['event'] == 'review-native-text']
                assert observed['status'] == 'NATIVE_DIALOG_TEXT' and observed['method'] == 'UIA_Name'
                assert observed['pid'] == child and observed['class'] == '#32770'
                assert observed['hwnd'] == observation['native']['foreground']
                assert observed['owner'] in observation['native']['owners']
                assert observed['enabled'] is True and observed['offscreen'] is False
                elements = observed['elements']
                assert all(e['pid'] == child and not e['offscreen'] and e['enabled'] for e in elements)
                content = '\n'.join(e['name'] for e in elements)
                for profile in source_profiles:
                    assert all(profile[field] in content for field in ('name', 'model', 'endpoint'))
                    assert profile['name'] not in native_text['observed']
                disclosure = ('Existing profiles will be kept. Keys and task approvals are not imported. '
                    'Reconnect external accounts before use. Every task still needs separate approval.'
                    if language == 'en' else 'Наявні профілі буде збережено. Ключі та погодження завдань не імпортуються. '
                    'Перед використанням зовнішніх облікових записів підключіться знову. Кожне завдання потребує окремого погодження.')
                assert disclosure in content
                no, = [e for e in elements if e['name'] == 'No']
                yes, = [e for e in elements if e['name'] == 'Yes']
                assert ready['native']['focus'] == observation['native']['focus'] == no['hwnd']
                review_keys = [row for row in keys if row['expected_handle'] == observed['hwnd']]
                assert review_keys[0]['native']['focus'] == no['hwnd']
                if decision == 'confirm':
                    assert [row['key'] for row in review_keys] == [9, 13]
                    assert review_keys[1]['native']['focus'] == yes['hwnd']
                else:
                    assert [row['key'] for row in review_keys] == [13]
                assert observation['elapsed_ms'] - ready['elapsed_ms'] < 8000
                details = dict(pid=child, hwnd=observed['hwnd'], owner=observed['owner'],
                    default_no_hwnd=no['hwnd'], affirmative_hwnd=yes['hwnd'],
                    title=observed['title'], body_sha256=hashlib.sha256(content.encode()).hexdigest(),
                    text_units=observed['text_units'], elements=len(elements),
                    exact_profile_and_disclosure_fields=True, default_no_verified=True,
                    raw_win32_child_text_lacks_profile_body=True,
                    real_tab_then_enter_on_yes_verified=decision == 'confirm')
            profile_observations.append(dict(language=language, decision=decision, status='PASS',
                child_pid=child, launcher_pid=launcher, launcher_grant=False, return_grant=True,
                elapsed_ms=max(r['elapsed_ms'] for r in rows), imported_profiles=len(profiles)-1,
                source_bytes_unchanged=True, no_credentials_or_task_approval_inherited=True,
                journal_sha256=hashlib.sha256(raw_journal).hexdigest(), review=details))
        primary.append(entry)

proof = dict(schema=1, verdict='EXACT_OWNER928_SOURCE_AND_NATIVE_ACCEPTED',
    source_head=HEAD, runtime_tree=RUNTIME, run=48331101456, conclusion='SUCCESS', primary=primary,
    native_profile_receipts=profile_observations,
    original_probe_root_cause='The raw Win32 child-text read contains button captions but omits the profile body; actual UIA Names include every required original field in all four review cases.',
    foreground_causality='All actual owned target guards passed. Launcher-to-child grants returned FALSE in every case; retiring child-to-parent grants returned TRUE. The success does not establish that the launcher grant caused the improvement, nor identify the old foreign PID6980.',
    historical_failures=dict(source392='48323061219 remains FAILURE,26/30 native PASS',
        source170='48327838838 remains FAILURE,27/30 native PASS'),
    composition=dict(local_candidate='2bff4c2815a1224592a0a5d2622d4481567f04cc',
        scope='Owner928 actual proof is distinct from the composition with frozen a3 and the exact assistant fixture/49th-suite addition.',
        receipts=['handoff928-a3-composition-review.json', 'assistant-ranking-composition-review.json']),
    not_run=['native NVDA in this workflow', 'physical keyboard', 'final application build or installation'],
    whole_plan6_status='NOT_CLAIMED')
(ROOT / 'owner928-source-native-review.json').write_text(
    json.dumps(proof, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
print(json.dumps(dict(verdict=proof['verdict'], run=proof['run'], primary=primary,
    profile_cases=len(profile_observations), actual_uia_reviews=sum(r['review'] is not None
    for r in profile_observations)), ensure_ascii=False, indent=2))
