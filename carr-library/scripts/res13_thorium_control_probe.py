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


def pulse_snapshot(env, process=None):
    """Record the isolated server's routing metadata, never a personal profile."""
    snapshot = {}
    for kind in ('sink-inputs', 'source-outputs'):
        rows = json.loads(command(['pactl', '--format=json', 'list', kind], env).stdout)
        snapshot[kind] = []
        for row in rows:
            props = row.get('properties') or {}
            pid = props.get('application.process.id')
            owned = False
            if pid is not None and process is not None:
                try:
                    owned = os.getpgid(int(pid)) == process.pid
                except (OSError, ValueError):
                    pass
            snapshot[kind].append(dict(index=row.get('index'), sink=row.get('sink'),
                source=row.get('source'), corked=row.get('corked'), mute=row.get('mute'),
                application=props.get('application.name'),
                binary=props.get('application.process.binary'), process_id=pid,
                owned_reader_group=owned))
    return snapshot


def coverage(before, after, required_seconds=15):
    if type(before) is not int or type(after) is not int or before<0 or after<before or before%2 or after%2:
        raise ValueError('invalid PCM byte counters')
    frames=(after-before)//2
    return {'post_trigger_frames':frames,'minimum_post_seconds':required_seconds,
            'status':'PASS' if frames>=48000*required_seconds else 'INSUFFICIENT_CAPTURE'}


def capture_attempt(root, stem, env, log, trigger, process=None, minimum_post_seconds=15):
    """Capture one explicitly labeled stimulus on the owned monitor only."""
    raw_path = root / (stem + '.pcm')
    capture = None
    snapshots = []
    try:
        with raw_path.open('xb') as raw:
            capture = subprocess.Popen(['parec', '--raw', '--format=s16le', '--rate=48000',
                '--channels=1', '--latency-msec=100', '--device=res13_owned.monitor'],
                env=env, stdout=raw, stderr=log, start_new_session=True)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                assert capture.poll() is None
                before = pulse_snapshot(env, process)
                if any(str(row.get('process_id')) == str(capture.pid)
                       for row in before['source-outputs']):
                    break
                time.sleep(.1)
            else:
                raise RuntimeError('Owned monitor capture was not registered by PulseAudio')
            snapshots.append(dict(phase='before', **before))
            trigger_start = time.monotonic()
            trigger()
            trigger_seconds = time.monotonic() - trigger_start
            if capture.poll() is not None:
                raise RuntimeError('Monitor capture exited during the stimulus')
            post_trigger_bytes = raw_path.stat().st_size
            observation_start = time.monotonic()
            phases = [(.25, 'after-0.25'), (1, 'after-1.0'), (3, 'after-3.0')]
            if minimum_post_seconds:
                phases += [(8, 'after-8.0'), (15, 'after-15.0'), (18, 'after-18.0')]
            for offset, phase in phases:
                time.sleep(max(0, observation_start + offset - time.monotonic()))
                if capture.poll() is not None:
                    raise RuntimeError('Monitor capture exited during observation')
                snapshots.append(dict(phase=phase, **pulse_snapshot(env, process)))
            # Byte growth is measured separately from wall-clock wait. Do not
            # equate a nominal 18s wait with captured 18s of PCM.
            if minimum_post_seconds:
                deadline = observation_start + 24
                while raw_path.stat().st_size-post_trigger_bytes < minimum_post_seconds*96000:
                    if time.monotonic() >= deadline or capture.poll() is not None:
                        break
                    time.sleep(.2)
            elapsed_after_trigger = time.monotonic() - observation_start
            final_observed_bytes = raw_path.stat().st_size
            if process is not None:
                assert process.poll() is None
    finally:
        stop_owned(capture)
    return dict(pcm=tone_metrics(raw_path), routing=snapshots, file=raw_path.name,
                capture_registered_before_trigger=True, trigger_seconds=trigger_seconds,
                observation_seconds=elapsed_after_trigger,
                capture_coverage=coverage(post_trigger_bytes, final_observed_bytes, minimum_post_seconds))


