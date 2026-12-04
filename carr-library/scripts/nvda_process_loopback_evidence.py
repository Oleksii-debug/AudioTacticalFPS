"""Pure contracts for an observed NVDA say-all/synth/process-PCM interval.

The native caller supplies the actual retained NVDA owner and its original
transcript/WAV. These functions do not invoke NVDA, read a microphone, alter a
route or infer spoken words from samples. A nonzero interval is machine evidence,
not semantic listening acceptance.
"""
from __future__ import annotations

from hashlib import sha256
import json
import marshal
from pathlib import PurePosixPath
import re
import struct
import types

MAX_EVENTS = 10000
MAX_STACK = 96
MAX_PCM = 16 * 1024 * 1024
MIN_SIGNAL_PACKETS = 10
SIGNAL_THRESHOLD = 0.00001
CODE_HASH_FORMAT = "cpython-marshal-v2"
RATE, ALIGN = 44100, 4
FORMAT = struct.pack("<HHIIHHH", 1, 2, RATE, RATE * ALIGN, ALIGN, 16, 0)
SCRIPT_STATUS = "OBSERVED_EXECUTING_SELECTED_SAY_ALL"
ORIGIN_SPEC = {
    "execute_script": ("scriptHandler", "executeScript"),
    "say_all_script": ("globalCommands", "GlobalCommands.script_sayAll"),
    "read_text": ("speech.sayAll", "_SayAllHandler.readText"),
    "next_line": ("speech.sayAll", "_TextReader.nextLine"),
    "manager_speak": ("speech.manager", "SpeechManager.speak"),
}
CONTROL_COMMANDS = frozenset({
    "speech.commands.IndexCommand", "speech.commands.LangChangeCommand",
    "speech.commands.PitchCommand", "speech.commands.RateCommand",
    "speech.commands.VolumeCommand", "speech.commands.CharacterModeCommand",
    "speech.commands.EndUtteranceCommand", "speech.commands.CallbackCommand",
    "speech.commands.ConfigProfileTriggerCommand",
})


class EvidenceError(ValueError):
    pass


def require(value, message):
    if not value:
        raise EvidenceError(message)


def unsigned(value, *, maximum=2**64 - 1):
    require(type(value) is int and 0 <= value <= maximum, "A native integer is absent or out of bounds.")
    return value


def decimal(value, *, maximum=2**63 - 1):
    require(type(value) is str and re.fullmatch(r"0|[1-9][0-9]{0,19}", value) is not None,
            "Preserve the original clock integer as a canonical decimal string.")
    result = int(value)
    require(result <= maximum, "The original native clock value exceeds its integer width.")
    return result


def qpc_bounds(clock):
    require(type(clock) is dict and set(clock) == {"ticks", "frequency"},
            "A raw QPC observation must retain ticks and frequency.")
    ticks = decimal(clock["ticks"])
    frequency = decimal(clock["frequency"], maximum=10**12)
    require(frequency > 0, "The actual QPC frequency must be positive.")
    numerator = ticks * 10000000
    lower, upper = numerator // frequency, (numerator + frequency - 1) // frequency
    require(upper < 2**64, "The converted QPC bound exceeds the packet timestamp width.")
    return lower, upper


