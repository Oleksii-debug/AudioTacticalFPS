"""Record actual commands and unmodified strict-runner output for one exact source."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
mode = sys.argv[1]
assert mode in ('source', 'installed')
selection = json.loads((root / 'verification/final-selection-attempt2.json').read_text())
checkout = root / 'resonance'
project = checkout / 'carr-library'
python = root / ('installed-env' if mode == 'installed' else 'test-env') / 'bin/python'
out = root / 'verification' / ('final-' + mode + '-attempt2')
out.mkdir(exist_ok=True)

def git(*args):
    return subprocess.check_output(['git', *args], cwd=checkout, text=True).strip()

assert git('rev-parse', 'HEAD') == selection['source']
assert git('rev-parse', 'HEAD^{tree}') == selection['tree']
assert not git('status', '--porcelain')
environment = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1'}
receipt = {
    'mode': mode, 'source': selection['source'], 'whole_tree': selection['tree'],
    'source_tree': selection['source_tree'], 'cwd': str(project),
    'started_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'environment_overrides': {key: environment[key] for key in ('PYTHONDONTWRITEBYTECODE', 'PYTEST_DISABLE_PLUGIN_AUTOLOAD')},
    'runner_sha256': hashlib.sha256((project / 'scripts/ci_check.py').read_bytes()).hexdigest(),
    'commands': [], 'git_status_before': '',
}
codes = {}
for group, paths in selection['groups'].items():
    argv = [str(python), '-B', 'scripts/ci_check.py']
    if mode == 'installed':
        argv.append('--installed')
    argv += ['--jobs', '2']
    if group == 'numeric-loopback':
        argv.append('--allow-loopback')
    argv += paths
    command = {'group': group, 'argv': argv, 'started_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}
    receipt['commands'].append(command)
    (out / 'execution.json').write_text(json.dumps(receipt, indent=2) + '\n')
    log = out / (group + '.log')
    with log.open('wb') as stream:
        code = subprocess.run(argv, cwd=project, env=environment, stdout=stream, stderr=subprocess.STDOUT).returncode
    codes[group] = code
    command.update(exit_code=code, ended_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                   log_bytes=log.stat().st_size, log_sha256=hashlib.sha256(log.read_bytes()).hexdigest())
    print(json.dumps({'mode': mode, 'group': group, 'exit': code}), flush=True)
receipt['ended_at_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
receipt['git_status_after'] = git('status', '--porcelain')
receipt['head_after'] = git('rev-parse', 'HEAD')
receipt['whole_tree_after'] = git('rev-parse', 'HEAD^{tree}')
(out / 'execution.json').write_text(json.dumps(receipt, indent=2) + '\n')
(out / 'exit-codes.json').write_text(json.dumps(codes, indent=2) + '\n')
assert not receipt['git_status_after']
assert receipt['head_after'] == selection['source']
assert receipt['whole_tree_after'] == selection['tree']
sys.exit(1 if any(codes.values()) else 0)
