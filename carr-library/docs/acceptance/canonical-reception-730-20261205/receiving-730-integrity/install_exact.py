"""Preserve and install the newly built receiving wheel without downloads."""
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess

REPO = Path('/resonance-work-65d05310cdc5/integration-work')
WORK = Path('/resonance-work-65d05310cdc5/reader-reception-730934-qualification')
EVIDENCE = WORK / 'evidence'
COMMIT = '730934e44f4761453443677a36336aaf78c03c84'
PYTHON = WORK / 'environment/bin/python'
WORKSPACE = Path('/workspace/scratch/65d05310cdc5')
record = json.loads((EVIDENCE / 'wheel-source-verification.json').read_text())
assert record['state'] == 'PASS' and record['source_commit'] == COMMIT
assert record['verification']['payload_files'] == 554
assert record['python_module_count'] == 482
wheel = Path(record['wheel'])
assert sha256(wheel.read_bytes()).hexdigest() == record['wheel_sha256']
old = {
    'installed-c1d6-qualification': '8fc7ab9b4be1bf336d9b14094e1198d7abdbc540187989a5823bfd25c69b5d37',
    'installed-adf9f2f9-qualification': '4e9147f23ebbd7aa710563ff00dd3b724fb919bb61cf1ad12e3c92f96d0b58ef',
    'installed-69a59b17-qualification': 'db93c00eb5057ef64066bade699ea691d741fb9e60dfc8add706f1e17700b82b',
    'installed-298fb737-qualification': '6e1ad37ea594dbfc87487fd70d01367ab9ad201458300e864522ed54000bd8d8',
}
for directory, expected in old.items():
    assert sha256((WORKSPACE / directory / 'dist' / wheel.name).read_bytes()).hexdigest() == expected
dist = WORKSPACE / 'installed-730934e4-qualification/dist'
dist.mkdir(parents=True)
preserved = dist / wheel.name
assert not preserved.exists()
shutil.copyfile(wheel, preserved)
assert preserved.read_bytes() == wheel.read_bytes()
env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1')
env.pop('PYTHONPATH', None)
verification_command = [str(PYTHON), '-B', str(EVIDENCE / 'verify_existing_wheel.py'),
    '--repo', str(REPO), '--commit', COMMIT, '--wheel', str(preserved),
    '--output', str(EVIDENCE / 'preserved-wheel-source-verification.json')]
subprocess.run(verification_command, check=True, env=env, stdout=subprocess.DEVNULL)
preservation = dict(created_utc=datetime.now(timezone.utc).isoformat(),
    source_commit=COMMIT, original_wheel=str(wheel), preserved_wheel=str(preserved),
    wheel_bytes=preserved.stat().st_size, wheel_sha256=record['wheel_sha256'],
    byte_identical=True, existing_wheels_unchanged=old,
    preserved_file_verifier_command=verification_command,
    source_binding='Exact local frozen receiving commit; remote publication not yet claimed.')
(EVIDENCE / 'wheel-preservation.json').write_text(json.dumps(preservation, indent=2) + '\n')
commands = []
for stem, command in [
    ('install', [str(PYTHON), '-B', '-m', 'pip', 'install', '--no-index', '--no-deps', '--no-compile', str(preserved)]),
    ('pip-check', [str(PYTHON), '-B', '-m', 'pip', 'check']),
]:
    with (EVIDENCE / (stem + '.stdout.log')).open('xb') as log:
        completed = subprocess.run(command, cwd=WORK, env=env, stdout=log, stderr=subprocess.STDOUT)
    raw = (EVIDENCE / (stem + '.stdout.log')).read_bytes()
    zipped = gzip.compress(raw, compresslevel=9, mtime=0)
    assert gzip.decompress(zipped) == raw
    (EVIDENCE / (stem + '.stdout.log.gz')).write_bytes(zipped)
    commands.append(dict(command=command, returncode=completed.returncode,
        stdout_file=stem + '.stdout.log', stdout_bytes=len(raw), stdout_sha256=sha256(raw).hexdigest()))
    if completed.returncode:
        (EVIDENCE / 'install-failure.json').write_text(json.dumps(commands, indent=2) + '\n')
        raise SystemExit(completed.returncode)
origin_code = '''import hashlib,importlib,importlib.metadata as m,json,site,sys,numpy as np
from pathlib import Path
assert np.__version__==m.version('numpy')=='2.3.5'
repo=Path(sys.argv[1]);selected={}
for name in ('carr_library','bootstrap','carr_library.reader._capture_original',
 'carr_library.audio.media_worker','carr_library.conversion.service','carr_library.audio.jobs',
 'carr_library.audio.capture_process','carr_library.ingest.pipeline',
 'carr_library.ingest.publication_settlement','carr_library.extract.ocr_page_coverage',
 'carr_library.ui.literal_edit_name','carr_library.ui.pdfium_credits'):
 module=importlib.import_module(name);path=Path(module.__file__).resolve(strict=True)
 assert path.is_relative_to(Path(sys.prefix).resolve()) and not path.is_relative_to(repo)
 if name=='bootstrap': expected=repo/'carr-library/bootstrap/__init__.py'
 elif name=='carr_library': expected=repo/'carr-library/src/carr_library/__init__.py'
 else: expected=(repo/'carr-library/src').joinpath(*name.split('.')).with_suffix('.py')
 assert path.read_bytes()==expected.read_bytes()
 selected[name]=dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
print(json.dumps(dict(isolated=bool(sys.flags.isolated),bytecode_disabled=bool(sys.flags.dont_write_bytecode),user_site_enabled=site.ENABLE_USER_SITE,python=sys.executable,prefix=sys.prefix,sys_path=sys.path,selected_modules=selected,pytest=m.version('pytest'),reportlab=m.version('reportlab'),numpy_version=np.__version__,numpy_origin=str(Path(np.__file__).resolve())),indent=2))
'''
origin_command = [str(PYTHON), '-I', '-B', '-c', origin_code, str(REPO)]
origin = json.loads(subprocess.check_output(origin_command, cwd=WORK, env=env))
(EVIDENCE / 'installed-origin.json').write_text(json.dumps(origin, indent=2) + '\n')
installation = dict(state='PASS', source_commit=COMMIT,
    wheel_sha256=record['wheel_sha256'], commands=commands,
    origin_command=origin_command, shared_test_environment_modified=False,
    downloads=False, selected_origin_modules=len(origin['selected_modules']),
    all_three_new_runtime_modules_origin_verified=True,
    installed_capture_process_origin_verified=True)
(EVIDENCE / 'install-record.json').write_text(json.dumps(installation, indent=2) + '\n')
print(json.dumps(dict(state='PASS', environment=str(WORK / 'environment'),
    wheel=str(preserved), wheel_sha256=record['wheel_sha256'],
    selected_origin_modules=len(origin['selected_modules'])), indent=2))
