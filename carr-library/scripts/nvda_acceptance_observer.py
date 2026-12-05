"""Passive observer loaded only in the acceptance run's fresh NVDA scratchpad.

This does not implement a synthesizer, speak text, replace NVDA handlers, or
modify product accessibility objects. Only speech already queued by real NVDA
and real focus events belonging to the synthetic product process are retained.
"""
import json
import os
from pathlib import Path
from time import monotonic_ns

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
        pre_speechQueued.register(self.on_speech)
        core.postNvdaStartup.register(self.on_started)

    def write(self, kind, **values):
        self.sequence += 1
        if self.sequence > 10000:
            raise RuntimeError('The bounded NVDA acceptance transcript is full.')
        self.stream.write(json.dumps(dict(sequence=self.sequence, kind=kind,
            monotonic_ns=monotonic_ns(), nvda_pid=os.getpid(),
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
        pre_speechQueued.unregister(self.on_speech)
        core.postNvdaStartup.unregister(self.on_started)
        synth = synthDriverHandler.getSynth()
        self.write('stopped', configured_output_device=config.conf['audio']['outputDevice'],
                   voice=None if synth is None else synth.voice,
                   voice_language=None if synth is None else synth.language)
        self.stream.close()
        super().terminate()
