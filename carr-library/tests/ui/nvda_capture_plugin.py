"""Read-only NVDA observer used only by the disposable Windows acceptance profile.

This module is copied to that profile's scratchpad/globalPlugins directory.
It observes NVDA's actual accessibility focus and speech-synthesizer events.
It never calls a speech function, changes a speech sequence, replaces a
synthesizer, sends input, or exposes a network listener. Only synthetic test
material belongs in the profile. See native_nvda_research_smoke.py.
The optional bounded native-feed counters observe an existing eSpeak player;
they do not establish rendering or replace the independent PCM acceptance.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import threading
import time
from types import ModuleType

import api
import config
import core
import globalPluginHandler
import globalVars
from speech.extensions import pre_speech
import synthDriverHandler
import versionInfo


class _SpeechLinks:
    """Bounded observations of NVDA 2026.3.2's original command identities.

    speech.speech preserves the cancellable command object while processing
    text. SpeechManager maps that exact object to the utterance's final index
    before pre_synthSpeak. Reading the map does not alter speech or its queue.
    Ambiguous, consumed and expired observations cannot supply a new link.
    """
    LIMIT = 128

    def __init__(self):
        self._lock = threading.Lock()
        self._entries = []

    def remember(self, sequence, commands, synth, focus):
        if (synth != 'espeak' or len(commands) != 1
                or type(commands[0]).__name__ != 'FocusLossCancellableSpeechCommand'):
            return
        command = commands[0]
        with self._lock:
            for entry in self._entries:
                if entry[0] is command:
                    # Preserve a tombstone until normal bounded expiration;
                    # re-observing one object must not select either raw row.
                    entry[1] = None
                    return
            self._entries.append([command, sequence, dict(focus, states=list(focus['states']))])
            del self._entries[:-self.LIMIT]

    def observe(self, speech_sequence, synth, focus):
        indices = []
        try:
            command_type = sys.modules['speech.commands'].IndexCommand
            indices = [item.index for item in speech_sequence if type(item) is command_type]
            if any(type(index) is not int or not 1 <= index <= 9999 for index in indices):
                return [], None
            if (synth != 'espeak' or not indices or len(indices) > self.LIMIT
                    or len(indices) != len(set(indices))):
                return indices, None
            manager = sys.modules['speech.speech']._manager
            current = manager._cancelCommandsForUtteranceBeingSpokenBySynth
            if type(current) is not dict or len(current) > self.LIMIT:
                return indices, None
            mapped = tuple(current.items())
            if any(type(index) is not int or not 1 <= index <= 9999 for _, index in mapped):
                return indices, None
        except (AttributeError, KeyError, RuntimeError, TypeError):
            return indices, None
        with self._lock:
            matches = [(entry, index) for entry in self._entries for command, index in mapped
                       if entry[0] is command and index in indices]
            link = None
            if len(matches) == 1:
                entry, index = matches[0]
                if entry[1] is not None and entry[2] == focus:
                    link = dict(schema='nvda-generated-synth-link/1',
                                generated_sequence=entry[1], utterance_index=index)
            for entry, _ in matches:
                # Even an ambiguous or changed-focus occurrence is retired.
                # A later event must never borrow its old generated row.
                entry[1] = None
            return indices, link

    def clear(self):
        with self._lock:
            self._entries.clear()


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._sequence = 0
        self._speech_links = _SpeechLinks()
        self._path = Path(globalVars.appArgs.configPath) / "resonance-speech.jsonl"
        self._stream = self._path.open("x", encoding="utf-8", buffering=1)
        self._feed_observer = None
        self._feed_identity = dict(status='NOT_RUN', reason='startup_not_observed',
                                   render_audio_acceptance='NOT_ESTABLISHED')
        core.postNvdaStartup.register(self._started)
        pre_speech.register(self._generated)
        synthDriverHandler.pre_synthSpeak.register(self._speech)
        synthDriverHandler.synthDoneSpeaking.register(self._done)
        self._write("observer_loaded", nvda_version=versionInfo.version)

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

    def _write(self, kind, **values):
        if kind in ('ready', 'observer_stopped'):
            values['native_feed'] = self._native_feed_snapshot(
                synth=values.get('synth'), close=kind == 'observer_stopped')
        with self._lock:
            self._sequence += 1
            self._stream.write(json.dumps({
                "sequence": self._sequence, "kind": kind,
                "pid": os.getpid(), "monotonic": time.monotonic(),
                "perf_counter_ns": time.perf_counter_ns(), **values,
            }, ensure_ascii=False) + "\n")
            self._stream.flush()
            return self._sequence

    @staticmethod
    def _object(obj):
        return {
            "name": obj.name, "role": obj.role.name,
            "states": sorted(state.name for state in obj.states),
            "process_id": obj.processID,
            "window_handle": getattr(obj, "windowHandle", None),
            "app_name": obj.appModule.appName,
        }

    def _started(self):
        synth = synthDriverHandler.getSynth()
        self._write("ready", nvda_version=versionInfo.version,
                    synth=synth.name if synth is not None else None,
                    voice=getattr(synth, "voice", None),
                    voice_language=getattr(synth, "language", None),
                    config_path=str(Path(globalVars.appArgs.configPath).resolve()),
                    configured_output_device=config.conf['audio']['outputDevice'],
                    observer_path=str(Path(__file__).resolve()),
                    executable_path=str(Path(sys.executable).resolve()))

    def _generated(self, speechSequence, symbolLevel, priority):
        # The same generated sequence also reaches NVDA Speech Viewer. This
        # observer neither requests speech nor changes the normal sequence.
        synth = synthDriverHandler.getSynth().name
        focus = self._object(api.getFocusObject())
        commands = [item for item in speechSequence if not isinstance(item, str)]
        sequence = self._write("generated_speech",
                    text=" ".join(item for item in speechSequence if isinstance(item, str)),
                    commands=[type(item).__name__ for item in commands],
                    synth=synth, focus=focus)
        self._speech_links.remember(sequence, commands, synth, focus)

    def _speech(self, speechSequence):
        # This extension point runs immediately before the existing synth's
        # speak() call. The event is observation, not physical audio evidence.
        synth = synthDriverHandler.getSynth().name
        focus = self._object(api.getFocusObject())
        indices, link = self._speech_links.observe(speechSequence, synth, focus)
        self._write("synth_speech",
                    text=" ".join(item for item in speechSequence if isinstance(item, str)),
                    commands=[type(item).__name__ for item in speechSequence
                              if not isinstance(item, str)],
                    synth=synth, focus=focus, speech_indices=indices,
                    **({'speech_link': link} if link is not None else {}))

    def _done(self, synth):
        self._write("synth_done", synth=synth.name)

    def event_gainFocus(self, obj, nextHandler):
        try:
            self._write("focus", **self._object(obj))
        finally:
            nextHandler()

    def terminate(self):
        try:
            core.postNvdaStartup.unregister(self._started)
            pre_speech.unregister(self._generated)
            synthDriverHandler.pre_synthSpeak.unregister(self._speech)
            synthDriverHandler.synthDoneSpeaking.unregister(self._done)
            synth = synthDriverHandler.getSynth()
            self._write("observer_stopped", configured_output_device=config.conf['audio']['outputDevice'],
                        voice=getattr(synth, "voice", None),
                        voice_language=getattr(synth, "language", None))
        finally:
            self._speech_links.clear()
            self._native_feed_snapshot(close=True)
            try:
                self._stream.close()
            finally:
                super().terminate()
