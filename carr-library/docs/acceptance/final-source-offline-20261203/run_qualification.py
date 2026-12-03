"""Execute the already-required offline workflow selection on exact eda9ec."""
import ast
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import time
import tomllib
from packaging.requirements import Requirement

REPO = Path('/workspace/scratch/2c4d37d21fca/delivery-guide-work')
PROJECT = REPO / 'carr-library'
EVIDENCE = Path(__file__).absolute().parent
COMMIT = 'eda9ec2627285b5c9cc26033f19d55aab1b28df5'
WORKFLOW = '.github/workflows/resonance-final-source.yml'

def git(*args):
    return subprocess.check_output(['git', '-C', str(REPO), *args])

assert git('rev-parse', 'HEAD').decode().strip() == COMMIT
assert not git('status', '--porcelain', '--untracked-files=no').strip()
workflow = (REPO / WORKFLOW).read_bytes()
assert workflow == git('show', COMMIT + ':' + WORKFLOW)
selection = re.findall(r'^\s+suites = (\[.*\])$', workflow.decode('utf-8'), re.MULTILINE)
assert len(selection) == 1
suites = json.loads(selection[0])
assert len(suites) == len(set(suites)) == 44
assert all((PROJECT / name).is_file() for name in suites)
(EVIDENCE / 'required-suites.json').write_text(json.dumps(suites, indent=2) + '\n', encoding='utf-8')
project = tomllib.loads((PROJECT / 'pyproject.toml').read_text(encoding='utf-8'))['project']
assert not list(metadata.distributions(name=project['name']))
overrides = {'beautifulsoup4>=4.12,<5': 'beautifulsoup4==4.15.0',
             'openpyxl>=3.1,<4': 'openpyxl==3.1.5', 'packaging>=25,<27': 'packaging==26.4',
             'Pillow>=10.3,<14': 'Pillow==13.0.0'}
declared = project['dependencies'] + project['optional-dependencies']['test'] + project['optional-dependencies']['ocr-language-detection']
requirements = list(dict.fromkeys(overrides.get(value, value) for value in declared))
requirements += re.findall(r'^([A-Za-z0-9_.-]+==[^\s\\]+)',
                           (PROJECT / 'packaging/trusted-client.lock').read_text(), re.MULTILINE)
requirement_identity = []
for raw in requirements:
    requirement = Requirement(raw)
    version = metadata.version(requirement.name)
    assert version in requirement.specifier, (raw, version)
    requirement_identity.append({'requirement': raw, 'installed': version})
with (EVIDENCE / 'pip-check.log').open('w', encoding='utf-8') as stream:
    subprocess.run([sys.executable, '-B', '-m', 'pip', 'check'], stdout=stream,
                   stderr=subprocess.STDOUT, check=True)
inventory = sorted(({'name': item.metadata['Name'], 'version': item.version}
                    for item in metadata.distributions()), key=lambda row: row['name'].casefold())
(EVIDENCE / 'dependencies.json').write_text(json.dumps(inventory, indent=2) + '\n', encoding='utf-8')

sys.path[:0] = [str(PROJECT / 'src'), str(PROJECT)]
import carr_library
assert Path(carr_library.__file__).resolve() == PROJECT / 'src/carr_library/__init__.py'
selected = suites + ['scripts/ci_check.py', 'tests/conftest.py', 'pyproject.toml',
    'packaging/trusted-client.lock', 'packaging/create_delivery.py',
    'packaging/res10_core_delivery.py', 'packaging/res10_private_package.py',
    'src/carr_library/assistant/translation_setup.py', 'src/carr_library/assistant/translation_runtime.py',
    'src/carr_library/assistant/translation_worker.py', 'src/carr_library/ui/translation_setup.py']
identity = {}
for name in selected:
    raw = (PROJECT / name).read_bytes()
    assert raw == git('show', COMMIT + ':carr-library/' + name), name
    if name.endswith('.py'):
        ast.parse(raw, filename=name)
    identity[name] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                      'git_blob': git('rev-parse', COMMIT + ':carr-library/' + name).decode().strip()}
