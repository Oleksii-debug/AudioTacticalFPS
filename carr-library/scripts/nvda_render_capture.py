"""Bind owned NVDA acceptance to one observed native render endpoint.

This is a test harness adapter, not an audio driver or NVDA synthesizer. The
receipt does not prove routing: actual WASAPI packets and passive NVDA settings
are retained separately. Physical hearing and audio process identity are not
established by endpoint loopback capture.
"""
from __future__ import annotations

from hashlib import sha256
import importlib.util
from pathlib import Path
import re
import sys


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def _identifier(value):
    require(type(value) is str and value
            and not any(ord(c) < 32 or c in '\x85\u2028\u2029' for c in value),
            "A native endpoint identity must be nonempty literal text without controls.")
    require(len(value.encode("utf-16-le", errors="strict")) <= 2048,
            "A native endpoint identity exceeds its bounded UTF-16 allowance.")
    return value


OWNED_SPEAKERS_POLICY = "owned-speakers-v1"


def receipt_endpoint(receipt):
    """Only an old Scream receipt without selection retains historical UDP."""
    if "render_capture" not in receipt:
        audio = receipt.get("audio_endpoint")
        require(not (type(audio) is dict and audio.get("preparation") ==
                     "ordinary_signed_vbcable_pack46_x64_driver"),
                "VBCABLE requires an explicit owned WASAPI render selection; UDP is unavailable.")
        return None
    selected = receipt["render_capture"]
    require(type(selected) is dict and set(selected) in (
                {"schema", "backend", "endpoint"},
                {"schema", "backend", "endpoint", "selection_policy"})
            and type(selected["schema"]) is int and selected["schema"] == 1
            and selected["backend"] == "wasapi-loopback",
            "A present render-capture selection must be the complete WASAPI contract.")
    audio = receipt.get("audio_endpoint")
    vbcable = type(audio) is dict and audio.get("preparation") == "ordinary_signed_vbcable_pack46_x64_driver"
    if "selection_policy" in selected:
        require(vbcable and type(selected["selection_policy"]) is str
                and selected["selection_policy"] == OWNED_SPEAKERS_POLICY,
                "A present native selection policy must be the exact admitted VBCABLE speaker policy.")
    else:
        require(not vbcable, "VBCABLE requires its explicit native speaker selection policy.")
    row = selected["endpoint"]
    require(type(row) is dict and set(row) == {"endpoint_id", "adapter_device_id",
            "adapter_instance_id", "state", "data_flow", "connector_count"},
            "The render endpoint must retain the complete native topology row.")
    for name in ("endpoint_id", "adapter_device_id", "adapter_instance_id"):
        _identifier(row[name])
    require(row["endpoint_id"] != "default" and type(row["state"]) is int
            and row["state"] == 1 and row["data_flow"] == "eRender"
            and type(row["connector_count"]) is int and row["connector_count"] == 1,
            "The selected endpoint must be one explicit active native render connector.")
    audio = receipt.get("audio_endpoint")
    devices = audio.get("device_ids") if type(audio) is dict else None
    require(type(devices) is list and len(devices) == 1
            and type(devices[0]) is str and row["adapter_instance_id"] == devices[0],
            "The selected render endpoint does not belong to the exact admitted adapter.")
    # Copies prevent a caller's mutable receipt from retargeting an admitted run.
    return dict(row)


def receipt_selection_policy(receipt):
    """Validate every present policy before any capture factory can select a route."""
    receipt_endpoint(receipt)
    selected = receipt.get("render_capture")
    return selected.get("selection_policy") if type(selected) is dict else None


def profile_audio_section(endpoint_id):
    """Write one ConfigObj string literally, without changing the global route.

    NVDA release-2026.3.2 config/configSpec.py defines audio.outputDevice as a
    string; nvwave.py passes it to native wasapi.cpp IMMDevice.GetDevice. The
    ConfigObj quote forms preserve backslashes, commas and comment characters.
    No escaping or endpoint-name conversion is performed.
    """
    if endpoint_id is None:
        return ""
    _identifier(endpoint_id)
    require(endpoint_id != "default", "WASAPI acceptance must not select a default device.")
    # NVDA's ConfigObj loader retains interpolation even for quoted strings.
    # Reject its recognized token instead of escaping or retargeting an opaque ID.
    require(re.search(r"%\([^)]*\)s", endpoint_id) is None,
            "The literal endpoint contains a ConfigObj interpolation token.")
    for quote in ('"', "'", '"""', "'''"):
        if quote not in endpoint_id:
            return "[audio]\noutputDevice = " + quote + endpoint_id + quote + "\n"
    raise AssertionError("The literal endpoint cannot be represented safely in this fresh profile.")


