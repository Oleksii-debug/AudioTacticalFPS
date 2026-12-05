"""Finite source contracts for the ephemeral public base18 Hy3 carrier.

No compiler, installer, model, network listener, native API or received archive
member is executed. Small local fixtures exercise the same byte readers,
HTTPResponse, ZIP reader, source recipe and ownership boundaries. Synthetic
admission records here are test inputs, never actual source or native evidence.
"""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import http.client
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import sys
import types
import urllib.error
import urllib.request
from uuid import uuid4
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/prepare_hymt3_integration_carrier.py"
INPUTS = ROOT / "scripts/hymt3_integration_carrier_inputs.json"


@pytest.fixture
def carrier():
    name = "_test_hy3_carrier_" + uuid4().hex
    assert name not in sys.modules
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    try:
        spec.loader.exec_module(value)
        yield value
    finally:
        assert sys.modules.get(name) is value
        del sys.modules[name]


def fixed_plan(carrier):
    return carrier.inputs(INPUTS)


def admitted_fixture(carrier):
    plan = deepcopy(fixed_plan(carrier))
    pin = plan["source_gate"]
    pin.update(status="ROOT_ACCEPTED", proof_commit="1" * 40,
               proof_tree="2" * 40, run_id=17, run_attempt=1)
    receipt = dict(schema="resonance-current-prebuild-source-admission/1",
        status="PASS", source_commit=carrier.PRODUCT, source_tree=carrier.TREE,
        control_commit=pin["control"], run_id=17, run_attempt=1,
        proof_commit=pin["proof_commit"],
        source_scope="DECLARED_380_MODULE_COMPOSITION",
        complete_repository_scope=False,
        original_totals={
            "linux": dict(modules=343, passed=1000, failed=0, skipped=4),
            "windows": dict(modules=377, passed=1200, failed=0, skipped=15)})
    raw = carrier.encoded(receipt)
    pin.update(admission_bytes=len(raw), admission_sha256=sha256(raw).hexdigest())
    return plan, raw


def command_record(path, raw=b"{}\n", *, code=0, settled=True, pid=171):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return dict(returncode=code, owned_family_settled=settled, owned_pid=pid,
                stdout=dict(path=str(path), bytes=len(raw),
                            sha256=sha256(raw).hexdigest()))


class DelegatingFile:
    def __init__(self, actual, *, read_error=None, close_error=None,
                 on_read=None, on_close=None, write_error=None):
        self.actual = actual
        self.read_error, self.close_error = read_error, close_error
        self.on_read, self.on_close = on_read, on_close
        self.write_error = write_error
        self.close_calls = 0

    def __getattr__(self, name):
        return getattr(self.actual, name)

    def read(self, size=-1):
        if self.read_error is not None:
            raise self.read_error
        value = self.actual.read(size)
        if self.on_read is not None:
            self.on_read(value)
        return value

    def write(self, value):
        if self.write_error is not None:
            raise self.write_error
        return self.actual.write(value)

    def close(self):
        self.close_calls += 1
        self.actual.close()
        if self.on_close is not None:
            self.on_close()
        if self.close_error is not None:
            raise self.close_error


def opened_wrapper(monkeypatch, path, mode, **kwargs):
    actual_open = Path.open
    captured = []
    expected_mode = mode

    def replacement(selected, mode="r", *args, **options):
        value = actual_open(selected, mode, *args, **options)
        if Path(selected) == path and mode == expected_mode:
            value = DelegatingFile(value, **kwargs)
            captured.append(value)
        return value

    monkeypatch.setattr(Path, "open", replacement)
    return captured


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class MemorySocket:
    """The real HTTPResponse receives a finite file, never an opened socket."""
    def __init__(self, wire):
        self.closed = False
        self.timeouts = []
        self.on_read = None
        self.on_close = None
        self.read_error = None
        self.close_error = None
        self.stream = MemoryHTTPFile(wire, self)

    def makefile(self, mode):
        assert mode == "rb"
        return self.stream

    def settimeout(self, value):
        if self.closed:
            raise OSError(9, "A closed finite transport must not be touched")
        self.timeouts.append(value)


class MemoryHTTPFile(io.BytesIO):
    def __init__(self, raw, sock):
        super().__init__(raw)
        self.raw = types.SimpleNamespace(_sock=sock)
        self.sock = sock
        self.close_calls = 0

    def read1(self, maximum=-1):
        if self.sock.read_error is not None:
            raise self.sock.read_error
        value = super().read(maximum)
        if self.sock.on_read is not None:
            self.sock.on_read(value)
        return value

    def close(self):
        self.close_calls += 1
        self.sock.closed = True
        super().close()
        if self.sock.on_close is not None:
            self.sock.on_close()
        if self.sock.close_error is not None:
            raise self.sock.close_error


class Opener:
    def __init__(self, response=None, error=None):
        self.response, self.error = response, error
        self.calls = []

    def open(self, request, timeout):
        self.calls.append((request, timeout))
        if self.error is not None:
            raise self.error
        return self.response


def http_fixture(body=b"finite archive", *, length=None, headers=()):
    length = len(body) if length is None else length
    rows = [b"HTTP/1.1 200 OK",
            b"Content-Length: " + str(length).encode("ascii"),
            *[row.encode("ascii") for row in headers]]
    sock = MemorySocket(b"\r\n".join(rows) + b"\r\n\r\n" + body)
    response = http.client.HTTPResponse(sock)
    response.begin()
    return response, sock


def input_row(body, *, cap=None, exact=True):
    result = dict(url="https://github.com/fixed/public/releases/download/v1/input.zip",
                  sha256=sha256(body).hexdigest(),
                  maximum_bytes=len(body) if cap is None else cap)
    if exact:
        result["bytes"] = len(body)
    return result


def make_zip(path, entries, *, compression=zipfile.ZIP_STORED):
    with zipfile.ZipFile(path, "w", compression=compression) as archive:
        for name, body in entries:
            archive.writestr(name, body)
    raw = path.read_bytes()
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest(),
                maximum_entries=100, maximum_expanded_bytes=1024 * 1024,
                top_directory="zig-x86_64-windows-0.14.1")


def test_real_input_map_is_complete_without_native_acceptance(carrier):
    plan = fixed_plan(carrier)
    assert plan["scope"] == "PORTABLE_INSTALLED_BASE18_HY3_ONLY"
    assert len(plan["payloads"]) == 591
    assert sum(row["required_runtime"] is True for row in plan["payloads"]) == 500
    assert plan["expected_dependencies"] == 18
    assert plan["new_hymt3_original_files"] == 19
    assert len(plan["fixed_source_files"]) == 16
    assert plan["source_gate"]["status"] in {"UNBOUND", "ROOT_ACCEPTED"}
    if plan["source_gate"]["status"] == "UNBOUND":
        assert plan["source_gate"]["proof_commit"] == "UNBOUND"
    else:
        assert len(plan["source_gate"]["proof_commit"]) == 40
    assert plan["model_inference"] == "NOT_RUN"
    assert plan["binary_retention"] == "EPHEMERAL_RUNNER_ONLY_NO_LOG_OR_ARTIFACT_BYTES"
    assert plan["physical_entry_authority"]["hardcoded_source_runtime_entry_used"] is False
    assert set(plan["physical_entry_authority"]["uses"]) == {
        "runtime_snapshot", "parse_source_configuration", "require_source_environment",
        "require_no_source_shadow", "current_process_image", "require_process_image"}
    assert carrier.git_blob(INPUTS.read_bytes()) == carrier.INPUT_BLOB


