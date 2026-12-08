"""Independent DAISY-only playback; reuses exact previous capture helpers.
No application install, physical keyboard, human listening or EPUB verdict.
"""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
import zipfile

import pexpect
from res13_thorium_control_probe import (
    capture_attempt, capture_positive_control, command, digest,
    profile_env, publication_title, stop_owned,
)


class OwnedTerminal:
    child = None

    @property
    def pid(self):
        return self.child.pid if self.child is not None else None

    def poll(self):
        if self.child is None or self.child.isalive():
            return None
        return self.child.exitstatus if self.child.exitstatus is not None else 1

    def close(self):
        if self.child is None:
            return
        try:
            if self.child.isalive():
                self.child.send('q')
                self.child.expect(pexpect.EOF, timeout=5)
        except (pexpect.ExceptionPexpect, OSError):
            if self.child.isalive() and os.getpgid(self.child.pid) == self.child.pid:
                os.killpg(self.child.pid, signal.SIGTERM)
        finally:
            self.child.close(force=True)


def extract_known_book(path, dest):
    """Only flat, exact synthetic fixture members; no archive path traversal."""
    with zipfile.ZipFile(path) as book:
        names = book.namelist()
        if len(set(names)) != len(names) or not all(
            Path(n).name == n and n not in ('.', '..') and '\\' not in n
            for n in names
        ):
            raise ValueError('unexpected fixture archive structure')
        if 'ncc.html' not in names or sum(n.endswith('.mp3') for n in names) != 1:
            raise ValueError('not the expected DAISY fixture')
        for n in names:
            (dest / n).write_bytes(book.read(n))


def one(root, row, env, sink_index, log):
    book = (root / row['file']).resolve(strict=True)
    assert book.parent == root and digest(book) == row['sha256']
    title = publication_title(book)
    result = dict(role=row['role'], file=book.name, status='FAIL', opened='NOT_RUN',
                  expected_title=title, source_sha256=row['sha256'])
    term = OwnedTerminal()
    try:
        with tempfile.TemporaryDirectory(prefix='res13-daisy-') as name:
            temp = Path(name)
            folder = temp / 'book'
            folder.mkdir()
            home = temp / 'home'
            home.mkdir()
            extract_known_book(book, folder)
            child_env = profile_env(env, home)
            child_env['TERM'] = 'xterm-256color'
            with (root / ('terminal-' + row['role'] + '.txt')).open('w', encoding='utf-8') as terminal_log:
                def trigger():
                    term.child = pexpect.spawn('/usr/bin/daisy-player',
                        [str(folder), '-d', f'{sink_index}:pulseaudio', '-i', '-T', '-n'],
                        env=child_env, encoding='utf-8', codec_errors='replace',
                        dimensions=(45, 160), timeout=30)
                    term.child.logfile_read = terminal_log
                    term.child.expect(re.compile(re.escape(title), re.IGNORECASE), timeout=30)
                    result['opened'] = 'PASS'
                    term.child.send('\r')
                    result['play_key'] = 'PTY Enter (programmatic)'
                try:
                    capture = capture_attempt(root, 'daisy-player-' + row['role'],
                                              env, log, trigger, term)
                    result['capture'] = capture
                    own_stream = any(s.get('owned_reader_group') for snap in capture['routing']
                                     for s in snap['sink-inputs'])
                    result['owned_stream_observed'] = own_stream
                    result['status'] = 'PASS' if (
                        capture['pcm']['status'] == 'PASS'
                        and capture['capture_coverage']['status'] == 'PASS'
                        and own_stream
                        and result['opened'] == 'PASS'
                    ) else 'FAIL'
                finally:
                    term.close()
    except Exception as exc:
        result['error'] = repr(exc)
    finally:
        result['source_unchanged'] = digest(book) == row['sha256']
        if not result['source_unchanged']:
            result['status'] = 'FAIL'
    return result