def _load_script(name):
    require(name in ("windows_render_endpoints", "windows_wasapi_capture"),
            "Only the exact source capture helpers may be loaded.")
    path = Path(__file__).resolve().with_name(name + ".py")
    module_name = "_resonance_owned_" + name
    spec = importlib.util.spec_from_file_location(module_name, path)
    require(spec is not None and spec.loader is not None, "A source capture helper is absent.")
    module = importlib.util.module_from_spec(spec)
    previous = sys.modules.get(module_name)
    sys.modules[module_name] = module  # dataclasses resolves its defining module.
    try:
        spec.loader.exec_module(module)
    except BaseException:
        if previous is None:
            sys.modules.pop(module_name, None)
        else:
            sys.modules[module_name] = previous
        raise
    require(Path(module.__file__).resolve() == path,
            "The native capture helper was loaded from a different source.")
    return module


class OwnedWasapiCapture:
    """Re-observe one owned adapter around actual bounded WASAPI capture."""

    def __init__(self, endpoint, path, *, selection_policy=None, observed_process_id=None):
        # The caller already validated the official runtime/driver receipt.
        # Reuse its complete endpoint contract rather than accept a loose ID.
        selected = dict(schema=1, backend="wasapi-loopback", endpoint=endpoint)
        audio = dict(device_ids=[endpoint.get("adapter_instance_id")])
        if selection_policy is not None:
            selected["selection_policy"] = selection_policy
            audio["preparation"] = "ordinary_signed_vbcable_pack46_x64_driver"
        checked = dict(render_capture=selected, audio_endpoint=audio)
        self.endpoint = receipt_endpoint(checked)
        self.selection_policy = receipt_selection_policy(checked)
        self.selection_observations = []
        require(observed_process_id is None or (type(observed_process_id) is int
                and 0 < observed_process_id <= 0xFFFFFFFF),
                "The observed process must be one positive native PID.")
        self.observed_process_id = observed_process_id
        self.path = Path(path)
        self.error = None
        self.before = self.after = None
        self.result = None
        self._capture = self._endpoints = None
        self._started = self._finished = False
        self.errors = []
        self.helper_sha256 = {}

    def _observe(self):
        if self.selection_policy is None:
            rows = self._endpoints.observe_endpoints(timeout=10.0)
            selected = self._endpoints.select_endpoint(rows, self.endpoint["adapter_instance_id"])
        else:
            try:
                observed = self._endpoints.observe_selected_endpoint(self.endpoint["adapter_instance_id"],
                    selection_policy=self.selection_policy, timeout=10.0)
            except BaseException as error:
                partial = getattr(error, "endpoint_selection_observation", None)
                if type(partial) is dict:
                    self.selection_observations.append(partial)
                raise
            require(type(observed) is dict and observed.get("selection_policy") == self.selection_policy
                    and type(observed.get("observation_passes")) is int
                    and observed["observation_passes"] == 2
                    and type(observed.get("selection_observations")) is list
                    and len(observed["selection_observations"]) == 2
                    and observed["selection_observations"][0] == observed["selection_observations"][1],
                    "The native speaker route did not retain two stable typed observations.")
            previous = self.selection_observations[0] if self.selection_observations else None
            self.selection_observations.append(observed)
            if previous is not None:
                require(observed["selection_observations"] == previous["selection_observations"],
                        "The typed owned speaker route changed during native capture.")
            rows = observed["endpoints"]
            require(observed.get("selected_endpoint") == self.endpoint,
                    "The explicit owned speaker route changed before or after capture.")
            selected = observed["selected_endpoint"]["endpoint_id"]
        require(selected == self.endpoint["endpoint_id"],
                "The owned adapter now selects a different native render endpoint.")
        matches = [row for row in rows if row.get("endpoint_id") == selected]
        require(len(matches) == 1 and matches[0] == self.endpoint,
                "The complete owned endpoint/adapter topology changed.")
        return dict(matches[0])

    def _problem(self, error, primary):
        if self.error is None:
            self.error = error
        self.errors.append(type(error).__name__ + ": " + str(error))
        if primary is not None and error is not primary:
            primary.add_note("Owned render capture also failed: " + str(error))
        return primary if primary is not None else error

    def __enter__(self):
        require(not self._started, "An owned render capture cannot be reused.")
        self._started = True
        try:
            self._endpoints = _load_script("windows_render_endpoints")
            native = _load_script("windows_wasapi_capture")
            self.helper_sha256 = {Path(module.__file__).name: sha256(Path(module.__file__).read_bytes()).hexdigest()
                                  for module in (self._endpoints, native)}
            self.helper_sha256[Path(__file__).name] = sha256(Path(__file__).read_bytes()).hexdigest()
            self.before = self._observe()
            diagnostics = ({} if self.observed_process_id is None else
                           {"observed_process_id": self.observed_process_id})
            self._capture = native.WasapiLoopbackCapture(self.endpoint["endpoint_id"], self.path,
                seconds=180.0, max_bytes=64 * 1024 * 1024, **diagnostics)
            self._capture.__enter__()
            return self
        except BaseException as primary:
            self._problem(primary, None)
            if self._capture is not None:
                self._finish(type(primary), primary, primary.__traceback__)
            raise

    def _finish(self, kind, primary, tb):
        pending = primary
        try:
            self._capture.__exit__(kind, primary, tb)
        except BaseException as error:
            pending = self._problem(error, pending)
        native_error = getattr(self._capture, "error", None)
        if isinstance(native_error, BaseException) and native_error is not self.error:
            pending = self._problem(native_error, pending)
        try:
            self.result = self._capture.evidence()
            require(type(self.result) is dict, "Actual capture did not return a complete record.")
            require(self.result.get("status") == "PASS"
                    and self.result.get("actual_native") == "WASAPI_CAPTURED"
                    and self.result.get("cleanup") == "OWNED_RESOURCES_CLOSED"
                    and self.result.get("ended_by") == "owner_stop"
                    and self.result.get("endpoint_id") == self.endpoint["endpoint_id"],
                    "The real selected-endpoint capture did not complete with owned cleanup.")
            require(type(self.result.get("signal_packets")) is int
                    and self.result["signal_packets"] >= 10
                    and type(self.result.get("nonzero_samples")) is int
                    and self.result["nonzero_samples"] > 0 and self.packet_count >= 10,
                    "The selected endpoint did not produce sufficient non-silent packet evidence.")
            size = self.result.get("wav_bytes")
            require(type(size) is int and 44 <= size <= 64 * 1024 * 1024 + 128
                    and self.path.is_file() and self.path.stat().st_size == size,
                    "The recorded native WAV file is absent or outside its size bound.")
            with self.path.open("rb") as stream:
                digest, remaining = sha256(), size
                while remaining:
                    block = stream.read(min(64 * 1024, remaining))
                    require(bool(block), "The recorded native WAV file was truncated.")
                    remaining -= len(block)
                    digest.update(block)
                require(not stream.read(1), "The recorded native WAV grew beyond its bound.")
            require(digest.hexdigest() == self.result.get("wav_sha256"),
                    "The actual native WAV bytes changed after capture.")
        except BaseException as error:
            pending = self._problem(error, pending)
        # A failure above must not skip the independent final topology check.
        try:
            self.after = self._observe()
        except BaseException as error:
            pending = self._problem(error, pending)
        self._finished = True
        if pending is not None and pending is not primary:
            raise pending

    def __exit__(self, kind, primary, tb):
        require(self._capture is not None and not self._finished,
                "The owned capture has no active native session.")
        self._finish(kind, primary, tb)
        return False

    @property
    def packet_count(self):
        packets = self.result.get("packets") if type(self.result) is dict else None
        return len(packets) if type(packets) is list else 0

    @property
    def nonzero_packets(self):
        packets = self.result.get("packets") if type(self.result) is dict else None
        return sum(type(row) is dict and type(row.get("nonzero_samples")) is int
                   and row["nonzero_samples"] > 0 for row in packets) if type(packets) is list else 0

    def evidence(self):
        # Preserve the native packet, negotiated format and per-packet hashes
        # verbatim; compatibility counters are derived from those actual rows.
        result = dict(self.result) if type(self.result) is dict else {}
        result.update(backend="wasapi-loopback", selected_endpoint=dict(self.endpoint),
            binding_before=self.before, binding_after=self.after,
            selection_policy=self.selection_policy,
            selection_observations=list(self.selection_observations),
            binding_status="PASS" if self._finished and self.error is None else "FAIL",
            source_helper_sha256=dict(self.helper_sha256), capture_errors=list(self.errors),
            capture_error=None if self.error is None else str(self.error),
            packet_count=self.packet_count, nonzero_packets=self.nonzero_packets,
            captured_bytes=result.get("audio_bytes", 0), physical_hearing="NOT_RUN",
            speaker_or_process_identity="NOT_ESTABLISHED")
        if not self._finished or self.error is not None:
            result["status"] = "FAIL"
        return result
