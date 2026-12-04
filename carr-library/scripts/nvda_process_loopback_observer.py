"""Passive NVDA plugin support for the separate owned-process audio probe.

This module is copied with its pure evidence module into a new private package.
Importing it is inert. plugin_class() is called only by that owned NVDA scratchpad.
It does not replace a script, synthesizer, speech manager, gesture or audio route.
"""
from __future__ import annotations

import ctypes
from hashlib import sha256
import json
import marshal
import os
import re
from pathlib import Path
import stat
import sys
import threading
import types

MAX_TRANSCRIPT = 8 * 1024 * 1024
MAX_ORIGIN = 128 * 1024 * 1024
CODE_HASH_FORMAT = "cpython-marshal-v2"


def require(value, message):
    if not value:
        raise ValueError(message)


def keep(first, later, label):
    if first is None:
        return later
    if later is not first:
        try:
            first.add_note(label + ": " + type(later).__name__ + ": " + str(later))
        except BaseException:
            pass
    return first


def identity(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)


class Qpc:
    def __init__(self):
        require(sys.platform == "win32", "The passive QPC observer requires Windows.")
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.QueryPerformanceCounter.argtypes = [ctypes.POINTER(ctypes.c_longlong)]
        self.kernel.QueryPerformanceCounter.restype = ctypes.c_int
        self.kernel.QueryPerformanceFrequency.argtypes = [ctypes.POINTER(ctypes.c_longlong)]
        self.kernel.QueryPerformanceFrequency.restype = ctypes.c_int
        frequency = ctypes.c_longlong()
        require(self.kernel.QueryPerformanceFrequency(ctypes.byref(frequency))
                and 0 < frequency.value <= 10**12, "QueryPerformanceFrequency failed.")
        self.frequency = frequency.value

    def __call__(self):
        ticks = ctypes.c_longlong()
        require(self.kernel.QueryPerformanceCounter(ctypes.byref(ticks)) and ticks.value >= 0,
                "QueryPerformanceCounter failed.")
        return dict(ticks=str(ticks.value), frequency=str(self.frequency))


class Recorder:
    """Serialize passive callbacks; never let an evidence failure change speech."""
    def __init__(self, stream, clock, nvda_pid, target_pid):
        require(type(nvda_pid) is int and type(target_pid) is int
                and 0 < nvda_pid < 2**32 and 0 < target_pid < 2**32
                and nvda_pid != target_pid, "The observer owners must be distinct current processes.")
        self.stream, self.clock = stream, clock
        self.nvda_pid, self.target_pid = nvda_pid, target_pid
        self.lock = threading.RLock()
        self.sequence = self.written = 0
        self.digest = sha256()
        self.started = self.closed = False
        self.first = None
        self.errors = []

    def emit(self, kind, **values):
        # This also serializes the raw clock read with event order.
        with self.lock:
            require(not self.closed and self.sequence < 10000, "The bounded transcript is closed or full.")
            row = dict(sequence=self.sequence + 1, kind=kind, qpc=self.clock(),
                       nvda_pid=self.nvda_pid, target_pid=self.target_pid, **values)
            raw = (json.dumps(row, ensure_ascii=True, allow_nan=False, separators=(",", ":")) + "\n").encode("ascii")
            require(len(raw) <= 512 * 1024 and self.written + len(raw) <= MAX_TRANSCRIPT,
                    "The complete native transcript exceeds its bound.")
            require(self.stream.write(raw) == len(raw), "The native transcript write was incomplete.")
            self.stream.flush()
            self.sequence += 1
            self.written += len(raw)
            self.digest.update(raw)
            return row

    def problem(self, error):
        with self.lock:
            self.first = keep(self.first, error, "Passive observer also failed")
            if len(self.errors) < 8:
                self.errors.append(type(error).__name__ + ": " + str(error)[:2048])
            if self.started and not self.closed:
                try:
                    self.emit("observer_error", error=self.errors[-1] if self.errors else "observer failed")
                except BaseException as later:
                    self.first = keep(self.first, later, "Failure observation also failed")

    def observe(self, action):
        # Extension actions must keep their actual behavior, even on an I/O or
        # clock fault. A failed/missing observation cannot satisfy the verifier.
        with self.lock:
            if not self.started or self.closed:
                return
            try:
                action()
            except BaseException as error:
                self.problem(error)

    def close(self, stopped):
        with self.lock:
            if self.closed:
                return
            try:
                if self.started:
                    self.emit("stopped", observer_errors=list(self.errors), **stopped())
            except BaseException as error:
                self.first = keep(self.first, error, "Observer completion also failed")
            finally:
                self.closed = True
                try:
                    self.stream.close()
                except BaseException as error:
                    self.first = keep(self.first, error, "Observer stream close also failed")
            if self.first is not None:
                raise self.first.with_traceback(self.first.__traceback__)