def main():
    root = Path(sys.argv[1]).resolve(strict=True)
    manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    assert manifest['status'] == 'PASS'
    assert manifest['source_commit'] == '9e342dabfbe1e76f53a17866cf6eb6e5d3c16f9a'
    products = [dict(r, role='product') for r in manifest['publications']
                if r['case'] == 'narrated-from-wav' and r['format'] == 'daisy-2.02']
    controls = [r for r in json.loads((root / 'control-manifest.json').read_text(encoding='utf-8'))
                if r['format'] == 'daisy-2.02']
    assert len(products) == len(controls) == 1
    assert controls[0]['role'] == 'experimental-control'
    import hashlib
    audio_hashes = set()
    for r in controls + products:
        book = (root / r['file']).resolve(strict=True)
        assert book.parent == root and digest(book) == r['sha256']
        with zipfile.ZipFile(book) as z:
            audio = [n for n in z.namelist() if n.endswith('.mp3')]
            assert len(audio) == 1
            audio_hashes.add(hashlib.sha256(z.read(audio[0])).hexdigest())
        assert max(i['end'] for i in r['intervals']) >= 15
    assert audio_hashes == {'2757611dc764ed7eb36dfb113eb6dc9e900d03174eb825f63048d783ce672721'}
    report = dict(status='FAIL', source_commit=manifest['source_commit'],
                  diagnostic_commit=os.environ.get('GITHUB_SHA'), results=[], controls=[],
                  reader_sha256=digest(Path('/usr/bin/daisy-player')),
                  reader_package=command(['dpkg-query', '-W', '-f=${Version}', 'daisy-player']).stdout,
                  physical_keyboard='NOT_RUN', human_listening='NOT_RUN',
                  actual_nvda='NOT_RUN', braille='NOT_RUN', epub='NOT_RUN',
                  text_audio_synchronization='NOT_RUN')
    pulse = None
    with tempfile.TemporaryDirectory(prefix='res13-daisy-pulse-') as name:
        temp = Path(name)
        cookie = temp / 'cookie'
        cookie.write_bytes(os.urandom(256))
        cookie.chmod(0o600)
        socket = temp / 'native'
        env = dict(os.environ, PULSE_SERVER='unix:' + str(socket), PULSE_COOKIE=str(cookie),
                   PULSE_SINK='res13_owned', PULSE_RUNTIME_PATH=str(temp), PULSE_STATE_PATH=str(temp))
        try:
            with (root / 'daisy-owned-runtime.log').open('wb') as log:
                pulse = subprocess.Popen(['pulseaudio', '--daemonize=no', '--use-pid-file=no',
                    '--exit-idle-time=-1', '--log-target=stderr', '-n',
                    '-L', f'module-native-protocol-unix socket={socket} auth-cookie={cookie}',
                    '-L', 'module-null-sink sink_name=res13_owned rate=48000 channels=1'],
                    env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    if pulse.poll() is not None:
                        raise RuntimeError('owned PulseAudio exited')
                    if socket.exists() and command(['pactl', 'info'], env, check=False).returncode == 0:
                        break
                    time.sleep(.2)
                command(['pactl', 'set-default-sink', 'res13_owned'], env)
                sinks = command(['pactl', 'list', 'short', 'sinks'], env).stdout.splitlines()
                assert len(sinks) == 1 and 'res13_owned' in sinks[0]
                sink_index = int(sinks[0].split()[0])
                report['controls'].append(capture_positive_control(root, 'daisy-control-before', env, log))
                if report['controls'][0]['pcm']['status'] != 'PASS':
                    raise RuntimeError('positive monitor control failed; reader NOT_RUN')
                for r in controls + products:
                    report['results'].append(one(root, r, env, sink_index, log))
                report['controls'].append(capture_positive_control(root, 'daisy-control-after', env, log))
                if (all(c['pcm']['status'] == 'PASS' for c in report['controls'])
                        and len(report['results']) == 2
                        and all(r['status'] == 'PASS' for r in report['results'])):
                    report['status'] = 'PASS'
        except Exception as exc:
            report['error'] = repr(exc)
        finally:
            stop_owned(pulse)
            (root / 'daisy-player-report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k not in ('results', 'controls')}))
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