def capture_positive_control(root, stem, env, log):
    """Prove the monitor can capture a known authored tone without using Thorium."""
    samples = array('h', (int(8000*math.sin(2*math.pi*440*i/48000))
                         for i in range(48000)))
    if sys.byteorder != 'little':
        samples.byteswap()
    def trigger():
        subprocess.run(['pacat', '--playback', '--raw', '--format=s16le', '--rate=48000',
                        '--channels=1', '--latency-msec=100', '--device=res13_owned'],
                       input=samples.tobytes(), env=env, stdout=log, stderr=log,
                       timeout=10, check=True)
    return capture_attempt(root, stem, env, log, trigger, minimum_post_seconds=0)


def one(reader, root, row, index, audio_env):
    book = (root / row['file']).resolve(strict=True)
    assert book.parent == root and digest(book) == row['sha256']
    title = publication_title(book)
    result = dict(case=row['case'], format=row['format'], role=row['role'], title=title, file=book.name,
                  source_sha256=row['sha256'], status='FAIL')
    stem = f'thorium-playback-{index+1}'
    with tempfile.TemporaryDirectory(prefix='res13-thorium-play-') as name:
        env = profile_env(audio_env, Path(name))
        app = capture = None
        try:
            with (root/(stem+'.log')).open('wb') as log:
                window = None
                def launch():
                    nonlocal app, window
                    app = subprocess.Popen([str(reader), str(book)], env=env, stdout=log,
                                           stderr=subprocess.STDOUT, start_new_session=True)
                    window, label = owned_reader_window(app, title, env)
                    result.update(window=window, observed_title=label, open='PASS',
                                  launch_routing=pulse_snapshot(env, app))
                # The isolated sink monitor is registered before the reader process exists.
                prelaunch = capture_attempt(root, stem+'-prelaunch', env, log, launch)
                result['prelaunch']=prelaunch
                assert app is not None and app.poll() is None and window is not None
                command(['xdotool','windowactivate','--sync',window],env,timeout=10)
                active = command(['xdotool','getactivewindow'],env).stdout.strip()
                assert int(active)==int(window) and owns_window(active, app, env)
                def key_play():
                    assert int(command(['xdotool','getactivewindow'],env).stdout.strip())==int(window)
                    assert owns_window(window,app,env)
                    command(['xdotool','key','--clearmodifiers','ctrl+2'],env)
                baseline=capture_attempt(root, stem+'-baseline', env, log, key_play, app)
                result['baseline']=baseline
                result['key']='Ctrl+2 (native X11 injection, not physical)'
                metrics=baseline['pcm']
                if metrics['status']!='PASS' and prelaunch['pcm']['status']!='PASS':
                    # Independent diagnostic fallback: a toggle on an already-playing
                    # reader can pause it; first explicitly stop and focus the toolbar.
                    # Retain the failed baseline separately, never rewrite its result.
                    command(['xdotool','key','--clearmodifiers','ctrl+4'],env)
                    time.sleep(.5)
                    command(['xdotool','key','--clearmodifiers','ctrl+t'],env)
                    time.sleep(.3)
                    fallback=capture_attempt(root, stem+'-reset-toolbar', env, log, key_play, app)
                    result['fallback']=fallback
                    metrics=fallback['pcm']
                    result['key']='Ctrl+4, Ctrl+T, Ctrl+2 (native X11 injection, not physical)'
                result['key_stimulus_audio_observed']=metrics['status']
                if prelaunch['pcm']['status']=='PASS':
                    metrics=prelaunch['pcm']
                    result['selected_capture']='prelaunch'
                else:
                    result['selected_capture']='fallback' if 'fallback' in result else 'baseline'
                result['pcm']=metrics
                result['source_unchanged']=digest(book)==row['sha256']
                attempts = [result[k] for k in ('prelaunch','baseline','fallback') if k in result]
                result['capture_integrity'] = ('PASS' if all(
                    a['capture_coverage']['status']=='PASS' for a in attempts)
                    else 'INSUFFICIENT_CAPTURE')
                result['status']='PASS' if (metrics['status']=='PASS' and result['source_unchanged']
                    and result['capture_integrity']=='PASS') else 'FAIL'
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
    assert manifest['status']=='PASS' and manifest['source_commit']=='9e342dabfbe1e76f53a17866cf6eb6e5d3c16f9a'
    product=[dict(r,role='product') for r in manifest['publications'] if r['case']=='narrated-from-wav']
    controls=json.loads((root/'control-manifest.json').read_text(encoding='utf-8'))
    assert len(product)==len(controls)==2
    assert {r['format'] for r in product}=={r['format'] for r in controls}=={'epub','daisy-2.02'}
    assert all(r['role']=='experimental-control' for r in controls)
    audio_hashes=set()
    for row in product+controls:
        book=root/row['file']
        assert book.resolve().parent==root and digest(book)==row['sha256']
        with zipfile.ZipFile(book) as z:
            audio=[n for n in z.namelist() if n.endswith('.mp3')]
            assert len(audio)==1
            audio_hashes.add(hashlib.sha256(z.read(audio[0])).hexdigest())
    assert audio_hashes=={'2757611dc764ed7eb36dfb113eb6dc9e900d03174eb825f63048d783ce672721'}
    rows=[controls[0],product[0],controls[1],product[1]]
    assert all(max(i['end'] for i in r['intervals']) >= 15 for r in rows)
    report=dict(source_commit=manifest['source_commit'], diagnostic_commit=os.environ['GITHUB_SHA'],
                audio_sha256=next(iter(audio_hashes)), reader='Thorium 3.5.1',
                reader_sha256=digest(reader), playback_results=[], capture_positive_controls=[], status='FAIL',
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
                before=capture_positive_control(root,'pulse-control-before',env,log)
                report['capture_positive_controls'].append(before)
                print(json.dumps(dict(positive_control='before', **before),ensure_ascii=True),flush=True)
                if before['pcm']['status']!='PASS':
                    raise RuntimeError('Owned monitor positive control failed; reader playback is NOT_RUN')
                for index,row in enumerate(rows):
                    result=one(reader,root,row,index,env)
                    report['playback_results'].append(result)
                    print(json.dumps(result,ensure_ascii=True),flush=True)
                after=capture_positive_control(root,'pulse-control-after',env,log)
                report['capture_positive_controls'].append(after)
                print(json.dumps(dict(positive_control='after', **after),ensure_ascii=True),flush=True)
                if (after['pcm']['status']=='PASS' and len(report['playback_results'])==4
                        and all(r['status']=='PASS' for r in report['playback_results'])):
                    report['status']='PASS'
        except Exception as exc:
            report['error']=repr(exc)
        finally:
            stop_owned(pulse)
            stop_owned(wm)
            report['comparisons']={}
            for kind in ('epub','daisy-2.02'):
                rows_by_role={r['role']:r for r in report['playback_results'] if r['format']==kind}
                p=rows_by_role.get('product',{}).get('status','NOT_RUN')
                c=rows_by_role.get('experimental-control',{}).get('status','NOT_RUN')
                interpretation=('BOTH_PASS' if p==c=='PASS' else 'CONTROL_PASS_PRODUCT_FAIL' if c=='PASS' and p=='FAIL' else 'CONTROL_UNQUALIFIED_NO_FORMAT_CAUSE' if c=='FAIL' else 'INCOMPLETE')
                report['comparisons'][kind]={'product':p,'control':c,'interpretation':interpretation}
            (root/'thorium-comparison-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return 0 if report['status']=='PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
