"""Bounded observation of the unchanged installed synthetic Hy-MT3 probe.

This qualification-only helper delegates every request, result, exception and
owned-process action to the original implementation. It never changes a timeout,
model setting, source text, returned translation, or retry policy.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import threading
import time
import traceback

MAX_TOTAL = 16 * 1024**2
MAX_FILE = 2 * 1024**2
MAX_PIPE = 512 * 1024
MAX_EVENTS = 2048


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def error_row(error):
    if error is None:
        return None
    message = str(error)
    return {'class': type(error).__name__, 'message': message[:2048],
            'message_sha256': digest(message.encode('utf-8', errors='replace')),
            'notes': [str(note)[:2048] for note in getattr(error, '__notes__', ())[:8]]}


class PipeCopy:
    def __init__(self, stream, observer, name):
        self.stream, self.observer, self.name = stream, observer, name

    def read1(self, count):
        method = getattr(self.stream, 'read1', self.stream.read)
        raw = method(count)
        self.observer.pipe(self.name, raw)
        return raw


class Observation:
    def __init__(self, output):
        self.output = Path(output)
        self.output.mkdir(mode=0o700)
        self.started = time.monotonic()
        self.lock = threading.RLock()
        self.total = self.events = self.posts = self.routes = 0
        self.errors, self.files, self.sessions = [], {}, []
        self.pipes = {name: {'bytes': 0, 'prefix': bytearray(), 'tail': bytearray()}
                      for name in ('stdout', 'stderr')}
        self.event_stream = (self.output / 'events.log').open('xb', buffering=0)
        self.original_factory = self.original_probe_type = self.probe = None

    def failed_observation(self, error):
        with self.lock:
            if len(self.errors) < 16:
                self.errors.append(error_row(error))

    def event(self, kind, **fields):
        try:
            with self.lock:
                if self.events >= MAX_EVENTS:
                    raise ValueError('Diagnostic event count exceeded its fixed allowance.')
                raw = (json.dumps({'event': kind, 'elapsed_seconds': round(time.monotonic() - self.started, 6),
                                  **fields}, ensure_ascii=True, allow_nan=False) + '\n').encode('utf-8')
                if len(raw) > 16384 or self.total + len(raw) > MAX_TOTAL:
                    raise ValueError('Diagnostic event byte allowance exceeded.')
                self.event_stream.write(raw)
                self.total += len(raw)
                self.events += 1
        except Exception as error:
            self.failed_observation(error)

    def save(self, name, raw):
        try:
            with self.lock:
                if (not isinstance(raw, bytes) or len(raw) > MAX_FILE
                        or self.total + len(raw) > MAX_TOTAL or len(self.files) >= 416
                        or Path(name).name != name or name in self.files):
                    raise ValueError('Diagnostic file identity or byte allowance exceeded.')
                with (self.output / name).open('xb') as stream:
                    stream.write(raw)
                row = {'file': name, 'bytes': len(raw), 'sha256': digest(raw)}
                self.files[name] = row
                self.total += len(raw)
                return row
        except Exception as error:
            self.failed_observation(error)
        return None

    def save_json(self, name, value):
        try:
            raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2,
                              allow_nan=False) + '\n').encode('utf-8')
        except Exception as error:
            self.failed_observation(error)
            return None
        return self.save(name, raw)

    def pipe(self, name, raw):
        try:
            if not raw:
                return
            with self.lock:
                row = self.pipes[name]
                row['bytes'] += len(raw)
                row['prefix'].extend(raw[:max(0, MAX_PIPE - len(row['prefix']))])
                row['tail'].extend(raw)
                if len(row['tail']) > MAX_PIPE:
                    del row['tail'][:-MAX_PIPE]
        except Exception as error:
            self.failed_observation(error)

    def owner(self, session):
        try:
            process = session.process
            with session.state_lock:
                failure = error_row(session.failure)
            return {'pid': None if process is None else process.pid,
                    'poll': None if process is None else process.poll(),
                    'closed': session.closed,
                    'family_quiescent': False if process is None else bool(getattr(process, '_carr_family_quiescent', False)),
                    'failure': failure, 'limits': getattr(session, 'limits', None),
                    'capacity': getattr(session, 'capacity', None)}
        except Exception as error:
            self.failed_observation(error)
            return {'observation_error': error_row(error)}

    def install_helper(self, helper):
        observer = self
        original_factory = helper._module
        self.original_factory = original_factory

        def factory(name, raw):
            module = original_factory(name, raw)
            if name != 'resonance_hymt3_bridge':
                return module
            original = module.NativeSession

            class ObservedSession(original):
                def __init__(self, *args, **kwargs):
                    observer.sessions.append(self)
                    try:
                        super().__init__(*args, **kwargs)
                    finally:
                        observer.event('native_created', owner=observer.owner(self))

                def _drain(self, stream):
                    name = 'stdout' if stream is self.process.stdout else 'stderr'
                    return super()._drain(PipeCopy(stream, observer, name))

                def request(self, route, body, deadline):
                    with observer.lock:
                        observer.routes += 1
                        ordinal = observer.routes
                    label = 'native-%03d' % ordinal
                    started = time.monotonic()
                    if ordinal <= 152:
                        observer.save_json(label + '.request.json', {'route': route, 'body': body})
                    else:
                        observer.failed_observation(ValueError('Unexpected native request count.'))
                    observer.event('native_request_started', ordinal=ordinal, route=route,
                                   remaining_seconds=max(0, deadline - started), owner=observer.owner(self))
                    try:
                        value = super().request(route, body, deadline)
                    except BaseException as error:
                        observer.save(label + '.error.txt', ''.join(traceback.format_exception(error)).encode('utf-8'))
                        observer.event('native_request_failed', ordinal=ordinal, route=route,
                                       seconds=time.monotonic() - started, error=error_row(error), owner=observer.owner(self))
                        raise
                    if ordinal <= 152:
                        observer.save_json(label + '.response.json', value)
                    observer.event('native_request_completed', ordinal=ordinal, route=route,
                                   seconds=time.monotonic() - started, owner=observer.owner(self))
                    return value

                def close(self):
                    observer.event('native_close_started', owner=observer.owner(self))
                    try:
                        return super().close()
                    finally:
                        observer.event('native_close_finished', owner=observer.owner(self))

            module.NativeSession = ObservedSession
            return module

        helper._module = factory

    def install_probe(self, probe):
        observer = self
        original = probe.CountedTransport
        self.probe, self.original_probe_type = probe, original

        class ObservedTransport(original):
            def post(self, profile, route, payload, headers, **options):
                with observer.lock:
                    observer.posts += 1
                    ordinal = observer.posts
                label = 'application-%03d' % ordinal
                raw = payload.encode('utf-8') if isinstance(payload, str) else payload
                started = time.monotonic()
                if ordinal <= 50:
                    observer.save(label + '.request.json', raw)
                else:
                    observer.failed_observation(ValueError('Unexpected application POST count.'))
                observer.event('application_post_started', ordinal=ordinal, route=route,
                               payload_bytes=len(raw), payload_sha256=digest(raw))
                try:
                    value = super().post(profile, route, payload, headers, **options)
                except BaseException as error:
                    observer.save(label + '.error.txt', ''.join(traceback.format_exception(error)).encode('utf-8'))
                    observer.event('application_post_failed', ordinal=ordinal,
                                   seconds=time.monotonic() - started, error=error_row(error))
                    raise
                response = value.encode('utf-8') if isinstance(value, str) else value
                if ordinal <= 50:
                    observer.save(label + '.response.json', response)
                observer.event('application_post_completed', ordinal=ordinal,
                               seconds=time.monotonic() - started,
                               response_bytes=len(response), response_sha256=digest(response))
                return value

        probe.CountedTransport = ObservedTransport

    def finish(self, helper, *, ready, partial_result, bridge_errors, primary):
        helper._module = self.original_factory
        if self.probe is not None:
            self.probe.CountedTransport = self.original_probe_type
        owners = [self.owner(session) for session in self.sessions]
        self.event('qualification_finished', ready=ready, owners=owners,
                   primary=error_row(primary), bridge_errors=[{'error': error_row(error), 'after_stop': after}
                                                            for error, after in bridge_errors])
        for name, pipe in self.pipes.items():
            prefix, tail = bytes(pipe['prefix']), bytes(pipe['tail'])
            self.save_json('native-' + name + '.json', {
                'observed_bytes': pipe['bytes'], 'prefix_bytes': len(prefix), 'prefix_sha256': digest(prefix),
                'prefix_base64': base64.b64encode(prefix).decode('ascii'),
                'tail_bytes': len(tail), 'tail_sha256': digest(tail),
                'tail_base64': base64.b64encode(tail).decode('ascii'),
                'truncated': pipe['bytes'] > MAX_PIPE})
        self.save_json('partial-application.json', {'ready': ready, 'partial_result': partial_result,
                                                   'native_owners': owners, 'primary': error_row(primary)})
        self.event_stream.close()
        events = (self.output / 'events.log').read_bytes()
        self.files['events.log'] = {'file': 'events.log', 'bytes': len(events), 'sha256': digest(events)}
        index = {'schema': 'resonance.installed-hymt3-observation/1',
                 'status': 'OBSERVED' if not self.errors else 'OBSERVATION_FAILED',
                 'application_posts': self.posts, 'native_requests': self.routes,
                 'files': self.files, 'errors': self.errors,
                 'inference_results_changed': False, 'retries_added': False,
                 'timeouts_or_native_guards_changed': False}
        with (self.output / 'index.json').open('x', encoding='utf-8', newline='\n') as stream:
            json.dump(index, stream, ensure_ascii=True, indent=2, allow_nan=False)
            stream.write('\n')
        if self.errors:
            raise RuntimeError('The bounded qualification observer did not retain complete diagnostics.')
