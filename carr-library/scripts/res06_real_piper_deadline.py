"""Real public Piper whole-attempt expiry; no clock or renderer substitution.

Diagnostic only. A deliberately consumed part of the actual allowance
makes the second chapter start close to expiry. Fail if no real Piper child
is observed while the second chapter is in flight. No listening verdict.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import threading
import time

from qualify_piper_studio import ObservedRegistry, sha, write
from carr_library.audio.production import parse_script, render_project
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.operations import ResourceBroker, ResourceLimits
from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry

FIRST = 'Сьогодні ми перевіряємо збереження першого запису.'
SECOND_PARAGRAPH = ('Друга глава розповідає про тиху бібліотеку та її історію. '
          'Уранці читачі приходять до просторої зали. '
          'На полицях стоять книжки про природу, музику та подорожі. '
          'Бібліотекар уважно записує назви нових видань. '
          'Після обіду учні читають цікаві оповідання. '
          'Наприкінці зустрічі кожен обирає книжку для дому.')
# The original short paragraph finished within the actual four-second remainder
# (run 48494182445). Keep one bounded request below the unchanged 7000-character
# production limit and 8000-character engine limit, but make actual synthesis
# long enough to cross the deadline. This authored repetition is a timing
# fixture, not a speech-quality corpus.
SECOND = ' '.join([SECOND_PARAGRAPH] * 16)

def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()

def piper_children():
    # Linux CI: observe actual direct child PIDs rather than a Popen mock.
    result = set()
    for pid in Path(f'/proc/{os.getpid()}/task/{os.getpid()}/children').read_text().split():
        try:
            args = Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
        except (FileNotFoundError, ProcessLookupError):
            continue
        if b'--model' in args and b'--config' in args:
            result.add(int(pid))
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--ffmpeg', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    report = {'status': 'FAIL', 'source_commit': subprocess.check_output(
        ['git', 'rev-parse', 'HEAD'], text=True).strip(),
        'harness_sha256': sha(__file__), 'manifest_sha256': sha(args.manifest),
        'ffmpeg_sha256': sha(args.ffmpeg), 'human_listening': 'NOT_RUN',
        'physical_gpu': 'NOT_RUN', 'NVDA': 'NOT_RUN', 'attempts': [],
        'status_events': []}
    try:
        manifest = LocalModelManifest.load(args.manifest, engine='piper')
        report['model'] = manifest.cache_identity()
        report['runtime_inventory'] = manifest.verify(require_complete=True)
        library = root / 'library'
        library.mkdir()
        profile = EngineProfileStore(library).register(args.manifest, name='Reviewed public Piper')
        base = configured_voice_registry(library, ffmpeg=args.ffmpeg)
        voice = sorted(v.id for v in base.voices(refresh=True) if v.engine == 'local-' + profile.id)[0]
        report['voice'] = voice
        class Registry(ObservedRegistry):
            def synthesize_admitted(self, text, output, *, resource_lease, **settings):
                entry = {'text_sha256': digest(text), 'text_characters': len(text),
                         'state': 'started', 'started_elapsed_seconds': time.monotonic() - started}
                report['attempts'].append(entry)
                try:
                    result = super().synthesize_admitted(text, output, resource_lease=resource_lease, **settings)
                except BaseException as exc:
                    entry.update(state='error', error=type(exc).__name__,
                                 cancelled=bool(settings['cancelled']()))
                    raise
                finally:
                    entry['finished_elapsed_seconds'] = time.monotonic() - started
                entry['state'] = 'complete'
                return result
        registry = Registry(base)
        assert 1000 < len(SECOND) < 7000, len(SECOND)
        plan = parse_script(f'[output sample_rate=24000 stems=false]\n'
                            f'[role Narrator voice={voice} language=uk-UA]\n'
                            f'# First\nNarrator: {FIRST}\n# Second\nNarrator: {SECOND}')
        project = root / 'project'
        journal = project / 'render-journal.json'
        broker_path = root / 'broker'
        broker = ResourceBroker(broker_path, limits=ResourceLimits(cpu_slots=1, production_seconds=45))
        started = time.monotonic()
        second = threading.Event()
        stop_observer = threading.Event()
        observed_pids = set()
        pid_observations = {}
        observer_errors = []
        def observe():
            try:
                while not stop_observer.wait(.02):
                    if second.is_set():
                        current = piper_children()
                        observed_pids.update(current)
                        elapsed = time.monotonic() - started
                        for pid in current:
                            observation = pid_observations.setdefault(pid, {
                                'pid': pid, 'first_seen_elapsed_seconds': elapsed})
                            observation['last_seen_elapsed_seconds'] = elapsed
            except BaseException as exc:
                observer_errors.append({'error': type(exc).__name__, 'message': str(exc)})
        observer = threading.Thread(target=observe, daemon=True)
        observer.start()
        def status(message):
            report['status_events'].append({'message': str(message),
                                           'elapsed_seconds': time.monotonic() - started})
            if str(message).startswith('Rendering chapter 2 of'):
                # Use real elapsed time, not a synthetic clock or cancellation.
                # Preserve the first chapter and leave a small real allowance.
                assert registry.calls and registry.calls[0]['text_sha256'] == digest(FIRST)
                remaining = 45 - (time.monotonic() - started)
                assert remaining > 4, remaining
                report['timing_alignment'] = {'allowance_seconds': 45,
                    'remaining_before_wait_seconds': remaining,
                    'deliberate_wait_seconds': remaining - 4,
                    'target_remainder_seconds': 4}
                time.sleep(remaining - 4)
                report['timing_alignment']['second_ready_elapsed_seconds'] = time.monotonic() - started
                second.set()
        try:
            try:
                render_project(plan, project, engine=registry, ffmpeg=args.ffmpeg,
                               broker=broker, on_status=status)
            except (RenderCancelled, InterruptedError) as exc:
                report['expiry_exception'] = type(exc).__name__
            else:
                raise AssertionError('Expected production deadline expiry')
        finally:
            stop_observer.set()
            observer.join(2)
            elapsed = time.monotonic() - started
            report.update(elapsed_seconds=elapsed, observed_piper_pids=sorted(observed_pids),
                          piper_observations=[pid_observations[pid] for pid in sorted(pid_observations)],
                          observer_errors=observer_errors, observer_alive=observer.is_alive(),
                          successful_calls=registry.calls.copy())
        assert not observer.is_alive() and not observer_errors, observer_errors
        assert 45 <= elapsed < 65, elapsed
        assert second.is_set() and observed_pids, 'No actual Piper child observed in chapter 2'
        assert report['attempts'][-1]['state'] == 'error' and report['attempts'][-1]['cancelled']
        assert not piper_children(), 'Owned Piper child still present'
        assert len(registry.calls) == 1, registry.calls
        before = json.loads(journal.read_text(encoding='utf-8'))
        assert before['state'] == 'cancelled' and before['completed_steps'] >= 1
        assert not list((project / 'renders').glob('*/complete.json'))
        assert broker.snapshot()['leases'] == []
        report['cancelled_checkpoint'] = before['completed_steps']
        broker.configure(ResourceLimits(cpu_slots=1, production_seconds=180))
        reopened = ResourceBroker(broker_path)
        assert reopened.limits.production_seconds == 180
        resumed = Registry(base)
        result = render_project(plan, project, engine=resumed, ffmpeg=args.ffmpeg, broker=reopened)
        assert resumed.calls and all(c['text_sha256'] != digest(FIRST) for c in resumed.calls)
        info = wav_info(result['output'])
        assert info.frames > 0 and info.rate == 24000 and info.channels == 2
        assert json.loads(journal.read_text(encoding='utf-8'))['state'] == 'complete'
        assert reopened.snapshot()['leases'] == [] and not piper_children()
        report.update(status='PASS', resumed_calls=resumed.calls, output_sha256=sha(result['output']),
                      frames=info.frames, rate=info.rate, channels=info.channels)
    except BaseException as exc:
        report.update(failure_type=type(exc).__name__, failure_message=str(exc))
        raise
    finally:
        write(root / 'result.json', report)
        print(json.dumps(report, ensure_ascii=False), flush=True)

if __name__ == '__main__':
    main()