class OriginFiles:
    """Retain concrete runtime origin readers and recheck those exact bytes."""
    def __init__(self, runtime):
        self.runtime = Path(runtime).resolve(strict=True)
        require(self.runtime.is_dir(), "The current NVDA runtime directory is absent.")
        self.rows = {}

    def member(self, module_file):
        require(type(module_file) is str and 0 < len(module_file) < 32768 and "\0" not in module_file,
                "The actual module has no bounded file origin.")
        path = Path(module_file)
        if not path.is_absolute():
            path = self.runtime / path
        # zipimport origins include the member suffix after the actual archive.
        # Only walk that recorded origin upwards; never search another runtime.
        while not path.is_file():
            require(path != path.parent and path != self.runtime,
                    "The recorded runtime origin has no actual containing file.")
            path = path.parent
        require(not path.is_symlink(), "A runtime origin is an indirect file.")
        resolved = path.resolve(strict=True)
        require(resolved.is_relative_to(self.runtime), "The actual code origin is outside the admitted NVDA.")
        relative = resolved.relative_to(self.runtime).as_posix()
        if relative not in self.rows:
            before = resolved.stat()
            require(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= MAX_ORIGIN,
                    "The actual runtime code file is absent or oversized.")
            stream = resolved.open("rb")
            first = None
            try:
                opened = os.fstat(stream.fileno())
                require(identity(before) == identity(opened), "The runtime origin changed while opening.")
                row = dict(path=resolved, stream=stream, identity=identity(opened))
                self.rows[relative] = row
                observed = self._hash(row)
                row["record"] = dict(relative_path=relative, **observed)
            except BaseException as error:
                first = error
                self.rows.pop(relative, None)
                try:
                    stream.close()
                except BaseException as later:
                    keep(first, later, "Partial runtime reader close also failed")
                raise
        return dict(self.rows[relative]["record"])

    def _hash(self, row):
        stream, path = row["stream"], row["path"]
        require(identity(os.fstat(stream.fileno())) == row["identity"]
                == identity(path.stat()) and not path.is_symlink(), "The retained runtime identity changed.")
        stream.seek(0)
        digest, count = sha256(), 0
        while block := stream.read(65536):
            count += len(block)
            require(count <= MAX_ORIGIN, "The retained runtime origin grew.")
            digest.update(block)
        require(count == row["identity"][2]
                and identity(os.fstat(stream.fileno())) == row["identity"] == identity(path.stat()),
                "The retained runtime code bytes changed while reading.")
        return dict(bytes=count, sha256=digest.hexdigest())

    def observe(self, functions, contracts):
        # Match script_context: explicit format 2 excludes transient reference
        # and interning state, while preserving the complete code content.
        result = {}
        require(set(functions) == set(contracts.ORIGIN_SPEC), "The concrete selected code inventory changed.")
        for name, function in functions.items():
            module_name, qualified = contracts.ORIGIN_SPEC[name]
            require(type(function) is types.FunctionType and function.__module__ == module_name
                    and function.__qualname__ == qualified, "The selected NVDA function origin differs.")
            module = sys.modules.get(module_name)
            require(module is not None and function.__globals__ is vars(module),
                    "The selected NVDA function has another actual module dictionary.")
            module_file = getattr(module, "__file__", None)
            spec_origin = getattr(getattr(module, "__spec__", None), "origin", None)
            require(type(spec_origin) is str and spec_origin == module_file,
                    "The selected NVDA module has a different loader origin.")
            result[name] = dict(module=module_name, qualname=qualified, module_file=module_file,
                spec_origin=spec_origin, code_file=function.__code__.co_filename,
                code_hash_format=CODE_HASH_FORMAT,
                code_sha256=sha256(marshal.dumps(function.__code__, 2)).hexdigest(),
                origin_file=self.member(module_file))
        for row in self.rows.values():
            require(self._hash(row) == {key: row["record"][key] for key in ("bytes", "sha256")},
                    "The retained runtime origin no longer matches its original hash.")
        return contracts.code_origins(result)

    def close(self):
        first = None
        for row in reversed(list(self.rows.values())):
            try:
                row["stream"].close()
            except BaseException as error:
                first = keep(first, error, "Another runtime code reader close failed")
        if first is not None:
            raise first


