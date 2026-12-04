"""Portable contracts, not native NVDA/audio acceptance."""
from __future__ import annotations

from copy import deepcopy
from contextlib import contextmanager
import ctypes
from hashlib import sha256
import importlib.util
import io
import json
import marshal
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import types
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def load(name):
    path = SCRIPTS / (name + ".py")
    spec = importlib.util.spec_from_file_location("_binding_test_" + name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = value
    spec.loader.exec_module(value)
    return value


evidence = load("nvda_process_loopback_evidence")
observer = load("nvda_process_loopback_observer")
caller = load("windows_nvda_process_loopback_smoke")


def origin_functions(archive):
    """Several selected functions share one actual module dictionary."""
    modules, functions = {}, {}
    for name, (module_name, qualified) in evidence.ORIGIN_SPEC.items():
        module = modules.get(module_name)
        if module is None:
            module = types.ModuleType(module_name)
            module.__file__ = str(archive / (module_name.replace(".", "/") + ".pyc"))
            module.__spec__ = types.SimpleNamespace(origin=module.__file__)
            modules[module_name] = module
        exec(compile("def entry():\n    return 1\n", "fixture-" + name + ".py", "exec"), vars(module))
        function = module.entry
        function.__qualname__ = qualified
        functions[name] = function
    return modules, functions


class Frames:
    """A real Python call chain exercising the shipped frame observer."""
    def __init__(self, callback=None):
        outer = self
        self.started = True
        self.caret = object()
        class Gesture:
            identifiers = ("kb(desktop):NVDA+downArrow", "kb:NVDA+downArrow")
            vkCode = 0x28
            isModifier = False
        Gesture.__module__ = "keyboardHandler"
        Gesture.__qualname__ = "KeyboardInputGesture"
        self.Gesture, self.gesture = Gesture, Gesture()
        class Manager:
            def speak(self):
                if callback is not None:
                    return callback()
                return evidence.script_context(sys._getframe(), **outer.arguments())
        class Reader:
            def __init__(self, handler):
                self.handler = handler
            def nextLine(self):
                return outer.manager.speak()
            def stop(self):
                pass
        class Handler:
            def readText(self, cursor, startedFromScript=False):
                return outer.reader.nextLine()
        class Commands:
            def script_sayAll(self, gesture):
                return outer.handler.readText(outer.caret, startedFromScript=outer.started)
        def executeScript(script, gesture, repeat=False):
            if repeat:
                return executeScript(script, gesture)
            return script(gesture)
        self.manager, self.handler, self.commands = Manager(), Handler(), Commands()
        self.reader = Reader(self.handler)
        self.execute = executeScript
        self.functions = dict(execute_script=executeScript, say_all_script=Commands.script_sayAll,
            read_text=Handler.readText, next_line=Reader.nextLine, manager_speak=Manager.speak)
        self.script = self.commands.script_sayAll

    def arguments(self):
        return dict(**self.functions, gesture_type=self.Gesture, command_instance=self.commands,
                    handler_instance=self.handler, caret=self.caret)

    def run(self, *, repeat=False):
        return self.execute(self.script, self.gesture, repeat)


def origin_fixture():
    return {name: dict(module=module, qualname=qualified,
        module_file="C:/owned/library.zip/" + module.replace(".", "/") + ".pyc",
        spec_origin="C:/owned/library.zip/" + module.replace(".", "/") + ".pyc",
        code_file=module.replace(".", "/") + ".py", code_hash_format=evidence.CODE_HASH_FORMAT,
        code_sha256="a" * 64,
        origin_file=dict(relative_path="library.zip", bytes=99, sha256="b" * 64))
        for name, (module, qualified) in evidence.ORIGIN_SPEC.items()}


def fixture():
    """Inert, explicitly synthetic evidence with all original PCM bytes retained."""
    base = 9007199254740993
    clock = lambda offset: dict(ticks=str(base + offset), frequency="10000000")
    source = "Process audio observation amber birch cedar daisy elm fern garden hazel."
    marker = "amber birch cedar daisy elm fern garden hazel"
    origins = origin_fixture()
    callback = dict(type="speech.commands.CallbackCommand", role="selected_say_all_line",
                    owner_token="42", code_hash_format=evidence.CODE_HASH_FORMAT, code_sha256="c" * 64)
    witness = dict(status=evidence.SCRIPT_STATUS,
        script="globalCommands.GlobalCommands.script_sayAll", dispatch="scriptHandler.executeScript",
        reader="speech.sayAll._TextReader.nextLine", reader_token="42",
        started_from_script=True, cursor="CARET",
        frame_depths=dict(manager_speak=2, next_line=5, read_text=7, say_all_script=9, execute_script=10),
        code_hash_format=evidence.CODE_HASH_FORMAT, code_hashes={name: "a" * 64 for name in origins},
        gesture=dict(type="keyboardHandler.KeyboardInputGesture",
            normalized_identifiers=["kb(desktop):nvda+downarrow", "kb:nvda+downarrow"],
            vk_code=0x28, is_modifier=False))
    def row(kind, offset, **values):
        return dict(sequence=0, kind=kind, qpc=clock(offset), nvda_pid=111, target_pid=222, **values)
    focus = dict(process_id=222, hwnd=333, role="EDITABLETEXT", text_info=source)
    events = [
        row("ready", -2000000, code_origins=origins),
        row("focus", -1000000, focus=focus),
        row("queued", -500000, focus=focus, execution=witness, text=[source],
            commands=[callback], redacted_text=False),
        row("synth", 0, text=[source], redacted_text=False,
            commands=[dict(type="speech.commands.IndexCommand", index=7)], indices=[7],
            synth_token="44", synthesizer="espeak", is_current=True),
        row("index", 1700000, index=7, synth_token="44", is_current=True),
        row("done", 2000000, synth_token="44", is_current=True),
        row("stopped", 3000000, code_origins=deepcopy(origins), observer_errors=[]),
    ]
    for number, item in enumerate(events, 1):
        item["sequence"] = number
    block = struct.pack("<hh", 1234, -1234) * 441
    packets = [dict(frames=441, flags=1 if number == 0 else 0, device_position=number * 441,
        qpc_100ns=base + (number + 1) * 100000, payload_sha256=sha256(block).hexdigest(),
        nonzero_samples=882, peak_normalized=1234 / 32768) for number in range(12)]
    payload = block * 12
    capture = dict(status="PROCESS_AUDIO_CAPTURED", actual_native="EXECUTED",
        native_cleanup_complete=True, wav_finalized_and_closed=True,
        mode="INCLUDE_TARGET_PROCESS_TREE", mode_value=0, stream_flags=0x80060000,
        target=dict(pid=111), frames=5292, audio_bytes=len(payload),
        audio_sha256=sha256(payload).hexdigest(), packets=packets,
        format=dict(kind="pcm", channels=2, sample_rate=44100, container_bits=16,
                    valid_bits=16, block_align=4, channel_mask=0,
                    waveformat_hex=evidence.FORMAT.hex(),
                    waveformat_sha256=sha256(evidence.FORMAT).hexdigest()),
        nonzero_samples=10584, signal_packets=12, silent_packets=0, discontinuities=1,
        timestamp_errors=0, peak_normalized=1234 / 32768)
    header = (b"RIFF" + struct.pack("<I", 50 + len(payload)) + b"WAVE"
        + b"fmt " + struct.pack("<I", 18) + evidence.FORMAT
        + b"fact" + struct.pack("<II", 4, 5292) + b"data" + struct.pack("<I", len(payload)))
    wav = header + payload
    capture.update(wav_bytes=len(wav), wav_sha256=sha256(wav).hexdigest())
    kwargs = dict(nvda_pid=111, target_pid=222, hwnd=333, source=source, marker=marker,
        after_sequence=2, expected_origins=origins,
        gesture_window=dict(before_qpc=clock(-700000), after_qpc=clock(-600000)))
    return capture, events, wav, kwargs


def resequence(events):
    for index, row in enumerate(events, 1):
        row["sequence"] = index


def completion_for(events):
    raw = b"".join((json.dumps(row, ensure_ascii=True, allow_nan=False) + "\n").encode("ascii")
                   for row in events)
    record = dict(schema=1, status="OBSERVER_OWNERS_CLOSED", nvda_pid=111, target_pid=222,
        session_nonce="d" * 32, records=len(events),
        transcript=dict(bytes=len(raw), sha256=sha256(raw).hexdigest()),
        observer_path="C:/owned/profile/observer.py",
        closed=dict(transcript=True, runtime_readers=True, base_plugin_termination=True),
        observer_errors=[])
    return dict(record=record, transcript=raw, session_nonce="d" * 32,
                observer_path=record["observer_path"])


def bind(data):
    capture, events, wav, kwargs = data
    arguments = dict(kwargs)
    arguments.setdefault("completion", completion_for(events))
    return evidence.bind_interval(capture, events, wav, **arguments)



@contextmanager
def passive_plugin(frames, stream=None):
    """Only the NVDA import/native-object boundary is a fixture.

    The returned class and all callbacks are the actual shipped plugin factory.
    This does not produce an actual-native or acoustic acceptance result.
    """
    class Action:
        def register(self, value):
            pass
        def unregister(self, value):
            pass
    class Base:
        def terminate(self):
            self.base_terminated = True
    class IndexCommand:
        def __init__(self, index):
            self.index = index
    class CallbackCommand:
        def __init__(self, callback):
            self._callback = callback
    for value in (IndexCommand, CallbackCommand):
        value.__module__, value.__qualname__ = "speech.commands", value.__name__
    role = types.SimpleNamespace(name="EDITABLETEXT")
    focus = types.SimpleNamespace(processID=222, windowHandle=333, role=role, states=set(),
        makeTextInfo=lambda unused: types.SimpleNamespace(text=fixture()[3]["source"]))
    current = dict(focus=focus)
    synth = types.SimpleNamespace(name="espeak")
    values = {
        "api": dict(getFocusObject=lambda: current["focus"]),
        "config": dict(conf={}),
        "controlTypes": dict(Role=types.SimpleNamespace(EDITABLETEXT=role)),
        "core": dict(postNvdaStartup=Action()),
        "globalCommands": dict(GlobalCommands=type(frames.commands), commands=frames.commands),
        "globalPluginHandler": dict(GlobalPlugin=Base),
        "globalVars": dict(appArgs=types.SimpleNamespace(configPath="unused-fixture")),
        "keyboardHandler": dict(KeyboardInputGesture=frames.Gesture),
        "scriptHandler": dict(executeScript=frames.execute),
        "speech.commands": dict(IndexCommand=IndexCommand, CallbackCommand=CallbackCommand),
        "speech.manager": dict(SpeechManager=type(frames.manager)),
        "speech.sayAll": dict(_SayAllHandler=type(frames.handler), _TextReader=type(frames.reader),
            SayAllHandler=frames.handler, CURSOR=types.SimpleNamespace(CARET=frames.caret)),
        "speech.extensions": dict(pre_speechQueued=Action(), pre_speechCanceled=Action()),
        "synthDriverHandler": dict(getSynth=lambda: synth, pre_synthSpeak=Action(),
            synthIndexReached=Action(), synthDoneSpeaking=Action()),
        "textInfos": dict(POSITION_ALL="all"),
        "versionInfo": dict(version="fixture-only"),
    }
    modules = {}
    for name, content in values.items():
        module = types.ModuleType(name)
        vars(module).update(content)
        modules[name] = module
    package = types.ModuleType("speech")
    package.__path__ = []
    for name in ("commands", "manager", "sayAll", "extensions"):
        setattr(package, name, modules["speech." + name])
    modules["speech"] = package
    stream = io.BytesIO() if stream is None else stream
    ticks = iter(range(1000000, 1001000))
    record = observer.Recorder(stream, lambda: dict(ticks=str(next(ticks)), frequency="10000000"), 111, 222)
    record.emit("ready")
    record.started = True
    first = None
    try:
        with patch.dict(sys.modules, modules):
            actual_class = observer.plugin_class(evidence)
            plugin = actual_class.__new__(actual_class)
            plugin.recorder, plugin.functions = record, frames.functions
            plugin.registered, plugin.origins = [], None
            yield plugin, stream, current, synth, IndexCommand
    except BaseException as error:
        first = error
        raise
    finally:
        try:
            record.close(lambda: {})
        except BaseException as error:
            if first is None:
                raise
            observer.keep(first, error, "Fixture observer close")

class OriginalIntervalContracts(unittest.TestCase):
    def test_complete_original_packet_interval_and_large_integer_clocks(self):
        data = fixture()
        result = bind(data)
        self.assertEqual(result["complete_signal_packet_numbers"], list(range(1, 12)))
        self.assertEqual(result["interval_100ns_bounds"]["start_ceil"], "9007199254740993")
        self.assertFalse(result["host_monotonic_epoch_used"])
        self.assertEqual(result["acoustic_text_identity"], "NOT_ESTABLISHED")
        self.assertEqual(result["product_reader_acceptance"], "NOT_RUN")
        self.assertEqual(evidence.qpc_bounds(dict(ticks="1", frequency="3")), (3333333, 3333334))

    def test_qpc_width_format_frequency_and_native_integer_types(self):
        invalid = [
            dict(ticks=True, frequency="10000000"), dict(ticks="01", frequency="10"),
            dict(ticks="-1", frequency="10"), dict(ticks="1", frequency="0"),
            dict(ticks=str(2**63), frequency="10"), dict(ticks="1", frequency=str(10**12 + 1)),
            dict(ticks=str(2**63 - 1), frequency="1"),
        ]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(evidence.EvidenceError):
                evidence.qpc_bounds(value)
        for value in (True, 1.0, -1, 2**64):
            with self.subTest(value=value), self.assertRaises(evidence.EvidenceError):
                evidence.unsigned(value)

    def test_real_live_script_frames_retain_only_scalar_evidence(self):
        frames = Frames()
        row = frames.run()
        self.assertEqual(row["status"], evidence.SCRIPT_STATUS)
        self.assertTrue(row["started_from_script"])
        self.assertEqual(row["reader_token"], str(id(frames.reader)))
        self.assertEqual(set(row["code_hashes"]), set(frames.functions))
        self.assertNotIn("self", json.dumps(row))
        self.assertIs(frames.script.__self__, frames.commands)

    def test_missing_wrong_gesture_started_context_and_rebound_globals_refuse(self):
        for change in (
            lambda f: setattr(f, "started", False),
            lambda f: setattr(f, "gesture", object()),
            lambda f: setattr(f.gesture, "vkCode", 0x26),
            lambda f: setattr(f.gesture, "identifiers", ("kb:NVDA+upArrow",)),
            lambda f: setattr(f.reader, "handler", object()),
        ):
            frames = Frames()
            change(frames)
            with self.subTest(change=change), self.assertRaises(evidence.EvidenceError):
                frames.run()
        frames = Frames()
        with self.assertRaises(evidence.EvidenceError):
            frames.manager.speak()
        function = frames.functions["say_all_script"]
        clone = types.FunctionType(function.__code__, dict(function.__globals__),
            function.__name__, function.__defaults__, function.__closure__)
        frames.script = types.MethodType(clone, frames.commands)
        with self.assertRaises(evidence.EvidenceError):
            frames.run()

    def test_duplicate_and_overbound_real_execution_stack_refuse(self):
        with self.assertRaises(evidence.EvidenceError):
            Frames().run(repeat=True)
        def recurse(count, action):
            if count:
                return recurse(count - 1, action)
            return action()
        with self.assertRaises(evidence.EvidenceError):
            recurse(100, Frames().run)

    def test_focus_nonce_never_replaces_actual_script_execution(self):
        for change in (
            lambda row: row.pop("execution"),
            lambda row: row["execution"].update(status="NOT_SELECTED_EXECUTION"),
            lambda row: row["execution"].update(started_from_script=False),
            lambda row: row["commands"].append(dict(type="speech.commands.FocusLossCancellableSpeechCommand")),
            lambda row: row.update(redacted_text=True),
        ):
            data = fixture()
            change(data[1][2])
            with self.subTest(change=change), self.assertRaises(evidence.EvidenceError):
                bind(data)

    def test_selected_source_window_and_code_origins_are_bound(self):
        changes = [
            lambda d: d[1][2]["focus"].update(hwnd=334),
            lambda d: d[1][2]["focus"].update(process_id=223),
            lambda d: d[1][2]["focus"].update(text_info="another source"),
            lambda d: d[1][2]["execution"]["code_hashes"].update(read_text="d" * 64),
            lambda d: d[1][-1]["code_origins"]["read_text"].update(code_sha256="d" * 64),
            lambda d: d[1][2]["execution"]["frame_depths"].update(execute_script=1),
            lambda d: d[1][2]["execution"]["gesture"].update(vk_code=True),
        ]
        for change in changes:
            data = fixture()
            change(data)
            with self.subTest(change=change), self.assertRaises(evidence.EvidenceError):
                bind(data)
        for name in ("../library.zip", "/library.zip", "a\\library.zip", "a//library.zip", "x:library.zip"):
            with self.subTest(name=name), self.assertRaises(evidence.EvidenceError):
                evidence.relative_name(name)

    def test_selected_queue_requires_the_actual_reader_line_callback(self):
        for change in (
            lambda row: row["commands"][0].update(owner_token="43"),
            lambda row: row["commands"][0].update(role="unadmitted_callback"),
            lambda row: row["commands"].append(dict(type="speech.commands.BeepCommand")),
            lambda row: row["commands"].clear(),
        ):
            data = fixture()
            change(data[1][2])
            with self.subTest(change=change), self.assertRaises(evidence.EvidenceError):
                bind(data)

    def test_requested_keyboard_qpc_window_must_contain_actual_queue(self):
        for key, value in (("frequency", "1000"), ("ticks", "9007199255740993")):
            data = fixture()
            data[3]["gesture_window"]["before_qpc"][key] = value
            with self.subTest(key=key), self.assertRaises(evidence.EvidenceError):
                bind(data)
        data = fixture()
        data[3]["after_sequence"] = 3
        with self.assertRaises(evidence.EvidenceError):
            bind(data)

    def test_full_synth_index_and_done_owner_sequence_is_required(self):
        changes = [
            lambda d: d[1][3].update(synthesizer="other"),
            lambda d: d[1][3].update(indices=[8]),
            lambda d: d[1][4].update(index=8),
            lambda d: d[1][4].update(is_current=False),
            lambda d: d[1][5].update(synth_token="45"),
            lambda d: d[1][3]["commands"].append(dict(type="speech.commands.PhonemeCommand")),
            lambda d: d[1][3].update(redacted_text=True),
        ]
        for change in changes:
            data = fixture()
            change(data)
            with self.subTest(change=change), self.assertRaises(evidence.EvidenceError):
                bind(data)
        data = fixture()
        data[1].insert(5, deepcopy(data[1][4]))
        resequence(data[1])
        with self.assertRaises(evidence.EvidenceError):
            bind(data)

    def test_cancel_other_text_and_unrelated_callback_are_preserved_and_refused(self):
        for extra in (
            dict(kind="cancel"),
            dict(kind="queued", text=["another utterance"], commands=[], redacted_text=False),
            dict(kind="queued", text=[], commands=[], redacted_text=True),
            dict(kind="queued", text=[], redacted_text=False,
                 commands=[dict(type="speech.commands.CallbackCommand", role="unadmitted_callback")]),
            dict(kind="queued", text=[], redacted_text=False,
                 commands=[dict(type="speech.commands.WaveFileCommand")]),
        ):
            data = fixture()
            row = dict(sequence=0, qpc=dict(ticks="9007199254790993", frequency="10000000"),
                       nvda_pid=111, target_pid=222, **extra)
            data[1].insert(4, row)
            resequence(data[1])
            with self.subTest(extra=extra), self.assertRaises(evidence.EvidenceError):
                bind(data)
            self.assertEqual(data[1][4], row)

    def test_exact_reader_stop_control_may_intervene_without_new_text(self):
        data = fixture()
        extra = dict(kind="queued", sequence=0, nvda_pid=111, target_pid=222,
            qpc=dict(ticks="9007199254790993", frequency="10000000"),
            text=[], redacted_text=False, commands=[
                dict(type="speech.commands.EndUtteranceCommand"),
                dict(type="speech.commands.CallbackCommand", role="selected_say_all_stop", owner_token="42")])
        data[1].insert(4, extra)
        resequence(data[1])
        self.assertEqual(bind(data)["control_only_intervening_sequences"], [5])
        extra["commands"][1]["owner_token"] = "43"
        with self.assertRaises(evidence.EvidenceError):
            bind(data)

    def test_original_wav_every_packet_hash_and_sample_accounts_are_revalidated(self):
        changes = [
            lambda d: d[0].update(audio_sha256="0" * 64),
            lambda d: d[0].update(wav_sha256="0" * 64),
            lambda d: d[0]["packets"][3].update(payload_sha256="0" * 64),
            lambda d: d[0]["packets"][4].update(nonzero_samples=1),
            lambda d: d[0]["packets"][5].update(peak_normalized=1.0),
            lambda d: d[0].update(signal_packets=11),
            lambda d: d[0].update(nonzero_samples=True),
            lambda d: d[0].update(peak_normalized=0.5),
            lambda d: d[0]["format"].update(channel_mask=3),
        ]
        for change in changes:
            data = fixture()
            change(data)
            with self.subTest(change=change), self.assertRaises(evidence.EvidenceError):
                bind(data)
        capture, events, wav, kwargs = fixture()
        for changed in (wav[:-1], wav[:20] + b"\xff" + wav[21:]):
            with self.subTest(changed=len(changed)), self.assertRaises(evidence.EvidenceError):
                evidence.bind_interval(capture, events, changed, completion=completion_for(events), **kwargs)

    def test_original_silent_timestamp_and_interval_boundaries_cannot_supply_signal(self):
        for fields in (dict(flags=2), dict(flags=4), dict(frames=0), dict(qpc_100ns=True)):
            data = fixture()
            data[0]["packets"][2].update(fields)
            with self.subTest(fields=fields), self.assertRaises(evidence.EvidenceError):
                bind(data)
        data = fixture()
        for row in data[0]["packets"]:
            row["qpc_100ns"] += 3000000
        with self.assertRaises(evidence.EvidenceError):
            bind(data)
        data = fixture()
        data[0]["packets"][3]["qpc_100ns"] = 1
        with self.assertRaises(evidence.EvidenceError):
            bind(data)

    def test_missing_settlement_wrong_owner_and_observer_failures_refuse(self):
        for change in (
            lambda d: d[0].update(native_cleanup_complete=False),
            lambda d: d[0].update(wav_finalized_and_closed=False),
            lambda d: d[0]["target"].update(pid=112),
            lambda d: d[0].update(actual_native="NOT_RUN"),
            lambda d: d[1][-1].update(observer_errors=["write failed"]),
            lambda d: d[1][1].update(kind="observer_error"),
            lambda d: d[1][1].update(nvda_pid=112),
            lambda d: d[1][-1].update(kind="done"),
        ):
            data = fixture()
            change(data)
            with self.subTest(change=change), self.assertRaises(evidence.EvidenceError):
                bind(data)
        for bad in (None, {}, dict(completion_for(fixture()[1]),
                    record={**completion_for(fixture()[1])["record"],
                            "closed": dict(transcript=True, runtime_readers=False, base_plugin_termination=True)})):
            data = fixture()
            data[3]["completion"] = bad
            with self.subTest(completion=bad), self.assertRaises(evidence.EvidenceError):
                bind(data)
        data = fixture()
        data[3]["completion"] = completion_for(data[1])
        data[3]["completion"]["record"]["session_nonce"] = "e" * 32
        with self.assertRaises(evidence.EvidenceError):
            bind(data)
        data = fixture()
        data[3]["completion"] = completion_for(data[1])
        data[3]["completion"]["transcript"] += b"\n"
        with self.assertRaises(evidence.EvidenceError):
            bind(data)

    def test_no_host_monotonic_epoch_or_aggregate_only_shortcut(self):
        data = fixture()
        data[0].update(started_monotonic=-1000000, finished_monotonic=10**100)
        self.assertEqual(bind(data)["process_pcm_interval"], "OBSERVED")
        data[0]["packets"] = data[0]["packets"][:9]
        with self.assertRaises(evidence.EvidenceError):
            bind(data)

    def test_early_poll_is_only_stopping_observation_and_needs_real_script_kind(self):
        data = fixture()
        rows, marker = data[1], data[3]["marker"]
        self.assertIs(caller.final_observed_index(rows, marker, 2), rows[5])
        rows[2]["execution"]["status"] = "NOT_SELECTED_EXECUTION"
        self.assertIsNone(caller.final_observed_index(rows, marker, 2))


class PassiveObserverContracts(unittest.TestCase):
    def test_qpc_uses_signed64_native_pointers_and_records_exact_decimal_values(self):
        seen = []
        def frequency(pointer):
            seen.append(("frequency", type(pointer._obj)))
            pointer._obj.value = 10000000
            return 1
        def counter(pointer):
            seen.append(("counter", type(pointer._obj)))
            pointer._obj.value = 9007199254740993
            return 1
        kernel = types.SimpleNamespace(QueryPerformanceFrequency=frequency,
                                       QueryPerformanceCounter=counter)
        with patch.object(observer.sys, "platform", "win32"), \
             patch.object(observer.ctypes, "WinDLL", return_value=kernel, create=True):
            clock = observer.Qpc()
            self.assertEqual(clock(), dict(ticks="9007199254740993", frequency="10000000"))
        self.assertEqual(seen, [("frequency", ctypes.c_longlong), ("counter", ctypes.c_longlong)])
        self.assertEqual(counter.restype, ctypes.c_int)
        self.assertEqual(counter.argtypes, [ctypes.POINTER(ctypes.c_longlong)])

    def test_recorder_retains_real_file_order_and_complete_shutdown(self):
        with TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "events.ndjson"
            ticks = iter(range(10, 20))
            stream = path.open("xb")
            record = observer.Recorder(stream,
                lambda: dict(ticks=str(next(ticks)), frequency="10000000"), 111, 222)
            record.emit("ready")
            record.started = True
            record.observe(lambda: record.emit("cancel"))
            record.close(lambda: dict(code_origins={}))
            self.assertTrue(stream.closed)
            rows = caller.read_events(path, complete=True)
            self.assertEqual([row["kind"] for row in rows], ["ready", "cancel", "stopped"])
            self.assertEqual(rows[-1]["observer_errors"], [])
            self.assertEqual([row["qpc"]["ticks"] for row in rows], ["10", "11", "12"])
            native_transcript = Path(folder).resolve() / "plugin.ndjson"
            completion_path = Path(folder).resolve() / "observer-complete.json"
            closed = []
            class Origins:
                rows = {}
                def observe(self, functions, contracts):
                    return {}
                def close(self):
                    closed.append("runtime readers")
            with passive_plugin(Frames(), native_transcript.open("xb")) as (plugin, stream, current, synth, Index):
                plugin.origins, plugin.configuration = Origins(), lambda: {}
                plugin.completion_path, plugin.session_nonce = completion_path, "d" * 32
                plugin.terminate()
                self.assertTrue(plugin.base_terminated)
                self.assertTrue(stream.closed)
                self.assertEqual(closed, ["runtime readers"])
            raw = native_transcript.read_bytes()
            record = json.loads(completion_path.read_bytes())
            admitted = evidence.observer_completion(dict(record=record, transcript=raw,
                session_nonce="d" * 32, observer_path=str(SCRIPTS / "nvda_process_loopback_observer.py")),
                caller.read_events(native_transcript, complete=True), 111, 222)
            self.assertEqual(admitted["status"], "OBSERVER_OWNERS_CLOSED")

    def test_recorder_short_write_and_write_close_keep_first_failure_passively(self):
        first, later = OSError("write failed"), OSError("close failed")
        class Broken(io.BytesIO):
            def write(self, value):
                raise first
            def close(self):
                if self.closed:
                    return
                super().close()
                raise later
        stream = Broken()
        record = observer.Recorder(stream, lambda: dict(ticks="1", frequency="10"), 111, 222)
        record.started = True
        self.assertIsNone(record.observe(lambda: record.emit("queued")))
        self.assertIs(record.first, first)
        with self.assertRaises(OSError) as caught:
            record.close(lambda: {})
        self.assertIs(caught.exception, first)
        self.assertTrue(stream.closed)
        self.assertIn("close failed", "\n".join(first.__notes__))
        class Short(io.BytesIO):
            def write(self, value):
                return super().write(value[:-1])
        record = observer.Recorder(Short(), lambda: dict(ticks="1", frequency="10"), 111, 222)
        record.started = True
        self.assertIsNone(record.observe(lambda: record.emit("queued")))
        with self.assertRaises(ValueError):
            record.close(lambda: {})
        # Actual plugin termination must preserve a pre-existing observer error
        # even when unregistering and closing another retained owner also fail.
        original = RuntimeError("original passive observation")
        unregister_error, close_error = OSError("unregister failed"), OSError("origin close failed")
        completed = []
        class Action:
            def unregister(self, callback):
                completed.append("unregister")
                raise unregister_error
        class Origins:
            def observe(self, functions, contracts):
                return {}
            def close(self):
                completed.append("origin close")
                raise close_error
        with passive_plugin(Frames()) as (plugin, stream, current, synth, Index):
            plugin.recorder.problem(original)
            plugin.registered = [(Action(), object())]
            plugin.origins = Origins()
            plugin.configuration = lambda: {}
            with self.assertRaises(RuntimeError) as caught:
                plugin.terminate()
            self.assertIs(caught.exception, original)
            self.assertTrue(stream.closed)
            self.assertEqual(completed, ["unregister", "origin close"])
            self.assertIn("unregister failed", "\n".join(original.__notes__))
            self.assertIn("origin close failed", "\n".join(original.__notes__))
        # NVDA catches terminate exceptions. A valid stopped row therefore is
        # insufficient: late owner failure must leave no final closed witness.
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            transcript = root / "events.ndjson"
            complete = root / "observer-complete.json"
            class LateOrigins:
                rows = {}
                def observe(self, functions, contracts):
                    return {}
                def close(self):
                    raise close_error
            with passive_plugin(Frames(), transcript.open("xb")) as (plugin, stream, current, synth, Index):
                plugin.origins = LateOrigins()
                plugin.configuration = lambda: {}
                plugin.completion_path, plugin.session_nonce = complete, "d" * 32
                with self.assertRaises(OSError) as caught:
                    plugin.terminate()
                self.assertIs(caught.exception, close_error)
            rows = caller.read_events(transcript, complete=True)
            self.assertEqual(rows[-1]["kind"], "stopped")
            self.assertEqual(rows[-1]["observer_errors"], [])
            self.assertFalse(complete.exists())
            with self.assertRaises(FileNotFoundError):
                caller.read_bytes(complete, 65536)
            # A pending-file close failure likewise cannot publish completion.
            class LateClose(io.BytesIO):
                def close(self):
                    if self.closed:
                        return
                    super().close()
                    raise OSError("pending close failed")
            with patch.object(observer.Path, "open", return_value=LateClose()):
                with self.assertRaisesRegex(OSError, "pending close"):
                    observer.publish_completion(complete, dict(status="fixture"))
            self.assertFalse(complete.exists())
            # The real file publication succeeds only after closing the pending
            # bytes; an already published result cannot be overwritten.
            observer.publish_completion(complete, dict(status="closed fixture"))
            self.assertEqual(json.loads(complete.read_bytes()), dict(status="closed fixture"))
            with self.assertRaises(ValueError):
                observer.publish_completion(complete, dict(status="replacement"))

    def test_recorder_clock_interrupt_does_not_change_registered_action_behavior(self):
        original = KeyboardInterrupt("original clock interrupt")
        def fail():
            raise original
        stream = io.BytesIO()
        record = observer.Recorder(stream, fail, 111, 222)
        record.started = True
        self.assertIsNone(record.observe(lambda: record.emit("done")))
        self.assertIs(record.first, original)
        with self.assertRaises(KeyboardInterrupt) as caught:
            record.close(lambda: {})
        self.assertIs(caught.exception, original)
        self.assertTrue(stream.closed)

    def test_runtime_archive_reader_is_same_retained_file_and_detects_substitution(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            archive = root / "library.zip"
            initial = b"explicit inert archive fixture"
            changed = b"changed explicit fixture bytes"
            self.assertEqual(len(initial), len(changed))
            archive.write_bytes(initial)
            before = archive.stat()
            modules, functions = origin_functions(archive)
            origins = observer.OriginFiles(root)
            held = None
            try:
                row = origins.member(str(archive / "speech" / "manager.pyc"))
                self.assertEqual(row["sha256"], sha256(archive.read_bytes()).hexdigest())
                held = origins.rows["library.zip"]["stream"]
                self.assertFalse(held.closed)
                self.assertEqual(origins.member(str(archive / "scriptHandler.pyc")), row)
                with patch.dict(sys.modules, modules):
                    origins.observe(functions, evidence)
                    try:
                        archive.write_bytes(changed)
                    except PermissionError as error:
                        # A real Windows sharing refusal is prevention, not an
                        # observed mutation. Keep that distinct and prove bytes.
                        self.assertEqual(getattr(error, "winerror", None), 32)
                        self.assertEqual(archive.read_bytes(), initial)
                        origins.observe(functions, evidence)
                    else:
                        self.assertEqual(archive.read_bytes(), changed)
                        # Exercise the saved-digest comparison even when the
                        # file length and metadata remain the original values.
                        os.utime(archive, ns=(before.st_atime_ns, before.st_mtime_ns))
                        with self.assertRaises(ValueError):
                            origins.observe(functions, evidence)
                    self.assertFalse(held.closed)
            finally:
                origins.close()
            self.assertIsNotNone(held)
            self.assertTrue(held.closed)

    def test_concrete_function_module_loader_and_code_identity_are_recorded(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            archive = root / "library.zip"
            archive.write_bytes(b"inert code-origin container")
            modules, functions = origin_functions(archive)
            origins = observer.OriginFiles(root)
            try:
                with patch.dict(sys.modules, modules):
                    actual = origins.observe(functions, evidence)
                    self.assertEqual(set(actual), set(evidence.ORIGIN_SPEC))
                    self.assertEqual(actual["read_text"]["code_sha256"],
                        sha256(marshal.dumps(functions["read_text"].__code__, 2)).hexdigest())
                    self.assertEqual(len(origins.rows), 1)
                    modules["scriptHandler"].__spec__.origin = "different"
                    with self.assertRaises(ValueError):
                        origins.observe(functions, evidence)
            finally:
                origins.close()

    def test_runtime_origin_outside_exact_tree_and_empty_file_refuse(self):
        with TemporaryDirectory() as folder:
            parent = Path(folder).resolve()
            root = parent / "runtime"
            root.mkdir()
            outside = parent / "foreign.zip"
            outside.write_bytes(b"foreign")
            empty = root / "empty.zip"
            empty.write_bytes(b"")
            origins = observer.OriginFiles(root)
            try:
                for path in (outside, empty):
                    with self.subTest(path=path), self.assertRaises(ValueError):
                        origins.member(str(path / "scriptHandler.pyc"))
                self.assertEqual(origins.rows, {})
            finally:
                origins.close()

    def test_sequence_records_only_actual_nested_reader_and_stop_callback_identity(self):
        class IndexCommand:
            def __init__(self, index):
                self.index = index
        class CallbackCommand:
            def __init__(self, callback):
                self._callback = callback
        commands = types.SimpleNamespace(IndexCommand=IndexCommand, CallbackCommand=CallbackCommand)
        class Reader:
            def stop(self):
                pass
            def nextLine(self):
                def _onLineReached():
                    return self
                return _onLineReached
        reader = Reader()
        line = reader.nextLine()
        other = lambda: None
        result = observer.sequence_record([CallbackCommand(line), CallbackCommand(reader.stop),
                CallbackCommand(other), IndexCommand(9), "owned text"], owned=True, commands=commands,
                stop_function=Reader.stop, next_line_function=Reader.nextLine)
        self.assertEqual([item.get("role") for item in result["commands"][:3]],
                         ["selected_say_all_line", "selected_say_all_stop", "unadmitted_callback"])
        self.assertEqual(result["commands"][0]["owner_token"], str(id(reader)))
        self.assertEqual(result["commands"][-1]["index"], 9)
        # Execute the actual shipped callbacks from both a real script-shaped
        # frame chain and ordinary focus-like queue dispatch. Same source text
        # alone cannot give the latter the selected-script witness.
        selected = {}
        frames = Frames(callback=lambda: selected["plugin"].on_queued([fixture()[3]["source"]]))
        original_functions = dict(frames.functions)
        with passive_plugin(frames) as (plugin, stream, current, synth, Index):
            selected["plugin"] = plugin
            frames.run()
            plugin.on_queued([fixture()[3]["source"]])
            plugin.on_synth([fixture()[3]["source"], Index(7)])
            plugin.on_index(synth=synth, index=7)
            plugin.on_done(synth=synth)
            rows = [json.loads(line) for line in stream.getvalue().splitlines()]
            self.assertEqual(rows[1]["execution"]["status"], evidence.SCRIPT_STATUS)
            self.assertEqual(rows[2]["execution"]["status"], "NOT_SELECTED_EXECUTION")
            self.assertEqual(rows[3]["indices"], [7])
            self.assertTrue(rows[3]["is_current"])
            self.assertEqual(rows[3]["synth_token"], rows[4]["synth_token"])
            self.assertEqual(rows[4]["synth_token"], rows[5]["synth_token"])
            self.assertEqual(frames.functions, original_functions)

    def test_foreign_speech_text_is_redacted_but_cannot_be_control_only(self):
        class IndexCommand:
            pass
        class CallbackCommand:
            pass
        def line():
            pass
        commands = types.SimpleNamespace(IndexCommand=IndexCommand, CallbackCommand=CallbackCommand)
        result = observer.sequence_record(["not owned private text"], owned=False,
            commands=commands, stop_function=line, next_line_function=line)
        self.assertEqual(result["text"], [])
        self.assertTrue(result["redacted_text"])
        self.assertNotIn("private text", json.dumps(result))
        self.assertFalse(evidence.control_only(result, "42"))
        frames = Frames()
        with passive_plugin(frames) as (plugin, stream, current, synth, Index):
            current["focus"] = types.SimpleNamespace(processID=999)
            continued = []
            plugin.event_gainFocus(current["focus"], lambda: continued.append("native next handler"))
            plugin.on_queued(["not owned private text"])
            plugin.on_cancel()
            rows = [json.loads(line) for line in stream.getvalue().splitlines()]
            self.assertEqual(continued, ["native next handler"])
            self.assertTrue(rows[-2]["redacted_text"])
            self.assertEqual(rows[-2]["text"], [])
            self.assertEqual(rows[-1]["kind"], "cancel")
            self.assertNotIn("private text", stream.getvalue().decode("ascii"))


class CallerOwnershipContracts(unittest.TestCase):
    def test_transcript_complete_partial_duplicate_and_original_bytes(self):
        with TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "events.ndjson"
            original = b'{"sequence":1,"kind":"ready"}\n{"sequence":2'
            path.write_bytes(original)
            self.assertEqual(len(caller.read_events(path)), 1)
            with self.assertRaises(ValueError):
                caller.read_events(path, complete=True)
            self.assertEqual(path.read_bytes(), original)
            path.write_bytes(b'{"sequence":1,"sequence":1}\n')
            with self.assertRaises(ValueError):
                caller.read_events(path, complete=True)

    def test_new_profile_keeps_source_plugin_bytes_and_only_child_environment(self):
        class Reader:
            @staticmethod
            def render_capture_support():
                return types.SimpleNamespace(profile_audio_section=lambda value: "\n[audio]\noutputDevice = " + value + "\n")
        before = dict(os.environ)
        with TemporaryDirectory() as folder:
            parent = Path(folder).resolve()
            private = parent / "private"
            private.mkdir()
            result = caller.prepare_profile(private, parent / "nvda.exe", "owned-endpoint", Reader())
            for name, source in (("evidence.py", "nvda_process_loopback_evidence.py"),
                                 ("observer.py", "nvda_process_loopback_observer.py")):
                self.assertEqual((result["package"] / name).read_bytes(), (SCRIPTS / source).read_bytes())
            self.assertEqual((result["package"] / "__init__.py").read_bytes(), caller.BOOTSTRAP.encode("ascii"))
            self.assertEqual((result["profile"] / "nvda.ini").read_bytes(), (parent / "profile-before.ini").read_bytes())
            self.assertEqual(result["environment"]["RESONANCE_NVDA_TARGET_PID"], str(os.getpid()))
            self.assertEqual(os.environ, before)
            with self.assertRaises(FileExistsError):
                caller.prepare_profile(private, parent / "nvda.exe", "owned-endpoint", Reader())

    def test_actual_configuration_and_route_readback_remain_exact(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            profile = root / "profile"
            profile.mkdir()
            plugin = root / "observer.py"
            plugin.write_text("# inert", encoding="utf-8")
            row = dict(version="2026.3.2", synthesizer="espeak", synth_rate=50,
                keyboard_layout="desktop", nvda_modifier_keys=4, save_configuration_on_exit=False,
                configured_output_device="owned-endpoint", config_path=str(profile), observer_path=str(plugin))
            self.assertEqual(caller.check_configuration(row, profile=profile, observer=plugin,
                output_device="owned-endpoint"), row)
            for key, value in (("synth_rate", True), ("nvda_modifier_keys", 5),
                               ("save_configuration_on_exit", True), ("configured_output_device", "other")):
                changed = dict(row, **{key: value})
                with self.subTest(key=key), self.assertRaises(ValueError):
                    caller.check_configuration(changed, profile=profile, observer=plugin,
                                               output_device="owned-endpoint")

    def test_original_evidence_write_and_secondary_close_failure_keep_first(self):
        first, later = OSError("original write"), OSError("secondary close")
        class Broken(io.BytesIO):
            def write(self, raw):
                raise first
            def close(self):
                if self.closed:
                    return
                super().close()
                raise later
        with patch.object(caller.Path, "open", return_value=Broken()):
            with self.assertRaises(OSError) as caught:
                caller.write_new(Path("not-written"), b"original")
            self.assertIs(caught.exception, first)
            self.assertIn("secondary close", "\n".join(first.__notes__))
        class Short(io.BytesIO):
            def write(self, raw):
                return super().write(raw[:-1])
        with patch.object(caller.Path, "open", return_value=Short()):
            with self.assertRaises(ValueError):
                caller.write_new(Path("not-written"), b"original")

    def test_real_retained_input_preserves_body_error_over_late_mutation(self):
        with TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "input.bin"
            path.write_bytes(b"original")
            first = RuntimeError("consumer failed")
            with self.assertRaises(RuntimeError) as caught:
                with caller.held_file(path, 1024) as record:
                    self.assertEqual(record["sha256"], sha256(b"original").hexdigest())
                    path.write_bytes(b"changed")
                    raise first
            self.assertIs(caught.exception, first)
            self.assertIn("Final held input", "\n".join(first.__notes__))

    def test_real_owned_process_and_file_survive_repeated_settlement_interrupts(self):
        first = RuntimeError("original action failed")
        process = subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8", "-c",
            "import sys; sys.stdin.readline()"], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        native = types.SimpleNamespace(
            FindWindowW=lambda *args: 99,
            PostMessageW=lambda *args: (process.stdin.write(b"exit\n"), process.stdin.flush(), True)[-1])
        reader = types.SimpleNamespace(window_pid=lambda *args: process.pid)
        original_poll = process.poll
        calls, readers = 0, []
        original_open = Path.open
        try:
            with TemporaryDirectory() as folder:
                path = Path(folder).resolve() / "input.bin"
                path.write_bytes(b"held input")
                def opened(current, *args, **kwargs):
                    value = original_open(current, *args, **kwargs)
                    if current == path:
                        readers.append(value)
                    return value
                def poll():
                    nonlocal calls
                    calls += 1
                    self.assertTrue(readers and all(not stream.closed for stream in readers))
                    if calls in (1, 2):
                        raise KeyboardInterrupt("secondary settlement interrupt")
                    return original_poll()
                with patch.object(caller.Path, "open", opened):
                    with caller.held_file(path, 1024):
                        with patch.object(process, "poll", side_effect=poll):
                            actual = caller.stop_and_retain(process, reader, native, {}, first)
                        self.assertIs(actual, first)
                        self.assertIsNotNone(process.returncode)
                        self.assertTrue(all(not stream.closed for stream in readers))
                self.assertTrue(all(stream.closed for stream in readers))
                self.assertIn("secondary settlement interrupt", "\n".join(first.__notes__))
        finally:
            if original_poll() is None:
                process.kill()
            process.wait(timeout=10)
            process.stdin.close()



@contextmanager
def owned_focus_scenario(*, owned_after=5, lose_after_modifier=False, kind_after_modifier=None):
    """Real shipped caller/key-release code; only wx/native boundaries are fixtures."""
    reader_module = load("windows_nvda_reader_smoke")
    with TemporaryDirectory() as folder:
        path = Path(folder).resolve() / "events.ndjson"
        output = path.open("xb")
        state = dict(now=100.0, yields=0, trace=[], rows=[], text=None, frame=None,
                     native_foreground=True, owned_event=None, modifier=False)
        nvda_pid, target_pid = os.getpid() + 1000, os.getpid()
        qpc = lambda: dict(ticks=str(round(state["now"] * 10000000)), frequency="10000000")
        def emit(kind, **values):
            row = dict(sequence=len(state["rows"]) + 1, kind=kind, qpc=qpc(),
                       nvda_pid=nvda_pid, target_pid=target_pid, **values)
            raw = (json.dumps(row, ensure_ascii=True) + "\n").encode("ascii")
            output.write(raw)
            output.flush()
            state["rows"].append(row)
            return row
        def focused():
            return dict(owned=True, process_id=target_pid, hwnd=333,
                        role="EDITABLETEXT", text_info=state["text"].value,
                        states=["FOCUSABLE", "FOCUSED", "MULTILINE", "READONLY"])
        emit("ready")
        class App:
            def __init__(self, unused):
                pass
            def Yield(self):
                state["yields"] += 1
                state["now"] += .02
                if state["yields"] == 1:
                    emit("focus", focus=dict(owned=False))
                if state["yields"] == 2:
                    # Source text in an ordinary queue is not a gain-focus event.
                    emit("queued", focus=focused(), text=[state["text"].value],
                         execution=dict(status="NOT_SELECTED_EXECUTION"))
                if state["yields"] == owned_after:
                    state["owned_event"] = emit("focus", focus=focused())
            def ProcessPendingEvents(self):
                state["trace"].append("pending")
            def Destroy(self):
                state["trace"].append("app-destroy")
        class Frame:
            def __init__(self, parent, **kwargs):
                state["frame"] = self
            def Show(self):
                state["trace"].append("show")
            def Raise(self):
                state["trace"].append("raise")
            def GetHandle(self):
                return 222
            def Destroy(self):
                state["trace"].append("frame-destroy")
        class Text:
            def __init__(self, frame, *, value, style):
                self.value, self.position = value, 0
                state["text"] = self
            def SetName(self, value):
                pass
            def SetInsertionPoint(self, value):
                self.position = value
            def SetFocus(self):
                pass
            def GetHandle(self):
                return 333
            def GetInsertionPoint(self):
                return self.position
            def GetValue(self):
                return self.value
        class Simulator:
            def KeyDown(self, key):
                state["trace"].append(("down", key, state["yields"]))
                state["modifier"] = True
                state["now"] += .001
                if lose_after_modifier:
                    emit("focus", focus=dict(owned=False))
                if kind_after_modifier is not None:
                    emit(kind_after_modifier, error="explicit observer-boundary fixture")
                return True
            def Char(self, key):
                state["trace"].append(("char", key, state["yields"]))
                source = state["text"].value
                for kind, values in (
                    ("queued", dict(text=[source], execution=dict(status=evidence.SCRIPT_STATUS))),
                    ("synth", dict(text=[source], indices=[7], synth_token="44")),
                    ("index", dict(index=7, synth_token="44")),
                    ("done", dict(synth_token="44")),
                ):
                    state["now"] += .001
                    emit(kind, **values)
                return True
            def KeyUp(self, key):
                state["trace"].append(("up", key, state["yields"]))
                state["modifier"] = False
                return True
        wx = types.ModuleType("wx")
        vars(wx).update(Platform="__WXMSW__", App=App, GUIEventLoop=lambda: object(),
            EventLoopActivator=lambda loop: object(), Frame=Frame, TextCtrl=Text,
            UIActionSimulator=Simulator, Window=types.SimpleNamespace(FindFocus=lambda: state["text"]),
            WXK_DOWN=40, WXK_INSERT=45, TE_MULTILINE=1, TE_READONLY=2,
            MilliSleep=lambda milliseconds: state.update(now=state["now"] + milliseconds / 1000))
        reader = types.SimpleNamespace(spoken_source_marker=reader_module.spoken_source_marker,
            window_pid=lambda native, hwnd: target_pid, press_nvda_key=reader_module.press_nvda_key)
        native = types.SimpleNamespace(GetForegroundWindow=lambda: 222 if state["native_foreground"] else 0)
        nvda = types.SimpleNamespace(pid=nvda_pid, poll=lambda: None)
        report = dict(owned_nvda_pid=nvda_pid)
        state.update(path=path, report=report,
            run=lambda: caller.exercise_owned_text(reader, native, nvda, path, report, qpc))
        try:
            with patch.dict(sys.modules, {"wx": wx}), patch.object(caller.time, "monotonic",
                                                                  side_effect=lambda: state["now"]):
                yield state
        finally:
            output.close()


class FocusAdmissionContracts(unittest.TestCase):
    def test_exact_latest_nvda_focus_is_required_and_later_contrary_observation_revokes_it(self):
        source = "Process audio observation amber birch cedar daisy elm fern garden hazel."
        focus = dict(owned=True, process_id=222, hwnd=333, role="EDITABLETEXT", text_info=source,
                     states=["FOCUSABLE", "FOCUSED", "MULTILINE", "READONLY"])
        def row(kind, **values):
            return dict(sequence=0, kind=kind, qpc=dict(ticks="123456789", frequency="10000000"),
                        nvda_pid=111, target_pid=222, **values)
        rows = [row("ready"), row("focus", focus=dict(owned=False)),
                row("queued", focus=deepcopy(focus), text=[source]),
                row("focus", focus=deepcopy(focus)), row("synth", focus=deepcopy(focus))]
        resequence(rows)
        arguments = dict(nvda_pid=111, target_pid=222, hwnd=333, source=source, after_sequence=1)
        original = deepcopy(rows)
        self.assertIsNone(caller.observed_owned_edit(rows[:3], **arguments))
        self.assertIs(caller.observed_owned_edit(rows, **arguments), rows[3])
        self.assertEqual(rows, original)
        for change in (
            lambda value: value.update(owned=False),
            lambda value: value.update(process_id=999),
            lambda value: value.update(process_id=True),
            lambda value: value.update(hwnd=334),
            lambda value: value.update(role="WINDOW"),
            lambda value: value.update(text_info=source + " altered"),
            lambda value: value.update(states=["FOCUSABLE", "MULTILINE", "READONLY"]),
            lambda value: value.update(states=focus["states"] + ["OFFSCREEN"]),
            lambda value: value.update(states=focus["states"] + ["FOCUSED"]),
        ):
            changed = deepcopy(rows)
            change(changed[3]["focus"])
            with self.subTest(change=repr(change)):
                self.assertIsNone(caller.observed_owned_edit(changed, **arguments))
        for tail in (row("focus", focus=dict(owned=False)),
                     row("queued", focus=dict(owned=False)), row("error"), row("stopped")):
            changed = deepcopy(rows) + [tail]
            resequence(changed)
            self.assertIsNone(caller.observed_owned_edit(changed, **arguments))
        for key, value in (("nvda_pid", 999), ("target_pid", 333), ("sequence", True)):
            changed = deepcopy(rows)
            changed[3][key] = value
            self.assertIsNone(caller.observed_owned_edit(changed, **arguments))
        self.assertIsNone(caller.observed_owned_edit(rows, **dict(arguments, after_sequence=4)))
        changed = deepcopy(rows)
        changed[3]["qpc"]["ticks"] = True
        with self.assertRaises(ValueError):
            caller.observed_owned_edit(changed, **arguments)
        for kind in ("observer_error", "unknown_observer_event", "ready", "stopped"):
            changed = [row("ready"), row(kind), row("focus", focus=deepcopy(focus))]
            resequence(changed)
            for baseline in (1, 2):
                with self.subTest(kind=kind, baseline=baseline):
                    self.assertIsNone(caller.observed_owned_edit(
                        changed, **dict(arguments, after_sequence=baseline)))
        # Exercise the exact shipped producer, not only a hand-spelled error fixture.
        stream = io.BytesIO()
        recorder = observer.Recorder(stream, lambda: dict(ticks="123456789", frequency="10000000"),
                                     111, 222)
        recorder.emit("ready")
        recorder.started = True
        failure = RuntimeError("actual passive recorder failure")
        recorder.problem(failure)
        recorder.emit("focus", focus=deepcopy(focus))
        actual_rows = [json.loads(line) for line in stream.getvalue().splitlines()]
        self.assertEqual(actual_rows[1]["kind"], "observer_error")
        for baseline in (1, 2):
            self.assertIsNone(caller.observed_owned_edit(
                actual_rows, **dict(arguments, after_sequence=baseline)))
        with self.assertRaises(RuntimeError) as caught:
            recorder.close(lambda: {})
        self.assertIs(caught.exception, failure)
        self.assertTrue(stream.closed)

    def test_shipped_caller_waits_for_observed_focus_before_one_real_key_protocol(self):
        with owned_focus_scenario(owned_after=5) as state:
            state["run"]()
            keys = [item for item in state["trace"] if isinstance(item, tuple)]
            self.assertEqual([item[:2] for item in keys], [("down", 45), ("char", 40), ("up", 45)])
            self.assertTrue(all(item[2] >= 5 for item in keys))
            self.assertFalse(state["modifier"])
            admission = state["report"]["focus_admission"]
            self.assertEqual([item["phase"] for item in admission["checks"]],
                             ["focus_ready", "before_modifier", "before_command"])
            self.assertTrue(all(item["focus_event"] == state["owned_event"] for item in admission["checks"]))
            self.assertIs(caller.require_focus_admission(state["report"], state["rows"]), admission)
            self.assertTrue(state["report"]["keyboard"]["sent"])
            self.assertEqual(state["report"]["observed_done"]["kind"], "done")
            self.assertEqual(state["trace"][-3:], ["frame-destroy", "pending", "app-destroy"])
            self.assertLess(state["now"], 104)

    def test_native_foreground_and_nonce_queue_alone_cannot_extend_four_second_focus_budget(self):
        for owned_after, native_foreground in ((1000, True), (5, False)):
            with self.subTest(native_foreground=native_foreground), owned_focus_scenario(
                    owned_after=owned_after) as state:
                state["native_foreground"] = native_foreground
                with self.assertRaisesRegex(ValueError, "both native and observed NVDA focus"):
                    state["run"]()
                self.assertFalse(any(isinstance(item, tuple) for item in state["trace"]))
                self.assertNotIn("keyboard", state["report"])
                self.assertEqual(state["report"]["focus_admission"]["status"], "WAITING")
                self.assertEqual(state["report"]["focus_admission"]["checks"], [])
                self.assertGreaterEqual(state["now"], 104)
                self.assertLess(state["now"], 104.05)
                self.assertEqual(state["trace"][-3:], ["frame-destroy", "pending", "app-destroy"])

    def test_focus_loss_after_modifier_refuses_command_and_releases_only_owned_modifier(self):
        for options in (dict(lose_after_modifier=True), dict(kind_after_modifier="observer_error"),
                        dict(kind_after_modifier="unknown_observer_event")):
            with self.subTest(options=options), owned_focus_scenario(**options) as state:
                with self.assertRaisesRegex(ValueError, "both native and observed NVDA focus") as caught:
                    state["run"]()
                self.assertEqual([item[:2] for item in state["trace"] if isinstance(item, tuple)],
                                 [("down", 45), ("up", 45)])
                self.assertFalse(state["modifier"])
                self.assertFalse(state["report"]["keyboard"]["sent"])
                self.assertEqual(len(state["report"]["focus_admission"]["checks"]), 2)
                self.assertEqual(state["trace"][-3:], ["frame-destroy", "pending", "app-destroy"])
                self.assertNotIn("cleanup", str(caught.exception).lower())

    def test_closed_original_focus_prefixes_and_keyboard_clocks_are_revalidated(self):
        with owned_focus_scenario() as state:
            state["run"]()
            original, rows = deepcopy(state["report"]), deepcopy(state["rows"])
            self.assertEqual(caller.require_focus_admission(original, rows), original["focus_admission"])
            for change in (
                lambda r: r["focus_admission"].update(maximum_focus_wait_seconds=5),
                lambda r: r["focus_admission"].update(maximum_focus_wait_seconds=True),
                lambda r: r["focus_admission"].update(maximum_action_seconds=17),
                lambda r: r["focus_admission"].update(status="NATIVE_FOREGROUND_ONLY"),
                lambda r: r["focus_admission"].update(extra="unbounded"),
                lambda r: r["focus_admission"]["checks"].pop(),
                lambda r: r["focus_admission"]["checks"].append(deepcopy(r["focus_admission"]["checks"][-1])),
                lambda r: r["focus_admission"]["checks"][1].update(phase="after_command"),
                lambda r: r["focus_admission"]["checks"][1].update(through_sequence=len(rows)),
                lambda r: r["focus_admission"]["checks"][1]["focus_event"]["focus"].update(hwnd=999),
                lambda r: r["focus_admission"]["checks"][1]["checked_qpc"].update(ticks="0"),
                lambda r: r["focus_admission"]["checks"][1]["checked_qpc"].update(frequency="999"),
                lambda r: r["keyboard"].update(sent=False),
                lambda r: r["keyboard"]["after_qpc"].update(ticks="0"),
                lambda r: r.update(after_sequence=0),
            ):
                changed = deepcopy(original)
                change(changed)
                with self.subTest(change=repr(change)), self.assertRaises(ValueError):
                    caller.require_focus_admission(changed, rows)
            changed_rows = deepcopy(rows)
            number = original["focus_admission"]["checks"][0]["focus_event"]["sequence"]
            changed_rows[number - 1]["focus"] = dict(owned=False)
            with self.assertRaises(ValueError):
                caller.require_focus_admission(original, changed_rows)
            self.assertEqual(state["report"], original)


class StableCodeIdentityContracts(unittest.TestCase):
    def test_static_nested_callback_lifetime_changes_reference_tags_without_changing_code_content(self):
        observed = {}

        def outer(visit):
            def nested():
                return "unchanged nested code"
            visit(sys._getframe(), nested)

        code = outer.__code__
        original_code_bytes = bytes(bytearray(code.co_code))
        before = marshal.dumps(code)
        complete_content = marshal.dumps(code, 2)

        def visit(frame, callback):
            self.assertIs(frame.f_code, code)
            self.assertIs(callback.__globals__, outer.__globals__)
            observed["default"] = marshal.dumps(code)
            observed["content"] = marshal.dumps(code, 2)
            observed["same_code_bytes"] = frame.f_code.co_code == original_code_bytes
            self.assertTrue(any(callback.__code__ is value for value in code.co_consts
                                if type(value) is types.CodeType))

        outer(visit)
        self.assertNotEqual(before, observed["default"])
        self.assertEqual(marshal.dumps(code), before)
        self.assertEqual(observed["content"], complete_content)
        self.assertEqual(marshal.dumps(code, 2), complete_content)
        self.assertTrue(observed["same_code_bytes"])
        # Decode only our bounded, ordinary code objects in this interpreter.
        # The two default encodings represent identical complete code content.
        self.assertEqual(marshal.dumps(marshal.loads(before), 2), complete_content)
        self.assertEqual(marshal.dumps(marshal.loads(observed["default"]), 2), complete_content)

    def test_all_five_real_selected_frame_hashes_remain_equal_with_a_live_nested_callback(self):
        frames, retained = Frames(), []

        def nextLine(self):
            def _onLineReached():
                return self
            retained.append(_onLineReached)
            return frames.manager.speak()

        type(frames.reader).nextLine = nextLine
        frames.functions["next_line"] = nextLine
        expected = {name: sha256(marshal.dumps(function.__code__, 2)).hexdigest()
                    for name, function in frames.functions.items()}
        default_before = marshal.dumps(nextLine.__code__)
        row = frames.run()
        self.assertEqual(row["status"], evidence.SCRIPT_STATUS)
        self.assertEqual(row["code_hashes"], expected)
        self.assertEqual(row["code_hash_format"], evidence.CODE_HASH_FORMAT)
        self.assertEqual(set(row["frame_depths"]), set(evidence.ORIGIN_SPEC))
        depths = row["frame_depths"]
        self.assertTrue(depths["manager_speak"] < depths["next_line"] < depths["read_text"]
                        < depths["say_all_script"] < depths["execute_script"])
        self.assertEqual(row["reader_token"], str(id(frames.reader)))
        self.assertEqual(len(retained), 1)
        self.assertNotEqual(marshal.dumps(nextLine.__code__), default_before)
        retained.clear()
        self.assertEqual(marshal.dumps(nextLine.__code__), default_before)
        self.assertEqual(row["code_hashes"], expected)
        self.assertNotIn("frame", json.dumps({key: value for key, value in row.items()
                                            if key != "frame_depths"}))

    def test_dynamic_origin_and_callback_producers_use_the_same_stable_complete_encoding(self):
        class IndexCommand:
            pass
        class CallbackCommand:
            def __init__(self, callback):
                self._callback = callback
        commands = types.SimpleNamespace(IndexCommand=IndexCommand, CallbackCommand=CallbackCommand)
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            archive = root / "library.zip"
            archive.write_bytes(b"inert retained origin for ordinary nested-code fixture")
            modules, functions = origin_functions(archive)
            module = modules["speech.sayAll"]
            exec(compile("def entry(self):\n"
                         "    def _onLineReached():\n"
                         "        return self\n"
                         "    return _onLineReached\n",
                         "dynamic-nested-fixture.py", "exec"), vars(module))
            function = module.entry
            function.__qualname__ = evidence.ORIGIN_SPEC["next_line"][1]
            functions["next_line"] = function
            original = marshal.dumps(function.__code__)
            stable = marshal.dumps(function.__code__, 2)
            origins = observer.OriginFiles(root)
            try:
                with patch.dict(sys.modules, modules):
                    before = origins.observe(functions, evidence)
                    reader = object()
                    callback = function(reader)
                    self.assertNotEqual(marshal.dumps(function.__code__), original)
                    self.assertEqual(origins.observe(functions, evidence), before)
                    self.assertEqual(before["next_line"]["code_sha256"], sha256(stable).hexdigest())
                    self.assertTrue(all(row["code_hash_format"] == evidence.CODE_HASH_FORMAT
                                        for row in before.values()))
                    sequence = observer.sequence_record([CallbackCommand(callback)], owned=True,
                        commands=commands, stop_function=functions["read_text"], next_line_function=function)
                    item = sequence["commands"][0]
                    self.assertEqual(item["role"], "selected_say_all_line")
                    self.assertEqual(item["owner_token"], str(id(reader)))
                    self.assertEqual(item["code_hash_format"], evidence.CODE_HASH_FORMAT)
                    self.assertEqual(item["code_sha256"],
                                     sha256(marshal.dumps(callback.__code__, 2)).hexdigest())
                    self.assertEqual(marshal.dumps(marshal.loads(original), 2), stable)
                    self.assertEqual(marshal.dumps(
                        marshal.loads(marshal.dumps(function.__code__)), 2), stable)
                    del callback
                    self.assertEqual(marshal.dumps(function.__code__), original)
                    self.assertEqual(origins.observe(functions, evidence), before)
            finally:
                origins.close()

    def test_complete_code_content_or_mixed_hash_formats_cannot_pass_binding(self):
        original = compile("value = (1.5, -2.25j, 'retained text', b'bytes')\n",
                           "content-fixture.py", "exec")
        expected = sha256(marshal.dumps(original, 2)).hexdigest()
        changed = (
            original.replace(co_consts=original.co_consts + (b"changed unused constant",)),
            original.replace(co_filename="another-origin.py"),
            original.replace(co_firstlineno=original.co_firstlineno + 1),
            compile("value = (2.5, -2.25j, 'retained text', b'bytes')\n",
                    "content-fixture.py", "exec"),
        )
        for code in changed:
            with self.subTest(code_file=code.co_filename, first_line=code.co_firstlineno):
                actual = sha256(marshal.dumps(code, 2)).hexdigest()
                self.assertNotEqual(actual, expected)
                data = fixture()
                data[3]["expected_origins"]["next_line"]["code_sha256"] = expected
                data[1][-1]["code_origins"]["next_line"]["code_sha256"] = expected
                data[1][2]["execution"]["code_hashes"]["next_line"] = actual
                with self.assertRaisesRegex(evidence.EvidenceError, "frames/code changed"):
                    bind(data)

        # Even identical digest spelling cannot mix an untagged/default-format
        # origin, live frame, or nested callback into a format-2 transcript.
        for target in ("origin", "execution", "callback"):
            for replacement in (None, "marshal-default", "cpython-marshal-v3", 2, True):
                with self.subTest(target=target, replacement=replacement):
                    data = fixture()
                    if target == "origin":
                        rows = [data[3]["expected_origins"]["next_line"],
                                data[1][-1]["code_origins"]["next_line"]]
                    elif target == "execution":
                        rows = [data[1][2]["execution"]]
                    else:
                        rows = [data[1][2]["commands"][0]]
                    for row in rows:
                        if replacement is None:
                            row.pop("code_hash_format")
                        else:
                            row["code_hash_format"] = replacement
                    with self.assertRaises(evidence.EvidenceError):
                        bind(data)



class EmptyContinuationContracts(unittest.TestCase):
    def continuation_fixture(self):
        """Actual frame and callback producers; inert transcript/PCM boundary."""
        data = fixture()
        callbacks, selected, callback_only = [], {}, [False]

        class IndexCommand:
            def __init__(self, index):
                self.index = index

        class CallbackCommand:
            def __init__(self, callback):
                self._callback = callback

        for command in (IndexCommand, CallbackCommand):
            command.__module__, command.__qualname__ = "speech.commands", command.__name__
        commands = types.SimpleNamespace(IndexCommand=IndexCommand, CallbackCommand=CallbackCommand)

        def observe_selected():
            selected["execution"] = evidence.script_context(sys._getframe(), **frames.arguments())
            selected.update(record([CallbackCommand(callbacks[-1]), data[3]["source"]]))

        frames = Frames(callback=observe_selected)

        def nextLine(self):
            def _onLineReached():
                return self
            callbacks.append(_onLineReached)
            if callback_only[0]:
                return _onLineReached
            return frames.manager.speak()

        def record(sequence, *, owned=True):
            return observer.sequence_record(sequence, owned=owned, commands=commands,
                stop_function=type(frames.reader).stop, next_line_function=nextLine)

        type(frames.reader).nextLine = nextLine
        frames.functions["next_line"] = nextLine
        frames.run()
        self.assertEqual(selected["execution"]["status"], evidence.SCRIPT_STATUS)
        self.assertEqual(selected["execution"]["reader_token"], str(id(frames.reader)))
        self.assertEqual(selected["commands"][0]["owner_token"], str(id(frames.reader)))
        for name, function in frames.functions.items():
            actual = sha256(marshal.dumps(function.__code__, 2)).hexdigest()
            self.assertEqual(selected["execution"]["code_hashes"][name], actual)
            data[3]["expected_origins"][name]["code_sha256"] = actual
            data[1][-1]["code_origins"][name]["code_sha256"] = actual
        data[1][2].update(selected)
        callback_only[0] = True
        continuation = frames.reader.nextLine()
        self.assertIsNot(continuation, callbacks[0])
        self.assertIs(continuation.__code__, callbacks[0].__code__)
        row = dict(kind="queued", qpc=dict(ticks="9007199255240993", frequency="10000000"),
            nvda_pid=111, target_pid=222,
            execution=dict(status="NOT_SELECTED_EXECUTION",
                           reason="Ordinary callback continuation outside the script dispatch."),
            focus=deepcopy(data[1][2]["focus"]),
            **record([CallbackCommand(continuation)]))
        data[1].insert(4, row)
        resequence(data[1])
        return dict(data=data, row=row, selected_callback=data[1][2]["commands"][0],
                    continuation=continuation, frames=frames, record=record, commands=commands)

    def test_actual_observer_empty_same_reader_continuation_binds_and_stop_stays_admitted(self):
        case = self.continuation_fixture()
        data, row = case["data"], case["row"]
        self.assertEqual(row["text"], [])
        self.assertIs(row["redacted_text"], False)
        self.assertEqual(row["commands"], [case["selected_callback"]])
        self.assertFalse(evidence.control_only(row, str(id(case["frames"].reader))))
        before = deepcopy(data)
        result = bind(data)
        self.assertEqual(result["control_only_intervening_sequences"], [5])
        self.assertEqual(result["complete_signal_packet_numbers"], list(range(1, 12)))
        self.assertEqual(data, before)
        self.assertEqual(result["acoustic_text_identity"], "NOT_ESTABLISHED")
        self.assertEqual(result["product_reader_acceptance"], "NOT_RUN")

        stop = dict(kind="queued", qpc=dict(ticks="9007199255340993", frequency="10000000"),
            nvda_pid=111, target_pid=222,
            **case["record"]([case["commands"].CallbackCommand(case["frames"].reader.stop)]))
        data[1].insert(5, stop)
        resequence(data[1])
        self.assertTrue(evidence.control_only(stop, str(id(case["frames"].reader))))
        self.assertEqual(bind(data)["control_only_intervening_sequences"], [5, 6])

    def test_empty_continuation_requires_every_exact_selected_callback_field(self):
        case = self.continuation_fixture()
        original = deepcopy(case["data"])
        changes = [
            ("owner_token", "43"), ("owner_token", 42), ("role", "unadmitted_callback"),
            ("code_hash_format", "cpython-marshal-v3"), ("code_hash_format", 2),
            ("code_sha256", "f" * 64), ("code_sha256", None),
            ("type", "speech.commands.ForeignCallbackCommand"), ("extra", "not in selected callback"),
        ]
        for key, value in changes:
            data = deepcopy(original)
            data[1][4]["commands"][0][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(evidence.EvidenceError):
                bind(data)
        for key in tuple(case["selected_callback"]):
            data = deepcopy(original)
            data[1][4]["commands"][0].pop(key)
            with self.subTest(missing=key), self.assertRaises(evidence.EvidenceError):
                bind(data)
        # Equality includes additional fields, not just a digest/role allowlist.
        data = deepcopy(original)
        data[1][2]["commands"][0]["selected_extra"] = "only on the selected original"
        with self.assertRaises(evidence.EvidenceError):
            bind(data)
        # Missing/wrong identity on both records cannot bootstrap admission.
        for key in ("owner_token", "code_hash_format", "code_sha256"):
            data = deepcopy(original)
            for row in (data[1][2], data[1][4]):
                row["commands"][0].pop(key)
            with self.subTest(missing_from_both=key), self.assertRaises(evidence.EvidenceError):
                bind(data)

    def test_empty_continuation_refuses_text_redaction_mixed_commands_and_synth(self):
        case = self.continuation_fixture()
        original = deepcopy(case["data"])
        changes = [
            lambda row: row.update(text=[""]),
            lambda row: row.update(text=[" \t\r\n"]),
            lambda row: row.update(text=["other audible text"]),
            lambda row: row.update(redacted_text=True),
            lambda row: row.update(redacted_text=0),
            lambda row: row.update(kind="synth"),
            lambda row: row["commands"].append(dict(type="speech.commands.IndexCommand", index=8)),
            lambda row: row["commands"].append(deepcopy(row["commands"][0])),
            lambda row: row["commands"].append(dict(type="speech.commands.PhonemeCommand")),
            lambda row: row["commands"].append(dict(type="speech.commands.BeepCommand")),
            lambda row: row["commands"].append(dict(type="speech.commands.CallbackCommand",
                role="selected_say_all_stop", owner_token=row["commands"][0]["owner_token"])),
            lambda row: row["commands"][0].update(role="unadmitted_callback"),
        ]
        for change in changes:
            data = deepcopy(original)
            change(data[1][4])
            with self.subTest(change=change), self.assertRaises(evidence.EvidenceError):
                bind(data)
        for kind in ("synth", "focus", "ready", "stopped", "index", "done", "cancel", "unknown"):
            row = deepcopy(case["row"])
            row["kind"] = kind
            with self.subTest(kind=kind):
                self.assertFalse(evidence.control_only(row, str(id(case["frames"].reader)),
                    selected_line_callback=case["selected_callback"]))
        redacted = case["record"]([case["commands"].CallbackCommand(case["continuation"]),
                                   "foreign text"], owned=False)
        self.assertEqual(redacted["text"], [])
        self.assertTrue(redacted["redacted_text"])
        self.assertNotIn("foreign text", json.dumps(redacted))
        data = deepcopy(original)
        data[1][4].update(redacted)
        with self.assertRaises(evidence.EvidenceError):
            bind(data)

    def test_actual_observer_foreign_or_modified_callback_cannot_supply_continuation(self):
        case = self.continuation_fixture()
        callback, frames = case["continuation"], case["frames"]
        other_reader = type(frames.reader)(frames.handler)
        foreign_owner = other_reader.nextLine()
        copied_globals = types.FunctionType(callback.__code__, dict(callback.__globals__),
            callback.__name__, callback.__defaults__, callback.__closure__)
        changed_code = types.FunctionType(callback.__code__.replace(
            co_consts=callback.__code__.co_consts + ("changed callback content",)),
            callback.__globals__, callback.__name__, callback.__defaults__, callback.__closure__)
        unrelated = lambda: None
        for candidate, expected_role in (
            (foreign_owner, "selected_say_all_line"),
            (copied_globals, "unadmitted_callback"),
            (changed_code, "unadmitted_callback"),
            (unrelated, "unadmitted_callback"),
            (other_reader.stop, "selected_say_all_stop"),
        ):
            produced = case["record"]([case["commands"].CallbackCommand(candidate)])
            self.assertEqual(produced["commands"][0]["role"], expected_role)
            data = deepcopy(case["data"])
            data[1][4].update(produced)
            with self.subTest(role=expected_role), self.assertRaises(evidence.EvidenceError):
                bind(data)

    def test_empty_continuation_preserves_cancel_final_index_owner_and_gesture_guards(self):
        case = self.continuation_fixture()
        original = deepcopy(case["data"])
        changes = [
            lambda data: data[1][5].update(kind="cancel"),
            lambda data: data[1][5].update(index=8),
            lambda data: data[1][5].update(synth_token="45"),
            lambda data: data[1][5].update(is_current=False),
            lambda data: data[1][6].update(synth_token="45"),
            lambda data: data[1][3].update(indices=[]),
            lambda data: data[1][2]["execution"]["code_hashes"].update(next_line="f" * 64),
            lambda data: data[1][2]["execution"]["gesture"].update(vk_code=0x26),
            lambda data: data[3]["gesture_window"]["before_qpc"].update(ticks="9007199256740993"),
        ]
        for change in changes:
            data = deepcopy(original)
            change(data)
            with self.subTest(change=change), self.assertRaises(evidence.EvidenceError):
                bind(data)
        data = deepcopy(original)
        cancel = dict(kind="cancel", qpc=dict(ticks="9007199255340993", frequency="10000000"),
                      nvda_pid=111, target_pid=222)
        data[1].insert(5, cancel)
        resequence(data[1])
        with self.assertRaisesRegex(evidence.EvidenceError, "canceled"):
            bind(data)


if __name__ == "__main__":
    unittest.main()