def test_unbound_prepare_refuses_before_paths_process_or_package_tools(carrier, tmp_path, monkeypatch):
    touched = []

    def forbidden(*args, **kwargs):
        touched.append((args, kwargs))
        raise AssertionError("UNBOUND must stop before this boundary")

    plan = fixed_plan(carrier)
    plan["source_gate"]["status"] = "UNBOUND"
    path = tmp_path / "unbound-input.json"
    raw = carrier.encoded(plan)
    path.write_bytes(raw)
    monkeypatch.setattr(carrier, "INPUT_BLOB", carrier.git_blob(raw))
    monkeypatch.setattr(carrier, "directory", forbidden)
    monkeypatch.setattr(carrier, "importlib", types.SimpleNamespace(
        metadata=types.SimpleNamespace(version=forbidden)))
    monkeypatch.setattr(carrier.urllib.request, "build_opener", forbidden)
    with pytest.raises(ValueError, match="UNBOUND"):
        carrier.prepare(tmp_path / "missing-product", tmp_path / "work",
            tmp_path / "missing-evidence", call=forbidden, source_admission=b"{}",
            physical_donor=tmp_path / "missing-donor", input_path=path)
    assert touched == [] and not (tmp_path / "work").exists()


def test_exact_source_admission_binds_each_current_platform_and_original(carrier):
    plan, raw = admitted_fixture(carrier)
    assert carrier.require_source_admission(plan, raw)["run_id"] == 17
    mutations = [
        lambda value: value.update(status="FAIL"),
        lambda value: value.update(source_commit="a" * 40),
        lambda value: value.update(source_tree="b" * 40),
        lambda value: value.update(control_commit="c" * 40),
        lambda value: value.update(run_id=18),
        lambda value: value.update(run_attempt=2),
        lambda value: value.update(proof_commit="d" * 40),
        lambda value: value.update(source_scope="DECLARED_320_MODULE_COMPOSITION"),
        lambda value: value.update(complete_repository_scope=True),
        lambda value: value["original_totals"]["linux"].update(modules=299),
        lambda value: value["original_totals"]["windows"].update(modules=328),
        lambda value: value["original_totals"]["linux"].update(failed=1),
        lambda value: value["original_totals"]["windows"].update(skipped=16),
        lambda value: value["original_totals"]["linux"].update(passed=True),
    ]
    for mutate in mutations:
        changed, candidate = deepcopy(plan), carrier.decode(raw)
        mutate(candidate)
        body = carrier.encoded(candidate)
        changed["source_gate"].update(admission_bytes=len(body),
            admission_sha256=sha256(body).hexdigest())
        with pytest.raises(ValueError):
            carrier.require_source_admission(changed, body)
    with pytest.raises(ValueError):
        carrier.require_source_admission(plan, raw + b"\n")
    for field in ("status", "proof_commit", "proof_tree", "run_id", "admission_bytes", "admission_sha256"):
        changed = deepcopy(plan)
        changed["source_gate"][field] = "UNBOUND"
        with pytest.raises(ValueError, match="UNBOUND"):
            carrier.require_source_admission(changed, raw)


def test_duplicate_nonfinite_and_non_utf8_originals_are_refused(carrier):
    for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":Infinity}', b'{"a":"\xff"}'):
        with pytest.raises((ValueError, UnicodeError)):
            carrier.decode(raw)
    assert carrier.decode(carrier.encoded({"text": "Джерело", "value": 1})) == {
        "text": "Джерело", "value": 1}


def test_helper_load_is_fresh_and_removed_after_each_scope(carrier, tmp_path):
    path = tmp_path / "inert-helper.py"
    raw = b"VALUE = 17\n"
    path.write_bytes(raw)
    prefix = "_carrier_fixture"
    foreign = types.ModuleType(prefix)
    assert prefix not in sys.modules
    sys.modules[prefix] = foreign
    names = []
    try:
        for _ in range(2):
            with carrier.module(path, carrier.git_blob(raw), prefix) as helper:
                names.append(helper.__name__)
                assert helper.VALUE == 17
                assert helper.__name__ != prefix
                assert sys.modules[helper.__name__] is helper
                assert sys.modules[prefix] is foreign
            assert names[-1] not in sys.modules
        assert len(set(names)) == 2 and sys.modules[prefix] is foreign
    finally:
        assert sys.modules.get(prefix) is foreign
        del sys.modules[prefix]


def test_helper_collision_wrong_pin_and_exec_error_never_remove_foreign(carrier, tmp_path, monkeypatch):
    path = tmp_path / "inert-helper.py"
    raw = b"VALUE = 17\n"
    path.write_bytes(raw)
    selected = "_fixture_collision_abc"
    foreign = types.ModuleType(selected)
    assert selected not in sys.modules
    sys.modules[selected] = foreign
    try:
        monkeypatch.setattr(carrier, "uuid4", lambda: types.SimpleNamespace(hex="abc"))
        with pytest.raises(ValueError, match="already owned"):
            with carrier.module(path, carrier.git_blob(raw), "_fixture_collision"):
                pytest.fail("must not enter")
        assert sys.modules[selected] is foreign
        with pytest.raises(ValueError, match="helper changed"):
            with carrier.module(path, "0" * 40, "_fixture_collision"):
                pytest.fail("must not enter")
    finally:
        assert sys.modules.get(selected) is foreign
        del sys.modules[selected]
    broken = b"def unfinished(:\n"
    path.write_bytes(broken)
    with pytest.raises(SyntaxError):
        with carrier.module(path, carrier.git_blob(broken), "_fixture_compile"):
            pytest.fail("must not enter")
    assert "_fixture_compile_abc" not in sys.modules


def test_helper_replacement_retains_body_error_and_foreign_registration(carrier, tmp_path):
    path = tmp_path / "inert-helper.py"
    raw = b"VALUE = 17\n"
    path.write_bytes(raw)
    first = RuntimeError("original scoped body")
    foreign = types.ModuleType("replacement")
    selected = None
    try:
        with pytest.raises(RuntimeError) as caught:
            with carrier.module(path, carrier.git_blob(raw), "_fixture_replace") as helper:
                selected = helper.__name__
                sys.modules[selected] = foreign
                raise first
        assert caught.value is first
        assert sys.modules[selected] is foreign
        assert any("registration close" in row for row in first.__notes__)
    finally:
        if selected is not None:
            assert sys.modules.get(selected) is foreign
            del sys.modules[selected]
    with pytest.raises(ValueError, match="registration changed"):
        with carrier.module(path, carrier.git_blob(raw), "_fixture_missing") as helper:
            del sys.modules[helper.__name__]
    assert helper.__name__ not in sys.modules