def script_context(frame, *, execute_script, say_all_script, read_text, next_line,
                   manager_speak, gesture_type, command_instance, handler_instance, caret):
    """Observe actual code objects and live arguments without changing handlers.

    The native observer passes references imported from its pinned NVDA runtime.
    A fixture can exercise the same frame protocol, but cannot turn its result
    into an actual-native admission. No frame or gesture object is returned.
    """
    functions = dict(execute_script=execute_script, say_all_script=say_all_script,
                     read_text=read_text, next_line=next_line, manager_speak=manager_speak)
    require(all(type(value) is types.FunctionType for value in functions.values()),
            "The selected NVDA code references must be ordinary Python functions.")
    require(len({id(value.__code__) for value in functions.values()}) == len(functions),
            "The selected native code references overlap.")
    found, depth, current = {}, 0, frame
    try:
        while current is not None and depth < MAX_STACK:
            for name, function in functions.items():
                if current.f_code is function.__code__:
                    require(name not in found, "A selected native execution frame is duplicated.")
                    require(current.f_globals is function.__globals__,
                            "A selected code object executes with another global namespace.")
                    found[name] = (depth, current)
            current, depth = current.f_back, depth + 1
        require(current is None, "The bounded native execution stack was exhausted.")
        require(set(found) == set(functions), "This queued speech is not inside the selected say-all script.")
        positions = {name: row[0] for name, row in found.items()}
        require(positions["manager_speak"] < positions["next_line"] < positions["read_text"]
                < positions["say_all_script"] < positions["execute_script"],
                "The native say-all execution chain is not in the reviewed order.")
        execution = found["execute_script"][1].f_locals
        script = found["say_all_script"][1].f_locals
        reading = found["read_text"][1].f_locals
        line = found["next_line"][1].f_locals
        gesture = execution.get("gesture")
        bound = execution.get("script")
        require(type(gesture) is gesture_type and script.get("gesture") is gesture
                and getattr(bound, "__func__", None) is say_all_script
                and getattr(bound, "__self__", None) is command_instance
                and script.get("self") is command_instance,
                "The executing native keyboard gesture/script owner is not the selected one.")
        require(reading.get("self") is handler_instance
                and reading.get("cursor") is caret and reading.get("startedFromScript") is True,
                "Say-all was not started from the actual selected caret script.")
        reader = line.get("self")
        require(reader is not None and getattr(reader, "handler", None) is handler_instance,
                "The actual say-all reader belongs to another handler.")
        identifiers = tuple(getattr(gesture, "identifiers", ()))
        require(identifiers == ("kb(desktop):NVDA+downArrow", "kb:NVDA+downArrow")
                or tuple(str(item).casefold() for item in identifiers)
                == ("kb(desktop):nvda+downarrow", "kb:nvda+downarrow"),
                "The actual native gesture is not desktop NVDA+DownArrow.")
        require(getattr(gesture, "vkCode", None) == 0x28
                and getattr(gesture, "isModifier", None) is False,
                "The native gesture does not contain the requested DownArrow command.")
        # Format 2 serializes all code content without live reference-count or
        # string-interning tags. A nested callback can change those tags while
        # the exact selected code object and every constant remain unchanged.
        return dict(status=SCRIPT_STATUS, frame_depths=positions,
                    script="globalCommands.GlobalCommands.script_sayAll",
                    dispatch="scriptHandler.executeScript",
                    reader="speech.sayAll._TextReader.nextLine",
                    reader_token=str(id(reader)), started_from_script=True, cursor="CARET",
                    code_hash_format=CODE_HASH_FORMAT,
                    code_hashes={name: sha256(marshal.dumps(function.__code__, 2)).hexdigest()
                                 for name, function in functions.items()},
                    gesture=dict(identifiers=list(identifiers),
                        normalized_identifiers=[value.casefold() for value in identifiers],
                        type=gesture_type.__module__ + "." + gesture_type.__qualname__,
                        vk_code=0x28, is_modifier=False))
    finally:
        # Frame references would otherwise retain the active reader, GUI and stack.
        found.clear()
        current = frame = None


def text_parts(row):
    values = row.get("text")
    require(type(values) is list and len(values) <= 256
            and all(type(value) is str and len(value) <= 8192 and "\0" not in value for value in values)
            and sum(len(value) for value in values) <= 65536,
            "The original text sequence is absent or exceeds its bound.")
    return " ".join(" ".join(values).split())


def command_types(row):
    values = row.get("commands")
    require(type(values) is list and len(values) <= 512
            and all(type(value) is dict and type(value.get("type")) is str for value in values),
            "The original command sequence is absent or exceeds its bound.")
    return [value["type"] for value in values]


def control_only(row, reader_token, *, selected_line_callback=None):
    # A callback-only continuation is not another utterance. Admit only the
    # exact concrete callback already validated in the selected script queue.
    if (type(selected_line_callback) is dict
            and selected_line_callback.get("type") == "speech.commands.CallbackCommand"
            and selected_line_callback.get("role") == "selected_say_all_line"
            and selected_line_callback.get("owner_token") == reader_token
            and selected_line_callback.get("code_hash_format") == CODE_HASH_FORMAT
            and type(selected_line_callback.get("code_sha256")) is str
            and re.fullmatch(r"[0-9a-f]{64}", selected_line_callback["code_sha256"]) is not None
            and row.get("kind") == "queued"
            and type(row.get("text")) is list and row["text"] == []
            and row.get("redacted_text") is False
            and type(row.get("commands")) is list and len(row["commands"]) == 1
            and type(row["commands"][0]) is dict
            and row["commands"][0] == selected_line_callback):
        return True
    if text_parts(row) or row.get("redacted_text") is not False:
        return False
    if not all(value in CONTROL_COMMANDS for value in command_types(row)):
        return False
    for command in row["commands"]:
        if command["type"] == "speech.commands.CallbackCommand":
            if (command.get("role") != "selected_say_all_stop"
                    or command.get("owner_token") != reader_token):
                return False
    return True