audio = []
for name in ('ffmpeg', 'ffprobe'):
    path = Path(shutil.which(name)).resolve(strict=True)
    audio.append({'program': name, 'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                  'version': subprocess.check_output([str(path), '-version'], text=True).splitlines()[0]})
environment = dict(os.environ)
environment.update(PYTHONPATH=os.pathsep.join((str(PROJECT / 'src'), str(PROJECT))),
    PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
    PYTHONUTF8='1', PYTHONUNBUFFERED='1', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1',
    HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1', TRANSFORMERS_OFFLINE='1',
    ORT_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1', CARR_FFMPEG=audio[0]['path'])
command = [sys.executable, '-B', 'scripts/ci_check.py', '--jobs', '2', *suites]
record = dict(schema='resonance-final-offline-source/1', source_commit=COMMIT,
    source_tree=git('rev-parse', 'HEAD:carr-library').decode().strip(),
    workflow={'path': WORKFLOW, 'sha256': hashlib.sha256(workflow).hexdigest()},
    platform=platform.platform(), python=sys.version, interpreter=sys.executable,
    command=command, complete_modules=suites, requirements=requirement_identity, files=identity,
    audio_runtime=audio, application_build='NOT_RUN', application_installation='NOT_RUN',
    native_gui='NOT_RUN', native_msaa='NOT_RUN', nvda='NOT_RUN', real_model_inference='NOT_RUN',
    windows_execution='NOT_RUN', physical_keyboard='NOT_RUN', human_listening='NOT_RUN')
(EVIDENCE / 'source-identity.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
print('START: exact eda9ec; 44 complete offline modules; declared versions verified.', flush=True)
started = time.monotonic()
with (EVIDENCE / 'strict-source.log').open('w', encoding='utf-8') as output:
    result = subprocess.run(command, cwd=PROJECT, env=environment, stdout=output, stderr=subprocess.STDOUT)
record.update(exit_code=result.returncode, elapsed_seconds=round(time.monotonic() - started, 3))
log = (EVIDENCE / 'strict-source.log').read_text(encoding='utf-8')
rows = re.findall(r'^PASS: (\S+): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+), elapsed_seconds=([\d.]+)$', log, re.MULTILINE)
record['results'] = [dict(module=p, passed=int(n), failed=int(f), skipped=int(s), exit_code=int(e), elapsed_seconds=float(t))
                     for p,n,f,s,e,t in rows]
record['status'] = 'PASS' if (result.returncode == 0 and len(rows) == 44
    and {row[0] for row in rows} == set(suites)
    and 'Required suites complete: 44; passed=44; failed=0' in log) else 'FAIL'
record['reported_passed_modules'] = len(rows)
record['failed_modules'] = re.findall(r'^FAIL: (.*)$', log, re.MULTILINE)
if record['status'] == 'PASS':
    assert all(row['failed'] == row['skipped'] == row['exit_code'] == 0 and row['passed'] > 0 for row in record['results'])
    record['totals'] = dict(complete_modules=44, passed=sum(row['passed'] for row in record['results']), failed=0, skipped=0)
for name in selected:
    assert hashlib.sha256((PROJECT / name).read_bytes()).hexdigest() == identity[name]['sha256'], name
assert not git('status', '--porcelain', '--untracked-files=no').strip()
record['evidence_sha256'] = {name: hashlib.sha256((EVIDENCE / name).read_bytes()).hexdigest()
                           for name in ('source-identity.json', 'strict-source.log', 'required-suites.json',
                                        'dependencies.json', 'pip-check.log', 'run_qualification.py')}
(EVIDENCE / 'qualification.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
print(json.dumps({key: record[key] for key in ('status', 'source_commit', 'exit_code', 'elapsed_seconds',
                                               'reported_passed_modules', 'failed_modules')}, indent=2), flush=True)
raise SystemExit(0 if record['status'] == 'PASS' else 1)