def test_bounded_files_hashes_and_create_only_text_readback(carrier, tmp_path):
    path = tmp_path / "original.json"
    raw = carrier.encoded({"text": "Точний оригінал"})
    row = carrier.write(path, raw)
    assert row["bytes"] == len(raw) and row["sha256"] == sha256(raw).hexdigest()
    assert carrier.read(path) == raw
    observed = carrier.digest_file(path, len(raw))
    assert observed["bytes"] == len(raw)
    assert observed["sha256"] == row["sha256"]
    assert observed["file_identity"] == list(carrier.identity(path.lstat()))
    with pytest.raises(FileExistsError):
        carrier.write(path, raw)
    with pytest.raises(ValueError):
        carrier.read(path, len(raw) - 1)
    with pytest.raises(ValueError):
        carrier.digest_file(path, len(raw) - 1)
    binary = tmp_path / "not-text.bin"
    with pytest.raises(UnicodeError):
        carrier.write(binary, b"\xff")
    assert not binary.exists()
    with pytest.raises(ValueError):
        carrier.plain(tmp_path)


def test_reader_and_writer_closes_preserve_original_failure(carrier, tmp_path, monkeypatch):
    path = tmp_path / "original.bin"
    path.write_bytes(b"original")
    first, later = OSError("first read"), OSError("later close")
    with monkeypatch.context() as patch:
        captured = opened_wrapper(patch, path, "rb", read_error=first, close_error=later)
        with pytest.raises(OSError) as caught:
            carrier.read(path)
        assert caught.value is first and captured[0].close_calls == 1
        assert captured[0].actual.closed
        assert any("reader close" in note for note in first.__notes__)
    out = tmp_path / "new.json"
    first = OSError("first write")
    with monkeypatch.context() as patch:
        captured = opened_wrapper(patch, out, "xb", write_error=first, close_error=later)
        with pytest.raises(OSError) as caught:
            carrier.write(out, b"{}\n")
        assert caught.value is first and captured[0].close_calls == 1
        assert captured[0].actual.closed
        assert any("writer close" in note for note in first.__notes__)
        assert any("final readback" in note for note in first.__notes__)


def test_final_file_hash_checks_follow_data_eof_and_close(carrier, tmp_path, monkeypatch):
    path = tmp_path / "finite.bin"
    path.write_bytes(b"four")
    for boundary in ("data", "eof", "close"):
        state = {"late": False}

        def after_read(value):
            if (boundary == "data" and value) or (boundary == "eof" and not value):
                state["late"] = True

        def after_close():
            if boundary == "close":
                state["late"] = True

        def check():
            if state["late"]:
                raise TimeoutError(boundary)

        with monkeypatch.context() as patch:
            captured = opened_wrapper(patch, path, "rb", on_read=after_read, on_close=after_close)
            with pytest.raises(TimeoutError, match=boundary):
                carrier.digest_file(path, 4, check=check)
            assert captured[0].actual.closed and captured[0].close_calls == 1
    first = OSError("original hash read")
    with monkeypatch.context() as patch:
        captured = opened_wrapper(patch, path, "rb", read_error=first,
            on_close=lambda: state.update(late=True))
        state["late"] = False
        with pytest.raises(OSError) as caught:
            carrier.digest_file(path, 4, check=check)
        assert caught.value is first
        assert any("final hashing deadline" in note for note in first.__notes__)


