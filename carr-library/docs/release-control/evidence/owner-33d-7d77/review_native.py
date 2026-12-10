"""Read the original installed qualification; never rerun its application."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import subprocess
import zipfile

ROOT = Path(__file__).parent
REPO = Path('/workspace/scratch/7d77b6777852/resonance-20261210')
APP = '33d3f8d62dc22b079b6f6fa43b8267791d51d94e'


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


audit = module(ROOT / 'original_handoff_verifier.py', 'original_verifier')
raw = (ROOT / 'native-original.zip').read_bytes()
meta = json.loads((ROOT / 'native-artifact.json').read_bytes())
assert len(raw) == meta['size_in_bytes'] and meta['digest'] == 'sha256:' + digest(raw)
files = audit.read_zip(raw)
assert len(files) == 51
objects = {name: audit.decode(data) for name, data in files.items() if name.endswith('.json')}
wheel_name = 'universal_research_library-0.2.0.dev3-py3-none-any.whl'
wheel_path = ROOT / wheel_name
with wheel_path.open('xb') as stream:
    stream.write(files[wheel_name])
verifier = module(REPO / 'carr-library/packaging/source_wheel.py', 'source_wheel')
expected = subprocess.check_output(['git', '-C', str(REPO), 'show', APP + ':carr-library/packaging/source_wheel.py'])
assert Path(verifier.__file__).read_bytes() == expected
wheel_review = verifier.verify_application_wheel(wheel_path, REPO, APP)
assert wheel_review == objects['application-source.json']
assert wheel_review['payload_files'] == 606 and wheel_review['required_runtime_files'] == 534
with zipfile.ZipFile(io.BytesIO(files[wheel_name])) as wheel:
    wheel_bytes = {name: wheel.read(name) for name in wheel.namelist() if not name.endswith('/')}


def source_hashes(record):
    hashes = record['source_sha256']
    for name, value in hashes.items():
        prefix = name.replace('.', '/')
        paths = [candidate for candidate in (prefix + '.py', prefix + '/__init__.py') if candidate in wheel_bytes]
        assert len(paths) == 1, name
        assert digest(wheel_bytes[paths[0]]) == value, name
    return len(hashes)


binding = objects['core-installation-binding.json']
assert binding['status'] == 'PASS' and binding['source_commit'] == APP
for field, filename in (
    ('core_manifest_sha256', 'core-bundle-manifest.json'),
    ('local_manifest_sha256', 'local-bundle-manifest.json'),
    ('native_manifest_sha256', 'native-runtime-manifest.json'),
    ('windows_qualification_sha256', 'windows-qualification.json'),
):
    assert binding[field] == digest(files[filename])
desktop = objects['installed-desktop.json']
assert desktop['status'] == 'PASS' and desktop['source_commit'] == APP
assert desktop['manifest_sha256'] == binding['local_manifest_sha256']
desktop_count = source_hashes(desktop)
ocr = objects['native-ocr-controls.json']
assert ocr['result'] == 'PASS' and not ocr['errors'] and ocr['failed_stage'] is None
assert len(ocr['checks']) == ocr['check_count'] == 26
ocr_count = source_hashes(ocr)
studio = objects['installed-piper-identity.json']
actual_studio = objects['installed-piper-result.json']
assert studio['status'] == actual_studio['status'] == 'PASS'
assert studio['source_commit'] == actual_studio['source_commit'] == APP
assert studio['exact_python_files'] == 534 and studio['actual_synthesis_calls'] == 5
assert studio['result_sha256'] == digest(files['installed-piper-result.json'])
assert [item['name'] for item in actual_studio['phases']] == studio['actual_studio_phases']
assert all(item['status'] == 'PASS' for item in actual_studio['phases'])
nvda = objects['installed-nvda/result.json']
assert nvda['status'] == 'PASS' and nvda['source_commit'] == APP
assert nvda['selected_synthesizer'] == 'oneCore'
locales = {}
for language in ('en', 'uk'):
    record = objects['installed-nvda/' + language + '/result.json']
    assert record == next(row for row in nvda['languages'] if row['language'] == language)
    assert record['source_commit'] == APP and record['status'] == 'PASS'
    for field in ('actual_nvda_queued_speech', 'native_keyboard', 'ordinary_shutdown', 'nvda_ordinary_exit', 'app_owned_job_identity'):
        assert record[field] == 'PASS'
    assert record['native_window_destroyed'] is True
    events = [json.loads(line) for line in files['installed-nvda/' + language + '/nvda-events.jsonl'].decode('utf-8-sig').splitlines() if line.strip()]
    assert len(record['speech_checks']) == 5
    for check in record['speech_checks']:
        observed = check['evidence']
        assert observed in events and observed['kind'] == 'queued_speech'
        assert observed['target_pid'] == observed['focus']['process_id'] == record['app_pid']
        assert observed['nvda_pid'] == record['nvda_pid']
        assert check['expected'] in observed['text'] and observed['synthesizer'] == 'oneCore'
    locales[language] = dict(status='PASS', source_module_hashes=source_hashes(record), primary_events=len(events), matched_speech_observations=5, native_input_records=len(record['keyboard']), owned_shutdown='PASS', actual_audio='NOT_ESTABLISHED')
suites = {}
for name in ('installed-contracts.txt', 'installed-audio-export-contracts.txt'):
    records = re.findall(r'^PASS: (.+?): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+)', files[name].decode('utf-8-sig'), re.M)
    assert records and len({row[0] for row in records}) == len(records)
    assert all(row[2:] == ('0', '0', '0') for row in records)
    suites[name] = dict(modules=len(records), passed=sum(int(row[1]) for row in records), failed=0, skipped=0, sha256=digest(files[name]))
report = dict(schema=1, status='PASS', source_commit=APP, native_run=48498095821, native_job=148985301447,
    original_artifact=dict(id=meta['id'], bytes=len(raw), sha256=digest(raw), entries=len(files), all_member_crc='PASS'),
    canonical_wheel_source=wheel_review, exact_binding_hashes='PASS', native_desktop_source_modules=desktop_count,
    native_ocr_controls=26, native_ocr_source_modules=ocr_count, installed_suites=suites,
    actual_studio=dict(phases=len(studio['actual_studio_phases']), synthesis_calls=5, verified_python_files=534, backup_restore_and_cache_reuse='PASS'),
    nvda=locales, manual_nvda='NOT_RUN', physical_listening='NOT_RUN', independent_model_quality='NOT_ASSESSED',
    signed_release='NOT_CLAIMED', owner_cmd='SEPARATE_PENDING_RUN_48498659710')
(ROOT / 'independent-native-review.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(report, ensure_ascii=False))