def sequence_record(sequence, *, owned, commands, stop_function, next_line_function):
    require(type(sequence) in (list, tuple) and len(sequence) <= 512,
            "The actual speech sequence is not a bounded complete list.")
    text, control, redacted = [], [], False
    nested = {value for value in next_line_function.__code__.co_consts if type(value) is types.CodeType}
    for value in sequence:
        if type(value) is str:
            require(len(value) <= 8192, "The original speech item exceeds its bound.")
            if owned:
                text.append(value)
            elif value:
                redacted = True
            continue
        item = dict(type=type(value).__module__ + "." + type(value).__qualname__)
        if type(value) is commands.IndexCommand:
            require(type(value.index) is int and 0 < value.index <= 10000, "The actual synth index is invalid.")
            item["index"] = value.index
        if type(value) is commands.CallbackCommand:
            callback = value._callback
            item["role"] = "unadmitted_callback"
            if getattr(callback, "__func__", None) is stop_function:
                item.update(role="selected_say_all_stop", owner_token=str(id(callback.__self__)))
            elif (type(callback) is types.FunctionType
                  and any(callback.__code__ is code for code in nested)
                  and callback.__globals__ is next_line_function.__globals__):
                cells = dict(zip(callback.__code__.co_freevars,
                                 (cell.cell_contents for cell in (callback.__closure__ or ()))))
                if callback.__name__ == "_onLineReached" and "self" in cells:
                    item.update(role="selected_say_all_line", owner_token=str(id(cells["self"])),
                                code_hash_format=CODE_HASH_FORMAT,
                                code_sha256=sha256(marshal.dumps(callback.__code__, 2)).hexdigest())
        control.append(item)
    require(sum(map(len, text)) <= 65536, "The actual speech text exceeds its bound.")
    return dict(text=text, commands=control, redacted_text=redacted)



def publish_completion(path, result):
    """Only a successfully closed pending file can become the final witness.

    The hard-link operation creates a new final name atomically without
    overwriting another result. Both owned small files are retained. An error
    closing the pending stream leaves no final completion name.
    """
    path = Path(path)
    pending = path.with_name(path.name + ".pending")
    require(not path.exists() and not pending.exists(), "A completion name already exists.")
    raw = (json.dumps(result, ensure_ascii=True, allow_nan=False, sort_keys=True) + "\n").encode("ascii")
    require(0 < len(raw) <= 65536, "The bounded observer completion is invalid.")
    stream, first = pending.open("xb"), None
    try:
        require(stream.write(raw) == len(raw), "Observer completion write was incomplete.")
    except BaseException as error:
        first = error
        raise
    finally:
        try:
            stream.close()
        except BaseException as error:
            if first is None:
                raise
            keep(first, error, "Completion pending-file close also failed")
    # No native operation or required cleanup follows publication.
    os.link(pending, path, follow_symlinks=False)