def test_changed_read_descriptor_and_closed_write_identity_are_refused(carrier, tmp_path, monkeypatch):
    path = tmp_path / "original.bin"
    path.write_bytes(b"first")
    original_open = Path.open
    alternative = tmp_path / "other.bin"
    alternative.write_bytes(b"first")

    def wrong_file(selected, mode="r", *args, **kwargs):
        return original_open(alternative if Path(selected) == path and mode == "rb" else selected,
                             mode, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", wrong_file)
        with pytest.raises(ValueError, match="before opening"):
            carrier.read(path)
    output = tmp_path / "result.json"

    def replace_closed():
        replacement = tmp_path / "replacement.json"
        replacement.write_bytes(b"{}\n")
        os.replace(replacement, output)

    with monkeypatch.context() as patch:
        captured = opened_wrapper(patch, output, "xb", on_close=replace_closed)
        with pytest.raises(ValueError, match="read back"):
            carrier.write(output, b"{}\n")
        assert captured[0].actual.closed and output.read_bytes() == b"{}\n"


def test_real_httpresponse_exact_length_closes_before_following_eof(carrier, tmp_path):
    body = b"exact fixed archive bytes"
    response, sock = http_fixture(body)
    opener, clock = Opener(response), Clock()
    target = tmp_path / "archive.bin"
    result = carrier.download_input(input_row(body), target, opener=opener, clock=clock, seconds=1)
    assert target.read_bytes() == body and result["bytes"] == len(body)
    assert result["sha256"] == sha256(body).hexdigest()
    assert response.isclosed() and sock.closed and sock.stream.close_calls == 1
    assert sock.timeouts == [1.0]
    assert opener.calls[0][1] == 1.0
    request = opener.calls[0][0]
    assert request.get_header("Accept-encoding") == "identity"
    assert not any(key.lower() in {"authorization", "cookie"} for key, _ in request.header_items())


def test_http_headers_count_encoding_and_partial_body_refusals(carrier, tmp_path):
    body = b"bounded archive"
    variants = (
        ("declared-extra", len(body) + 1, (), input_row(body)),
        ("declared-short", len(body) - 1, (), input_row(body)),
        ("duplicate-length", len(body), ("Content-Length: 3",), input_row(body)),
        ("encoded", len(body), ("Content-Encoding: gzip",), input_row(body)),
        ("chunked", len(body), ("Transfer-Encoding: chunked",), input_row(body)),
        ("zero", 0, (), input_row(body)),
    )
    for name, length, headers, row in variants:
        response, sock = http_fixture(body, length=length, headers=headers)
        target = tmp_path / name
        with pytest.raises(ValueError):
            carrier.download_input(row, target, opener=Opener(response), clock=Clock(), seconds=1)
        assert response.isclosed() and sock.stream.close_calls == 1
        assert not target.exists()
    # The real HTTPResponse.read1 returns a short EOF without read()'s
    # IncompleteRead behavior. The caller must compare the original length.
    response, sock = http_fixture(body[:-2], length=len(body))
    target = tmp_path / "short-body"
    with pytest.raises(ValueError, match="checksum or length"):
        carrier.download_input(input_row(body), target, opener=Opener(response), clock=Clock(), seconds=1)
    assert target.read_bytes() == body[:-2] and response.isclosed()
    assert sock.stream.close_calls == 1


def test_wrong_archive_digest_preserves_received_bytes_and_closes(carrier, tmp_path):
    body = b"original bytes"
    changed = b"changed! bytes"
    assert len(body) == len(changed)
    response, sock = http_fixture(changed)
    target = tmp_path / "mismatch.bin"
    with pytest.raises(ValueError, match="checksum or length"):
        carrier.download_input(input_row(body), target, opener=Opener(response), clock=Clock(), seconds=1)
    assert target.read_bytes() == changed and sock.stream.close_calls == 1
    # A close-delimited response is refused before a file can be created.
    raw = b"HTTP/1.1 200 OK\r\n\r\n" + body
    sock = MemorySocket(raw)
    response = http.client.HTTPResponse(sock)
    response.begin()
    target = tmp_path / "unframed.bin"
    with pytest.raises(ValueError, match="byte count"):
        carrier.download_input(input_row(body), target, opener=Opener(response), clock=Clock(), seconds=1)
    assert not target.exists() and response.isclosed()


def test_same_http_deadline_covers_data_eof_final_close_and_hash(carrier, tmp_path, monkeypatch):
    body = b"finite"
    for boundary in ("data", "eof", "response-close", "closed-file-hash"):
        response, sock = http_fixture(body)
        clock = Clock()
        original_read1, original_close = response.read1, response.close

        def delayed_read1(size):
            value = original_read1(size)
            if (boundary == "data" and value) or (boundary == "eof" and not value):
                clock.now = 1.01
            return value

        def delayed_close():
            original_close()
            if boundary == "response-close":
                clock.now = 1.01

        response.read1, response.close = delayed_read1, delayed_close
        target = tmp_path / boundary
        with monkeypatch.context() as patch:
            if boundary == "closed-file-hash":
                opened_wrapper(patch, target, "rb",
                    on_read=lambda _raw: setattr(clock, "now", 1.01))
            with pytest.raises(TimeoutError):
                carrier.download_input(input_row(body), target,
                    opener=Opener(response), clock=clock, seconds=1)
        assert response.isclosed() and sock.stream.close_calls == 1
        assert all(0 < value <= 1 for value in sock.timeouts)


def test_http_first_read_error_wins_over_writer_response_close_and_deadline(carrier, tmp_path, monkeypatch):
    body = b"finite"
    response, sock = http_fixture(body)
    clock = Clock()
    first = OSError("first body read")
    sock.read_error = first
    sock.close_error = OSError("secondary response close")
    sock.on_close = lambda: setattr(clock, "now", 2)
    target = tmp_path / "partial.bin"
    captured = opened_wrapper(monkeypatch, target, "xb",
                              close_error=OSError("secondary archive close"))
    with pytest.raises(OSError) as caught:
        carrier.download_input(input_row(body), target, opener=Opener(response), clock=clock, seconds=1)
    assert caught.value is first
    assert captured[0].actual.closed and captured[0].close_calls == 1
    assert sock.stream.close_calls == 1 and response.isclosed()
    assert target.read_bytes() == b""
    notes = "\n".join(first.__notes__)
    assert "archive writer close" in notes and "HTTP response close" in notes
    assert "final acquisition deadline" in notes


def test_http_error_body_closed_once_and_redirects_have_no_credentials(carrier, tmp_path):
    body = io.BytesIO(b"fixed upstream error")
    first = urllib.error.HTTPError("https://github.com/fixed/input", 403, "refused", {}, body)
    calls = []
    close = first.close

    def counted():
        calls.append("closed")
        close()

    first.close = counted
    with pytest.raises(urllib.error.HTTPError) as caught:
        carrier.download_input(input_row(b"finite"), tmp_path / "absent.bin",
            opener=Opener(error=first), clock=Clock(), seconds=1)
    assert caught.value is first and calls == ["closed"] and body.closed
    assert not (tmp_path / "absent.bin").exists()
    request = urllib.request.Request("https://github.com/fixed/input",
                                    headers={"Authorization": "fixture-secret", "Cookie": "fixture"})
    redirect = carrier._Redirects().redirect_request(request, None, 302, "", {},
        "https://release-assets.githubusercontent.com/fixed")
    assert {key.lower() for key, _ in redirect.header_items()} == {"accept-encoding", "user-agent"}
    for url in ("http://github.com/fixed", "https://user:secret@github.com/fixed",
                "https://github.com:444/fixed", "https://github.com/fixed#fragment",
                "https://unadmitted.invalid/fixed"):
        with pytest.raises(ValueError):
            carrier._Redirects().redirect_request(request, None, 302, "", {}, url)


def test_compiler_zip_ordinary_crc_inventory_without_execution(carrier, tmp_path):
    archive = tmp_path / "compiler.zip"
    root = "zig-x86_64-windows-0.14.1"
    directory_info = zipfile.ZipInfo(root + "/lib/")
    directory_info.create_system = 3
    directory_info.external_attr = (stat.S_IFDIR | 0o755) << 16 | 0x10
    entries = [(root + "/zig.exe", b"INERT NOT AN EXECUTABLE"),
               (directory_info, b""), (root + "/lib/readme.txt", b"source fixture\n")]
    pin = make_zip(archive, entries)
    result = carrier.extract_zig(archive, tmp_path / "extracted", pin)
    expected = [
        dict(path=root + "/zig.exe", kind="file", bytes=23,
             sha256=sha256(b"INERT NOT AN EXECUTABLE").hexdigest()),
        dict(path=root + "/lib", kind="directory", bytes=0),
        dict(path=root + "/lib/readme.txt", kind="file", bytes=15,
             sha256=sha256(b"source fixture\n").hexdigest()),
    ]
    # Derive lengths from the literal fixture bytes, not native/compiler output.
    expected[0]["bytes"] = len(b"INERT NOT AN EXECUTABLE")
    expected[2]["bytes"] = len(b"source fixture\n")
    assert result["members"] == 3
    assert result["expanded_bytes"] == sum(row["bytes"] for row in expected)
    assert result["inventory_sha256"] == sha256(carrier.encoded(expected)).hexdigest()
    assert Path(result["compiler"]).read_bytes() == b"INERT NOT AN EXECUTABLE"
    assert result["archive"]["sha256"] == pin["sha256"]
    assert archive.read_bytes() and (tmp_path / "extracted" / root / "lib/readme.txt").read_bytes() == b"source fixture\n"


def test_compiler_zip_refuses_unsafe_aliases_types_and_finite_bounds(carrier, tmp_path):
    root = "zig-x86_64-windows-0.14.1"
    symlink = zipfile.ZipInfo(root + "/linked")
    symlink.create_system = 3
    symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
    # ZipInfo normalizes os.sep in its constructor on Windows. Set the actual
    # header name afterwards so both platforms receive the same unsafe bytes.
    backslash = zipfile.ZipInfo(root + "/elsewhere")
    backslash.filename = backslash.orig_filename = root + "\\elsewhere"
    variants = [
        ("parent", [(root + "/../outside", b"x")], {}),
        ("absolute", [("/outside", b"x")], {}),
        ("drive", [(root + "/C:stream", b"x")], {}),
        ("backslash", [(backslash, b"x")], {}),
        ("reserved", [(root + "/CON", b"x")], {}),
        ("trailing", [(root + "/name.", b"x")], {}),
        ("wrong-root", [("different/file", b"x")], {}),
        ("symlink", [(symlink, b"target")], {}),
        ("case-alias", [(root + "/A", b"a"), (root + "/a", b"b")], {}),
        ("unicode-alias", [(root + "/\u00e9", b"a"), (root + "/e\u0301", b"b")], {}),
        ("extra-compiler", [(root + "/sub/zig.exe", b"x")], {}),
        ("entry-cap", [(root + "/extra", b"x")], {"maximum_entries": 1}),
        ("expanded-cap", [(root + "/extra", b"x")], {"maximum_expanded_bytes": 3}),
    ]
    for label, other, change in variants:
        archive = tmp_path / (label + ".zip")
        pin = make_zip(archive, [(root + "/zig.exe", b"base"), *other])
        if label == "backslash":
            assert (root + "\\elsewhere").encode("utf-8") in archive.read_bytes()
        pin.update(change)
        with pytest.raises((ValueError, FileExistsError)):
            carrier.extract_zig(archive, tmp_path / ("output-" + label), pin)
        assert not (tmp_path / "outside").exists()


def test_compiler_original_hash_crc_and_after_close_cancellation(carrier, tmp_path, monkeypatch):
    root = "zig-x86_64-windows-0.14.1"
    archive = tmp_path / "compiler.zip"
    pin = make_zip(archive, [(root + "/zig.exe", b"sentinel-for-crc")])
    wrong = dict(pin, sha256="0" * 64)
    with pytest.raises(ValueError, match="fixed pin"):
        carrier.extract_zig(archive, tmp_path / "not-created", wrong)
    assert not (tmp_path / "not-created").exists()
    original = archive.read_bytes()
    offset = original.index(b"sentinel-for-crc")
    changed = bytearray(original)
    changed[offset] ^= 1
    archive.write_bytes(changed)
    # Admit the whole small fixture bytes, then the unchanged member CRC must fail.
    pin.update(sha256=sha256(changed).hexdigest())
    with pytest.raises(zipfile.BadZipFile):
        carrier.extract_zig(archive, tmp_path / "bad-crc", pin)
    archive.write_bytes(original)
    pin.update(sha256=sha256(original).hexdigest())
    state = {"closed": False}
    actual_close = zipfile.ZipFile.close

    def close_after(selected):
        was_open = selected.fp is not None
        actual_close(selected)
        if was_open:
            state["closed"] = True

    def check():
        if state["closed"]:
            raise TimeoutError("same total allowance after archive close")

    monkeypatch.setattr(zipfile.ZipFile, "close", close_after)
    with pytest.raises(TimeoutError, match="after archive close"):
        carrier.extract_zig(archive, tmp_path / "late-close", pin, check=check)
    assert (tmp_path / "late-close" / root / "zig.exe").read_bytes() == b"sentinel-for-crc"


def test_compiler_member_close_failure_keeps_original_read_error(carrier, tmp_path, monkeypatch):
    root = "zig-x86_64-windows-0.14.1"
    archive = tmp_path / "compiler.zip"
    pin = make_zip(archive, [(root + "/zig.exe", b"finite member")])
    original_open = zipfile.ZipFile.open
    first = OSError("member read failed")
    captured = []

    def opened(selected, *args, **kwargs):
        value = original_open(selected, *args, **kwargs)
        wrapped = DelegatingFile(value, read_error=first,
                                 close_error=OSError("member close failed"))
        captured.append(wrapped)
        return wrapped

    monkeypatch.setattr(zipfile.ZipFile, "open", opened)
    with pytest.raises(OSError) as caught:
        carrier.extract_zig(archive, tmp_path / "partial", pin)
    assert caught.value is first and captured[0].close_calls == 1
    assert captured[0].actual.closed
    assert any("Compiler member close" in note for note in first.__notes__)


def source_tree_original(carrier, plan):
    entries = {row["source_relative"]: row["git_blob"] for row in plan["payloads"]}
    entries.update({row["path"]: row["git_blob"] for row in plan["fixed_source_files"]})
    return b"".join(("100644 blob " + blob + "\t" + path).encode("utf-8") + b"\0"
                    for path, blob in sorted(entries.items()))


def test_actual_source_recipe_reads_all585_exact_payloads(carrier, tmp_path):
    plan = fixed_plan(carrier)
    raw = source_tree_original(carrier, plan)
    record = command_record(tmp_path / "tree.bin", raw)
    calls = []

    def run(label, command, **kwargs):
        calls.append((label, command, kwargs))
        return record

    before = set(sys.modules)
    result = carrier.source_payloads(ROOT, plan, run, {})
    assert len(result) == 591 and sum(row["required_runtime"] for row in result) == 500
    assert len(calls) == 1 and calls[0][0] == "carrier-source-inventory"
    assert calls[0][2]["timeout"] == 30
    assert carrier.PRODUCT in calls[0][1]
    assert not any(name.startswith("_hy3_carrier_inventory_") for name in set(sys.modules) - before)
    for expected, observed in zip(plan["payloads"], result):
        assert {key: observed[key] for key in expected} == expected
        exact = (ROOT.parent / expected["source_relative"]).read_bytes()
        assert carrier.git_blob(exact) == expected["git_blob"]
        assert len(exact) == expected["bytes"] and sha256(exact).hexdigest() == observed["sha256"]


def test_source_recipe_rejects_stale_duplicate_and_nonregular_git_rows(carrier, tmp_path):
    plan = fixed_plan(carrier)
    raw = source_tree_original(carrier, plan)
    first = raw.split(b"\0")[0] + b"\0"
    target = plan["payloads"][0]["git_blob"].encode("ascii")
    variants = (
        raw + first,
        raw.replace(target, b"0" * 40, 1),
        raw.replace(b"100644 blob ", b"120000 blob ", 1),
        raw.replace(first, b"", 1),
    )
    for index, changed in enumerate(variants):
        record = command_record(tmp_path / ("tree-" + str(index)), changed)
        with pytest.raises(ValueError):
            carrier.source_payloads(ROOT, plan, lambda *args, **kwargs: record, {})
    record = command_record(tmp_path / "changed-output", raw)
    Path(record["stdout"]["path"]).write_bytes(raw + b"\0")
    with pytest.raises(ValueError, match="inventory changed"):
        carrier.source_payloads(ROOT, plan, lambda *args, **kwargs: record, {})


def wheel_fixture(tmp_path):
    product, work = tmp_path / "project", tmp_path / "work"
    (product / "packaging").mkdir(parents=True)
    (work / "wheelhouse").mkdir(parents=True)
    (product / "packaging/build_windows_bundle.py").write_bytes(
        (ROOT / "packaging/build_windows_bundle.py").read_bytes())
    lock, components, wheels = [], [], []
    for index in range(18):
        name, version = "fixture" + str(index), "1.0"
        path = work / "wheelhouse" / (name + "-" + version + "-py3-none-any.whl")
        metadata = ("Metadata-Version: 2.1\nName: " + name
                    + "\nVersion: " + version + "\n\n").encode("ascii")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(name + "-" + version + ".dist-info/METADATA", metadata)
            archive.writestr(name + "/data.txt", b"finite data")
        digest = sha256(path.read_bytes()).hexdigest()
        lock.append(name + "==" + version + " --hash=sha256:" + digest)
        components.append(dict(name=name, version=version,
                               hashes=[dict(alg="SHA-256", content=digest)]))
        wheels.append(path)
    (product / "packaging/windows-cp311.lock").write_text("\n".join(lock) + "\n", encoding="utf-8")
    (product / "packaging/windows-sbom.cdx.json").write_text(json.dumps(
        dict(bomFormat="CycloneDX", specVersion="1.5", components=components)), encoding="utf-8")
    return product, work, wheels


def test_real_lock_sbom_and_wheel_parsers_check_complete18_fixture(carrier, tmp_path):
    product, work, wheels = wheel_fixture(tmp_path)
    result = carrier.wheelhouse_inventory(product, work, {})
    assert result["dependency_count"] == 18 and len(result["wheels"]) == 18
    assert result["bytes"] == sum(path.stat().st_size for path in wheels)
    assert {row["name"] for row in result["wheels"]} == {"fixture" + str(i) for i in range(18)}
    expected_expanded = 0
    for path in wheels:
        with zipfile.ZipFile(path) as archive:
            expected_expanded += sum(info.file_size for info in archive.infolist())
    assert result["expanded_bytes"] == expected_expanded
    assert not any(name.startswith("_hy3_carrier_bundle_profile_") for name in sys.modules)


def test_wheelhouse_refuses_missing_changed_sbom_hash_and_budgets(carrier, tmp_path, monkeypatch):
    for kind in ("missing", "hash", "sbom", "bytes", "expanded"):
        product, work, wheels = wheel_fixture(tmp_path / kind)
        with monkeypatch.context() as patch:
            if kind == "missing":
                wheels[0].unlink()
            elif kind == "hash":
                raw = wheels[0].read_bytes()
                wheels[0].write_bytes(raw + b"not the locked wheel")
            elif kind == "sbom":
                path = product / "packaging/windows-sbom.cdx.json"
                value = json.loads(path.read_text(encoding="utf-8"))
                value["components"][0]["version"] = "2.0"
                path.write_text(json.dumps(value), encoding="utf-8")
            elif kind == "bytes":
                patch.setattr(carrier, "MAX_WHEELHOUSE", 1)
            else:
                patch.setattr(carrier, "MAX_DEPENDENCY_EXPANDED", 1)
            with pytest.raises(ValueError):
                carrier.wheelhouse_inventory(product, work, {})
        assert not any(name.startswith("_hy3_carrier_bundle_profile_") for name in sys.modules)


def test_wheel_expansion_error_retains_original_over_archive_close(carrier, tmp_path, monkeypatch):
    product, work, wheels = wheel_fixture(tmp_path)
    actual_zip = zipfile.ZipFile
    primary = OSError("original expansion inventory")
    created = []

    class InventoryFault:
        def __init__(self, path):
            self.actual = actual_zip(path)
            self.close_calls = 0
            created.append(self)

        def infolist(self):
            raise primary

        def close(self):
            self.close_calls += 1
            self.actual.close()
            raise OSError("secondary archive close")

    # The real pinned builder imports its own ZipFile function for wheel
    # metadata. Only the carrier's later expansion reader is fault-injected.
    original_module = carrier.module

    @contextmanager
    def pinned_builder(*args, **kwargs):
        with original_module(*args, **kwargs) as builder:
            monkeypatch.setattr(carrier.zipfile, "ZipFile", InventoryFault)
            yield builder

    monkeypatch.setattr(carrier, "module", pinned_builder)
    with pytest.raises(OSError) as caught:
        carrier.wheelhouse_inventory(product, work, {})
    assert caught.value is primary and len(created) == 1
    assert created[0].close_calls == 1 and created[0].actual.fp is None
    assert any("Dependency wheel metadata close" in note for note in primary.__notes__)


def test_process_record_requires_settlement_pid_and_exact_closed_stdout(carrier, tmp_path):
    record = command_record(tmp_path / "stdout.json", b'{"observed":true}\n')
    assert carrier.process_json(record) == {"observed": True}
    for field, value in (("returncode", 7), ("returncode", False),
                         ("owned_family_settled", False), ("owned_family_settled", 1),
                         ("owned_pid", 0), ("owned_pid", True)):
        changed = dict(record, **{field: value})
        with pytest.raises(ValueError, match="settled process"):
            carrier.process_json(changed)
    Path(record["stdout"]["path"]).write_bytes(b'{"observed":false}\n')
    with pytest.raises(ValueError):
        carrier.process_json(record)


def test_child_environment_removes_credentials_and_ambient_python(carrier, tmp_path):
    source = {"SystemRoot": str(tmp_path / "Windows"), "PATH": "fixed",
              "TEMP": str(tmp_path), "GH_TOKEN": "do-not-inherit",
              "GITHUB_TOKEN": "do-not-inherit", "HF_TOKEN": "do-not-inherit",
              "PYTHONPATH": "untrusted", "PYTHONHOME": "untrusted",
              "__PYVENV_LAUNCHER__": "untrusted", "PIP_INDEX_URL": "untrusted",
              "PIP_CONFIG_FILE": "untrusted", "HTTP_PROXY": "untrusted"}
    actual = carrier._environment(tmp_path, source)
    assert actual["SystemRoot"] == source["SystemRoot"] and actual["PATH"] == "fixed"
    assert not ({"GH_TOKEN", "GITHUB_TOKEN", "HF_TOKEN", "PYTHONPATH", "PYTHONHOME",
                 "__PYVENV_LAUNCHER__", "PIP_INDEX_URL", "HTTP_PROXY"} & set(actual))
    assert actual["PIP_CONFIG_FILE"] == os.devnull
    assert actual["GIT_ALLOW_PROTOCOL"] == "" and actual["GIT_TERMINAL_PROMPT"] == "0"
    assert Path(actual["LOCALAPPDATA"]).is_relative_to(tmp_path)
    assert Path(actual["ZIG_GLOBAL_CACHE_DIR"]).is_relative_to(tmp_path)
    assert source["GH_TOKEN"] == "do-not-inherit"


def test_disk_admission_uses_actual_free_bytes_and_no_budget_raise(carrier, tmp_path, monkeypatch):
    requested = carrier.INITIAL_SPACE
    assert carrier.MIN_FREE == 2 * 1024**3
    assert carrier.MAX_WHEELHOUSE == 512 * 1024**2
    assert carrier.MAX_DEPENDENCY_EXPANDED == 2 * 1024**3
    monkeypatch.setattr(carrier.shutil, "disk_usage", lambda path: types.SimpleNamespace(free=requested))
    assert carrier._space(tmp_path, requested)["free_bytes"] == requested
    with pytest.raises(ValueError):
        carrier._space(tmp_path, requested + 1)
    with pytest.raises(ValueError):
        carrier._space(tmp_path, True)


class PrepareFixture:
    """Reach early owner and final-retention branches without a build command."""
    def __init__(self, carrier, tmp_path, monkeypatch):
        self.carrier, self.root = carrier, tmp_path
        self.product = tmp_path / "product"
        self.evidence = tmp_path / "evidence"
        self.work = tmp_path / "ephemeral"
        self.product.mkdir()
        self.evidence.mkdir()
        self.plan, self.admission = admitted_fixture(carrier)
        self.input_path = tmp_path / "fixture-inputs.json"
        body = carrier.encoded(self.plan)
        self.input_path.write_bytes(body)
        monkeypatch.setattr(carrier, "INPUT_BLOB", carrier.git_blob(body))
        self.donor = tmp_path / "physical-api.py"
        self.donor.write_bytes(b"# INERT SOURCE FIXTURE ONLY\n")
        monkeypatch.setattr(carrier, "IMAGE_HELPER_BLOB", carrier.git_blob(self.donor.read_bytes()))
        self.calls = []
        monkeypatch.setattr(carrier, "sys", types.SimpleNamespace(
            platform="win32", version_info=(3, 11, 18),
            flags=types.SimpleNamespace(isolated=1, utf8_mode=1),
            dont_write_bytecode=True, executable=sys.executable, modules=sys.modules))
        monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
        monkeypatch.setattr(carrier, "importlib", types.SimpleNamespace(
            metadata=types.SimpleNamespace(version=lambda name: self.plan["build_tools"][name])))
        monkeypatch.setattr(carrier.shutil, "which", lambda name: str(tmp_path / "git.exe"))
        monkeypatch.setattr(carrier.shutil, "disk_usage",
                            lambda path: types.SimpleNamespace(free=64 * 1024**3))
        self.environment = {"SystemRoot": str(tmp_path / "Windows"), "PATH": "fixed"}

    def invoke(self, call, *, check=lambda: None):
        return self.carrier.prepare(self.product, self.work, self.evidence,
            call=call, source_admission=self.admission, physical_donor=self.donor,
            input_path=self.input_path, environment=self.environment, check=check)

    def output(self, label, *, code=0, settled=True):
        if label in ("carrier-source-before", "carrier-source-after"):
            raw = ("\n".join(self.plan["product"][key] for key in
                ("commit", "tree", "source_tree", "bootstrap_tree", "ci_check_blob")) + "\n").encode("ascii")
        else:
            raw = b""
        return command_record(self.root / ("closed-" + label), raw, code=code, settled=settled)


def test_unsettled_process_failure_never_starts_final_source_child(carrier, tmp_path, monkeypatch):
    scene = PrepareFixture(carrier, tmp_path, monkeypatch)
    primary = OSError("owner could not establish settlement")

    def call(label, *args, **kwargs):
        scene.calls.append(label)
        raise primary

    with pytest.raises(OSError) as caught:
        scene.invoke(call)
    assert caught.value is primary and scene.calls == ["carrier-source-before"]
    after = carrier.decode((scene.evidence / "source-after.json").read_bytes())
    assert after == dict(status="NOT_OBSERVED_AFTER_OWNER_FAILURE",
                         source_identity_claim=False, new_child_started=False)
    outcome = carrier.decode((scene.evidence / "carrier-result.json").read_bytes())
    assert outcome["status"] == "FAIL" and outcome["owned_processes_settled"] is False
    assert outcome["first_failure_stage"] == "carrier-source-before"
    assert outcome["binaries"] == "EPHEMERAL_ONLY"
    assert (scene.evidence / "source-admission.json").read_bytes() == scene.admission
    assert set(path.name for path in scene.evidence.iterdir()) <= set(carrier.TEXT_ORIGINALS)


def test_settled_nonzero_keeps_failure_and_allows_final_source_readmission(carrier, tmp_path, monkeypatch):
    scene = PrepareFixture(carrier, tmp_path, monkeypatch)

    def call(label, *args, **kwargs):
        scene.calls.append(label)
        return scene.output(label, code=7 if label == "carrier-source-before" else 0)

    with pytest.raises(ValueError, match="successful whole-family"):
        scene.invoke(call)
    assert scene.calls == ["carrier-source-before", "carrier-source-after",
                           "carrier-source-after-unchanged"]
    outcome = carrier.decode((scene.evidence / "carrier-result.json").read_bytes())
    assert outcome["status"] == "FAIL" and outcome["owned_processes_settled"] is True
    assert outcome["commands"][0]["returncode"] == 7
    assert carrier.decode((scene.evidence / "source-after.json").read_bytes()) == scene.plan["product"]
    assert outcome["first_failure_stage"] == "carrier-source-before"


def test_prepare_preserves_first_error_through_final_save_and_deadline(carrier, tmp_path, monkeypatch):
    scene = PrepareFixture(carrier, tmp_path, monkeypatch)
    primary = OSError("primary owner failure")
    state = {"outcome_written": False}
    actual_write = carrier.write

    def write(path, raw):
        result = actual_write(path, raw)
        if Path(path).name == "carrier-result.json":
            state["outcome_written"] = True
        return result

    def check():
        if state["outcome_written"]:
            raise TimeoutError("same outer deadline after closed retention")

    def call(*args, **kwargs):
        raise primary

    monkeypatch.setattr(carrier, "write", write)
    with pytest.raises(OSError) as caught:
        scene.invoke(call, check=check)
    assert caught.value is primary and state["outcome_written"]
    assert any("post-retention total deadline" in note for note in primary.__notes__)
    assert carrier.decode((scene.evidence / "carrier-result.json").read_bytes())["status"] == "FAIL"


def test_failed_final_outcome_retention_cannot_hide_first_owner_error(carrier, tmp_path, monkeypatch):
    scene = PrepareFixture(carrier, tmp_path, monkeypatch)
    first = OSError("original owner failure")
    actual_write = carrier.write

    def write(path, raw):
        if Path(path).name == "carrier-result.json":
            raise OSError("later closed outcome publication")
        return actual_write(path, raw)

    def call(*args, **kwargs):
        raise first

    monkeypatch.setattr(carrier, "write", write)
    with pytest.raises(OSError) as caught:
        scene.invoke(call)
    assert caught.value is first
    assert any("final original outcome retention" in note for note in first.__notes__)
    assert (scene.evidence / "source-admission.json").read_bytes() == scene.admission
    assert (scene.evidence / "source-after.json").exists()


def test_installed_authority_refuses_wrong_product_scope_and_paths_before_loader(carrier, tmp_path, monkeypatch):
    program = tmp_path / "program"
    program.mkdir()
    authority = dict(schema="hymt3-portable-installed-authority/1",
        scope=carrier.SCOPE, product_commit=carrier.PRODUCT, product_tree=carrier.TREE,
        payloads=[{} for _ in range(591)],
        logical_python=str(program / ".venv/Scripts/python.exe"),
        physical_python=str(program / "runtime/python.exe"))
    touched = []

    def forbidden(*args, **kwargs):
        touched.append(True)
        raise AssertionError("invalid authority must stop before helper import")

    monkeypatch.setattr(carrier, "module", forbidden)
    for field, value in (("schema", "other"), ("scope", "MANAGED_INSTALL"),
                         ("product_commit", "0" * 40), ("product_tree", "0" * 40),
                         ("payloads", [{}]), ("logical_python", str(tmp_path / "other")),
                         ("physical_python", str(tmp_path / "other"))):
        with pytest.raises(ValueError):
            carrier.installed_identity(program, dict(authority, **{field: value}), tmp_path / "absent")
    assert touched == []


def test_fixed_worker_cli_requires_source_admission_before_dispatch(carrier, tmp_path, monkeypatch):
    plan = fixed_plan(carrier)
    plan["source_gate"]["status"] = "UNBOUND"
    input_path = tmp_path / "unbound.json"
    raw = carrier.encoded(plan)
    input_path.write_bytes(raw)
    monkeypatch.setattr(carrier, "INPUT_BLOB", carrier.git_blob(raw))
    admission = tmp_path / "no-admission.json"
    admission.write_bytes(b"{}\n")
    touched = []
    monkeypatch.setattr(carrier, "_worker", lambda *args, **kwargs: touched.append(True))
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--worker", "installed-identity",
        "--inputs", str(input_path), "--source-admission", str(admission),
        "--product", str(tmp_path / "missing"), "--work", str(tmp_path / "missing-work")])
    with pytest.raises(ValueError, match="UNBOUND"):
        carrier.main()
    assert touched == []


