"""Native independent-reader opening and authored-tone playback in owned X11/PulseAudio.
No remote-debugging switches, browser security bypass, installed Carr, physical keyboard,
human listening, or assertion of text-highlight timing.
"""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile

from array import array
import math


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def command(argv, env=None, timeout=15, check=True):
    return subprocess.run(argv, env=env, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=timeout, check=check)


def stop_owned(process):
    # The process group was created by this probe, never target an arbitrary app.
    if process is None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=10)


def owns_window(window, process, env):
    try:
        pid = int(command(['xdotool', 'getwindowpid', str(window)], env).stdout.strip())
        return pid == process.pid or os.getpgid(pid) == process.pid
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def publication_title(path):
    with zipfile.ZipFile(path) as book:
        if path.suffix == '.epub':
            packages = [n for n in book.namelist() if n.lower().endswith('.opf')]
            assert len(packages) == 1, packages
            root = ET.fromstring(book.read(packages[0]))
            names = [e.text for e in root.iter() if e.tag == '{http://purl.org/dc/elements/1.1/}title']
        else:
            indexes = [n for n in book.namelist() if Path(n).name.lower() == 'ncc.html']
            assert len(indexes) == 1, indexes
            root = ET.fromstring(book.read(indexes[0]))
            names = [e.get('content') for e in root.iter() if e.tag.split('}')[-1] == 'meta'
                     and e.get('name', '').lower() == 'dc:title']
        assert len(names) == 1 and names[0] and names[0].strip(), names
        return names[0].strip()


def owned_reader_window(process, title, env):
    deadline = time.monotonic() + 40
    last = []
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f'Thorium exited before reader opened: {process.returncode}')
        result = command(['xdotool', 'search', '--onlyvisible', '--name', '.'], env, check=False)
        last = []
        for window in result.stdout.split():
            if not owns_window(window, process, env):
                continue
            label = command(['xdotool', 'getwindowname', window], env, check=False).stdout.strip()
            last.append([window, label])
            if title.casefold() in label.casefold():
                return window, label
        time.sleep(.2)
    raise RuntimeError(f'No owned visible reader titled {title!r}; observed {last!r}')


def tone_metrics(path):
    data = array('h')
    data.frombytes(path.read_bytes())
    if sys.byteorder != 'little':
        data.byteswap()
    window = 2400
    qualified = []
    nonzero = sum(x != 0 for x in data)
    hann = [.5 - .5*math.cos(2*math.pi*i/(window-1)) for i in range(window)]
    basis = [([math.cos(2*math.pi*k*i/window) for i in range(window)],
              [math.sin(2*math.pi*k*i/window) for i in range(window)])
             for k in range(20,25)]
    for offset in range(0, len(data) - window + 1, window):
        chunk = data[offset:offset+window]
        rms = math.sqrt(sum(x*x for x in chunk)/window)
        if rms < 50:
            continue
        tapered = [x*h for x,h in zip(chunk,hann)]
        # Parseval: one-sided spectral energy. 20 Hz bins, band 400-480 Hz.
        total = window*sum(x*x for x in tapered)/2
        band = sum(sum(x*c for x,c in zip(tapered,cosine))**2 +
                   sum(x*t for x,t in zip(tapered,sine))**2
                   for cosine,sine in basis)
        fraction = min(1.0,band/max(total,1))
        if fraction >= .7:
            qualified.append([offset/48000, round(rms,3), round(fraction,5)])
    return dict(frames=len(data), nonzero=nonzero,
                peak=max((abs(x) for x in data),default=0),
                authored_440hz_windows=qualified, status='PASS' if len(qualified)>=2 else 'FAIL')


def profile_env(base, home):
    env = {k:v for k,v in base.items() if not k.startswith('ELECTRON_')
           and k not in ('NODE_OPTIONS','NODE_EXTRA_CA_CERTS')}
    env.update(HOME=str(home), XDG_CONFIG_HOME=str(home/'config'),
               XDG_DATA_HOME=str(home/'data'), XDG_CACHE_HOME=str(home/'cache'),
               LANG='C.UTF-8', LC_ALL='C.UTF-8')
    for key in ('XDG_CONFIG_HOME','XDG_DATA_HOME','XDG_CACHE_HOME'):
        Path(env[key]).mkdir(mode=0o700)
    return env


