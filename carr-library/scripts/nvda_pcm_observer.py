"""Bounded, passive observation of the existing NVDA WASAPI feed boundary.

ABI reference: NVDA 4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42,
source/wasapi.py: wasPlay_feed(HANDLE, c_char_p, c_uint, POINTER(c_uint)).
Its nvwave.WavePlayer.feed catches native OSError. Its native feed can also
return S_OK after Stop, without sending all remaining frames. Neither a return
nor a nonzero input prefix establishes rendering, audibility, or acceptance.

Only an already-owned eSpeak profile should construct NativeFeedObserver(nvwave.wasapi,
lambda: getattr(getattr(_espeak, "player", None), "_player", None),
on_summary=its_existing_diagnostic_sink), install it, and later explicitly call
emit_summary() and uninstall() in its own cleanup. Resolve the CURRENT eSpeak
handle on each admitted call. The resolver must be a short, read-only lookup.
Install and uninstall on the plugin's hook-management thread. No summary callback or
logging runs automatically on the feed thread; no route or volume is changed.
This module imports no NVDA modules and opens no audio. It must not activate
eSpeak in silence/text modes. A snapshot fits the existing ready/stopped
diagnostic payload or a separate diagnostic file, without per-call logging.
Take a ready baseline before the scenario and retain the closing snapshot;
startup observations are not evidence for a later capture window. If needed,
use the still-finite max_total_bytes=1024*1024 and max_calls=4096 for the owned
scenario. The four aggregate perf_counter_ns bounds describe prefix-read times,
not rendering times. On CPython 3.10+ Windows this clock uses system-wide QPC;
compare only after the existing capture's QPC units are converted to the same
clock domain. Do not mix it with the outer CPython 3.11 monotonic_ns clock,
which uses GetTickCount64 on Windows. Bounds
are not an event history, and missing timestamps or exhausted quotas remain
explicit. No timing bound or baseline delta is itself audio acceptance.

Only the pinned four-positional-argument shape is sampled. A valid live buffer
of at least the sampled size is a prerequisite of that ABI: this helper cannot
validate arbitrary foreign addresses. Rejected types, invalid uint32 sizes,
null buffers and exhausted quotas are never dereferenced. A temporary bounded
binary prefix is read BEFORE the original call and discarded immediately;
addresses, full PCM, speech text, returns and exceptions are never retained.
All snapshots have fixed keys and bounded scalar values. An all-zero PREFIX
does not establish silence in the unobserved remainder. This is diagnostic
only, not a release gate or an alternative to native audio acceptance.
"""

from __future__ import annotations

import ctypes
import threading
import time
from types import ModuleType
from typing import Callable


NVDA_ABI_REVISION = "4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42"
MAX_PREFIX_BYTES = 16 * 1024
MAX_TOTAL_BYTES = 1024 * 1024
MAX_CALLS = 4096
MAX_REPORTS = 64
MAX_SNAPSHOT_BYTES = 4096
_MAX_COUNTER = (1 << 63) - 1
_MAX_ERRORS = MAX_CALLS + MAX_REPORTS
_MAX_HANDLE = (1 << (ctypes.sizeof(ctypes.c_void_p) * 8)) - 1
_MAX_SIZE = (1 << 32) - 1


def _handle_value(value: object) -> int | None:
    if type(value) is ctypes.c_void_p:
        value = value.value
    if type(value) is int and 0 < value <= _MAX_HANDLE:
        return value
    return None