def finite_redirect_response(code, headers, body=b"unused redirect body"):
    """Real parsed HTTPResponse; redirect/error bodies must never be drained."""
    wire = (("HTTP/1.1 " + str(code) + " Finite response\r\n"
             + "Content-Length: " + str(len(body)) + "\r\n"
             + "".join(name + "\r\n" for name in headers)
             + "\r\n").encode("ascii") + body)
    sock = MemorySocket(wire)
    response = http.client.HTTPResponse(sock)
    response.begin()

    def forbidden(*args, **kwargs):
        raise AssertionError("An intermediate or error response body must not be read")

    response.read = forbidden
    response.read1 = forbidden
    return response, sock


def install_finite_redirect_transport(carrier, monkeypatch, rows):
    """Exercise OpenerDirector and HTTPErrorProcessor without any socket."""
    original_builder = urllib.request.build_opener

    class FiniteHTTPS(urllib.request.BaseHandler):
        handler_order = 100

        def __init__(self):
            self.requests = []

        def https_open(self, request):
            index = len(self.requests)
            assert index < len(rows), "No unlisted request may be attempted"
            expected, response, sock = rows[index]
            assert request.full_url == expected
            for _, _, prior in rows[:index]:
                assert prior.closed and prior.stream.close_calls == 1
            self.requests.append(request)
            # Match the response adapter in CPython's actual do_open().
            response.url = request.full_url
            response.msg = response.reason
            return response

    transport = FiniteHTTPS()

    def build(*handlers):
        assert any(isinstance(handler, carrier._Redirects) for handler in handlers)
        return original_builder(*handlers, transport)

    monkeypatch.setattr(carrier.urllib.request, "build_opener", build)
    return transport


