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
import sys
import threading
import time

import api
import core
import globalPluginHandler
import globalVars
from speech.commands import IndexCommand
from speech.extensions import pre_speech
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
        pre_speech.register(self._generated)
        synthDriverHandler.pre_synthSpeak.register(self._speech)
        synthDriverHandler.synthDoneSpeaking.register(self._done)
        synthDriverHandler.synthIndexReached.register(self._index)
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
                    synth=synth.name if synth is not None else None,
                    synth_module=type(synth).__module__ if synth is not None else None,
                    synth_path=(str(Path(sys.modules[type(synth).__module__].__file__).resolve())
                                if synth is not None else None),
                    index_notifications=(synth is not None and
                        synthDriverHandler.synthIndexReached in synth.supportedNotifications),
                    done_notifications=(synth is not None and
                        synthDriverHandler.synthDoneSpeaking in synth.supportedNotifications),
                    config_path=str(Path(globalVars.appArgs.configPath).resolve()),
                    observer_path=str(Path(__file__).resolve()),
                    executable_path=str(Path(sys.executable).resolve()))

    def _generated(self, speechSequence, symbolLevel, priority):
        # The same generated sequence also reaches NVDA Speech Viewer. This
        # observer neither requests speech nor changes the normal sequence.
        self._write("generated_speech",
                    text=" ".join(item for item in speechSequence if isinstance(item, str)),
                    commands=[type(item).__name__ for item in speechSequence
                              if not isinstance(item, str)],
                    synth=synthDriverHandler.getSynth().name,
                    focus=self._object(api.getFocusObject()),
                    foreground=self._object(api.getForegroundObject()))

    def _speech(self, speechSequence):
        # This extension point runs immediately before the existing synth's
        # speak() call. The event is observation, not physical audio evidence.
        self._write("synth_speech",
                    text=" ".join(item for item in speechSequence if isinstance(item, str)),
                    commands=[type(item).__name__ for item in speechSequence
                              if not isinstance(item, str)],
                    synth=synthDriverHandler.getSynth().name,
                    indexes=[item.index for item in speechSequence if isinstance(item, IndexCommand)],
                    focus=self._object(api.getFocusObject()),
                    foreground=self._object(api.getForegroundObject()))

    def _index(self, synth, index):
        self._write("synth_index", synth=synth.name, index=index)

    def _done(self, synth):
        self._write("synth_done", synth=synth.name)

    def event_gainFocus(self, obj, nextHandler):
        try:
            self._write("focus", **self._object(obj),
                        foreground=self._object(api.getForegroundObject()))
        finally:
            nextHandler()

    def terminate(self):
        core.postNvdaStartup.unregister(self._started)
        pre_speech.unregister(self._generated)
        synthDriverHandler.pre_synthSpeak.unregister(self._speech)
        synthDriverHandler.synthDoneSpeaking.unregister(self._done)
        synthDriverHandler.synthIndexReached.unregister(self._index)
        self._write("observer_stopped")
        self._stream.close()
        super().terminate()
