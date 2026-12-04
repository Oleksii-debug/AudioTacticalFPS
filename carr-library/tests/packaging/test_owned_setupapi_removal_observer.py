"""Finite inert receipts, exact byte sections and real temporary filesystem tests.

No Windows log/device/service/native command is used. Existing native/product/
command receipt validators remain real; only their already-tested source loader
and upstream preparation validator are inert dependency boundaries here.
"""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import base64
import importlib.util
import json
import os
from pathlib import Path, PureWindowsPath
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


observer = load("_owned_setupapi_observer_contract", ROOT / "scripts/observe_owned_setupapi_removal.py")
control = load("_owned_setupapi_current_control_contract", ROOT / "scripts/qualify_current_product_nvda.py")
support = load("_owned_setupapi_native_control_contract", ROOT / "scripts/qualify_process_script_binding_native.py")
diagnostic = load("_owned_setupapi_endpoint_contract", ROOT / "scripts/observe_owned_endpoint_cleanup.py")
DEVICE, OEM = r"ROOT\MEDIA\0042", "oem17.inf"
CONTROL = "c" * 40
AUTHORITY = dict(device_id=DEVICE, published_inf=OEM, service="VBAudioVACMME")
WINDOW = dict(local_start="2026/01/01 14:00:10.001", local_end="2026/01/01 14:00:49.999")


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        value = cls(2026, 1, 1, 12, 1, 0, tzinfo=timezone.utc)
        return value if tz is not None else value.replace(tzinfo=None)

    def astimezone(self, tz=None):
        return super().astimezone(timezone(timedelta(hours=2)) if tz is None else tz)


def section(title=None, body="     dvi: Remove complete; restart required.\r\n", *,
            start="2026/01/01 14:00:20.123", end="2026/01/01 14:00:21.456", legacy=False):
    title = "Device Uninstall (DiUninstallDevice) - " + DEVICE if title is None else title
    if legacy:
        return (">>>  [" + title + "]\r\n>>>  " + start + ": Section start\r\n" + body
                + "<<<  [" + end + ": Section end]\r\n<<<  [Exit Status(0x00000000)]\r\n")
    return (">>>  [" + title + "]\r\n>>>  Section start " + start + "\r\n" + body
            + "<<<  Section end " + end + "\r\n<<<  [Exit status: SUCCESS]\r\n")


def parse(raw, *, codec="latin-1", bom=0, offset=0, window=WINDOW):
    provenance = dict(encoding=codec, bom_bytes=bom, code_unit_bytes=2 if "16" in codec else 1,
                      tail_offset=offset, prefix_omitted=offset > 0)
    return observer.parse_sections(raw, provenance, AUTHORITY, window), provenance


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = value if type(value) is bytes else (json.dumps(value, indent=2) + "\n").encode()
    path.write_bytes(raw)
    return raw


def fixed_log(base, raw):
    root = base / "Windows"
    (root / "INF").mkdir(parents=True)
    root = root.resolve(strict=True)
    path = root / "INF" / "setupapi.dev.log"
    path.write_bytes(raw)
    return root, path


def query_record(mode, audio, prepared, report_raw, prepared_raw, audio_raw, driver, family):
    spec = diagnostic.query_spec(mode, audio, prepared, driver.reader, driver.HELPERS, "42", "1")
    executable = str(PureWindowsPath(r"C:\Windows") / "System32" / spec["executable"])
    request = dict(spec, executable=executable)
    request_raw = (json.dumps(request, indent=2) + "\n").encode()
    streams = dict(stdout=b"finite original system observation\r\n", stderr=b"")
    record = dict(schema="resonance-readonly-owned-endpoint-observation/1",
        status="COMPLETE_READ_ONLY_OBSERVATION", product=driver.PRODUCT, helpers=driver.HELPERS,
        control=CONTROL, run_id="42", run_attempt="1", endpoint_cleanup_authority="UNCHANGED",
        request=spec, attempts=1, family_settlement="SETTLED", owned_pid=123,
        settled_exit_code=0, exit_code=0, process_family_sources=list(family.records),
        original_cleanup_status=audio.get("cleanup"),
        system_executable=dict(path=executable, bytes=4096, sha256="a" * 64),
        request_file=dict(path=mode + ".request.json", **observer.digest(request_raw)),
        original_audio_file=dict(path=mode + ".audio.json", **observer.digest(audio_raw)))
    for key, raw in (("native_report", report_raw), ("original_preparation", prepared_raw),
                     ("original_audio", audio_raw)):
        record[key] = observer.digest(raw)
    for name, raw in streams.items():
        record[name + "_original"] = dict(path=mode + "." + name + ".bin", **observer.digest(raw))
        record[name] = dict(observed_total_bytes=len(raw), retained_bytes=len(raw),
                            sha256=sha256(raw).hexdigest(), complete=True)
        record[name + "_complete"] = True
    settled = control.require_readonly_settlement(record, request, request_raw, streams, spec,
        report_raw, prepared_raw, audio_raw, executable, driver.PRODUCT, driver.HELPERS, CONTROL,
        "42", "1", list(family.records))
    return record, settled, request_raw, streams