def test_real_redirect_dispatch_closes_unread_original_and_uses_same_remaining_deadline(carrier, tmp_path, monkeypatch):
    body = b"fixed final archive after an owned redirect"
    row = input_row(body)
    target_url = "https://release-assets.githubusercontent.com/fixed/archive"
    for code in (301, 302, 303, 307, 308):
        redirect, previous = finite_redirect_response(code, ("Location: " + target_url,))
        final, received = http_fixture(body)
        clock = Clock()
        previous.on_close = lambda: setattr(clock, "now", .25)
        with monkeypatch.context() as patch:
            transport = install_finite_redirect_transport(carrier, patch, (
                (row["url"], redirect, previous), (target_url, final, received)))
            path = tmp_path / ("redirect-" + str(code))
            result = carrier.download_input(row, path, clock=clock, seconds=1)
        assert path.read_bytes() == body and result["sha256"] == row["sha256"]
        assert len(transport.requests) == 2
        assert [request.timeout for request in transport.requests] == [1.0, .75]
        assert received.timeouts == [.75]
        assert previous.closed and received.closed
        assert previous.stream.close_calls == received.stream.close_calls == 1
        for request in transport.requests:
            keys = {key.lower() for key, _ in request.header_items()}
            assert not ({"authorization", "cookie", "proxy-authorization"} & keys)
            assert request.get_header("Accept-encoding") == "identity"


