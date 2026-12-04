"""Public synthetic native-child contracts; no owner implementation or voice assets.

The test interpreter is copied as a stand-in executable. It reads the synthetic
serve-pipe script from the manifest-owned cwd. The actual adapter, admission
bridge, subprocess and owned-family cleanup all run without process mocks.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys
import time

import pytest

from carr_library.audio import engines
from carr_library.audio.dordiai_worker import PROTOCOL
from carr_library.audio.engines import DordiaiVoicesEngine, EngineUnavailable
from carr_library.audio.model_manifest import ModelManifestError
from tests.audio.test_dordiai_discovery import installed, write_manifest
from tests.audio.test_owned_audio_processes import _running

VOICE = 'dordiai-voices:fixture-alpha'

CHILD = r'''
import sys
assert sys.dont_write_bytecode, 'Synthetic native child must not write trusted runtime bytecode.'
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
    if attempt=='wrong-executable':argv[0]=sys.executable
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
    # Windows venv python.exe is a redirector requiring an adjacent pyvenv.cfg.
    # Copy the base interpreter that matches the PYTHONHOME and DLLs below.
    shutil.copy2(Path(sys._base_executable).resolve(), executable)
    executable.chmod(executable.stat().st_mode | 0o100)
    # The synthetic copied interpreter uses the same trusted standard library.
    # This does not represent or provision any separately installed voice Python.
    monkeypatch.setenv('PYTHONHOME', sys.base_prefix)
    monkeypatch.setenv('PYTHONDONTWRITEBYTECODE', '1')
    if os.name == 'nt':
        for dll in Path(sys.base_prefix).glob('python*.dll'):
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
