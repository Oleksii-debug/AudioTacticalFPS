"""One complete frozen93 diagnostic using the dedicated TranslateGemma protocol.

The surrounding runtime context admits and holds the exact model/native files.
This adapter owns only the already constructed Native object's lifetime, source
preflight, one completion per request, and unchanged returned strings.
"""
import hashlib
import json
import re
import time

STARTUP_SECONDS, REQUEST_SECONDS, TOTAL_SECONDS = 300, 570, 6900
EXPECTED_REQUESTS = 93
EXPECTED_NATIVE_CALLS = 7 + EXPECTED_REQUESTS * 3
EXPECTED_REVISION = 'translategemma-12b-q6_k-41d7c8a-translation-v1'
EXPECTED_PROTOCOL = 'translategemma-12b-translation/1'


def _identity(value, core):
    if (type(value) is not dict
            or value.get('schema') != 'resonance-translategemma12-admitted-runtime/1'
            or value.get('admission') != 'PASS'
            or type(value.get('manifest_sha256')) is not str
            or re.fullmatch('[0-9a-f]{64}', value['manifest_sha256']) is None):
        raise ValueError('An exact admitted runtime identity is required.')
    expected = {
        'model': core.MODEL,
        'runtime': {
            'device': 'cpu', 'threads': 2, 'context_tokens': core.CONTEXT_TOKENS,
            'native_commit': core.NATIVE['commit'],
            'native_archive_sha256': core.NATIVE['archive_sha256'],
        },
        'metadata': {
            'metadata_sha256': core.HEADER_METADATA_SHA256,
            'template_sha256': core.CHAT_TEMPLATE_SHA256,
        },
    }
    for key, required in expected.items():
        actual = value.get(key)
        if type(actual) is not dict or any(
                name not in actual or type(actual[name]) is not type(item) or actual[name] != item
                for name, item in required.items()):
            raise ValueError('The admitted dedicated model or native runtime changed.')
    return json.loads(core.encoded(value))


def _body(value, core):
    if (type(value) is not dict or set(value) != {'q', 'source', 'target', 'format'}
            or value['format'] != 'text'):
        raise ValueError('The original four-field plain-text request is required.')
    selected = {key: value[key] for key in ('q', 'source', 'target')}
    core.source_request(selected)
    return selected


