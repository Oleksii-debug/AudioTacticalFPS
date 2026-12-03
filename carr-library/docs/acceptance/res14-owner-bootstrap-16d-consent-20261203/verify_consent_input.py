from pathlib import Path
import hashlib, json, re, subprocess, sys, tempfile, yaml

root = Path('/workspace/scratch/e28fef40c29c/owner-bootstrap-work')
head = '16d0ca8d3f59eca0f85ec1b0a48baaad880825e0'
previous = '89b4ab69fd6037d807906e29f10bd61341b8647b'
def git(*args):
    return subprocess.check_output(['git', *args], cwd=root, text=True).strip()
assert git('rev-parse', 'HEAD') == head
assert not git('status', '--porcelain')
assert git('diff', '--name-only', previous, head) == '.github/workflows/res14-owner-bootstrap.yml'
workflow = root / '.github/workflows/res14-owner-bootstrap.yml'
raw = workflow.read_bytes()
before = subprocess.check_output(['git', 'show', previous + ':.github/workflows/res14-owner-bootstrap.yml'], cwd=root)
old = (b"              with tempfile.TemporaryFile() as incoming, tempfile.TemporaryFile() as output:\n"
       b"                  incoming.write(b'NO\\r\\n\\r\\n')\n"
       b"                  incoming.seek(0)\n")
new = (b"              incoming_path = temporary/'decline-input.txt'\n"
       b"              incoming_path.write_bytes(b'NO\\r\\n\\r\\n')\n"
       b"              with incoming_path.open('rb') as incoming, tempfile.TemporaryFile() as output:\n")
assert before.count(old) == 2 and raw.count(new) == 2
assert before.replace(old, new) == raw
workflow_blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
assert workflow_blob == '7f08484f7783385fc403bdea8648bb7c907d76e5'
parsed = yaml.safe_load(raw)
source_gates = [step for step in parsed['jobs']['source']['steps'] if 'run' in step]
owner = {step.get('name'): step for step in parsed['jobs']['owner-install']['steps']}
assert len(source_gates) == 3
for step in source_gates:
    assert step['run'] == owner[step['name']]['run']
compiled = 0
for job in parsed['jobs'].values():
    for step in job['steps']:
        for variable, program in re.findall(r"\$(\w+)\s*=\s*@'\n(.*?)\n'@", step.get('run', ''), re.S):
            compile(program, step.get('name', '') + ':' + variable, 'exec')
            compiled += 1
assert compiled == 7
assert 'a78ce815b687c8fbf1bcdf6c3749dcfe26be78d7' in parsed['env']['APPLICATION_SHA']
assert '47038165796' in parsed['env']['QUALIFICATION_RUN']

sys.path.insert(0, str(root / 'carr-library/src'))
from carr_library.audio import windows_job
guard = Path(windows_job.__file__).resolve()
assert guard == root / 'carr-library/src/carr_library/audio/windows_job.py'
guard_raw = guard.read_bytes()
guard_blob = hashlib.sha1(b'blob ' + str(len(guard_raw)).encode() + b'\0' + guard_raw).hexdigest()
assert guard_blob == git('rev-parse', head + ':carr-library/src/carr_library/audio/windows_job.py')
with tempfile.TemporaryDirectory(prefix='owner-consent-guard-') as directory:
    incoming_path = Path(directory) / 'decline-input.txt'
    incoming_path.write_bytes(b'NO\r\n\r\n')
    with incoming_path.open('rb') as incoming:
        descriptor = windows_job._stream(incoming, input_stream=True)
        assert descriptor == incoming.fileno() and not incoming.writable()
        assert incoming.read() == b'NO\r\n\r\n'
    with tempfile.TemporaryFile() as old_input:
        try:
            windows_job._stream(old_input, input_stream=True)
        except ValueError as error:
            assert str(error) == 'An owned child input stream must be read-only.'
        else:
            raise AssertionError('The existing writable-input rejection was weakened.')
assert not Path(directory).exists()
subprocess.run(['git', 'diff', '--check', previous, head], cwd=root, check=True)
assert not git('status', '--porcelain')
record = dict(
    schema=1, status='PASS', scope='Exact two-block consent fixture correction and existing stream admission only',
    bootstrap_commit=head, tree=git('rev-parse', 'HEAD^{tree}'),
    workflow_blob=workflow_blob, workflow_sha256=hashlib.sha256(raw).hexdigest(),
    only_two_stdin_blocks_changed=True, identical_source_gates=3, workflow_python_compiled=compiled,
    yaml='PASS', readonly_binary_input='PASS', original_writable_input_rejection='PASS',
    exact_input_bytes=6, owned_temporary_input_cleanup='PASS',
    guard_source_blob=guard_blob, guard_source_sha256=hashlib.sha256(guard_raw).hexdigest(),
    application_commit='a78ce815b687c8fbf1bcdf6c3749dcfe26be78d7',
    application_run=47038165796, source_suite_repeated=False,
    native_cmd_execution='NOT_RUN', final_owner_installation='NOT_RUN')
out = Path('/workspace/scratch/e28fef40c29c/evidence/owner-bootstrap-16d-consent/acceptance.json')
with out.open('x', encoding='utf-8', newline='\n') as stream:
    json.dump(record, stream, indent=2)
    stream.write('\n')
print(json.dumps(record, indent=2))