def test_real_redirect_dispatch_refuses_ambiguous_foreign_late_or_excessive_followups(carrier, tmp_path, monkeypatch):
    row = input_row(b"never received")
    valid = "https://release-assets.githubusercontent.com/fixed/archive"
    cases = (
        ("foreign", ("Location: https://unadmitted.invalid/input",), ValueError, False, False),
        ("credential", ("Location: https://user:secret@github.com/input",), ValueError, False, False),
        ("missing", (), ValueError, False, False),
        ("duplicate", ("Location: " + valid, "Location: " + valid), ValueError, False, False),
        ("oversized", ("Location: https://github.com/" + "x" * 32768,), ValueError, False, False),
        ("late-close", ("Location: " + valid,), TimeoutError, True, False),
        ("close-error", ("Location: " + valid,), OSError, False, True),
        ("foreign-close-deadline", ("Location: https://unadmitted.invalid/input",), ValueError, True, True),
    )
    for label, headers, expected, late, close_error in cases:
        response, sock = finite_redirect_response(302, headers)
        clock = Clock()
        if late:
            sock.on_close = lambda: setattr(clock, "now", 1)
        if close_error:
            sock.close_error = OSError("finite intermediate response close")
        with monkeypatch.context() as patch:
            transport = install_finite_redirect_transport(carrier, patch, ((row["url"], response, sock),))
            path = tmp_path / label
            with pytest.raises(expected) as caught:
                carrier.download_input(row, path, clock=clock, seconds=1)
        assert len(transport.requests) == 1 and not path.exists()
        assert response.isclosed() and sock.closed and sock.stream.close_calls == 1
        if label == "foreign-close-deadline":
            assert "credential-free HTTPS" in str(caught.value)
            notes = "\n".join(caught.value.__notes__)
            assert "intermediate redirect close" in notes
            assert "intermediate redirect deadline" in notes

    for label in ("repeated-target", "total-hops"):
        clock = Clock()
        count = 3 if label == "repeated-target" else 6
        urls = ([row["url"]] * (count + 1) if label == "repeated-target" else
                [row["url"], *["https://github.com/fixed/hop-" + str(index)
                               for index in range(1, count + 1)]])
        responses = [finite_redirect_response(302, ("Location: " + urls[index + 1],))
                     for index in range(count)]
        rows = tuple((urls[index], *responses[index]) for index in range(count))
        with monkeypatch.context() as patch:
            transport = install_finite_redirect_transport(carrier, patch, rows)
            with pytest.raises(ValueError, match="redirect allowance"):
                carrier.download_input(row, tmp_path / label, clock=clock, seconds=1)
        assert len(transport.requests) == count
        assert not (tmp_path / label).exists()
        assert all(sock.closed and sock.stream.close_calls == 1 for _, sock in responses)


