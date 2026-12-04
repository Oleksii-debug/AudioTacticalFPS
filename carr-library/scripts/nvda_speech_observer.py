"""Passive NVDA observer for one explicitly owned synthetic test application.

Loaded only through a private NVDA scratchpad. It neither generates speech nor
replaces a synthesizer, accessibility provider, focus event or application.
"""
import json
import os
from pathlib import Path
import time

import api
import buildVersion
import core
import globalPluginHandler
import speech.extensions
import synthDriverHandler


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    def __init__(self):
        super().__init__()
        self.target_pid = int(os.environ['RESONANCE_NVDA_TARGET_PID'])
        self.stop_file = Path(os.environ['RESONANCE_NVDA_STOP'])
        self.events = Path(os.environ['RESONANCE_NVDA_EVENTS']).open(
            'x', encoding='utf-8', newline='\n')
        self.sequence = 0
        self.stopping = False
        core.postNvdaStartup.register(self._ready)
        speech.extensions.pre_speechQueued.register(self._speech)
        core.callLater(100, self._watch_stop)

    def _record(self, kind, **values):
        if self.sequence >= 10000:
            raise RuntimeError('The bounded NVDA event allowance was exceeded.')
        self.sequence += 1
        self.events.write(json.dumps(dict(schema=1, sequence=self.sequence,
            kind=kind, nvda_pid=os.getpid(), target_pid=self.target_pid,
            monotonic=time.monotonic(), **values), ensure_ascii=False) + '\n')
        self.events.flush()

    def _focus(self, obj):
        if obj is None or obj.processID != self.target_pid:
            return None
        return dict(process_id=obj.processID, name=str(obj.name or '')[:2048],
            value=str(obj.value or '')[:4096],
            role=getattr(obj.role, 'name', str(obj.role)),
            window_handle=int(getattr(obj, 'windowHandle', 0) or 0))

    def _ready(self, **kwargs):
        self._record('observer_ready', version=buildVersion.version,
                     synthesizer=synthDriverHandler.getSynth().name)

    def _speech(self, speechSequence=None, **kwargs):
        focus = self._focus(api.getFocusObject())
        if focus is None:
            return
        text = ' '.join(item for item in (speechSequence or ()) if isinstance(item, str))
        if text:
            self._record('queued_speech', text=text[:16384], focus=focus,
                         synthesizer=getattr(synthDriverHandler.getSynth(), 'name', None))

    def event_gainFocus(self, obj, nextHandler):
        nextHandler()
        focus = self._focus(obj)
        if focus is not None:
            self._record('focus', focus=focus)

    def _watch_stop(self):
        if self.stop_file.is_file():
            if not self.stopping:
                self.stopping = True
                self._record('ordinary_exit_requested', accepted=core.triggerNVDAExit())
            return
        core.callLater(100, self._watch_stop)

    def terminate(self):
        core.postNvdaStartup.unregister(self._ready)
        speech.extensions.pre_speechQueued.unregister(self._speech)
        self._record('observer_stopped')
        self.events.close()
        super().terminate()
