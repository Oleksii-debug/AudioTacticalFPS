"""Public synthetic native-child contracts; no owner implementation or voice assets.

The test interpreter is copied as a stand-in executable. It reads the synthetic
serve-pipe script from the manifest-owned cwd. The actual adapter, admission
bridge, subprocess and owned-family cleanup all run without process mocks.
The Windows spelling cases also exercise the actual launch gate with a public
simulated Windows audit call; they do not claim a native Windows process run.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from carr_library.audio import engines
from carr_library.audio.dordiai_worker import PROTOCOL
from carr_library.audio.engines import DordiaiVoicesEngine, EngineUnavailable
from carr_library.audio.model_manifest import ModelManifestError
from tests.audio.test_dordiai_discovery import installed, write_manifest
from tests.audio.test_owned_audio_processes import _running

VOICE = 'dordiai-voices:fixture-alpha'

CHILD = r'''
import base64,json,os,sys,time
from pathlib import Path
config = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))
assert 'UNREVIEWED_RUNTIME_MUTATION' not in os.environ
Path(config['record']).write_text(json.dumps({'pid':os.getpid()}),encoding='utf-8')
if config['mode'] != 'block':
    reply = {'error':'synthetic native failure'} if config['mode']=='error' else {
        'chunk':base64.b64encode(b'\x01\x00'*48).decode(),
        'engine':'profile','profile':'fixture-alpha'}
    print(json.dumps(reply),flush=True)
while True:
    time.sleep(.02)
'''

WORKER = r'''
import json,os,subprocess,sys,time
from pathlib import Path
root=Path(__file__).resolve().parent
model=root/'models/native-demo'
config=json.loads((model/'settings.json').read_text(encoding='utf-8'))
request=json.loads(sys.stdin.readline())
argv=[str(model/'voice-child.exe'),'serve-pipe','--config',str(model/'settings.json'),
      '--profiles',str(root/'models/voices/fixture-profiles')]
options={'cwd':model,'stdin':subprocess.PIPE,'stdout':subprocess.PIPE,
         'stderr':subprocess.DEVNULL,'creationflags':
         (subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS) if os.name=='nt' else 0}
attempt=config.get('attempt','allowed')
try:
    if attempt=='extended-paths':
        argv=[('\\\\?\\'+value) if index in {0,3,5} else value
              for index,value in enumerate(argv)]
        options['cwd']='\\\\?\\'+str(model)
    elif attempt=='wrong-executable':argv[0]=sys.executable
    elif attempt=='extra-argument':argv.append('--unexpected')
    elif attempt=='wrong-config':argv[3]=str(root/'models/availability.json')
    elif attempt=='wrong-profiles':argv[5]=str(root/'models/voices')
    elif attempt=='wrong-cwd':options['cwd']=root
    elif attempt=='custom-environment':options['env']={**os.environ,'UNREVIEWED':'1'}
    elif attempt=='shell':options['shell']=True
    elif attempt=='executable-override':options['executable']=sys.executable
    elif attempt=='breakaway':options['creationflags']=0x01000000
    elif attempt=='new-session':options['start_new_session']=True
    elif attempt=='preexec':options['preexec_fn']=lambda:None
    elif attempt=='pass-fds':options['pass_fds']=(1,)
    elif attempt=='redirect-output':options['stdout']=subprocess.DEVNULL
    elif attempt=='mutated-executable':
        executable=model/'voice-child.exe'
        data=executable.read_bytes()
        executable.write_bytes(data[:-1]+bytes((data[-1]^1,)))
    elif attempt=='mutated-config':
        path=model/'settings.json'
        path.write_text(path.read_text(encoding='utf-8')+' ',encoding='utf-8')
    elif attempt=='os-system':
        os.system('echo unexpected-native-child')
        raise AssertionError('The shell operation was not denied.')
    elif attempt=='network':
        import socket
        socket.create_connection(('127.0.0.1',9),timeout=.5)
        raise AssertionError('The network operation was not denied.')
    # Mutation of the worker environment must not reach the reviewed native child.
    os.environ['UNREVIEWED_RUNTIME_MUTATION']='1'
    child=subprocess.Popen(argv,**options)
    if attempt=='repeat':
        deadline=time.monotonic()+8
        while not Path(config['record']).exists():
            if time.monotonic()>deadline:raise TimeoutError('First native child did not enter.')
            time.sleep(.01)
        subprocess.Popen(argv,**options)
        raise AssertionError('A second native child was not denied.')
    line=child.stdout.readline()
    if not line:raise RuntimeError('No synthetic native response.')
    print(line.decode('utf-8').strip(),flush=True)
    if json.loads(line).get('error') is None:
        assert json.loads(sys.stdin.readline())=={'mode':'next'}
        print('{"finished":true}',flush=True)
except Exception as error:
    Path(config['denial']).write_text(json.dumps({'type':type(error).__name__,
        'message':str(error)}),encoding='utf-8')
    print(json.dumps({'error':type(error).__name__}),flush=True)
'''


def native_installation(installed, tmp_path, monkeypatch, *, mode='audio', attempt='allowed',
                        capability=True, timeout=15):
    root, runtime = installed
    model = runtime / 'models/native-demo'
    model.mkdir()
    profiles = runtime / 'models/voices/fixture-profiles'
    profiles.mkdir()
    (profiles / 'fixture-profile.bin').write_bytes(b'synthetic independent profile')
    executable = model / 'voice-child.exe'
    # Windows venv executables are redirectors that require a nearby pyvenv.cfg.
    source_python = sys._base_executable if os.name == 'nt' else sys.executable
    shutil.copy2(Path(source_python).resolve(), executable)
    executable.chmod(executable.stat().st_mode | 0o100)
    # The synthetic copied interpreter uses the same trusted standard library.
    # This does not represent or provision any separately installed voice Python.
    monkeypatch.setenv('PYTHONHOME', sys.base_prefix)
    monkeypatch.setenv('PYTHONDONTWRITEBYTECODE', '1')
    if os.name == 'nt':
        # The loader needs these beside the relocated host before PYTHONHOME applies.
        for pattern in ('python*.dll', 'vcruntime*.dll'):
            for dll in Path(sys.base_prefix).glob(pattern):
                shutil.copyfile(dll, model / dll.name)
    else:
        monkeypatch.setenv('LD_LIBRARY_PATH', str(Path(sys.base_prefix) / 'lib')
                           + os.pathsep + os.environ.get('LD_LIBRARY_PATH', ''))
    (model / 'serve-pipe').write_text(CHILD, encoding='utf-8')
    record, denial = tmp_path / 'native-child.json', tmp_path / 'native-denial.json'
    config = {'mode': mode, 'attempt': attempt, 'record': str(record), 'denial': str(denial)}
    (model / 'settings.json').write_text(json.dumps(config), encoding='utf-8')
    (runtime / 'nvda_worker.py').write_text(WORKER, encoding='utf-8')
    (runtime / 'models/availability.json').write_text(json.dumps({
        'installed':['uk','en','ru'],
        'builtin':{code:['fixture-alpha'] for code in ('uk','en','ru')}}),encoding='utf-8')
    selected = {
        'protocol': PROTOCOL,
        'executable': executable.relative_to(root).as_posix(),
        'config': (model / 'settings.json').relative_to(root).as_posix(),
        'profiles': profiles.relative_to(root).as_posix(),
    }
    settings = {'native_russian_process': selected} if capability else {}
    provider = DordiaiVoicesEngine(write_manifest(root, runtime, **settings), timeout=timeout)
    return provider, record, denial, selected


def no_live_child(record):
    assert record.is_file(), 'The real native child did not enter its fixture.'
    assert not _running(json.loads(record.read_text(encoding='utf-8'))['pid'])


def test_manifest_capability_runs_only_owned_reviewed_child_and_reaps_it(installed, tmp_path, monkeypatch):
    provider, record, denial, _ = native_installation(installed, tmp_path, monkeypatch)
    output = provider.synthesize('Public synthetic text.', tmp_path / 'voice.wav',
                                 voice=VOICE, language='ru')
    assert output.is_file() and not denial.exists()
    no_live_child(record)
    assert provider.cache_identity(VOICE)['adapter'] == 'dordiai-speech-3'
    assert engines.ADAPTER_VERSION == 'local-speech-2'


def test_no_capability_does_not_advertise_russian_child_route(installed, tmp_path, monkeypatch):
    provider, record, _, _ = native_installation(installed, tmp_path, monkeypatch, capability=False)
    assert provider.voices()[0].languages == ('uk', 'en')
    with pytest.raises(EngineUnavailable, match='compatible installed resources'):
        provider.synthesize('Synthetic text.', tmp_path / 'absent.wav', voice=VOICE, language='ru')
    assert not record.exists() and not (tmp_path / 'absent.wav').exists()


@pytest.mark.parametrize('attempt', [
    'wrong-executable', 'extra-argument', 'wrong-config', 'wrong-profiles',
    'wrong-cwd', 'custom-environment', 'shell', 'executable-override', 'breakaway',
    'new-session', 'preexec', 'pass-fds', 'redirect-output', 'os-system', 'network',
])
def test_undeclared_native_operation_is_refused_before_any_child(
        installed, tmp_path, monkeypatch, attempt):
    provider, record, denial, _ = native_installation(installed, tmp_path, monkeypatch, attempt=attempt)
    with pytest.raises(EngineUnavailable):
        provider.synthesize('Synthetic text.', tmp_path / 'absent.wav', voice=VOICE, language='ru')
    assert json.loads(denial.read_text(encoding='utf-8'))['type'] == 'PermissionError'
    assert not record.exists() and not (tmp_path / 'absent.wav').exists()


@pytest.mark.parametrize('attempt', ['mutated-executable', 'mutated-config'])
def test_native_asset_change_after_parent_admission_never_executes(
        installed, tmp_path, monkeypatch, attempt):
    provider, record, denial, _ = native_installation(installed, tmp_path, monkeypatch, attempt=attempt)
    with pytest.raises(EngineUnavailable):
        provider.synthesize('Synthetic text.', tmp_path / 'absent.wav', voice=VOICE, language='ru')
    assert json.loads(denial.read_text(encoding='utf-8'))['type'] == 'ValueError'
    assert not record.exists() and not (tmp_path / 'absent.wav').exists()


def test_second_native_spawn_is_denied_and_first_child_is_reaped(installed, tmp_path, monkeypatch):
    provider, record, denial, _ = native_installation(installed, tmp_path, monkeypatch, attempt='repeat')
    with pytest.raises(EngineUnavailable):
        provider.synthesize('Synthetic text.', tmp_path / 'absent.wav', voice=VOICE, language='ru')
    assert json.loads(denial.read_text(encoding='utf-8'))['type'] == 'PermissionError'
    no_live_child(record)
    assert not (tmp_path / 'absent.wav').exists()


@pytest.mark.parametrize('condition', ['failure', 'cancel', 'timeout'])
def test_owned_native_child_is_reaped_on_failed_or_interrupted_render(
        installed, tmp_path, monkeypatch, condition):
    provider, record, _, _ = native_installation(installed, tmp_path, monkeypatch,
        mode='error' if condition == 'failure' else 'block', timeout=8)
    provider.voices()
    started = time.monotonic()
    expected = {'failure': EngineUnavailable, 'cancel': InterruptedError, 'timeout': TimeoutError}[condition]
    with pytest.raises(expected):
        provider.synthesize('Synthetic text.', tmp_path / 'absent.wav', voice=VOICE, language='ru',
                             cancelled=record.exists if condition == 'cancel' else lambda: False)
    assert time.monotonic() - started < 15
    no_live_child(record)
    assert not (tmp_path / 'absent.wav').exists()


@pytest.mark.parametrize('language', ['en', 'ru'])
@pytest.mark.parametrize('renderer', ['baseline', 'missing', 'wrong-profile'])
def test_selected_native_route_never_publishes_baseline_or_unidentified_pcm(
        installed, tmp_path, monkeypatch, language, renderer):
    provider, _, _, selected = native_installation(installed, tmp_path, monkeypatch)
    root, runtime = installed
    row = {'pcm':'AQA='}
    if renderer != 'missing':
        row.update(engine='profile' if renderer == 'wrong-profile' else 'baseline',
                   profile='wrong-voice' if renderer == 'wrong-profile' else 'fixture-alpha')
    (runtime / 'nvda_worker.py').write_text(
        'import sys;sys.stdin.readline();print(' + repr(json.dumps(row)) + ',flush=True)\n',encoding='utf-8')
    provider = DordiaiVoicesEngine(write_manifest(root, runtime, native_russian_process=selected))
    with pytest.raises(EngineUnavailable, match='fallback output was not accepted'):
        provider.synthesize('Synthetic text.', tmp_path / 'absent.wav', voice=VOICE, language=language)
    assert not (tmp_path / 'absent.wav').exists()


def test_native_english_fallback_is_refused_without_child_capability(installed, tmp_path, monkeypatch):
    provider, _, _, _ = native_installation(installed, tmp_path, monkeypatch, capability=False)
    root, runtime = installed
    (runtime / 'nvda_worker.py').write_text(
        'import sys;sys.stdin.readline();print(\'{"pcm":"AQA=","engine":"baseline","profile":"fixture-alpha"}\',flush=True)\n',
        encoding='utf-8')
    provider = DordiaiVoicesEngine(write_manifest(root, runtime))
    with pytest.raises(EngineUnavailable, match='fallback output was not accepted'):
        provider.synthesize('Synthetic text.', tmp_path / 'absent.wav', voice=VOICE, language='en')
    assert not (tmp_path / 'absent.wav').exists()


@pytest.mark.parametrize('change', [
    {'protocol':'unreviewed'}, {'allow_subprocess':True}, {'executable':'../unlisted.exe'},
    {'executable':'unlisted.exe'}, {'profiles':'../profiles'}, {'profiles':'unlisted'},
])
def test_invalid_native_manifest_admission_starts_no_worker(
        installed, tmp_path, monkeypatch, change):
    _, record, _, selected = native_installation(installed, tmp_path, monkeypatch)
    root, runtime = installed
    selected.update(change)
    monkeypatch.setattr(engines, '_run', lambda *a, **k: pytest.fail('Invalid manifest started a worker'))
    with pytest.raises((ModelManifestError, FileNotFoundError)):
        DordiaiVoicesEngine(write_manifest(root, runtime, native_russian_process=selected))
    assert not record.exists()


def test_extended_native_paths_keep_exact_identity_and_owned_cleanup(
        installed, tmp_path, monkeypatch):
    provider, record, denial, _ = native_installation(
        installed, tmp_path, monkeypatch, attempt='extended-paths')
    target = tmp_path / 'extended.wav'
    if os.name == 'nt':
        assert provider.synthesize('Public synthetic text.', target, voice=VOICE,
                                   language='ru') == target
        assert target.is_file() and not denial.exists()
        no_live_child(record)
    else:
        # Extended Windows spelling is not an alias on another operating system.
        with pytest.raises(EngineUnavailable):
            provider.synthesize('Public synthetic text.', target, voice=VOICE, language='ru')
        assert json.loads(denial.read_text(encoding='utf-8'))['type'] == 'PermissionError'
        assert not record.exists() and not target.exists()


def _windows_native_call(monkeypatch, tmp_path, *, slots=(), extended_cwd=False, change=None):
    from carr_library.audio import dordiai_worker as native

    root = r'C:\Public fixture\моделі'
    executable = root + r'\native-demo\voice-child.exe'
    config = root + r'\native-demo\settings.json'
    profiles = root + r'\voices\fixture-profiles'
    cwd = root + r'\native-demo'
    document = {
        'protocol': PROTOCOL,
        'executable': {'path': executable, 'sha256': 'a' * 64, 'bytes': 17},
        'config': {'path': config, 'sha256': 'b' * 64, 'bytes': 23},
        'profiles': profiles, 'cwd': cwd,
    }
    command = [executable, 'serve-pipe', '--config', config, '--profiles', profiles]
    for slot in slots:
        command[slot] = '\\\\?\\' + command[slot]
    selected_cwd = '\\\\?\\' + cwd if extended_cwd else cwd
    if change is not None:
        field, value = change
        if field == 'cwd':
            selected_cwd = value
        else:
            command[{'executable': 0, 'config': 3, 'profiles': 5}[field]] = value
    environment = {'PUBLIC_NATIVE_FIXTURE': '1'}
    hooks, entered, checked = [], [], []
    returned_process = object()

    def original_popen(argv, **options):
        # CPython's real Windows subprocess audit receives a quoted command
        # string and the explicitly forced executable. Exercise both guards.
        for hook in hooks:
            hook('subprocess.Popen', (options['executable'], subprocess.list2cmdline(argv),
                                      options['cwd'], options['env']))
        entered.append((list(argv), dict(options)))
        return returned_process

    process_api = SimpleNamespace(
        Popen=original_popen, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL,
        CREATE_NO_WINDOW=0x08000000, BELOW_NORMAL_PRIORITY_CLASS=0x00004000,
        list2cmdline=subprocess.list2cmdline)
    monkeypatch.setattr(native, 'os', SimpleNamespace(
        name='nt', environ=environment, fspath=os.fspath))
    monkeypatch.setattr(native, 'sys', SimpleNamespace(
        addaudithook=hooks.append, path=[], argv=[]))
    monkeypatch.setattr(native, 'subprocess', process_api)
    monkeypatch.setattr(native, '_verified', lambda record: checked.append(('verified', record)))
    monkeypatch.setattr(native, '_path', lambda value, *, directory=False:
                        checked.append(('path', value, directory)))
    worker = tmp_path / 'public-worker.py'

    def entry(path, *, run_name):
        assert path == str(worker) and run_name == '__main__'
        process = native.subprocess.Popen(
            command, cwd=selected_cwd, stdin=process_api.PIPE, stdout=process_api.PIPE,
            stderr=process_api.DEVNULL,
            creationflags=process_api.CREATE_NO_WINDOW | process_api.BELOW_NORMAL_PRIORITY_CLASS)
        assert process is returned_process

    monkeypatch.setattr(native, 'runpy', SimpleNamespace(run_path=entry))
    return (lambda: native.run(worker, document, ['public-argument']),
            entered, checked, document, environment)


@pytest.mark.parametrize('slots,extended_cwd', [
    ((), False), ((0, 3, 5), True), ((0,), False), ((3, 5), True),
])
def test_windows_native_gate_accepts_only_the_same_admitted_path_spellings(
        monkeypatch, tmp_path, slots, extended_cwd):
    invoke, entered, checked, document, environment = _windows_native_call(
        monkeypatch, tmp_path, slots=slots, extended_cwd=extended_cwd)
    invoke()
    assert len(entered) == 1
    _, options = entered[0]
    assert options['executable'] == document['executable']['path']
    assert options['env'] == environment and options['env'] is not environment
    assert checked == [
        ('verified', document['executable']), ('verified', document['config']),
        ('path', document['profiles'], True), ('path', document['cwd'], True)]


@pytest.mark.parametrize('field,value', [
    ('executable', r'\\.\C:\Public fixture\моделі\native-demo\voice-child.exe'),
    ('executable', r'\\?\UNC\server\share\voice-child.exe'),
    ('executable', r'\\?\C:relative\voice-child.exe'),
    ('executable', r'\\?\C:\Public fixture\моделі\native-demo\changed.exe'),
    ('config', r'\\?\C:\Public fixture\моделі\native-demo\changed.json'),
    ('config', r'\\?\C:\Public fixture\моделі\native-demo\child\..\settings.json'),
    ('profiles', r'\\?\C:\Public fixture\моделі\voices\changed-profiles'),
    ('cwd', r'\\?\C:\Public fixture\моделі\changed-directory'),
])
def test_windows_native_alias_cannot_change_an_admitted_child_binding(
        monkeypatch, tmp_path, field, value):
    invoke, entered, checked, _, _ = _windows_native_call(
        monkeypatch, tmp_path, slots=(0, 3, 5), extended_cwd=True, change=(field, value))
    with pytest.raises(PermissionError, match='undeclared native child'):
        invoke()
    assert not entered and not checked


def _native_asset_stat_views(monkeypatch, tmp_path, *, offset=1000000000,
                             change_phase=None, change_field=None):
    """Use real file bytes with separately controlled path and descriptor stamps."""
    from carr_library.audio import dordiai_worker as native

    path = tmp_path / 'public-native-asset.bin'
    payload = b'public synthetic native asset'
    path.write_bytes(payload)
    record = dict(path=str(path), sha256=sha256(payload).hexdigest(), bytes=len(payload))
    original_stat, original_fstat = Path.stat, os.fstat
    target = original_stat(path)
    calls = {'path': 0, 'descriptor': 0}

    def changed(info, **overrides):
        values = {key: getattr(info, key) for key in (
            'st_dev', 'st_ino', 'st_mode', 'st_size', 'st_mtime_ns', 'st_ctime_ns')}
        values['st_file_attributes'] = getattr(info, 'st_file_attributes', 0)
        values.update(overrides)
        return SimpleNamespace(**values)

    def stat_view(candidate, *args, **kwargs):
        info = original_stat(candidate, *args, **kwargs)
        if candidate != path or kwargs.get('follow_symlinks') is False:
            return info
        calls['path'] += 1
        # _path's first ordinary-file check and the pre-open snapshot are
        # followed by the two final path checks, all through the real API.
        if calls['path'] > 2 and change_phase == 'path':
            return changed(info, **{change_field: getattr(info, change_field) + 1})
        return info

    def descriptor_view(fd):
        info = original_fstat(fd)
        if (info.st_dev, info.st_ino) != (target.st_dev, target.st_ino):
            return info
        calls['descriptor'] += 1
        changes = {'st_ctime_ns': info.st_ctime_ns + offset}
        if ((change_phase == 'opening' and calls['descriptor'] == 1)
                or (change_phase == 'descriptor' and calls['descriptor'] > 1)):
            changes[change_field] = changes.get(change_field, getattr(info, change_field)) + 1
        return changed(info, **changes)

    monkeypatch.setattr(Path, 'stat', stat_view)
    monkeypatch.setattr(os, 'fstat', descriptor_view)
    return native, path, record, calls


@pytest.mark.parametrize('offset', [-1000000000, 1, 1000000000])
def test_native_asset_allows_stable_cross_api_ctime_views(monkeypatch, tmp_path, offset):
    native, path, record, calls = _native_asset_stat_views(
        monkeypatch, tmp_path, offset=offset)
    assert native._verified(record) == path
    assert calls == {'path': 4, 'descriptor': 2}


@pytest.mark.parametrize('phase', ['descriptor', 'path'])
def test_native_asset_rejects_same_api_ctime_change(monkeypatch, tmp_path, phase):
    native, _, record, calls = _native_asset_stat_views(
        monkeypatch, tmp_path, change_phase=phase, change_field='st_ctime_ns')
    with pytest.raises(ValueError, match='changed during reading|differs from its reviewed snapshot'):
        native._verified(record)
    assert calls['descriptor'] == 2


@pytest.mark.parametrize('phase', ['opening', 'descriptor', 'path'])
@pytest.mark.parametrize('field', ['st_dev', 'st_ino', 'st_size', 'st_mtime_ns'])
def test_native_asset_rejects_cross_api_or_later_identity_change(
        monkeypatch, tmp_path, phase, field):
    native, _, record, _ = _native_asset_stat_views(
        monkeypatch, tmp_path, change_phase=phase, change_field=field)
    with pytest.raises(ValueError, match='changed (before|during) reading|differs from its reviewed snapshot'):
        native._verified(record)