class NativeFeedObserver:
    """Own one reversible hook; keep only bounded aggregate diagnostics.

    snapshot() returns a fresh, fixed-size dictionary without emitting it.
    emit_summary() invokes the optional sink at most max_reports times, even
    when that sink raises. Call it from an existing diagnostic timer/cleanup,
    not from a synth callback. Creating a new observer starts a new budget.
    """

    def __init__(
        self,
        wasapi: ModuleType,
        current_handle: Callable[[], object],
        *,
        on_summary: Callable[[dict[str, object]], object] | None = None,
        max_prefix_bytes: int = 4096,
        max_total_bytes: int = 64 * 1024,
        max_calls: int = 256,
        max_reports: int = 8,
    ) -> None:
        if type(wasapi) is not ModuleType or not callable(current_handle):
            raise TypeError("A wasapi module and current-handle resolver are required")
        if on_summary is not None and not callable(on_summary):
            raise TypeError("The summary sink must be callable or None")
        limits = {
            "prefix_bytes": (max_prefix_bytes, MAX_PREFIX_BYTES),
            "total_bytes": (max_total_bytes, MAX_TOTAL_BYTES),
            "calls": (max_calls, MAX_CALLS),
            "reports": (max_reports, MAX_REPORTS),
        }
        for name, (value, ceiling) in limits.items():
            if type(value) is not int or not 0 <= value <= ceiling:
                raise ValueError(f"Invalid {name} observation limit")
        self._limits = {name: pair[0] for name, pair in limits.items()}
        self._namespace = vars(wasapi)
        original = self._namespace.get("wasPlay_feed")
        if not callable(original):
            raise TypeError("wasapi.wasPlay_feed must already be callable")
        self._original = original
        self._resolve = current_handle
        self._sink = on_summary
        self._lock = threading.Lock()
        self._retired = False
        self._install_conflict = False
        self._counts = dict.fromkeys(
            (
                "observed_calls", "native_returned_calls", "native_raised_calls",
                "in_flight_calls", "declared_size_bytes", "zero_size_calls",
                "null_data_calls", "invalid_size_calls", "unsupported_data_calls",
                "prefix_reserved_bytes", "prefix_observed_bytes",
                "nonzero_prefix_bytes", "nonzero_prefix_calls",
                "all_zero_observed_prefix_calls", "truncated_prefix_calls",
                "prefix_timestamp_missing_calls",
                "native_elapsed_ns", "native_max_elapsed_ns", "observer_errors",
                "report_attempts",
            ),
            0,
        )
        self._times = dict.fromkeys(
            (
                "first_prefix_perf_counter_ns", "last_prefix_perf_counter_ns",
                "first_nonzero_prefix_perf_counter_ns", "last_nonzero_prefix_perf_counter_ns",
            ),
            None,
        )

        def observed_feed(*args: object, **kwargs: object) -> object:
            tracked = False
            started = None
            try:
                tracked = self._start(args, kwargs)
                if tracked:
                    self._observe_prefix(args[1], args[2])
            except BaseException:
                self._note_error()
            if tracked:
                started = self._timestamp()
            try:
                result = original(*args, **kwargs)
            except BaseException:
                self._finish_safely(tracked, started, raised=True)
                raise
            self._finish_safely(tracked, started, raised=False)
            return result

        self._wrapper = observed_feed

    def install(self) -> bool:
        """Install only over the captured original; never replace a newer hook."""
        with self._lock:
            if self._retired:
                return False
            current = self._namespace.get("wasPlay_feed")
            if current is self._wrapper:
                return True
            if current is not self._original:
                self._install_conflict = True
                return False
            self._namespace["wasPlay_feed"] = self._wrapper
            return True

    def uninstall(self) -> bool:
        """Retire observation, restoring the original only while we own the slot."""
        with self._lock:
            self._retired = True
            if self._namespace.get("wasPlay_feed") is not self._wrapper:
                return False
            self._namespace["wasPlay_feed"] = self._original
            return True

    def _note_error(self) -> None:
        try:
            with self._lock:
                self._counts["observer_errors"] = min(
                    _MAX_ERRORS, self._counts["observer_errors"] + 1,
                )
        except BaseException:
            pass  # A diagnostic error must not replace the original outcome.

    def _timestamp(self) -> int | None:
        try:
            return min(_MAX_COUNTER, max(0, time.perf_counter_ns()))
        except BaseException:
            self._note_error()
            return None

    def _start(self, args: tuple[object, ...], kwargs: dict[str, object]) -> bool:
        if kwargs or len(args) != 4:
            return False
        with self._lock:
            if (self._retired or self._counts["observed_calls"] >= self._limits["calls"]
                    or self._counts["observer_errors"] >= _MAX_ERRORS):
                return False
        supplied_handle = _handle_value(args[0])
        if supplied_handle is None or supplied_handle != _handle_value(self._resolve()):
            return False
        with self._lock:
            if self._retired or self._counts["observed_calls"] >= self._limits["calls"]:
                return False
            self._counts["observed_calls"] += 1
            self._counts["in_flight_calls"] += 1
        return True

    def _observe_prefix(self, data: object, size: object) -> None:
        if type(size) is ctypes.c_uint:
            size = size.value
        with self._lock:
            if type(size) is not int or not 0 <= size <= _MAX_SIZE:
                self._counts["invalid_size_calls"] += 1
                return
            self._counts["declared_size_bytes"] += size
            if size == 0:
                self._counts["zero_size_calls"] += 1
                return
            if data is not None and type(data) not in (ctypes.c_char_p, ctypes.c_void_p):
                self._counts["unsupported_data_calls"] += 1
                return
            address = ctypes.cast(data, ctypes.c_void_p).value if data is not None else None
            if not address:
                self._counts["null_data_calls"] += 1
                return
            count = min(
                size, self._limits["prefix_bytes"],
                self._limits["total_bytes"] - self._counts["prefix_reserved_bytes"],
            )
            self._counts["truncated_prefix_calls"] += int(count < size)
            self._counts["prefix_reserved_bytes"] += count
        if count == 0:
            return
        # _timestamp may record an error using our lock; never call it while
        # holding that lock. The sample time is immediately before the read.
        observed_at = self._timestamp()
        # Never use c_char_p.value: PCM contains embedded NUL bytes.
        prefix = ctypes.string_at(address, count)
        nonzero = sum(byte != 0 for byte in prefix)
        del prefix
        with self._lock:
            self._counts["prefix_observed_bytes"] += count
            self._counts["nonzero_prefix_bytes"] += nonzero
            self._counts["nonzero_prefix_calls"] += int(nonzero != 0)
            self._counts["all_zero_observed_prefix_calls"] += int(nonzero == 0)
            if observed_at is None:
                self._counts["prefix_timestamp_missing_calls"] += 1
            else:
                families = ("prefix", "nonzero_prefix") if nonzero else ("prefix",)
                for family in families:
                    first = f"first_{family}_perf_counter_ns"
                    last = f"last_{family}_perf_counter_ns"
                    if self._times[first] is None or observed_at < self._times[first]:
                        self._times[first] = observed_at
                    if self._times[last] is None or observed_at > self._times[last]:
                        self._times[last] = observed_at

    def _finish_safely(self, tracked: bool, started: int | None, *, raised: bool) -> None:
        if not tracked:
            return
        try:
            ended = self._timestamp()
            with self._lock:
                self._counts["in_flight_calls"] -= 1
                key = "native_raised_calls" if raised else "native_returned_calls"
                self._counts[key] += 1
                if started is not None and ended is not None:
                    elapsed = max(0, ended - started)
                    self._counts["native_elapsed_ns"] = min(
                        _MAX_COUNTER, self._counts["native_elapsed_ns"] + elapsed,
                    )
                    self._counts["native_max_elapsed_ns"] = max(
                        self._counts["native_max_elapsed_ns"], elapsed,
                    )
        except BaseException:
            self._note_error()

    def snapshot(self) -> dict[str, object]:
        """Return aggregates, not PCM, pointers, exception text or playback claims."""
        with self._lock:
            return {
                "schema": 1,
                "kind": "nvda_native_feed_prefix",
                "clock": "time.perf_counter_ns",
                "abi_reference_revision": NVDA_ABI_REVISION,
                "render_audio_acceptance": "NOT_ESTABLISHED",
                "zero_prefix_proves_full_silence": False,
                "hook_owned": self._namespace.get("wasPlay_feed") is self._wrapper,
                "retired": self._retired,
                "install_conflict": self._install_conflict,
                "limits": dict(self._limits),
                "call_budget_exhausted": self._counts["observed_calls"] >= self._limits["calls"],
                "byte_budget_exhausted": self._counts["prefix_reserved_bytes"] >= self._limits["total_bytes"],
                **self._counts,
                **self._times,
            }

    def emit_summary(self) -> bool:
        """Explicit, bounded reporting; a failing sink consumes its attempt."""
        with self._lock:
            if self._sink is None or self._counts["report_attempts"] >= self._limits["reports"]:
                return False
            self._counts["report_attempts"] += 1
        try:
            self._sink(self.snapshot())
        except BaseException:
            self._note_error()
            return False
        return True