def admitted_fixture(base):
    evidence = base / "evidence"
    evidence.mkdir()
    evidence = evidence.resolve(strict=True)
    helper_identity = deepcopy(support.SOURCE)
    product_identity = dict(commit="1" * 40, tree="2" * 40, source_tree="3" * 40, bootstrap_tree="4" * 40)
    reader = SimpleNamespace(validate_runtime_receipt=Mock(), validate_audio_receipt=Mock())
    family = SimpleNamespace(records=[dict(path="finite-owner.py", bytes=12, sha256="a" * 64)])
    caller = SimpleNamespace(load_source=lambda name: reader if name == "windows_nvda_reader_smoke"
        else SimpleNamespace(owned_job_support=lambda: family))
    driver = SimpleNamespace(PRODUCT=product_identity, HELPERS=helper_identity, MAX_REPORT=8 * 1024 * 1024,
        CALLER_BLOB="b" * 40, load_exact=Mock(return_value=caller), reader=reader)
    owned = dict(AUTHORITY, package=dict(published_inf=OEM))
    audio = dict(status="PASS", preparation="ordinary_signed_vbcable_pack46_x64_driver",
        source_commit=helper_identity["commit"], run_id="42", run_attempt="1",
        work_directory=r"C:\work-42-1", windows_directory=r"C:\Windows",
        initial_state="ABSENT", install_started=True, ownership=owned,
        device_ids=[DEVICE], initial_device_ids=[r"ROOT\MEDIA\0001"],
        device_removal=None, package_removal=None)
    prepared = dict(audio_endpoint=deepcopy(audio), run_id="42", run_attempt="1")
    before_audio_raw = (json.dumps(audio, indent=2) + "\n").encode()
    audio.update(cleanup="FAIL", cleanup_error="Original ordinary cleanup refusal.")
    for name in ("device_removal", "package_removal"):
        audio[name] = dict(exit_code=0, owner=dict(owned_family_cleanup="SETTLED",
                                                  source_commit=helper_identity["commit"]))
    attempt = dict(schema=1, source=helper_identity, control=CONTROL, run_id="42", run_attempt="1",
                   nonce="a" * 32, caller_pid=42)
    report = dict(source_commit=helper_identity["commit"], product=product_identity, helpers=helper_identity,
        control=CONTROL, process_family_owner="FIRST_PARTY_JOB_LIST_AT_CREATE_PROCESS", owned_nvda_pid=456,
        nvda_shutdown=dict(owned_pid=456, owner="WINDOWS_JOB_PROCESS", retained_owner_settled=True,
            whole_family_settled=True, private_job_closed=True, original_leader_handle_closed=True,
            pending_native_member_handles=0),
        product_owner_lifetime=dict(schema=1, gui="SETTLED", desktop="SETTLED", reader="SETTLED"),
        current_product_reader=dict(gui_closed=True, desktop_window_closed=True, reader_window_closed=True,
            executors={name: dict(status="SETTLED", retained_until_stopped=True, live_threads=0)
                       for name in ("desktop", "reader")}))
    report_raw = write(evidence / "native/report.json", report)
    settled = support.family_receipt(report, attempt, report_raw)
    owners = control.product_settlement(report)
    write(evidence / "native-attempt.json", attempt)
    write(evidence / "family-settlement.json", settled)
    prepared_raw = write(evidence / "nvda-runtime.json", prepared)
    audio_raw = write(evidence / "nvda-audio.json", audio)
    query_values, query_settlements = {}, {}
    for mode, original_audio in (("device-relations", before_audio_raw), ("service-after-refusal", audio_raw)):
        value, query_settlement, request_raw, streams = query_record(mode, json.loads(original_audio),
            prepared, report_raw, prepared_raw, original_audio, driver, family)
        prefix = evidence / "readonly-endpoint" / mode
        write(Path(str(prefix) + ".audio.json"), original_audio)
        write(Path(str(prefix) + ".request.json"), request_raw)
        write(Path(str(prefix) + ".json"), value)
        for name, raw in streams.items():
            write(Path(str(prefix) + "." + name + ".bin"), raw)
        query_values[mode], query_settlements[mode] = value, query_settlement
    identity = dict(product=product_identity, helpers=helper_identity,
                    control=dict(commit=CONTROL, tree="d" * 40, source_tree="e" * 40, bootstrap_tree="f" * 40))
    common = dict(schema="resonance-current-product-nvda-qualification/1", control=CONTROL,
        product=product_identity, helpers=helper_identity, run_id="42", run_attempt="1",
        family_settlement=settled, product_owner_settlement=owners,
        identity_before=identity, identity_after=deepcopy(identity))
    write(evidence / "cleanup-readonly-admission.json", dict(common, phase="cleanup-readonly-admission",
        status="PASS", started_at_utc="2026-01-01T12:00:10.000100+00:00",
        readonly_family_settlement=query_settlements["device-relations"]))
    write(evidence / "service-after-refusal.json", dict(common, phase="service-after-refusal",
        status="COMPLETE_READ_ONLY_OBSERVATION", started_at_utc="2026-01-01T12:00:50.000900+00:00",
        readonly_observation=query_values["service-after-refusal"]))
    return evidence, driver


