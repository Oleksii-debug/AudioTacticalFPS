from __future__ import annotations
import argparse, hashlib, json, pathlib, re, subprocess, time
from datetime import datetime, timezone
p = argparse.ArgumentParser()
p.add_argument('label')
p.add_argument('--installed', action='store_true')
p.add_argument('--loopback', action='store_true')
p.add_argument('suites', nargs='+')
a = p.parse_args()
root = pathlib.Path('/workspace/scratch/fc3f3d8214b3/final-product-reconciliation-20261204')
repo = root / 'final-receiver'
out = root / 'final77-evidence'
out.mkdir(exist_ok=True)
python = str(root / 'final77-installed-venv/bin/python') if a.installed else '/workspace/scratch/fc3f3d8214b3/transport-canonical-20261204/venv/bin/python'
def stamp():
    return datetime.now(timezone.utc).isoformat()
def identity():
    result = []
    for item in subprocess.check_output(['git', 'ls-files', '-s', '-z'], cwd=repo).split(b'\0'):
        if not item:
            continue
        metadata, name = item.split(b'\t', 1)
        mode, expected, stage = metadata.decode().split()
        name = name.decode()
        if not name.startswith(('carr-library/src/', 'carr-library/bootstrap/', 'carr-library/packaging/')):
            continue
        assert stage == '0'
        b = (repo / name).read_bytes()
        oid = hashlib.sha1(b'blob ' + str(len(b)).encode() + b'\0' + b).hexdigest()
        assert oid == expected, name
        result.append({'path': name, 'blob': oid, 'bytes': len(b), 'sha256': hashlib.sha256(b).hexdigest()})
    for name in ['scripts/ci_check.py', 'pyproject.toml', *a.suites]:
        b = (repo / 'carr-library' / name).read_bytes()
        result.append({'path': 'carr-library/' + name, 'blob': hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest(), 'bytes': len(b), 'sha256': hashlib.sha256(b).hexdigest()})
    assert len({r['path'] for r in result}) == len(result)
    return result
assert subprocess.check_output(['git', 'write-tree'], cwd=repo, text=True).strip() == '419433f2d13a66a71c84bf51dd0dc009979d2a3c'
assert subprocess.check_output(['git', 'hash-object', 'carr-library/scripts/ci_check.py'], cwd=repo, text=True).strip() == 'd7f3c2c2f7bd08b7d16d8c4196e532b95ab0e6fb'
before = identity()
(out / (a.label + '-before.json')).write_text(json.dumps(before, indent=2)+'\n')
command = [python, 'scripts/ci_check.py', '--jobs', '2']
if a.installed:
    command.append('--installed')
if a.loopback:
    command.append('--allow-loopback')
command.extend(a.suites)
log = out / (a.label + '.log')
started, tick = stamp(), time.monotonic()
with log.open('wb') as stream:
    child = subprocess.run(command, cwd=repo / 'carr-library', stdout=stream, stderr=subprocess.STDOUT)
elapsed = time.monotonic()-tick
after = identity()
(out / (a.label+'-after.json')).write_text(json.dumps(after,indent=2)+'\n')
assert before == after
b = log.read_bytes()
rows = re.findall(r'^(PASS|FAIL): (.+?): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+), elapsed_seconds=([0-9.]+)$', b.decode(), re.M)
record = {'label': a.label, 'base': subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo,text=True).strip(), 'index_tree':subprocess.check_output(['git','write-tree'],cwd=repo,text=True).strip(), 'command':command, 'installed':a.installed, 'loopback':a.loopback, 'started_utc':started, 'finished_utc':stamp(), 'exit_code':child.returncode, 'elapsed_seconds':elapsed, 'tracked_inputs':len(before), 'runtime_inputs':sum(r['path'].startswith(('carr-library/src/','carr-library/bootstrap/','carr-library/packaging/')) for r in before), 'tracked_source_bootstrap_python_count':sum(r['path'].startswith(('carr-library/src/','carr-library/bootstrap/')) and r['path'].endswith('.py') for r in before), 'inputs_before_after_equal':True, 'log_bytes':len(b), 'log_sha256':hashlib.sha256(b).hexdigest(), 'requested_modules':len(a.suites), 'terminal_records':[{'status':r[0],'module':r[1],'passed':int(r[2]),'failed':int(r[3]),'skipped':int(r[4]),'exit_code':int(r[5]),'elapsed_seconds':float(r[6])} for r in rows], 'no_partial_dots_counted':True, 'ci_check_blob':'d7f3c2c2f7bd08b7d16d8c4196e532b95ab0e6fb', 'packaged_python_expected':479, 'installed_spawn_attribution_scope':'Current canonical d7 parent identity only; later accepted spawn harness is a separate scope.'}
(out/(a.label+'-execution.json')).write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record))
raise SystemExit(child.returncode)
