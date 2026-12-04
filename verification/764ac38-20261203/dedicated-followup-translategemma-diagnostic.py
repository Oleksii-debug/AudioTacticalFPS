"""Finite original93 TranslateGemma diagnostic in the existing private Windows Job.

This caller starts one separately pinned native backend, retains its complete
286-call Tape, and records exact held-input and process-family settlement.
It does not build an owner kit or infer linguistic acceptance.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import time
import uuid

APPLICATION = '48f08eea2b57d42e83d45493fda24c9df9db3898'
APPLICATION_TREE = '9cc9e4fdd5bf4fc45bc0c988042891531b76edeb'
BASE = 'carr-library/scripts/qualification/translategemma12/'
FIREWALL = BASE + 'native_loopback_boundary.ps1'
SOURCE_PINS = {
    BASE + 'translategemma_runtime.py': 'cd786dfe1395c48662da216c8e0f32e208973c3b',
    BASE + 'native-input-inventory.json': '4f76d61d8e98723364ab6c63c7bb2aa3b5890d67',
    BASE + 'native_worker.py': '0a5c5b866aac7bd2c892e8179a0f70fdde24d0c1',
    BASE + 'translategemma_core.py': '9cd474dde7f89966701d96edd17f5bb91fe44500',
    BASE + 'translategemma_backend.py': 'a7094b7aba5c26aa5d26b342d1e41ed7358a3402',
    BASE + 'owned_diagnostic.py': '54f75b28517ebd00cdf1450969f37cc01e6ef965',
    FIREWALL: 'ec293f6d06db25a1a796f9b941e5df0d43a677bf',
    'carr-library/scripts/qualification/res09/verify_windows_loopback_boundary.py':
        'cea373c7fb71aafbcc00292198a592bc0d88ffa9',
    'carr-library/scripts/qualification/translation_diagnostic/diagnostic_driver.py':
        '26a853377dedac3431f49d5206d333908486bee8',
    'carr-library/scripts/qualification/translation_diagnostic/frozen-request-geometry.json':
        '87c51b0af5e7844f04bd6a0d5db1714125b2b763',
    'carr-library/scripts/res09_quality_cases.py': '38e65befbed5872258cb8a0da12fa882f98d9a25',
    'carr-library/src/carr_library/audio/capture_types.py': 'a94b63e644f800b80b0cb507d52377c8416052bb',
    'carr-library/src/carr_library/audio/cleanup.py': 'f73a023a1078cce32138bfe0d8ba88076f40da4c',
    'carr-library/src/carr_library/audio/windows_job.py': '64953a31f6949c9f85ff5a2c6426f6126715e473',
    'carr-library/src/carr_library/audio/capture_process.py': 'f55ee680c0d1e0924f030c60e1532dcd14670da6',
    'carr-library/scripts/read_setup_asset_bytes.py': '267df4222b79fc6e9e975a62bb308dc1348e3445',
    'carr-library/scripts/publish_owner_draft.py': '7abbd74f15771e593894add35c5b6873ea5d23b0',
    'carr-library/scripts/observe_owner_publisher.py': '2b42f92e6ce47808215ae489dc9aacddb8a35f2e',
    'carr-library/scripts/wait_owner_publisher.py': 'f1bb4ff8b29dcf924e2ffb1d7127102037ca64cf',
    BASE + 'metadata/community-model-card.md': 'e156567c5a14d00e98d3af3962c41b9b05724351',
    BASE + 'metadata/official-gemma-terms.html': '8d8aa62e90c340e27561acf415707eb332f742e1',
    BASE + 'metadata/official-model-api.json': 'ca7c3149e34db629a3d8243b68e8b049cfa75ea4',
}


def require(value, message):
    if not value:
        raise ValueError(message)


def local(path):
    path = Path(path).absolute()
    for parent in (path, *path.parents):
        info = parent.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, 'st_file_attributes', 0) & 0x400,
                'Qualification path is linked.')
    info = path.stat()
    require((stat.S_ISREG(info.st_mode) and info.st_nlink == 1) or stat.S_ISDIR(info.st_mode),
            'Qualification path is not ordinary.')
    return path.resolve(strict=True)


def digest(path):
    result = hashlib.sha256()
    with local(path).open('rb') as stream:
        while block := stream.read(1024**2):
            result.update(block)
    return result.hexdigest()


def save(path, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
           + '\n').encode('utf-8')
    require(len(raw) <= 32 * 1024**2, 'Complete evidence exceeds its explicit file bound.')
    with Path(path).open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def source_record(root, relative, expected):
    path = local(Path(root) / relative)
    raw = path.read_bytes()
    require(0 < len(raw) <= 512 * 1024, 'Pinned qualification source exceeds its bound.')
    actual = hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
    require(actual == expected, 'Pinned qualification source differs: ' + relative)
    return {'git_blob': actual, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def git(root, *arguments):
    executable = shutil.which('git')
    require(executable is not None, 'Git source authority is unavailable.')
    return subprocess.check_output([str(local(executable)), '--no-replace-objects',
        '-C', str(local(root)), *arguments], timeout=30)


def bound(root, commit, relative):
    require(git(root, 'rev-parse', 'HEAD').decode().strip() == commit, 'Qualification HEAD changed.')
    return source_record(root, relative, SOURCE_PINS[relative])


def sources(root, commit, *, check_git):
    require(type(commit) is str and len(commit) == 40
            and all(char in '0123456789abcdef' for char in commit), 'Exact source commit required.')
    if check_git:
        require(git(root, 'rev-parse', 'HEAD').decode().strip() == commit, 'Qualification HEAD changed.')
        git(root, 'diff', '--exit-code', 'HEAD', '--')
    records = {relative: source_record(root, relative, expected)
               for relative, expected in SOURCE_PINS.items()}
    own = local(__file__)
    own_relative = own.relative_to(local(root)).as_posix()
    own_raw = own.read_bytes()
    own_blob = hashlib.sha1(b'blob ' + str(len(own_raw)).encode('ascii') + b'\0' + own_raw).hexdigest()
    if check_git:
        require(git(root, 'rev-parse', commit + ':' + own_relative).decode().strip() == own_blob,
                'Caller differs from its committed source.')
    records[own_relative] = {'git_blob': own_blob, 'bytes': len(own_raw),
                            'sha256': hashlib.sha256(own_raw).hexdigest()}
    return records


def loaded(root, relative, name):
    source_record(root, relative, SOURCE_PINS[relative])
    require(name not in sys.modules, 'Private diagnostic module namespace already exists.')
    spec = importlib.util.spec_from_file_location(name, Path(root) / relative)
    require(spec is not None and spec.loader is not None, 'Pinned module loader missing.')
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        exec(compile((Path(root) / relative).read_bytes(), str(Path(root) / relative), 'exec'),
             module.__dict__)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def native_command(core, root, model):
    require(core.CONTEXT_TOKENS == 4096 and core.INPUT_TOKENS == 2047
            and core.OUTPUT_TOKENS == 2048, 'Dedicated token recipe changed.')
    return [str(root / core.NATIVE['executable']), '--model', str(model),
        '--alias', core.REVISION, '--host', '127.0.0.1', '--port', '18092',
        '--ctx-size', '4096', '--parallel', '1', '--threads', '2', '--threads-batch', '2',
        '--n-gpu-layers', '0', '--override-tensor', '.*=CPU',
        '--batch-size', '512', '--ubatch-size', '128', '--flash-attn', 'off',
        '--cache-type-k', 'f16', '--cache-type-v', 'f16',
        '--load-mode', 'mmap', '--no-repack', '--no-context-shift', '--no-cont-batching',
        '--no-slots', '--no-webui', '--no-ui-mcp-proxy', '--offline', '--jinja',
        '--no-warmup', '--log-disable']


def reserve_native():
    value = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        value.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        value.bind(('127.0.0.1', 18092))
        value.listen(1)
    except BaseException:
        value.close()
        raise
    return value


def complete_wire(native_report):
    require(native_report.get('native_alive') is False
            and native_report.get('native_cleanup_complete') is True
            and native_report.get('native_reader_failed') is False,
            'The real native process or reader did not settle.')
    tape = native_report.get('native_wire')
    require(type(tape) is dict
            and type(tape.get('total_records')) is int and tape['total_records'] == 286
            and type(tape.get('retained_records')) is int and tape['retained_records'] == 286
            and type(tape.get('dropped_records')) is int and tape['dropped_records'] == 0,
            'All286 original native exchanges must be retained.')
    records = tape.get('records')
    require(type(records) is list and len(records) == 286,
            'Complete original native records are missing.')
    expected = [('GET', '/props'), ('GET', '/v1/models')]
    expected += [('POST', '/tokenize')] * 3 + [('POST', '/apply-template')] * 2
    expected += [('POST', '/tokenize')] * 93
    expected += [('POST', path) for _ in range(93) for path in ('/completion', '/detokenize')]
    for index, (item, identity) in enumerate(zip(records, expected, strict=True), 1):
        require(type(item) is dict and type(item.get('sequence')) is int
                and item['sequence'] == index
                and (item.get('method'), item.get('route')) == identity
                and type(item.get('status')) is int and item['status'] == 200
                and item.get('response_complete') is True
                and item.get('connection_closed') is True and item.get('error_type') is None
                and item.get('response_utf8_complete') is True,
                'An original native exchange is incomplete or out of order.')
        for prefix in ('request', 'response'):
            text = item.get(prefix + '_utf8')
            require(type(text) is str, 'A full original wire body is missing.')
            raw = text.encode('utf-8')
            require(type(item.get(prefix + '_bytes')) is int
                    and len(raw) == item[prefix + '_bytes']
                    and hashlib.sha256(raw).hexdigest() == item.get(prefix + '_sha256'),
                    'An original native wire body digest changed.')
    return {'status': 'PASS_COMPLETE_286_RAW_EXCHANGES', 'native_calls': 286,
            'original93': 93, 'native_wire_dropped_records': 0,
            'linguistic_quality': 'NOT_REVIEWED'}


class Boundary:
    def __init__(self, args, helper, folder, programs):
        self.args, self.helper, self.folder = args, helper, folder
        self.programs = sorted({os.path.normcase(os.path.abspath(path)) for path in programs})
        require(2 <= len(self.programs) <= 64, "Unexpected exact program inventory.")
        self.config = folder / "firewall-config.json"
        self.record = {"schema": 1, "group": "resonance-qwen64-" + uuid.uuid4().hex,
                       "programs": self.programs}
        save(self.config, self.record)
        self.checksum = digest(self.config)
        self.calls = []
        self.powershell = local(Path(os.environ["ProgramFiles"]) / "PowerShell/7/pwsh.exe")

    def call(self, action):
        require(digest(self.config) == self.checksum, "Owned firewall configuration changed.")
        bound(self.args.qualification, self.args.qualification_commit, FIREWALL)
        result = subprocess.run([str(self.powershell), "-NoProfile", "-NonInteractive",
            "-ExecutionPolicy", "Bypass", "-File", str(self.args.qualification / FIREWALL),
            "-Action", action, "-Config", str(self.config)], stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=180, check=False)
        for label, raw in (("stdout", result.stdout), ("stderr", result.stderr)):
            require(len(raw) <= 1024 * 1024, "Firewall command output exceeded its bound.")
            (self.folder / ("firewall-" + str(len(self.calls)) + "-" + action + "-" + label + ".log")).write_bytes(raw)
        require(result.returncode == 0, "Owned firewall operation failed: " + action)
        value = json.loads(result.stdout.decode("utf-8-sig"))
        require(value["status"] == "PASS" and value["config_sha256"] == self.checksum
                and value["group"] == self.record["group"], "Native firewall receipt binding differs.")
        if action != "Cleanup":
            require(set(value["profiles_enabled"]) == {"Domain", "Private", "Public"}
                    and len(value["rules"]) == len(self.programs), "Native firewall inventory differs.")
            observed = []
            for row in value["rules"]:
                require(row["direction"] == "Outbound" and row["action"] == "Block"
                        and row["enabled"] is True, "Native firewall rule is not an active outbound block.")
                self.helper.require_exact_boundary(row["expected"], row["observed"])
                observed.append(os.path.normcase(os.path.abspath(row["program"])))
            require(sorted(observed) == self.programs, "Native firewall program inventory differs.")
        else:
            require(value["errors"] == [], "Owned firewall cleanup did not settle.")
        self.calls.append({"action": action, "receipt": value})
        return value

def negative_control():
    observations = []
    for host in ("1.1.1.1", "2001:4860:4860::8888"):
        try:
            connection = socket.create_connection((host, 443), timeout=3)
        except OSError as error:
            observations.append({"host": host, "port": 443, "connected": False,
                                 "error_type": type(error).__name__, "errno": error.errno,
                                 "winerror": getattr(error, "winerror", None)})
        else:
            connection.close()
            raise AssertionError("The firewall-covered interpreter reached a non-loopback address.")
    return observations

def child(args):
    require(sys.platform == 'win32' and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode, 'Use isolated Windows Python without site imports.')
    root, inputs, evidence = local(args.qualification), local(args.inputs), local(args.evidence)
    before = sources(root, args.qualification_commit, check_git=False)
    save(evidence / 'child-source-before.json', before)
    runtime = loaded(root, BASE + 'translategemma_runtime.py', '_tg_child_runtime')
    worker = loaded(root, BASE + 'native_worker.py', '_tg_original_native_worker')
    core = loaded(root, BASE + 'translategemma_core.py', '_tg_dedicated_core')
    backend_module = loaded(root, BASE + 'translategemma_backend.py', '_tg_dedicated_backend')
    driver = loaded(root, 'carr-library/scripts/qualification/translation_diagnostic/diagnostic_driver.py',
                    '_tg_frozen_diagnostic_driver')
    workload, corpus = driver.load_frozen_inputs(root)
    worker.require_owned_job()
    runtime_root = local(inputs / 'runtime')
    model = local(inputs / runtime.MODEL['file'])
    native = None
    primary = cleanup = None
    report = {'schema': 'resonance-translategemma-owned-native-diagnostic/1', 'status': 'FAIL',
        'application_commit': APPLICATION, 'application_tree': APPLICATION_TREE,
        'qualification_commit': args.qualification_commit, 'source_host': sys.version,
        'source_executable': str(local(sys.executable)), 'current_child_pid': os.getpid(),
        'native_endpoint': 'http://127.0.0.1:18092',
        'whole_child_seconds': 7200, 'backend_seconds': 6900,
        'per_translation_seconds': 570, 'startup_seconds': 300,
        'quality': 'NOT_REVIEWED', 'owner_publication': 'NOT_RUN'}
    try:
        with runtime.held_runtime(root, inputs, worker, evidence) as admission:
            command = native_command(core, runtime_root, model)
            nonce = secrets.token_hex(32)
            environment = worker.native_environment(runtime_root, nonce)
            port = reserve_native()
            try:
                native = worker.Native(core, command, environment)
                backend = backend_module.Backend(core, native, model, admission)
                report['native_command'] = command
                report['native_environment_keys'] = sorted(environment)
                save(evidence / 'native-command.json', {
                    'argv': command, 'environment_keys': sorted(environment),
                    'source_worker_blob': SOURCE_PINS[BASE + 'native_worker.py'],
                    'source_core_blob': SOURCE_PINS[BASE + 'translategemma_core.py'],
                    'source_backend_blob': SOURCE_PINS[BASE + 'translategemma_backend.py'],
                    'auth_secret_retained': False})
            finally:
                port.close()
            worker.network_guard(command, environment)
            try:
                report['diagnostic'] = driver.run_diagnostic(
                    backend, workload, corpus, evidence / 'diagnostic')
            except BaseException as error:
                primary = error
            finally:
                try:
                    native.stop()
                    require(native.cleanup_complete and
                            (native.process is None or native.process.poll() is not None),
                            'The native child did not settle before releasing its inputs.')
                except BaseException as error:
                    cleanup = error
                    report['native_stop_error_type'] = type(error).__name__
                native_report = native.report()
                report['native_report'] = save(evidence / 'native-after.json', native_report)
                if primary is None and cleanup is None:
                    report['wire_validation'] = complete_wire(native_report)
            if primary is not None:
                raise primary
            if cleanup is not None:
                raise cleanup
        report['status'] = 'EXECUTION_COMPLETE_QUALITY_NOT_REVIEWED'
    except BaseException as error:
        if primary is None:
            primary = error
        report['error_type'] = type(error).__name__
    finally:
        try:
            after = sources(root, args.qualification_commit, check_git=False)
            save(evidence / 'child-source-after.json', after)
            require(after == before, 'Child diagnostic source changed.')
        except BaseException as error:
            if cleanup is None:
                cleanup = error
            report.update(status='FAIL', source_error_type=type(error).__name__)
        save(evidence / 'native-diagnostic.json', report)
    if primary is not None:
        raise primary
    if cleanup is not None:
        raise cleanup
    return report


def run(args):
    require(sys.platform == 'win32' and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode, 'Use isolated Windows source Python.')
    root, inputs, evidence = local(args.qualification), local(args.inputs), local(args.evidence)
    before = sources(root, args.qualification_commit, check_git=True)
    save(evidence / 'parent-source-before.json', before)
    owned = loaded(root, BASE + 'owned_diagnostic.py', '_tg_exact_owned_child')
    capture, jobs = owned.load_owned(root)
    boundary_helper = loaded(root, 'carr-library/scripts/qualification/res09/verify_windows_loopback_boundary.py',
                             '_tg_numeric_firewall')
    programs = [str(local(sys.executable))]
    programs += [str(local(path)) for path in (inputs / 'runtime/native').glob('*.exe')]
    firewall_folder = evidence / 'firewall'
    firewall_folder.mkdir()
    boundary = Boundary(args, boundary_helper, firewall_folder, programs)
    temporary = evidence / 'owned-temp'
    temporary.mkdir()
    environment = owned.child_environment(temporary)
    argv = [str(local(sys.executable)), '-I', '-S', '-B', str(local(__file__)), 'child',
            '--qualification', str(root), '--qualification-commit', args.qualification_commit,
            '--inputs', str(inputs), '--evidence', str(evidence)]
    primary = cleanup = None
    result = {'schema': 'resonance-translategemma-frozen93-outer/1', 'status': 'FAIL',
        'application_commit': APPLICATION, 'application_tree': APPLICATION_TREE,
        'qualification_commit': args.qualification_commit,
        'child_lifetime_source': SOURCE_PINS[BASE + 'owned_diagnostic.py'],
        'child_work_seconds': 7200,
        'cleanup_deadline': 'Unchanged stock ownership settlement; no separate bound claimed.',
        'quality': 'NOT_REVIEWED', 'owner_publication': 'NOT_RUN'}
    try:
        boundary.call('Apply')
        boundary.call('Check')
        result['negative_network_control'] = negative_control()
        result['owned_child'] = owned.run_owned(capture, jobs, argv, cwd=root,
            environment=environment, stdout_path=evidence / 'owned-child.stdout.log',
            stderr_path=evidence / 'owned-child.stderr.log',
            receipt_path=evidence / 'owned-child.json', timeout=7200)
        boundary.call('Check')
        value = json.loads((evidence / 'native-diagnostic.json').read_text('utf-8'))
        require(value['status'] == 'EXECUTION_COMPLETE_QUALITY_NOT_REVIEWED',
                'Complete owned native diagnostic is missing.')
        held = json.loads((evidence / 'held-inputs.json').read_text('utf-8'))
        require(held['status'] == 'PASS' and held['post_native_hashing'] == 'PASS'
                and held['all_input_read_handles_closed'] is True
                and held['before'] == held['after'], 'Held inputs did not close with exact bytes.')
        result['status'] = 'EXECUTION_COMPLETE_QUALITY_NOT_REVIEWED'
    except BaseException as error:
        primary = error
        result['error_type'] = type(error).__name__
    finally:
        try:
            boundary.call('Cleanup')
        except BaseException as error:
            cleanup = error
            result.update(status='FAIL', cleanup_error_type=type(error).__name__)
        save(evidence / 'firewall-observation.json', {
            'calls': boundary.calls, 'config_sha256': boundary.checksum,
            'native_endpoint': 'http://127.0.0.1:18092'})
        try:
            after = sources(root, args.qualification_commit, check_git=True)
            save(evidence / 'parent-source-after.json', after)
            require(before == after, 'Qualification source changed during the diagnostic.')
        except BaseException as error:
            if cleanup is None:
                cleanup = error
            result.update(status='FAIL', source_error_type=type(error).__name__)
        save(evidence / 'outer-diagnostic.json', result)
    if primary is not None:
        raise primary
    if cleanup is not None:
        raise cleanup
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('run', 'child'))
    parser.add_argument('--qualification', type=Path, required=True)
    parser.add_argument('--qualification-commit', required=True)
    parser.add_argument('--inputs', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    value = run(args) if args.mode == 'run' else child(args)
    print(json.dumps({'status': value['status'], 'scope': 'DIAGNOSTIC_QUALITY_NOT_REVIEWED'},
                     sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except BaseException as error:
        print(json.dumps({'status': 'TRANSLATEGEMMA_DIAGNOSTIC_FAILED',
                          'error_type': type(error).__name__}, sort_keys=True), file=sys.stderr)
        raise SystemExit(1)