@contextmanager
def admitted_context():
    def loader(path, name, expected):
        if path != control.CONTROL / observer.DIAGNOSTIC_PATH or expected != observer.DIAGNOSTIC_BLOB:
            raise AssertionError("A different ownership validator was requested.")
        return diagnostic
    with patch.dict(os.environ, dict(GITHUB_RUN_ID="42", GITHUB_RUN_ATTEMPT="1")), \
            patch.object(observer, "datetime", Clock), patch.object(control, "load_file", side_effect=loader):
        yield


class SetupApiParserContracts(unittest.TestCase):
    def test_exact_device_and_oem_sections_retain_raw_hashes_offsets_and_restart_lines(self):
        first = section().encode()
        second = section("SetupUninstallOEMInf - " + OEM).encode()
        foreign = section("Device Remove - ROOT\\MEDIA\\0043", body="PRIVATE FOREIGN TRANSACTION\r\n").encode()
        raw = b"finite header\r\n" + first + foreign + second
        value, _ = parse(raw)
        self.assertEqual(value["status"], "COMPLETE_READ_ONLY_OBSERVATION")
        self.assertEqual(value["selected_sections"], 2)
        for item, expected in zip(value["sections"], (first, second)):
            self.assertEqual(base64.b64decode(item["raw_base64"]), expected)
            self.assertEqual(raw[item["offset"]:item["end_offset"]], expected)
            self.assertEqual(item["sha256"], sha256(expected).hexdigest())
            self.assertTrue(any("restart" in row["categories"] for row in item["notable_lines"]))
        self.assertNotIn("PRIVATE FOREIGN", json.dumps(value))
        self.assertEqual(value["all_log_coverage"], "NOT_CLAIMED")

    def test_body_mentions_installation_and_prefix_lookalikes_never_select_a_transaction(self):
        names = ["Device Install - " + DEVICE, "Device Remove - " + DEVICE + "0",
                 "Device Remove - X" + DEVICE, "SetupUninstallOEMInf - oem117.inf",
                 "SetupUninstallOEMInf - " + OEM + ".old", "Unrelated - " + DEVICE]
        raw = "".join(section(name, body="    dvi: " + DEVICE + " " + OEM + "\r\n") for name in names).encode()
        value, _ = parse(raw)
        self.assertEqual(value["status"], "UNOBSERVED_READ_ONLY_LOG")
        self.assertEqual(value["sections"], [])

    def test_same_identifiers_outside_original_cleanup_interval_are_not_adopted(self):
        raw = (section(start="2026/01/01 13:59:20.000", end="2026/01/01 13:59:21.000")
               + section(start="2026/01/01 14:01:20.000", end="2026/01/01 14:01:21.000")).encode()
        self.assertEqual(parse(raw)[0]["sections"], [])

    def test_documented_legacy_and_current_frames_are_complete_without_invented_success(self):
        value, _ = parse((section(legacy=True) + section().replace(
            "[Exit status: SUCCESS]", "[Exit status: FAILURE(0x0000001f)]")).encode())
        self.assertEqual([item["exit_status"] for item in value["sections"]],
                         ["0x00000000", "FAILURE(0x0000001f)"])
        value, _ = parse(section(legacy=True).replace("[Exit Status(0x00000000)]", "[Exit]").encode())
        self.assertEqual(value["sections"][0]["exit_status"], "NOT_LOGGED")

    def test_utf8_and_both_utf16_boms_preserve_original_byte_ranges(self):
        for codec, bom in (("utf-8", b"\xef\xbb\xbf"), ("utf-16-le", b"\xff\xfe"), ("utf-16-be", b"\xfe\xff")):
            with self.subTest(codec=codec):
                original = section(body="     dvi: Український diagnostic; reboot.\r\n").encode(codec)
                raw = bom + original
                value, _ = parse(raw, codec=codec, bom=len(bom))
                self.assertEqual(value["sections"][0]["offset"], len(bom))
                self.assertEqual(base64.b64decode(value["sections"][0]["raw_base64"]), original)

    def test_ansi_bytes_remain_lossless_without_claiming_a_code_page(self):
        raw = section(body="     dvi: byte \x80\xff restart\r\n").encode("latin-1")
        value, _ = parse(raw)
        self.assertEqual(base64.b64decode(value["sections"][0]["raw_base64"]), raw)

    def test_incomplete_or_unparseable_owned_sections_never_emit_partial_raw_sections(self):
        complete = section()
        cases = [complete.split("<<<")[0], complete.rsplit("<<<", 1)[0],
                 complete.rstrip("\r\n"), complete.replace(">>>  Section start", ">>>  Unknown start"),
                 complete.replace("[Exit status: SUCCESS]", "[Exit unexpected]"),
                 complete.replace("14:00:20.123", "29:00:20.123")]
        for raw in cases:
            with self.subTest(raw=raw[-90:]):
                value, _ = parse(raw.encode())
                self.assertEqual(value["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
                self.assertEqual(value["sections"], [])

    def test_nested_foreign_header_ends_a_partial_owned_section_without_logging_foreign_body(self):
        raw = (section().split("<<<")[0] + section("Device Remove - ROOT\\MEDIA\\1111",
                                                    body="SENSITIVE UNRELATED\r\n")).encode()
        value, _ = parse(raw)
        self.assertEqual(value["sections"], [])
        self.assertEqual(value["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
        self.assertNotIn("SENSITIVE", json.dumps(value))

    def test_section_size_limit_includes_the_final_footer_bytes(self):
        prefix = section(body="").encode()
        fill = observer.MAX_SECTION_BYTES - len(prefix)
        rows = (b" a\r\n" * ((fill - 2) // 4)) + b" " * ((fill - 2) % 4) + b"\r\n"
        raw = section(body=rows.decode()).encode()
        self.assertEqual(len(raw), observer.MAX_SECTION_BYTES)
        self.assertEqual(parse(raw)[0]["selected_sections"], 1)
        raw = raw.replace(b"<<<  [Exit status: SUCCESS]", b"<<<   [Exit status: SUCCESS]", 1)
        value, _ = parse(raw)
        self.assertEqual(value["selected_sections"], 0)
        self.assertIn("MATCHING_SECTION_SIZE_CAP", value["reasons"])

    def test_selected_count_and_total_raw_output_are_bounded_without_discarding_earlier_complete_sections(self):
        value, _ = parse(section().encode() * (observer.MAX_SECTIONS + 1))
        self.assertEqual(value["selected_sections"], observer.MAX_SECTIONS)
        self.assertIn("SELECTED_SECTION_OR_OUTPUT_CAP", value["reasons"])
        body = "    dvi: detail\r\n" * 1800
        raw = section(body=body).encode()
        self.assertLess(len(raw), observer.MAX_SECTION_BYTES)
        value, _ = parse(raw * 5)
        self.assertLessEqual(value["selected_bytes"], observer.MAX_SELECTED_BYTES)
        self.assertEqual(value["selected_sections"], observer.MAX_SELECTED_BYTES // len(raw))

    def test_tail_boundary_never_promotes_a_partial_first_line_and_retains_only_complete_following_sections(self):
        raw = b"suffix of earlier transaction\r\n" + section().encode()
        value, provenance = parse(raw, offset=173)
        self.assertEqual(value["selected_sections"], 1)
        self.assertEqual(value["sections"][0]["offset"], 173 + len(b"suffix of earlier transaction\r\n"))
        self.assertEqual(value["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
        self.assertGreater(provenance["discarded_leading_bytes"], 0)

    def test_invalid_wide_encoding_nul_and_line_count_limits_fail_without_widening_parser(self):
        cases = [(b"\0" + section().encode(), "latin-1"),
                 (b"\xff" + section().encode(), "utf-8"),
                 (b"x" * (observer.MAX_LINE_BYTES + 1) + b"\n", "latin-1"),
                 (b"\n" * (observer.MAX_LINES + 1), "latin-1")]
        for raw, codec in cases:
            with self.subTest(codec=codec, size=len(raw)), self.assertRaises(ValueError):
                parse(raw, codec=codec)

    def test_reversed_or_outside_end_timestamp_cannot_complete_a_matching_transaction(self):
        for end in ("2026/01/01 14:00:19.000", "2026/01/01 14:00:50.000", "2026/01/01 14:00:51.000",
                    "2026/99/01 14:00:21.000"):
            value, _ = parse(section(end=end).encode())
            self.assertEqual(value["sections"], [])
            self.assertEqual(value["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")

    def test_notable_index_cap_is_labelled_while_full_selected_raw_bytes_are_preserved(self):
        raw = section(body="    dvi: restart required\r\n" * (observer.MAX_NOTABLE_LINES + 1)).encode()
        value, _ = parse(raw)
        item = value["sections"][0]
        self.assertEqual(len(item["notable_lines"]), observer.MAX_NOTABLE_LINES)
        self.assertGreater(item["notable_line_count"], observer.MAX_NOTABLE_LINES)
        self.assertEqual(base64.b64decode(item["raw_base64"]), raw)
        self.assertEqual(value["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")


class SetupApiFilesystemContracts(unittest.TestCase):
    def test_actual_fixed_file_is_read_twice_with_exact_tail_hash_and_no_unbounded_read(self):
        with TemporaryDirectory() as tmp:
            raw = b"z" * (observer.MAX_TAIL_BYTES + 100)
            root, path = fixed_log(Path(tmp), raw)
            provenance = {}
            observed = observer._read_fixed_log(root, provenance)
            self.assertEqual(observed, raw[-observer.MAX_TAIL_BYTES:])
            self.assertEqual(provenance["tail_offset"], 100)
            self.assertEqual(provenance["tail"], observer.digest(observed))
            self.assertLessEqual(provenance["actual_read_bytes"], observer.MAX_READ_BYTES)
            self.assertEqual(provenance["before"], provenance["after"])
            self.assertTrue(provenance["stable_two_reads"])
            self.assertEqual(path.read_bytes(), raw)

    def test_absent_empty_and_nonregular_fixed_log_are_not_observed(self):
        with TemporaryDirectory() as tmp:
            root, path = fixed_log(Path(tmp), b"")
            with self.assertRaises(ValueError):
                observer._read_fixed_log(root, {})
            path.unlink()
            with self.assertRaises(FileNotFoundError):
                observer._read_fixed_log(root, {})
            path.mkdir()
            with self.assertRaises(ValueError):
                observer._read_fixed_log(root, {})

    def test_real_hardlink_and_reparse_attributes_are_rejected_before_open(self):
        with TemporaryDirectory() as tmp:
            root, path = fixed_log(Path(tmp), section().encode())
            alias = Path(tmp) / "alias"
            os.link(path, alias)
            with self.assertRaises(ValueError):
                observer._read_fixed_log(root, {})
            alias.unlink()
            info = path.lstat()
            fields = {name: getattr(info, name) for name in (
                "st_dev", "st_ino", "st_mode", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")}
            info = SimpleNamespace(**fields, st_file_attributes=0x400)
            original_lstat = Path.lstat
            def lstat(value):
                return info if value == path else original_lstat(value)
            with patch.object(Path, "lstat", lstat), self.assertRaises(ValueError):
                observer._read_fixed_log(root, {})

    def test_growing_log_is_incomplete_and_never_returned_as_stable(self):
        with TemporaryDirectory() as tmp:
            root, path = fixed_log(Path(tmp), section().encode())
            open_original = Path.open
            reads = []
            class Growing:
                def __init__(self, stream):
                    self.stream = stream
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    self.stream.close()
                def fileno(self):
                    return self.stream.fileno()
                def seek(self, *args):
                    return self.stream.seek(*args)
                def read(self, maximum):
                    reads.append(maximum)
                    value = self.stream.read(maximum)
                    if len(reads) == 2:
                        with open_original(path, "ab") as output:
                            output.write(b"later change\r\n")
                    return value
            def opened(value, *args, **kwargs):
                stream = open_original(value, *args, **kwargs)
                return Growing(stream) if value == path and args[0] == "rb" else stream
            with patch.object(Path, "open", opened), self.assertRaisesRegex(ValueError, "changed"):
                observer._read_fixed_log(root, {})
            self.assertEqual(len(reads), 2)
            self.assertTrue(all(type(value) is int and 0 < value <= observer.MAX_TAIL_BYTES + 1 for value in reads))

    def test_same_size_rewrite_with_restored_mtime_is_not_an_original_stable_snapshot(self):
        with TemporaryDirectory() as tmp:
            original = section().encode()
            root, path = fixed_log(Path(tmp), original)
            info = path.stat()
            opened_original = Path.open
            class Rewrite:
                def __init__(self, stream):
                    self.stream, self.count = stream, 0
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    self.stream.close()
                def fileno(self):
                    return self.stream.fileno()
                def seek(self, *args):
                    return self.stream.seek(*args)
                def read(self, maximum):
                    value = self.stream.read(maximum)
                    self.count += 1
                    if self.count == 2:
                        with opened_original(path, "wb") as output:
                            output.write(original.replace(b"restart", b"RESTART"))
                        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
                    return value
            def opened(value, *args, **kwargs):
                stream = opened_original(value, *args, **kwargs)
                return Rewrite(stream) if value == path and args[0] == "rb" else stream
            with patch.object(Path, "open", opened), self.assertRaisesRegex(ValueError, "changed"):
                observer._read_fixed_log(root, {})

    def test_replacement_before_open_is_rejected_before_reading_foreign_bytes(self):
        with TemporaryDirectory() as tmp:
            root, path = fixed_log(Path(tmp), section().encode())
            other = Path(tmp) / "replacement"
            other.write_bytes(b"FOREIGN")
            original_open = Path.open
            def opened(value, *args, **kwargs):
                if value == path and args[0] == "rb":
                    os.replace(other, path)
                return original_open(value, *args, **kwargs)
            with patch.object(Path, "open", opened), self.assertRaisesRegex(ValueError, "before"):
                observer._read_fixed_log(root, {})

    def test_reader_close_replacement_is_not_labelled_stable(self):
        with TemporaryDirectory() as tmp:
            root, path = fixed_log(Path(tmp), section().encode())
            other = Path(tmp) / "replacement"
            other.write_bytes(section().encode())
            original_open = Path.open
            class ReplaceOnClose:
                def __init__(self, stream):
                    self.stream = stream
                def __enter__(self):
                    return self.stream
                def __exit__(self, *args):
                    self.stream.close()
                    os.replace(other, path)
            def opened(value, *args, **kwargs):
                stream = original_open(value, *args, **kwargs)
                return ReplaceOnClose(stream) if value == path and args[0] == "rb" else stream
            with patch.object(Path, "open", opened), self.assertRaisesRegex(ValueError, "close"):
                observer._read_fixed_log(root, {})

    def test_odd_utf16_and_utf32_file_formats_remain_unparseable(self):
        for data in (b"\xff\xfeA", b"\xff\xfe\0\0something", b"\0\0\xfe\xffsomething"):
            with self.subTest(raw=data), TemporaryDirectory() as tmp:
                root, _ = fixed_log(Path(tmp), data)
                with self.assertRaises(ValueError):
                    observer._read_fixed_log(root, {})


class SetupApiAdmissionContracts(unittest.TestCase):
    def test_original_phase_window_is_rounded_inward_and_converted_to_the_same_host_local_offset(self):
        with patch.object(observer, "datetime", Clock):
            value = observer._window("2026-01-01T12:00:10.000100+00:00",
                                     "2026-01-01T12:00:50.000900+00:00")
        self.assertEqual(value["local_start"], WINDOW["local_start"])
        self.assertEqual(value["local_end"], WINDOW["local_end"])
        self.assertEqual(value["local_utc_offset_seconds"], 7200)
        with patch.object(observer, "datetime", Clock):
            aligned = observer._window("2026-01-01T12:00:10+00:00", "2026-01-01T12:00:50+00:00")
        self.assertEqual(aligned["local_start"], "2026/01/01 14:00:10.000")
        self.assertEqual(aligned["local_end"], "2026/01/01 14:00:49.999")

    def test_future_reversed_stale_or_non_utc_phase_intervals_are_refused(self):
        cases = [("2026-01-01T12:00:50.000000+00:00", "2026-01-01T12:00:10.000000+00:00"),
                 ("2026-01-01T12:01:10.000000+00:00", "2026-01-01T12:01:50.000000+00:00"),
                 ("2026-01-01T11:55:10.000000+00:00", "2026-01-01T12:00:50.000000+00:00"),
                 ("2026-01-01T12:00:10.000000+02:00", "2026-01-01T12:00:50.000000+00:00")]
        for first, last in cases:
            with self.subTest(first=first), patch.object(observer, "datetime", Clock), self.assertRaises(ValueError):
                observer._window(first, last)

    def test_clock_offset_transition_does_not_assign_a_log_transaction_to_this_attempt(self):
        class ChangedClock(Clock):
            def astimezone(self, tz=None):
                offset = 1 if self.second < 30 else 2
                return super().astimezone(timezone(timedelta(hours=offset)) if tz is None else tz)
        with patch.object(observer, "datetime", ChangedClock), self.assertRaisesRegex(ValueError, "offset"):
            observer._window("2026-01-01T12:00:10.000000+00:00", "2026-01-01T12:00:50.000000+00:00")

    def test_system_root_must_match_original_windows_directory_without_unc_relative_or_parent_paths(self):
        prepared = dict(audio_endpoint=dict(windows_directory=r"C:\Windows"))
        with patch.object(observer.os, "environ", {"SystemRoot": r"C:\Windows"}):
            self.assertEqual(observer._system_root_text(prepared), r"C:\Windows")
        for value in (r"C:\Other", r"\\server\Windows", r"C:Windows", r"C:\temp\..\Windows", "", "C:\\Windows\0x"):
            with self.subTest(value=value), patch.object(observer.os, "environ", {"SystemRoot": value}), self.assertRaises(ValueError):
                observer._system_root_text(prepared)

    def test_actual_settlement_validators_admit_both_original_queries_and_exact_owned_selectors(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            value, originals, _ = observer._admit(evidence, Path(tmp), CONTROL, driver, support, control)
            self.assertEqual(value["ownership"]["device_id"], DEVICE)
            self.assertEqual(value["ownership"]["published_inf"], OEM)
            self.assertEqual(set(value["command_family_settlement"]), {"device-relations", "service-after-refusal"})
            self.assertEqual(len(originals), 17)
            self.assertTrue(driver.reader.validate_runtime_receipt.called)
            self.assertTrue(driver.reader.validate_audio_receipt.called)
            self.assertEqual(value["original_cleanup_status"], "FAIL")

    def test_cleanup_identity_ownership_and_every_command_family_guard_precedes_system_log_read(self):
        mutations = [
            ("nvda-audio.json", lambda item: item.update(cleanup="PASS")),
            ("nvda-audio.json", lambda item: item.update(initial_state="PRESENT")),
            ("nvda-audio.json", lambda item: item.update(run_attempt="2")),
            ("nvda-audio.json", lambda item: item["device_removal"]["owner"].update(owned_family_cleanup="PENDING")),
            ("nvda-audio.json", lambda item: item["package_removal"]["owner"].update(owned_family_cleanup="PENDING")),
            ("nvda-audio.json", lambda item: item["ownership"].update(device_id=r"ROOT\MEDIA\0043")),
            ("nvda-runtime.json", lambda item: item["audio_endpoint"]["ownership"]["package"].update(published_inf="../oem17.inf")),
            ("native/report.json", lambda item: item["product_owner_lifetime"].update(reader="PENDING")),
            ("family-settlement.json", lambda item: item.update(status="PENDING")),
            ("readonly-endpoint/device-relations.json", lambda item: item.update(family_settlement="PENDING")),
            ("readonly-endpoint/service-after-refusal.json", lambda item: item.update(family_settlement="PENDING")),
            ("readonly-endpoint/service-after-refusal.json", lambda item: item["stdout_original"].update(sha256="f" * 64)),
            ("cleanup-readonly-admission.json", lambda item: item.update(status="FAIL")),
            ("cleanup-readonly-admission.json", lambda item: item["identity_after"]["control"].update(commit="e" * 40)),
            ("service-after-refusal.json", lambda item: item.update(run_id="43")),
            ("service-after-refusal.json", lambda item: item["readonly_observation"].update(owned_pid=999)),
        ]
        for path, mutate in mutations:
            with self.subTest(path=path), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                value = json.loads((evidence / path).read_bytes())
                mutate(value)
                write(evidence / path, value)
                with patch.object(observer, "_read_system_log") as read:
                    result = observer.observe(evidence, Path(tmp), Path(tmp), CONTROL, driver, support, control)
                self.assertEqual(result["status"], "UNOBSERVED_READ_ONLY_LOG")
                read.assert_not_called()

    def test_changed_validator_pin_is_refused_without_loading_an_alternative(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            with patch.object(control, "DIAGNOSTIC_BLOB", "f" * 40), patch.object(observer, "_read_system_log") as read:
                result = observer.observe(evidence, Path(tmp), Path(tmp), CONTROL, driver, support, control)
            self.assertEqual(result["status"], "UNOBSERVED_READ_ONLY_LOG")
            read.assert_not_called()

    def test_observe_keeps_original_cleanup_failure_and_only_publishes_selected_lossless_sections(self):
        with TemporaryDirectory() as tmp, admitted_context():
            base = Path(tmp)
            evidence, driver = admitted_fixture(base)
            original_audio = (evidence / "nvda-audio.json").read_bytes()
            raw = section().encode()
            root, path = fixed_log(base, raw)
            def read(prepared, provenance):
                return observer._read_fixed_log(root, provenance)
            with patch.object(observer, "_read_system_log", side_effect=read):
                result = observer.observe(evidence, base, base, CONTROL, driver, support, control)
            self.assertEqual(result["status"], "COMPLETE_READ_ONLY_OBSERVATION")
            self.assertEqual(result["original_cleanup_status"], "FAIL")
            self.assertFalse(result["original_cleanup_result_replaced"])
            self.assertTrue(result["original_receipts_rechecked"])
            self.assertEqual((evidence / "nvda-audio.json").read_bytes(), original_audio)
            self.assertEqual(path.read_bytes(), raw)
            saved = (evidence / observer.RESULT_PATH).read_bytes()
            self.assertEqual(json.loads(saved), result)
            self.assertLessEqual(len(saved), observer.MAX_RESULT_BYTES)
            self.assertEqual(base64.b64decode(result["sections"][0]["raw_base64"]), raw)

    def test_original_receipt_change_during_log_read_discards_sections_and_preserves_first_failure(self):
        with TemporaryDirectory() as tmp, admitted_context():
            base = Path(tmp)
            evidence, driver = admitted_fixture(base)
            root, _ = fixed_log(base, section().encode())
            def read(prepared, provenance):
                raw = observer._read_fixed_log(root, provenance)
                with (evidence / "readonly-endpoint/service-after-refusal.stdout.bin").open("ab") as stream:
                    stream.write(b"changed")
                return raw
            with patch.object(observer, "_read_system_log", side_effect=read):
                result = observer.observe(evidence, base, base, CONTROL, driver, support, control)
            self.assertEqual(result["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
            self.assertEqual(result["sections"], [])
            self.assertEqual(result["original_cleanup_status"], "FAIL")
            self.assertEqual(json.loads((evidence / "nvda-audio.json").read_bytes())["cleanup_error"],
                             "Original ordinary cleanup refusal.")

    def test_absent_fixed_log_is_unobserved_and_does_not_replace_original_cleanup_failure(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            with patch.object(observer, "_read_system_log", side_effect=FileNotFoundError(2, "absent")):
                result = observer.observe(evidence, Path(tmp), Path(tmp), CONTROL, driver, support, control)
            self.assertEqual(result["status"], "UNOBSERVED_READ_ONLY_LOG")
            self.assertEqual(result["original_cleanup_status"], "FAIL")
            self.assertEqual(result["sections"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