def relative_name(value):
    require(type(value) is str and 0 < len(value) <= 1024 and "\0" not in value
            and "\\" not in value and ":" not in value,
            "A retained runtime member name is absent or indirect.")
    path = PurePosixPath(value)
    require(not path.is_absolute() and path.as_posix() == value
            and all(part not in ("", ".", "..") for part in path.parts),
            "A retained runtime member name is not canonical.")
    return value


def code_origins(value):
    require(type(value) is dict and set(value) == set(ORIGIN_SPEC),
            "The five concrete selected NVDA code origins are absent.")
    for name, (module, qualified) in ORIGIN_SPEC.items():
        row = value[name]
        require(type(row) is dict and row.get("module") == module
                and row.get("qualname") == qualified
                and row.get("code_hash_format") == CODE_HASH_FORMAT
                and type(row.get("code_sha256")) is str
                and re.fullmatch(r"[0-9a-f]{64}", row["code_sha256"]) is not None
                and all(type(row.get(key)) is str and 0 < len(row[key]) <= 32768
                        and "\0" not in row[key]
                        for key in ("module_file", "spec_origin", "code_file"))
                and type(row.get("origin_file")) is dict
                and type(row["origin_file"].get("sha256")) is str
                and re.fullmatch(r"[0-9a-f]{64}", row["origin_file"]["sha256"]) is not None
                and type(row["origin_file"].get("bytes")) is int
                and 0 < row["origin_file"]["bytes"] <= 128 * 1024 * 1024
                and type(row["origin_file"].get("relative_path")) is str,
                "A concrete selected NVDA code origin is incomplete or substituted.")
        relative_name(row["origin_file"]["relative_path"])
    return value


def native_sequence(events, nvda_pid, target_pid):
    require(type(events) is list and 2 <= len(events) <= MAX_EVENTS,
            "The original bounded native transcript is absent.")
    previous_ticks, frequency = -1, None
    for sequence, row in enumerate(events, 1):
        require(type(row) is dict and type(row.get("sequence")) is int
                and row["sequence"] == sequence and type(row.get("nvda_pid")) is int
                and row["nvda_pid"] == nvda_pid and type(row.get("target_pid")) is int
                and row["target_pid"] == target_pid,
                "The original native transcript has another owner or sequence.")
        require(row.get("kind") in {"ready", "focus", "queued", "synth", "index", "done",
                                    "cancel", "stopped", "observer_error"},
                "An original event has an unknown kind.")
        qpc_bounds(row.get("qpc"))
        ticks, current_frequency = decimal(row["qpc"]["ticks"]), decimal(row["qpc"]["frequency"])
        require(ticks >= previous_ticks and (frequency is None or frequency == current_frequency),
                "The recorded raw QPC ordering/frequency changed.")
        previous_ticks, frequency = ticks, current_frequency
        require(row["kind"] != "observer_error", "The passive native observer reported a failure.")
    require(events[0]["kind"] == "ready" and events[-1]["kind"] == "stopped"
            and events[-1].get("observer_errors") == [],
            "The original native observer did not start and close completely.")
    return frequency


