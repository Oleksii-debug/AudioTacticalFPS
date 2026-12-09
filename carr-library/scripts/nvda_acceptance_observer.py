"""Passive observer loaded only in the acceptance run's fresh NVDA scratchpad.

This does not implement a synthesizer, speak text, replace NVDA handlers, or
modify product accessibility objects. Speech already queued by real NVDA and
real focus events belonging to the synthetic product process are retained.
Bounded counters observe the existing eSpeak native feed without changing its
arguments or outcomes; these diagnostic prefixes do not establish rendering.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from time import monotonic_ns, perf_counter_ns
from types import ModuleType

import api
import controlTypes
import config
import core
import globalPluginHandler
import globalVars
from speech.extensions import pre_speechQueued
import synthDriverHandler
import textInfos
import versionInfo


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    def __init__(self):
        super().__init__()
        self.target_pid = int(os.environ['RESONANCE_NVDA_TARGET_PID'])
        self.path = Path(os.environ['RESONANCE_NVDA_EVENTS'])
        self.stream = self.path.open('x', encoding='utf-8', newline='\n')
        self.sequence = 0
        self._feed_observer = None
        self._feed_identity = dict(status='NOT_RUN', reason='startup_not_observed',
                                   render_audio_acceptance='NOT_ESTABLISHED')
        pre_speechQueued.register(self.on_speech)
        core.postNvdaStartup.register(self.on_started)

    def _native_feed_snapshot(self, *, synth=None, close=False):
        """Observe an existing eSpeak player without activating any audio path."""
        try:
            if synth is not None and self._feed_observer is None:
                if synth != 'espeak':
                    self._feed_identity = dict(status='NOT_RUN', reason='actual_synth_not_espeak',
                                               render_audio_acceptance='NOT_ESTABLISHED')
                else:
                    path = Path(globalVars.appArgs.configPath) / 'scratchpad/nvda_pcm_observer.py'
                    code = path.read_bytes()
                    module = ModuleType('resonance_owned_native_feed')
                    exec(compile(code, str(path), 'exec'), module.__dict__)
                    # These modules already belong to the selected live synth.
                    # A missing module is diagnostic failure, never an import
                    # that initializes a new player or changes the driver.
                    nvwave = sys.modules['nvwave']
                    espeak = sys.modules['synthDrivers._espeak']
                    self._feed_identity = dict(helper_path=str(path.resolve()),
                        helper_sha256=sha256(code).hexdigest(),
                        render_audio_acceptance='NOT_ESTABLISHED')
                    self._feed_observer = module.NativeFeedObserver(nvwave.wasapi,
                        lambda: getattr(getattr(espeak, 'player', None), '_player', None),
                        max_total_bytes=1024 * 1024, max_calls=4096)
                    installed = self._feed_observer.install()
                    self._feed_identity['status'] = ('OBSERVED_PREFIX_ONLY' if installed
                                                     else 'DIAGNOSTIC_ERROR')
            if self._feed_observer is not None:
                if close:
                    self._feed_observer.uninstall()
                return dict(self._feed_identity, **self._feed_observer.snapshot(),
                            phase='closing' if close else 'ready_baseline')
        except Exception as error:
            self._feed_identity.update(status='DIAGNOSTIC_ERROR', error_type=type(error).__name__)
        return dict(self._feed_identity, phase='closing' if close else 'ready_baseline')

    def write(self, kind, **values):
        if kind in ('ready', 'stopped'):
            values['native_feed'] = self._native_feed_snapshot(
                synth=values.get('synthesizer'), close=kind == 'stopped')
        self.sequence += 1
        if self.sequence > 10000:
            raise RuntimeError('The bounded NVDA acceptance transcript is full.')
        self.stream.write(json.dumps(dict(sequence=self.sequence, kind=kind,
            monotonic_ns=monotonic_ns(), perf_counter_ns=perf_counter_ns(), nvda_pid=os.getpid(),
            target_pid=self.target_pid, **values), ensure_ascii=False) + '\n')
        self.stream.flush()

    def owned(self, obj):
        return obj is not None and getattr(obj, 'processID', None) == self.target_pid

    def object_record(self, obj):
        # These are values exposed by the real NVDA object provider. Do not
        # introduce overlay classes or infer names from the application's wx API.
        # NVDA EditBase intentionally exposes value=None. Its real TextInfo
        # provider supplies native edit content; reading it does not move focus
        # or selection and avoids inferring text from the product's wx object.
        text = (obj.makeTextInfo(textInfos.POSITION_ALL).text
                if obj.role == controlTypes.Role.EDITABLETEXT else None)
        return dict(process_id=obj.processID, hwnd=getattr(obj, 'windowHandle', 0),
                    name=obj.name, value=obj.value, text_info=text,
                    role=getattr(obj.role, 'name', str(obj.role)),
                    states=sorted(getattr(state, 'name', str(state)) for state in obj.states))

    def on_started(self, **kwargs):
        synth = synthDriverHandler.getSynth()
        self.write('ready', version=versionInfo.version,
                   synthesizer=None if synth is None else synth.name,
                   voice=None if synth is None else synth.voice,
                   voice_language=None if synth is None else synth.language,
                   config_path=globalVars.appArgs.configPath,
                   configured_output_device=config.conf['audio']['outputDevice'],
                   observer_path=str(Path(__file__).resolve()))

    def on_speech(self, speechSequence, **kwargs):
        focus = api.getFocusObject()
        if self.owned(focus):
            self.write('speech', focus=self.object_record(focus),
                       text=[part for part in speechSequence if isinstance(part, str)],
                       command_types=[type(part).__name__ for part in speechSequence
                                      if not isinstance(part, str)])

    def event_gainFocus(self, obj, nextHandler):
        try:
            if self.owned(obj):
                self.write('focus', focus=self.object_record(obj))
        finally:
            nextHandler()

    def terminate(self):
        try:
            pre_speechQueued.unregister(self.on_speech)
            core.postNvdaStartup.unregister(self.on_started)
            synth = synthDriverHandler.getSynth()
            self.write('stopped', configured_output_device=config.conf['audio']['outputDevice'],
                       voice=None if synth is None else synth.voice,
                       voice_language=None if synth is None else synth.language)
        finally:
            # A full/failed transcript must not leave the reversible feed hook.
            self._native_feed_snapshot(close=True)
            try:
                self.stream.close()
            finally:
                super().terminate()
