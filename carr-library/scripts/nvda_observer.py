"""Read-only NVDA diagnostic plugin for an isolated synthetic test profile.

Loaded only from the temporary NVDA scratchpad by windows_nvda_smoke.py.
It observes NVDA's public speech extension and object events. It does not
replace a speech function, synthesize expected announcements, move focus,
invoke application handlers, or listen to any process other than the fixture.
"""
import json
import os
from pathlib import Path
import threading
import time

import api
import controlTypes
import core
import globalVars
import textInfos
import globalPluginHandler
import synthDriverHandler
import versionInfo
from speech.extensions import pre_speechQueued


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    def __init__(self):
        super().__init__()
        self._pid = int(os.environ["RESONANCE_NVDA_TARGET_PID"])
        self._path = Path(os.environ["RESONANCE_NVDA_OBSERVATIONS"])
        self._nonce = os.environ["RESONANCE_NVDA_NONCE"]
        self._lock = threading.Lock()
        self._sequence = 0
        pre_speechQueued.register(self._speech)
        core.postNvdaStartup.register(self._started)
        self._record("observer_loaded", nvda_version=versionInfo.version,
                     nvda_pid=os.getpid(), target_pid=self._pid)

    def _record(self, kind, **fields):
        with self._lock:
            self._sequence += 1
            if self._sequence > 10000:
                raise RuntimeError('The bounded NVDA acceptance transcript is full.')
            row = dict(sequence=self._sequence, kind=kind, nonce=self._nonce,
                       monotonic=time.monotonic(), **fields)
            with self._path.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    def _started(self):
        synth = synthDriverHandler.getSynth()
        self._record("startup_complete", nvda_version=versionInfo.version,
                     synthesizer=getattr(synth, "name", None), nvda_pid=os.getpid(),
                     target_pid=self._pid, config_path=globalVars.appArgs.configPath,
                     observer_path=str(Path(__file__).resolve()))

    def _object(self, obj):
        if obj is None or getattr(obj, "processID", None) != self._pid:
            return None
        result = {"process_id": self._pid}
        for name in ("name", "value", "windowClassName", "windowHandle", "role", "states"):
            try:
                value = getattr(obj, name, None)
                if name == "states":
                    value = sorted(getattr(item, "name", str(item)) for item in value)
                elif name == "role":
                    value = getattr(value, "name", str(value))
                elif name == "value" and isinstance(value, str):
                    value = value[:12000]
                result[name] = value
            except Exception as error:
                result[name + "_error"] = type(error).__name__
        try:
            # NVDA EditBase deliberately has value=None. Read exact content
            # from its native TextInfo provider, without moving the caret.
            # This also observes the read-only edit used by the source reader.
            if obj.role == controlTypes.Role.EDITABLETEXT:
                value = obj.makeTextInfo(textInfos.POSITION_ALL).text
                result["text_info"] = value[:12000]
        except Exception as error:
            result["text_info_error"] = type(error).__name__
        return result

    def _speech(self, speechSequence, priority=None):
        focus = self._object(api.getFocusObject())
        if focus is not None:
            self._record("speech_queued", text=" ".join(
                item for item in speechSequence if isinstance(item, str)),
                commands=[type(item).__name__ for item in speechSequence
                          if not isinstance(item, str)], focus=focus)

    def event_gainFocus(self, obj, nextHandler):
        nextHandler()
        focus = self._object(obj)
        if focus is not None:
            self._record("focus", focus=focus)

    def event_nameChange(self, obj, nextHandler):
        nextHandler()
        focus = self._object(obj)
        if focus is not None:
            self._record("name_change", focus=focus)

    def event_valueChange(self, obj, nextHandler):
        nextHandler()
        focus = self._object(obj)
        if focus is not None:
            self._record("value_change", focus=focus)

    def terminate(self):
        pre_speechQueued.unregister(self._speech)
        core.postNvdaStartup.unregister(self._started)
        self._record("observer_stopped")
        super().terminate()