def test_real_redirect_followed_by_http_error_retains_first_error_and_both_closed_originals(carrier, tmp_path, monkeypatch):
    row = input_row(b"never received")
    target_url = "https://release-assets.githubusercontent.com/fixed/refused"
    for later_failure in (False, True):
        first, previous = finite_redirect_response(302, ("Location: " + target_url,))
        final, refused = finite_redirect_response(403, (), body=b"fixed error body")
        clock = Clock()
        if later_failure:
            refused.close_error = OSError("finite final error response close")
            refused.on_close = lambda: setattr(clock, "now", 1)
        with monkeypatch.context() as patch:
            transport = install_finite_redirect_transport(carrier, patch, (
                (row["url"], first, previous), (target_url, final, refused)))
            path = tmp_path / ("after-error-" + str(later_failure))
            with pytest.raises(urllib.error.HTTPError) as caught:
                carrier.download_input(row, path, clock=clock, seconds=1)
        assert caught.value.code == 403
        assert len(transport.requests) == 2 and not path.exists()
        assert first.isclosed() and final.isclosed()
        assert previous.stream.close_calls == refused.stream.close_calls == 1
        if later_failure:
            notes = "\n".join(caught.value.__notes__)
            assert "HTTP response close" in notes and "final acquisition deadline" in notes
