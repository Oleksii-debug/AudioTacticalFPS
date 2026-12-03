"""Read-only NVDA observer used only by the disposable Windows acceptance profile.

This module is copied to that profile's scratchpad/globalPlugins directory.
It observes NVDA's actual accessibility focus and speech-synthesizer events.
It never calls a speech function, changes a speech sequence, replaces a
synthesizer, sends input, or exposes a network listener. Only synthetic test
material belongs in the profile. See native_nvda_research_smoke.py.
"""
import json
import os
from pathlib import Path
import threading
import time

import api
import core
import globalPluginHandler
import globalVars
import synthDriverHandler
import versionInfo


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._sequence = 0
        self._path = Path(globalVars.appArgs.configPath) / "resonance-speech.jsonl"
        self._stream = self._path.open("x", encoding="utf-8", buffering=1)
        core.postNvdaStartup.register(self._started)
        synthDriverHandler.pre_synthSpeak.register(self._speech)
        synthDriverHandler.synthDoneSpeaking.register(self._done)
        self._write("observer_loaded", nvda_version=versionInfo.version)

    def _write(self, kind, **values):
        with self._lock:
            self._sequence += 1
            self._stream.write(json.dumps({
                "sequence": self._sequence, "kind": kind,
                "pid": os.getpid(), "monotonic": time.monotonic(), **values,
            }, ensure_ascii=False) + "\n")
            self._stream.flush()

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
                    synth=synth.name if synth is not None else None)

    def _speech(self, speechSequence):
        # This extension point runs immediately before the existing synth's
        # speak() call. The event is observation, not physical audio evidence.
        self._write("synth_speech",
                    text=" ".join(item for item in speechSequence if isinstance(item, str)),
                    commands=[type(item).__name__ for item in speechSequence
                              if not isinstance(item, str)],
                    synth=synthDriverHandler.getSynth().name,
                    focus=self._object(api.getFocusObject()))

    def _done(self, synth):
        self._write("synth_done", synth=synth.name)

    def event_gainFocus(self, obj, nextHandler):
        try:
            self._write("focus", **self._object(obj))
        finally:
            nextHandler()

    def terminate(self):
        core.postNvdaStartup.unregister(self._started)
        synthDriverHandler.pre_synthSpeak.unregister(self._speech)
        synthDriverHandler.synthDoneSpeaking.unregister(self._done)
        self._write("observer_stopped")
        self._stream.close()
        super().terminate()