class Backend:
    def __init__(self, core, native, model_path, runtime_admission):
        if (core.PROTOCOL != EXPECTED_PROTOCOL or core.REVISION != EXPECTED_REVISION
                or core.CONTEXT_TOKENS != 4096 or core.INPUT_TOKENS != 2047
                or core.OUTPUT_TOKENS != 2048):
            raise ValueError('The separate dedicated protocol is required.')
        self.core, self.native, self.model_path = core, native, model_path
        self._core_identity = self._current_core_identity()
        self._identity = {
            'schema': 'resonance-translation-diagnostic-backend/1',
            'backend': EXPECTED_REVISION,
            'runtime_admission': _identity(runtime_admission, core),
            'recipe': {
                'protocol': core.PROTOCOL, 'model': core.MODEL, 'native': core.NATIVE,
                'template_sha256': core.CHAT_TEMPLATE_SHA256,
                'metadata_sha256': core.HEADER_METADATA_SHA256,
                'context_tokens': core.CONTEXT_TOKENS, 'input_tokens': core.INPUT_TOKENS,
                'output_tokens': core.OUTPUT_TOKENS,
                'sampling': json.loads(core.encoded(core.RECIPE)),
                'seed_role': 'fixed but unused by greedy selection',
                'source': 'verbatim original fragment inside measured dedicated template',
                'source_boundary': 'outer whitespace refused, never stripped',
                'source_special_token_parsing': False,
                'preflight': 'all93 complete source tokenizations before first completion',
                'output': 'exact native text after real EOS and exact detokenization',
                'output_repair_or_retry': False,
                'startup_seconds': STARTUP_SECONDS,
                'per_translation_seconds': REQUEST_SECONDS,
                'preflight_http_exchange_seconds': REQUEST_SECONDS,
                'whole_backend_seconds': TOTAL_SECONDS,
            },
        }
        # Freeze a private JSON copy; later native admission is retained as a
        # preflight result rather than changing this already-recorded identity.
        self._identity = json.loads(core.encoded(self._identity))
        self._bodies, self._plans, self._frame = (), (), None
        self._preflight_attempted = self._preflight_passed = False
        self._closed = self._failed = self._active = False
        self._completed = self._wire_calls = 0
        self._deadline = self._translation_deadline = None

    @property
    def identity(self):
        return json.loads(self.core.encoded(self._identity))

    def _current_core_identity(self):
        return self.core.encoded({
            'model': self.core.MODEL, 'native': self.core.NATIVE,
            'protocol': self.core.PROTOCOL, 'revision': self.core.REVISION,
            'template_sha256': self.core.CHAT_TEMPLATE_SHA256,
            'metadata_sha256': self.core.HEADER_METADATA_SHA256,
            'context_tokens': self.core.CONTEXT_TOKENS,
            'input_tokens': self.core.INPUT_TOKENS,
            'output_tokens': self.core.OUTPUT_TOKENS, 'recipe': self.core.RECIPE,
        })

    def _unchanged(self):
        if self._current_core_identity() != self._core_identity:
            raise ValueError('The dedicated recipe changed after construction.')

    def _call(self, method, route, value, *, emit, cancelled):
        if self._closed or self._failed or self._deadline is None:
            raise RuntimeError('The dedicated native lifetime is unavailable.')
        if cancelled() or time.monotonic() >= self._deadline:
            raise InterruptedError('The dedicated diagnostic was cancelled.')
        self._unchanged()
        self._wire_calls += 1
        index = self._wire_calls
        request = b'' if value is None else self.core.encoded(value)
        started = time.monotonic()
        try:
            result = self.native.call(method, route, value,
                deadline=min(self._deadline, started + REQUEST_SECONDS,
                    self._translation_deadline if self._translation_deadline is not None
                    else self._deadline), cancelled=cancelled)
        except BaseException as exc:
            emit({'phase': 'native_failed', 'sequence': index, 'method': method, 'route': route,
                  'error_type': type(exc).__name__,
                  'request_bytes': len(request),
                  'request_sha256': hashlib.sha256(request).hexdigest()})
            raise
        response = self.core.encoded(result)
        emit({'phase': 'native_returned', 'sequence': index, 'method': method, 'route': route,
              'request_bytes': len(request),
              'request_sha256': hashlib.sha256(request).hexdigest(),
              'response_canonical_bytes': len(response),
              'response_canonical_sha256': hashlib.sha256(response).hexdigest(),
              'elapsed_seconds': time.monotonic() - started,
              'exact_raw_request_and_response': 'retained by original Native Tape'})
        return result

    def preflight(self, bodies, *, emit, cancelled):
        if self._preflight_attempted or self._closed or self._failed or self._active:
            raise RuntimeError('Dedicated preflight cannot be replayed.')
        self._preflight_attempted = self._active = True
        try:
            self._unchanged()
            if type(bodies) is not tuple or len(bodies) != EXPECTED_REQUESTS:
                raise ValueError('All93 original requests are required.')
            values = tuple(_body(body, self.core) for body in bodies)
            self._bodies = tuple(self.core.encoded(body) for body in bodies)
            if cancelled():
                raise InterruptedError('The dedicated diagnostic was cancelled before startup.')
            started = time.monotonic()
            self._deadline = started + TOTAL_SECONDS
            self.native.start()
            self.native.wait_ready(min(self._deadline, started + STARTUP_SECONDS))
            if cancelled():
                raise InterruptedError('The dedicated diagnostic was cancelled during startup.')
            def call(method, route, value):
                return self._call(method, route, value, emit=emit, cancelled=cancelled)
            self._frame, admission = self.core.admit(call, self.model_path)
            plans = []
            for value in values:
                if cancelled():
                    raise InterruptedError('The dedicated diagnostic was cancelled during preflight.')
                plans.append(self.core.prepare(call, value, frame=self._frame, cancelled=cancelled))
            self._plans = tuple(plans)
            if self._wire_calls != 7 + EXPECTED_REQUESTS:
                raise ValueError('Dedicated preflight native call count changed.')
            self._preflight_passed = True
            report = {
                'status': 'PASS', 'requests': EXPECTED_REQUESTS,
                'native_admission': admission,
                'frame_token_ids': {name: list(part)
                                   for name, part in self._frame._asdict().items()},
                'complete_prompt_token_counts': [len(plan.tokens) for plan in self._plans],
                'all_sources_fit_without_truncation': True,
                'completions_during_preflight': 0,
                'elapsed_seconds': time.monotonic() - started,
            }
            emit({'phase': 'preflight_returned', 'requests': EXPECTED_REQUESTS,
                  'max_prompt_tokens': max(len(plan.tokens) for plan in self._plans)})
            return report
        except BaseException:
            self._failed = True
            raise
        finally:
            self._active = False

    def translate(self, body, *, emit, cancelled):
        if (not self._preflight_passed or self._closed or self._failed or self._active
                or self._completed >= EXPECTED_REQUESTS):
            raise RuntimeError('No original dedicated request is pending.')
        self._active = True
        try:
            self._unchanged()
            _body(body, self.core)
            if self.core.encoded(body) != self._bodies[self._completed]:
                raise ValueError('The original request or its order changed.')
            plan = self._plans[self._completed]
            self._translation_deadline = time.monotonic() + REQUEST_SECONDS
            def call(method, route, value):
                return self._call(method, route, value, emit=emit, cancelled=cancelled)
            before = self._wire_calls
            result = self.core.translate_prepared(call, plan, frame=self._frame, cancelled=cancelled)
            if self._wire_calls != before + 2:
                raise ValueError('Exactly one completion and one detokenization are required.')
            self._completed += 1
            emit({'phase': 'translation_returned', 'completed_requests': self._completed,
                  'translation_bytes': len(result.encode('utf-8')),
                  'translation_sha256': hashlib.sha256(result.encode('utf-8')).hexdigest(),
                  'output_repaired': False, 'retry_performed': False})
            return result
        except BaseException:
            self._failed = True
            raise
        finally:
            self._translation_deadline = None
            self._active = False

    def close(self, *, emit):
        if self._closed:
            return
        self._closed = True
        self.native.stop()
        process = self.native.process
        if (not self.native.cleanup_complete
                or process is not None and process.poll() is None):
            raise RuntimeError('The owned dedicated native process did not settle.')
        if self._completed == EXPECTED_REQUESTS and self._wire_calls != EXPECTED_NATIVE_CALLS:
            raise ValueError('The complete dedicated diagnostic call count changed.')
        emit({'phase': 'native_stopped', 'completed_requests': self._completed,
              'native_calls_excluding_health': self._wire_calls,
              'native_cleanup_complete': True,
              'native_returncode': None if process is None else process.poll(),
              'held_input_after_audit': 'required from surrounding admitted runtime context'})