def verify_original_pcm(capture, wav):
    """Re-read every actual PCM sample and packet hash from the original closed WAV."""
    require(type(wav) is bytes and len(wav) <= MAX_PCM + 1024,
            "The original bounded process WAV is absent.")
    require(type(capture) is dict and capture.get("status") == "PROCESS_AUDIO_CAPTURED"
            and capture.get("actual_native") == "EXECUTED"
            and capture.get("native_cleanup_complete") is True
            and capture.get("wav_finalized_and_closed") is True
            and capture.get("mode") == "INCLUDE_TARGET_PROCESS_TREE"
            and type(capture.get("mode_value")) is int and capture["mode_value"] == 0
            and type(capture.get("stream_flags")) is int and capture["stream_flags"] == 0x80060000,
            "The actual owned process-loopback source did not complete.")
    frames = unsigned(capture.get("frames"), maximum=MAX_PCM // ALIGN)
    audio_bytes = unsigned(capture.get("audio_bytes"), maximum=MAX_PCM)
    require(frames > 0 and audio_bytes == frames * ALIGN, "The original process WAV geometry differs.")
    header = (b"RIFF" + struct.pack("<I", 50 + audio_bytes) + b"WAVE"
              + b"fmt " + struct.pack("<I", len(FORMAT)) + FORMAT
              + b"fact" + struct.pack("<II", 4, frames)
              + b"data" + struct.pack("<I", audio_bytes))
    require(len(header) == 58 and wav[:58] == header and len(wav) == 58 + audio_bytes,
            "The original process WAV differs from the exact closed sample format.")
    require(type(capture.get("wav_bytes")) is int and capture["wav_bytes"] == len(wav)
            and capture.get("wav_sha256") == sha256(wav).hexdigest()
            and capture.get("audio_sha256") == sha256(wav[58:]).hexdigest(),
            "The original process WAV or complete payload hash changed.")
    fmt = capture.get("format", {})
    require(fmt == dict(kind="pcm", channels=2, sample_rate=RATE, container_bits=16, valid_bits=16,
                        block_align=ALIGN, channel_mask=0, waveformat_hex=FORMAT.hex(),
                        waveformat_sha256=sha256(FORMAT).hexdigest()),
            "The recorded fixed process format changed.")
    packets = capture.get("packets")
    require(type(packets) is list and 1 <= len(packets) <= 10000, "The complete original packets are absent.")
    offset, totals, previous_qpc = 58, dict(frames=0, nonzero=0, signal=0, silent=0, discontinuities=0, peak=0.0), -1
    observed = []
    for number, packet in enumerate(packets):
        require(type(packet) is dict, "An original packet is not an object.")
        count = unsigned(packet.get("frames"), maximum=MAX_PCM // ALIGN)
        flags = unsigned(packet.get("flags"), maximum=7)
        position, qpc = unsigned(packet.get("device_position")), unsigned(packet.get("qpc_100ns"))
        require(count > 0 and not flags & 4 and qpc >= previous_qpc,
                "A packet has invalid frame geometry or an unusable original QPC timestamp.")
        size = count * ALIGN
        raw = wav[offset:offset + size]
        require(len(raw) == size and packet.get("payload_sha256") == sha256(raw).hexdigest(),
                "An original packet payload hash or length differs.")
        nonzero, maximum = 0, 0
        for (sample,) in struct.iter_unpack("<h", raw):
            nonzero += sample != 0
            maximum = max(maximum, abs(sample))
        peak = maximum / 32768
        require((not flags & 2 or nonzero == 0)
                and type(packet.get("nonzero_samples")) is int
                and packet["nonzero_samples"] == nonzero
                and type(packet.get("peak_normalized")) in (int, float)
                and packet["peak_normalized"] == peak,
                "The original packet's actual sample accounting differs.")
        observed.append(dict(number=number, frames=count, flags=flags, device_position=position,
                             qpc_100ns=qpc, nonzero_samples=nonzero, peak_normalized=peak))
        totals["frames"] += count
        totals["nonzero"] += nonzero
        totals["signal"] += peak >= SIGNAL_THRESHOLD
        totals["silent"] += bool(flags & 2)
        totals["discontinuities"] += bool(flags & 1)
        totals["peak"] = max(totals["peak"], peak)
        offset += size
        previous_qpc = qpc
    require(offset == len(wav) and totals["frames"] == frames
            and type(capture.get("nonzero_samples")) is int and capture["nonzero_samples"] == totals["nonzero"]
            and type(capture.get("signal_packets")) is int and capture["signal_packets"] == totals["signal"]
            and type(capture.get("silent_packets")) is int and capture["silent_packets"] == totals["silent"]
            and type(capture.get("discontinuities")) is int and capture["discontinuities"] == totals["discontinuities"]
            and type(capture.get("timestamp_errors")) is int and capture["timestamp_errors"] == 0
            and type(capture.get("peak_normalized")) in (int, float)
            and capture["peak_normalized"] == totals["peak"],
            "The complete original process packet inventory or aggregate differs.")
    return observed



def observer_completion(value, events, nvda_pid, target_pid):
    """A stopped row alone cannot attest later close/termination success."""
    require(type(value) is dict
            and set(value) == {"record", "transcript", "session_nonce", "observer_path"},
            "The separate closed-observer completion evidence is absent.")
    record, raw = value["record"], value["transcript"]
    require(type(raw) is bytes and 0 < len(raw) <= 8 * 1024 * 1024 and raw.endswith(b"\n"),
            "The complete original observer transcript is absent.")
    require(type(record) is dict and set(record) == {
        "schema", "status", "nvda_pid", "target_pid", "session_nonce", "records",
        "transcript", "observer_path", "closed", "observer_errors"},
        "The completion witness shape differs.")
    require(type(record["schema"]) is int and record["schema"] == 1
            and record["status"] == "OBSERVER_OWNERS_CLOSED"
            and type(record["nvda_pid"]) is int and record["nvda_pid"] == nvda_pid
            and type(record["target_pid"]) is int and record["target_pid"] == target_pid
            and type(record["session_nonce"]) is str
            and re.fullmatch("[0-9a-f]{32}", record["session_nonce"]) is not None
            and record["session_nonce"] == value["session_nonce"]
            and type(record["observer_path"]) is str and record["observer_path"] == value["observer_path"]
            and type(record["records"]) is int and record["records"] == len(events)
            and record["observer_errors"] == [],
            "The closed-observer witness belongs to another process/session/source or failed owner.")
    require(type(record["closed"]) is dict
            and set(record["closed"]) == {"transcript", "runtime_readers", "base_plugin_termination"}
            and all(flag is True for flag in record["closed"].values()),
            "A required observer owner did not close successfully.")
    require(record["transcript"] == dict(bytes=len(raw), sha256=sha256(raw).hexdigest()),
            "The completion witness does not bind the complete original transcript.")
    def unique(pairs):
        result = {}
        for key, item in pairs:
            require(key not in result, "A complete original event duplicates a JSON key.")
            result[key] = item
        return result
    decoded = [json.loads(line.decode("ascii"), object_pairs_hook=unique,
        parse_constant=lambda item: (_ for _ in ()).throw(EvidenceError(item))) for line in raw.splitlines()]
    # JSON serialization retains bool versus integer distinctions that Python
    # container equality would otherwise collapse.
    require(json.dumps(decoded, ensure_ascii=True, allow_nan=False, sort_keys=True)
            == json.dumps(events, ensure_ascii=True, allow_nan=False, sort_keys=True),
            "The supplied event rows differ from the complete original transcript.")
    return dict(status=record["status"], transcript=dict(record["transcript"]),
                session_nonce=record["session_nonce"], records=record["records"])

def bind_interval(capture, events, wav, *, nvda_pid, target_pid, hwnd, source, marker,
                  after_sequence, expected_origins, gesture_window, completion):
    """Require actual script, queued nonce, synth/index/done, then interval PCM."""
    unsigned(nvda_pid, maximum=2**32 - 1)
    unsigned(target_pid, maximum=2**32 - 1)
    require(nvda_pid > 0 and target_pid > 0 and nvda_pid != target_pid
            and type(hwnd) is int and hwnd > 0 and type(after_sequence) is int and after_sequence >= 0,
            "The current owned native process/window/action boundary is absent.")
    require(type(source) is str and 1 <= len(source) <= 1024
            and type(marker) is str and len(marker.split()) == 8 and source.count(marker) == 1,
            "The fresh complete synthetic source/marker is invalid.")
    code_origins(expected_origins)
    closed_observer = observer_completion(completion, events, nvda_pid, target_pid)
    frequency = native_sequence(events, nvda_pid, target_pid)
    require(type(gesture_window) is dict and set(gesture_window) == {"before_qpc", "after_qpc"},
            "The original native keyboard dispatch QPC observations are absent.")
    for value in gesture_window.values():
        qpc_bounds(value)
        require(decimal(value["frequency"]) == frequency, "The actual caller/NVDA QPC frequencies differ.")
    gesture_before = decimal(gesture_window["before_qpc"]["ticks"])
    gesture_after = decimal(gesture_window["after_qpc"]["ticks"])
    require(gesture_before <= gesture_after, "The native keyboard dispatch clock reversed.")
    require(events[0].get("code_origins") == expected_origins
            and events[-1].get("code_origins") == expected_origins,
            "The concrete selected NVDA code origins changed.")
    target = capture.get("target", {})
    require(type(target.get("pid")) is int and target["pid"] == nvda_pid,
            "The captured process differs from the observed NVDA owner.")
    candidates = []
    for row in events:
        if row["sequence"] <= after_sequence or row["kind"] != "queued":
            continue
        witness = row.get("execution")
        if type(witness) is not dict or witness.get("status") != SCRIPT_STATUS:
            continue
        focus = row.get("focus", {})
        require(witness.get("script") == "globalCommands.GlobalCommands.script_sayAll"
                and witness.get("dispatch") == "scriptHandler.executeScript"
                and witness.get("reader") == "speech.sayAll._TextReader.nextLine"
                and witness.get("started_from_script") is True and witness.get("cursor") == "CARET"
                and witness.get("gesture", {}).get("type") == "keyboardHandler.KeyboardInputGesture"
                and type(witness["gesture"].get("vk_code")) is int
                and witness["gesture"]["vk_code"] == 0x28
                and witness["gesture"].get("is_modifier") is False
                and witness["gesture"].get("normalized_identifiers")
                    == ["kb(desktop):nvda+downarrow", "kb:nvda+downarrow"],
                "The observed actual selected script context differs.")
        positions = witness.get("frame_depths")
        require(type(positions) is dict and set(positions) == set(ORIGIN_SPEC)
                and all(type(value) is int and 0 <= value < MAX_STACK for value in positions.values())
                and positions["manager_speak"] < positions["next_line"] < positions["read_text"]
                    < positions["say_all_script"] < positions["execute_script"]
                and witness.get("code_hash_format") == CODE_HASH_FORMAT
                and witness.get("code_hashes") == {
                    name: value["code_sha256"] for name, value in expected_origins.items()}
                and type(witness.get("reader_token")) is str
                and re.fullmatch(r"[1-9][0-9]{0,19}", witness["reader_token"]) is not None,
                "The concrete actual selected execution frames/code changed.")
        require(type(focus.get("process_id")) is int and focus["process_id"] == target_pid
                and type(focus.get("hwnd")) is int and focus["hwnd"] == hwnd
                and focus.get("role") == "EDITABLETEXT"
                and type(focus.get("text_info")) is str
                and focus["text_info"].replace("\r\n", "\n") == source.replace("\r\n", "\n"),
                "The actual native edit source/window differs.")
        require(row.get("redacted_text") is False and text_parts(row).count(marker) == 1
                and not any("FocusLossCancellableSpeechCommand" in value for value in command_types(row)),
                "The source nonce is absent or belongs to cancellable focus speech.")
        require(all(value in CONTROL_COMMANDS for value in command_types(row)),
                "The selected queue includes an unadmitted audible command.")
        callbacks = [value for value in row["commands"]
                     if value["type"] == "speech.commands.CallbackCommand"]
        require(len(callbacks) == 1
                and callbacks[0].get("role") == "selected_say_all_line"
                and callbacks[0].get("owner_token") == witness["reader_token"]
                and callbacks[0].get("code_hash_format") == CODE_HASH_FORMAT
                and type(callbacks[0].get("code_sha256")) is str
                and re.fullmatch(r"[0-9a-f]{64}", callbacks[0]["code_sha256"]) is not None,
                "The selected original queue lacks its actual reader line callback.")
        candidates.append(row)
    require(len(candidates) == 1, "Require exactly one actual selected say-all queued nonce.")
    queued = candidates[0]
    selected_line_callback = next(value for value in queued["commands"]
                                  if value["type"] == "speech.commands.CallbackCommand")
    require(gesture_before <= decimal(queued["qpc"]["ticks"]) <= gesture_after + 10 * frequency,
            "The actual script queue is outside the requested keyboard action budget.")
    synths = [row for row in events if row["sequence"] > queued["sequence"]
              and row["kind"] == "synth" and text_parts(row).count(marker) == 1]
    require(len(synths) == 1, "Require one matching actual synthesizer sequence.")
    synth = synths[0]
    require(synth.get("synthesizer") == "espeak" and synth.get("is_current") is True
            and type(synth.get("synth_token")) is str
            and re.fullmatch(r"[1-9][0-9]{0,19}", synth["synth_token"]) is not None,
            "The original actual synthesizer differs.")
    indices = synth.get("indices")
    require(type(indices) is list and 1 <= len(indices) <= 512
            and all(type(value) is int and 0 < value <= 10000 for value in indices)
            and len(set(indices)) == len(indices)
            and [item.get("index") for item in synth.get("commands", [])
                 if item.get("type") == "speech.commands.IndexCommand"] == indices,
            "The actual synthesizer sequence has no unique indexes.")
    require(synth.get("redacted_text") is False and all(
        value in CONTROL_COMMANDS - {"speech.commands.CallbackCommand",
                                   "speech.commands.ConfigProfileTriggerCommand"}
        for value in command_types(synth)),
        "The selected synthesis sequence includes an unadmitted audible command.")
    reached = [row for row in events if row["sequence"] > synth["sequence"] and row["kind"] == "index"
               and row.get("index") == indices[-1] and row.get("synth_token") == synth["synth_token"]]
    require(len(reached) == 1 and reached[0].get("is_current") is True,
            "The matching actual final synthesis index was not observed once.")
    index = reached[0]
    done = next((row for row in events if row["sequence"] > index["sequence"] and row["kind"] == "done"
                 and row.get("synth_token") == synth["synth_token"]), None)
    require(done is not None and done.get("is_current") is True,
            "The actual same synthesizer did not report completion after its index.")
    intervening = []
    for row in events:
        if not queued["sequence"] < row["sequence"] < done["sequence"]:
            continue
        if row["kind"] == "cancel":
            raise EvidenceError("Speech was canceled before the bound interval completed.")
        if row["kind"] in ("queued", "synth") and row is not synth:
            require(control_only(row, queued["execution"]["reader_token"],
                                 selected_line_callback=selected_line_callback),
                    "Other text/phoneme/callback speech intervened in the bound interval.")
            intervening.append(row["sequence"])
    packets = verify_original_pcm(capture, wav)
    start_floor, start_ceil = qpc_bounds(synth["qpc"])
    end_floor, end_ceil = qpc_bounds(done["qpc"])
    require(end_floor > start_ceil, "The actual synthesis QPC interval is empty or reversed.")
    selected = []
    for packet in packets:
        # GetBuffer exposes integer 100ns QPC. Conservatively include one unit
        # on each side, and round the whole packet duration upwards.
        duration = (packet["frames"] * 10000000 + RATE - 1) // RATE
        if (packet["qpc_100ns"] - 1 >= start_ceil
                and packet["qpc_100ns"] + 1 + duration <= end_floor
                and packet["flags"] == 0
                and packet["nonzero_samples"] > 0
                and packet["peak_normalized"] >= SIGNAL_THRESHOLD):
            selected.append(packet["number"])
    require(len(selected) >= MIN_SIGNAL_PACKETS,
            "The actual script/synth interval lacks ten complete non-silent owned process packets.")
    return dict(status="SCRIPT_SYNTH_PCM_INTERVAL_OBSERVED", observer_completion=closed_observer,
        queued_sequence=queued["sequence"], synth_sequence=synth["sequence"],
        final_index_sequence=index["sequence"], done_sequence=done["sequence"],
        control_only_intervening_sequences=intervening,
        qpc_frequency=str(frequency), synth_start_raw=dict(synth["qpc"]), synth_done_raw=dict(done["qpc"]),
        interval_100ns_bounds=dict(start_floor=str(start_floor), start_ceil=str(start_ceil),
                                   end_floor=str(end_floor), end_ceil=str(end_ceil)),
        packet_rounding_allowance_100ns=1, host_monotonic_epoch_used=False,
        complete_signal_packet_numbers=selected,
        native_script_execution="OBSERVED", actual_synth_sequence="OBSERVED",
        process_pcm_interval="OBSERVED", acoustic_text_identity="NOT_ESTABLISHED",
        semantic_listening="NOT_RUN", physical_hearing="NOT_RUN",
        product_reader_acceptance="NOT_RUN")