def plugin_class(contracts):
    """Called by the exact copied private scratchpad package, inside real NVDA."""
    import api
    import config
    import controlTypes
    import core
    import globalCommands
    import globalPluginHandler
    import globalVars
    import keyboardHandler
    import scriptHandler
    from speech import commands, manager, sayAll
    from speech.extensions import pre_speechQueued, pre_speechCanceled
    import synthDriverHandler
    import textInfos
    import versionInfo

    class GlobalPlugin(globalPluginHandler.GlobalPlugin):
        def __init__(self):
            super().__init__()
            self.recorder = self.origins = None
            self.registered = []
            self.functions = None
            self.runtime = Path(os.environ["RESONANCE_NVDA_RUNTIME"]).resolve(strict=True)
            require(Path(sys.executable).resolve(strict=True).parent == self.runtime,
                    "This passive plugin is not inside the selected owned NVDA runtime.")
            self.profile = Path(globalVars.appArgs.configPath).resolve(strict=True)
            self.path = Path(os.environ["RESONANCE_NVDA_EVENTS"])
            self.completion_path = Path(os.environ["RESONANCE_NVDA_COMPLETION"])
            self.session_nonce = os.environ["RESONANCE_NVDA_SESSION_NONCE"]
            require(re.fullmatch("[0-9a-f]{32}", self.session_nonce) is not None
                    and self.completion_path.parent.resolve(strict=True) == self.path.parent.resolve(strict=True)
                    and self.completion_path.name == "observer-complete.json"
                    and not self.completion_path.exists(),
                    "The private observer completion/session identity is invalid.")
            require(self.path.parent.resolve(strict=True) == self.profile.parent
                    and not self.path.exists(), "The transcript must be a new sibling of the fresh private profile.")
            try:
                stream = self.path.open("xb")
                try:
                    self.recorder = Recorder(stream, Qpc(), os.getpid(),
                                             int(os.environ["RESONANCE_NVDA_TARGET_PID"]))
                except BaseException as first:
                    try:
                        stream.close()
                    except BaseException as later:
                        keep(first, later, "Initial observer stream close also failed")
                    raise
                for action, callback in (
                    (core.postNvdaStartup, self.on_started),
                    (pre_speechQueued, self.on_queued),
                    (synthDriverHandler.pre_synthSpeak, self.on_synth),
                    (synthDriverHandler.synthIndexReached, self.on_index),
                    (synthDriverHandler.synthDoneSpeaking, self.on_done),
                    (pre_speechCanceled, self.on_cancel),
                ):
                    action.register(callback)
                    self.registered.append((action, callback))
            except BaseException as first:
                try:
                    self.terminate()
                except BaseException as later:
                    keep(first, later, "Partial passive plugin cleanup also failed")
                raise

        def selected_functions(self):
            return dict(execute_script=scriptHandler.executeScript,
                say_all_script=globalCommands.GlobalCommands.script_sayAll,
                read_text=sayAll._SayAllHandler.readText, next_line=sayAll._TextReader.nextLine,
                manager_speak=manager.SpeechManager.speak)

        def configuration(self):
            return dict(version=versionInfo.version,
                config_path=str(Path(globalVars.appArgs.configPath).resolve(strict=True)),
                configured_output_device=config.conf["audio"]["outputDevice"],
                synthesizer=config.conf["speech"]["synth"],
                synth_rate=config.conf["speech"]["espeak"]["rate"],
                keyboard_layout=config.conf["keyboard"]["keyboardLayout"],
                nvda_modifier_keys=config.conf["keyboard"]["NVDAModifierKeys"],
                save_configuration_on_exit=config.conf["general"]["saveConfigurationOnExit"],
                observer_path=str(Path(__file__).resolve(strict=True)),
                python_runtime=dict(implementation=sys.implementation.name,
                    version=sys.version, version_info=list(sys.version_info[:3]),
                    marshal_default_version=marshal.version, code_hash_marshal_version=2,
                    code_hash_format=CODE_HASH_FORMAT))

        def on_started(self, **kwargs):
            # This action occurs after NVDA has initialized the actual say-all
            # handler and synthesizer. Earlier startup speech is not admitted.
            try:
                require(self.recorder is not None and not self.recorder.started,
                        "The actual startup action repeated.")
                require(sayAll.SayAllHandler is not None
                        and synthDriverHandler.getSynth().name == "espeak",
                        "Actual caret reading and the genuine eSpeak driver must be initialized.")
                self.functions = self.selected_functions()
                self.origins = OriginFiles(self.runtime)
                origins = self.origins.observe(self.functions, contracts)
                self.recorder.emit("ready", code_origins=origins, **self.configuration())
                self.recorder.started = True
            except BaseException as error:
                self.recorder.problem(error)

        def focus(self):
            obj = api.getFocusObject()
            owned = obj is not None and getattr(obj, "processID", None) == self.recorder.target_pid
            if not owned:
                return False, dict(owned=False)
            text = (obj.makeTextInfo(textInfos.POSITION_ALL).text
                    if obj.role == controlTypes.Role.EDITABLETEXT else None)
            require(text is None or type(text) is str and len(text) <= 16384,
                    "The owned native TextInfo exceeds its bound.")
            return True, dict(owned=True, process_id=obj.processID,
                hwnd=getattr(obj, "windowHandle", 0), role=obj.role.name, text_info=text,
                states=sorted(state.name for state in obj.states))

        def speech_row(self, sequence):
            owned, focus = self.focus()
            return dict(focus=focus, **sequence_record(sequence, owned=owned, commands=commands,
                stop_function=sayAll._TextReader.stop, next_line_function=sayAll._TextReader.nextLine))

        def on_queued(self, speechSequence, **kwargs):
            def observe():
                row = self.speech_row(speechSequence)
                frame = sys._getframe()
                try:
                    try:
                        execution = contracts.script_context(frame, **self.functions,
                            gesture_type=keyboardHandler.KeyboardInputGesture,
                            command_instance=globalCommands.commands,
                            handler_instance=sayAll.SayAllHandler, caret=sayAll.CURSOR.CARET)
                    except contracts.EvidenceError as error:
                        execution = dict(status="NOT_SELECTED_EXECUTION", reason=str(error))
                finally:
                    frame = None
                self.recorder.emit("queued", execution=execution, **row)
            self.recorder.observe(observe)

        def synth_values(self, synth):
            return dict(synthesizer=None if synth is None else synth.name,
                        synth_token=None if synth is None else str(id(synth)),
                        is_current=synth is not None and synth is synthDriverHandler.getSynth())

        def on_synth(self, speechSequence, **kwargs):
            def observe():
                row = self.speech_row(speechSequence)
                indices = [item["index"] for item in row["commands"] if "index" in item]
                self.recorder.emit("synth", indices=indices,
                    **self.synth_values(synthDriverHandler.getSynth()), **row)
            self.recorder.observe(observe)

        def on_index(self, synth=None, index=None, **kwargs):
            self.recorder.observe(lambda: self.recorder.emit("index", index=index, **self.synth_values(synth)))

        def on_done(self, synth=None, **kwargs):
            self.recorder.observe(lambda: self.recorder.emit("done", **self.synth_values(synth)))

        def on_cancel(self, **kwargs):
            self.recorder.observe(lambda: self.recorder.emit("cancel"))

        def event_gainFocus(self, obj, nextHandler):
            try:
                self.recorder.observe(lambda: self.recorder.emit("focus", focus=self.focus()[1]))
            finally:
                nextHandler()

        def terminate(self):
            first = self.recorder.first if self.recorder is not None else None
            for action, callback in reversed(self.registered):
                try:
                    action.unregister(callback)
                except BaseException as error:
                    first = keep(first, error, "Another passive action unregister failed")
            self.registered.clear()
            if self.recorder is not None:
                if first is not None:
                    self.recorder.problem(first)
                try:
                    self.recorder.close(lambda: dict(
                        code_origins=self.origins.observe(self.selected_functions(), contracts),
                        **self.configuration()))
                except BaseException as error:
                    first = keep(first, error, "Passive observer completion failed")
            if self.origins is not None:
                try:
                    self.origins.close()
                except BaseException as error:
                    first = keep(first, error, "Concrete runtime origin reader cleanup failed")
            try:
                super().terminate()
            except BaseException as error:
                first = keep(first, error, "Base plugin termination failed")
            if first is not None:
                raise first.with_traceback(first.__traceback__)
            require(self.recorder is not None and self.recorder.started and self.recorder.closed
                    and self.recorder.stream.closed and self.origins is not None
                    and all(row["stream"].closed for row in self.origins.rows.values()),
                    "Every actual observer owner must close before completion publication.")
            publish_completion(self.completion_path, dict(schema=1, status="OBSERVER_OWNERS_CLOSED",
                nvda_pid=self.recorder.nvda_pid, target_pid=self.recorder.target_pid,
                session_nonce=self.session_nonce, records=self.recorder.sequence,
                transcript=dict(bytes=self.recorder.written, sha256=self.recorder.digest.hexdigest()),
                observer_path=str(Path(__file__).resolve(strict=True)),
                closed=dict(transcript=True, runtime_readers=True, base_plugin_termination=True),
                observer_errors=[]))

    return GlobalPlugin
