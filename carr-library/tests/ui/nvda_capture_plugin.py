"""Read-only NVDA observer used only by the disposable Windows acceptance profile.

This module is copied to that profile's scratchpad/globalPlugins directory.
It observes NVDA's actual accessibility focus, speech-synthesizer events and
real held-Ctrl gestures and releases. Input state is observed without changing it.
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
import config
import inputCore
import keyboardHandler
import scriptHandler
import core
import globalPluginHandler
import globalVars
from speech.extensions import pre_speech
import synthDriverHandler
import versionInfo


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._sequence = 0
        self._terminated = False
        self._path = Path(globalVars.appArgs.configPath) / "resonance-speech.jsonl"
        self._stream = self._path.open("x", encoding="utf-8", buffering=1)
        core.postNvdaStartup.register(self._started)
        pre_speech.register(self._generated)
        synthDriverHandler.pre_synthSpeak.register(self._speech)
        synthDriverHandler.synthDoneSpeaking.register(self._done)
        inputCore.decide_handleRawKey.register(self._raw_key)
        self._write("observer_loaded", nvda_version=versionInfo.version)

    def _write(self, kind, **values):
        with self._lock:
            self._sequence += 1
            self._stream.write(json.dumps({
                "sequence": self._sequence, "kind": kind,
                "pid": os.getpid(), "monotonic": time.monotonic(), **values,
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

    @classmethod
    def _focus(cls):
        focus = cls._object(api.getFocusObject())
        # Observe NVDA's existing focus ancestry only. Native ListBox items
        # have their own names; the actual list caption belongs to an ancestor.
        focus["ancestors"] = [cls._object(obj) for obj in api.getFocusAncestors()[-4:]]
        return focus

    def _started(self):
        synth = synthDriverHandler.getSynth()
        self._write("ready", nvda_version=versionInfo.version,
                    synth=synth.name if synth is not None else None,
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
                    focus=self._focus())

    def _speech(self, speechSequence):
        # This extension point runs immediately before the existing synth's
        # speak() call. The event is observation, not physical audio evidence.
        self._write("synth_speech",
                    text=" ".join(item for item in speechSequence if isinstance(item, str)),
                    commands=[type(item).__name__ for item in speechSequence
                              if not isinstance(item, str)],
                    synth=synthDriverHandler.getSynth().name,
                    focus=self._focus())


    def _raw_key(self, vkCode, scanCode, extended, pressed, injected):
        # Observe only real injected Ctrl transitions and their A/Home keys.
        # Never change the pinned raw handler's state or decision.
        try:
            if (not self._terminated and vkCode in (0x11, 0xA2, 0xA3)
                    and not pressed and injected and not keyboardHandler.ignoreInjected
                    and config.conf["keyboard"]["handleInjectedKeys"]):
                sequence = self._write("control_key_up", vk_code=vkCode,
                    scan_code=scanCode, extended=bool(extended), pressed=False,
                    injected=True, ignored_injected=False)
                # This documented NVDA API safely marshals from the hook thread
                # into NVDA's core queue. No accessible object is read here.
                core.callLater(0, self._released_control, sequence, vkCode,
                               scanCode, bool(extended))
            elif (not self._terminated and injected
                    and config.conf["keyboard"]["handleInjectedKeys"]
                    and ((pressed and vkCode in (0x11, 0xA2, 0xA3)
                          and not keyboardHandler.ignoreInjected)
                         or (not pressed and vkCode in (0x41, 0x24)
                             and any(key in (0x11, 0xA2, 0xA3) and not flag
                                     for key, flag in tuple(keyboardHandler.currentModifiers))))):
                sequence = self._write("control_chord_key", vk_code=vkCode,
                    scan_code=scanCode, extended=bool(extended), pressed=bool(pressed),
                    injected=True, ignored_injected=bool(keyboardHandler.ignoreInjected))
                # The hook never reads accessible objects or changes state.
                # A main-key up may be NVDA's own forwarding. Its later idle
                # observation is useful only together with the exact native
                # selection/caret assertion in the external probe.
                core.callLater(0, self._settled_control_chord, sequence, vkCode,
                    scanCode, bool(extended), bool(pressed), time.monotonic() + 12, 0)
        except Exception as error:
            # An observation failure must never cancel or consume a real key.
            # Without a matching successful observation, the probe fails.
            try:
                self._write("observer_error", scope="control_release",
                            error=type(error).__name__ + ": " + str(error))
            except Exception:
                pass
        return True

    def _released_control(self, sequence, vk_code, scan_code, extended):
        if self._terminated:
            return
        # Read actual state/focus on the main queue. If Ctrl is still present,
        # the probe cannot accept this as a completed release.
        self._write("control_release", key_up_sequence=sequence,
                    vk_code=vk_code, scan_code=scan_code, extended=extended,
                    modifiers=[[key, bool(flag)]
                               for key, flag in sorted(keyboardHandler.currentModifiers)],
                    focus=self._focus())


    def _settled_control_chord(self, sequence, vk_code, scan_code, extended,
                               pressed, deadline, attempts):
        if self._terminated:
            return
        try:
            if time.monotonic() >= deadline:
                self._write("observer_error", scope="control_chord",
                    key_sequence=sequence, error="The held gesture did not settle within 12 seconds.")
                return
            modifiers = [[key, bool(flag)]
                         for key, flag in sorted(keyboardHandler.currentModifiers)]
            ignored = bool(keyboardHandler.ignoreInjected)
            running = scriptHandler.getCurrentScript() is not None
            waiting = bool(scriptHandler.isScriptWaiting())
            held = (len(modifiers) == 1 and modifiers[0][0] in (0x11, 0xA2, 0xA3)
                    and modifiers[0][1] is False)
            if not ignored and not running and not waiting and (held or not pressed):
                self._write("control_chord_settled", key_sequence=sequence,
                    vk_code=vk_code, scan_code=scan_code, extended=extended, pressed=pressed,
                    modifiers=modifiers, ignored_injected=False,
                    script_running=False, scripts_waiting=False, focus=self._focus())
            elif time.monotonic() < deadline and attempts < 511:
                # A condition-driven, bounded observation on NVDA's main queue:
                # do not release an input modifier while its script is queued,
                # executing or forwarding native keys under ignoreInjection().
                core.callLater(25, self._settled_control_chord, sequence, vk_code,
                    scan_code, extended, pressed, deadline, attempts + 1)
            else:
                self._write("observer_error", scope="control_chord",
                    key_sequence=sequence, error="The held gesture did not settle within 12 seconds.")
        except Exception as error:
            try:
                self._write("observer_error", scope="control_chord",
                    key_sequence=sequence, error=type(error).__name__ + ": " + str(error))
            except Exception:
                pass

    def _done(self, synth):
        self._write("synth_done", synth=synth.name)

    def event_gainFocus(self, obj, nextHandler):
        try:
            self._write("focus", **self._object(obj))
        finally:
            nextHandler()

    def terminate(self):
        self._terminated = True
        inputCore.decide_handleRawKey.unregister(self._raw_key)
        core.postNvdaStartup.unregister(self._started)
        pre_speech.unregister(self._generated)
        synthDriverHandler.pre_synthSpeak.unregister(self._speech)
        synthDriverHandler.synthDoneSpeaking.unregister(self._done)
        self._write("observer_stopped")
        self._stream.close()
        super().terminate()