def one(reader, root, row, index, audio_env):
    book = (root / row['file']).resolve(strict=True)
    assert book.parent == root and digest(book) == row['sha256']
    title = publication_title(book)
    result = dict(case=row['case'], format=row['format'], title=title, file=book.name,
                  source_sha256=row['sha256'], status='FAIL')
    stem = f'thorium-playback-{index+1}'
    with tempfile.TemporaryDirectory(prefix='res13-thorium-play-') as name:
        env = profile_env(audio_env, Path(name))
        app = capture = None
        try:
            with (root/(stem+'.log')).open('wb') as log:
                app = subprocess.Popen([str(reader), str(book)], env=env, stdout=log,
                                       stderr=subprocess.STDOUT, start_new_session=True)
                window, label = owned_reader_window(app, title, env)
                result.update(window=window, observed_title=label, open='PASS')
                time.sleep(1.0)
                command(['xdotool','windowactivate','--sync',window],env,timeout=10)
                active = command(['xdotool','getactivewindow'],env).stdout.strip()
                assert int(active)==int(window) and owns_window(active, app, env)
                with (root/(stem+'.pcm')).open('wb') as raw:
                    capture = subprocess.Popen(['parec','--raw','--format=s16le','--rate=48000',
                                                '--channels=1','--device=res13_owned.monitor'],
                                               env=env,stdout=raw,stderr=log,start_new_session=True)
                    time.sleep(.5)
                    assert capture.poll() is None
                    assert int(command(['xdotool','getactivewindow'],env).stdout.strip())==int(window)
                    assert owns_window(window,app,env)
                    # Thorium 3.5.1's documented source default AudioPlayPause:
                    # Control + Digit2, scoped to reader. No click coordinates.
                    command(['xdotool','key','--clearmodifiers','ctrl+2'],env)
                    result['key']='Ctrl+2 (native X11 injection, not physical)'
                    time.sleep(3.0)
                    assert app.poll() is None
                    stop_owned(capture)
                    capture=None
                metrics=tone_metrics(root/(stem+'.pcm'))
                result['pcm']=metrics
                result['source_unchanged']=digest(book)==row['sha256']
                result['status']='PASS' if metrics['status']=='PASS' and result['source_unchanged'] else 'FAIL'
                result['text_audio_synchronization']='NOT_RUN'
                result['physical_keyboard']='NOT_RUN'
                result['human_listening']='NOT_RUN'
        except Exception as exc:
            result['error']=repr(exc)
        finally:
            stop_owned(capture)
            stop_owned(app)
    return result


def main():
    reader=Path(sys.argv[1]).resolve(strict=True)
    root=Path(sys.argv[2]).resolve(strict=True)
    manifest=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
    assert manifest['status']=='PASS' and manifest['source_commit']==os.environ['GITHUB_SHA']
    rows=manifest['publications']
    assert len(rows)==6 and len({(r['format'],r['case']) for r in rows})==6
    report=dict(source_commit=manifest['source_commit'], reader='Thorium 3.5.1',
                reader_sha256=digest(reader), playback_results=[], status='FAIL',
                physical_keyboard='NOT_RUN',human_listening='NOT_RUN',
                actual_nvda='NOT_RUN',text_audio_synchronization='NOT_RUN')
    wm=pulse=None
    with tempfile.TemporaryDirectory(prefix='res13-pulse-') as name:
        temp=Path(name)
        env=os.environ.copy()
        cookie=temp/'cookie'
        cookie.write_bytes(os.urandom(256))
        cookie.chmod(0o600)
        socket=temp/'native'
        env.update(PULSE_SERVER='unix:'+str(socket),PULSE_COOKIE=str(cookie),
                   PULSE_SINK='res13_owned',PULSE_RUNTIME_PATH=str(temp),
                   PULSE_STATE_PATH=str(temp))
        try:
            with (root/'owned-runtime.log').open('wb') as log:
                wm=subprocess.Popen(['openbox'],env=env,stdout=log,stderr=subprocess.STDOUT,
                                    start_new_session=True)
                pulse=subprocess.Popen(['pulseaudio','--daemonize=no','--use-pid-file=no',
                         '--exit-idle-time=-1','--log-target=stderr','-n',
                         '-L',f'module-native-protocol-unix socket={socket} auth-cookie={cookie}',
                         '-L','module-null-sink sink_name=res13_owned rate=48000 channels=1'],
                         env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                deadline=time.monotonic()+15
                while time.monotonic()<deadline:
                    if pulse.poll() is not None:
                        raise RuntimeError(f'Owned PulseAudio exited: {pulse.returncode}')
                    if socket.exists() and command(['pactl','info'],env,check=False).returncode==0:
                        break
                    time.sleep(.2)
                command(['pactl','set-default-sink','res13_owned'],env)
                sinks=command(['pactl','list','short','sinks'],env).stdout
                assert len(sinks.splitlines())==1 and 'res13_owned' in sinks, sinks
                report['owned_sink']=sinks.strip()
                for index,row in enumerate(rows):
                    result=one(reader,root,row,index,env)
                    report['playback_results'].append(result)
                    print(json.dumps(result,ensure_ascii=True),flush=True)
                if len(report['playback_results'])==6 and all(r['status']=='PASS' for r in report['playback_results']):
                    report['status']='PASS'
        except Exception as exc:
            report['error']=repr(exc)
        finally:
            stop_owned(pulse)
            stop_owned(wm)
            (root/'thorium-playback-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return 0 if report['status']=='PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
