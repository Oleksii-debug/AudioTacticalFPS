"""Authenticate one fixed public Hy-MT3 GGUF and observe inert metadata only.

No native/model process, template, tokenizer, tensor or received code is run.
The old metadata collector supplies the unchanged original framing/error helpers;
this explicit whole-model stage has its own fixed acquisition authority.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import shutil
import ssl
import stat
import subprocess
import sys
import time
import urllib.parse

import inspect_hymt3_inputs as originals
import res09_hymt3_gguf as gguf

ROOT = Path(__file__).resolve().parents[2]
PARENT = "5729995507329fbbfa8fde7e36028e68045ea4aa"
PARENT_TREE = "5edd144ff035ab0cdd740f767d909968dde456e2"
PRODUCT_SOURCE = "1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c"
CORPUS_BLOB = "38e65befbed5872258cb8a0da12fa882f98d9a25"
BRANCH = "refs/heads/verification/res09-hymt3-gguf-eof-20261204"
METADATA_CONTROL = "77d04c02e6089ed2366d9639d7913c2a82757528"
METADATA_TREE = "e9a0774beb13bb7c84fe57637216bbf2de8fa842"
METADATA_RUN, METADATA_JOB = 47335719762, 145050428854
MODEL_NAME = "Hy-MT3-7B-Q8_0.gguf"
MODEL_BYTES = 8725748608
MODEL_SHA256 = "f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849"
MODEL_URL = ("https://huggingface.co/tencent/Hy-MT3-7B-GGUF/resolve/"
             "4447cb3fa166b0a9b7219fe942a7fa979ac46423/" + MODEL_NAME)
PREVIOUS_MODEL_BYTES = 7981928896
MAX_FILE = 10 * 1024**3
MAX_ORIGINALS = 8 * 1024**2
MAX_SMALL = 256 * 1024
RESERVE = 512 * 1024**2
ACQUIRE_SECONDS, TOTAL_SECONDS, SOCKET_SECONDS = 3600, 14400, 30
REDIRECT_HOSTS = frozenset(("huggingface.co", "us.aws.cdn.hf.co", "cas-bridge.xethub.hf.co"))
SOURCE_HELPER = ("carr-library/scripts/inspect_hymt3_inputs.py",
    "f380d692e46369c7291fa63835865b6a87f90ce0",
    "368dd5896f3687624330014f45f6d1886d21d88e9c4e9390a63ec51d9b18c3c0", 32527)
INPUTS = {
    "hf/base/LICENSE.txt": {
        "path": "carr-library/docs/evidence/hy-mt3-7b-feasibility-20261204/actual-77d04c/originals/hf/base/LICENSE.txt",
        "bytes": 9673,
        "sha256": "974b62424d5627567283a4808181293e3ea53894cea7e75341d8e9f5f1b874cc",
        "git_blob_sha1": "7a3099d9e85efe74232548b47874c3fafe71c96c"
    },
    "hf/base/README.md": {
        "path": "carr-library/docs/evidence/hy-mt3-7b-feasibility-20261204/actual-77d04c/originals/hf/base/README.md",
        "bytes": 21221,
        "sha256": "dcba51d1b15ba208a4646ba96440ddae40ba748402051e7c738d20267fca575a",
        "git_blob_sha1": "08571c1adfd84b3597fb1978325ab4b1bafad11e"
    },
    "hf/base/chat_template.jinja": {
        "path": "carr-library/docs/evidence/hy-mt3-7b-feasibility-20261204/actual-77d04c/originals/hf/base/chat_template.jinja",
        "bytes": 662,
        "sha256": "788ac16c5d7bfefc28655928ad524c8f378a44cb24d24fb125d6a5859b167677",
        "git_blob_sha1": "cfa52f550c16e3be14adcf73aa87454840365af2"
    },
    "hf/base/config.json": {
        "path": "carr-library/docs/evidence/hy-mt3-7b-feasibility-20261204/actual-77d04c/originals/hf/base/config.json",
        "bytes": 1349,
        "sha256": "fde831b202d5e43429c43a425d9d3d139e9453502a2dd84f64e362fa0dac983a",
        "git_blob_sha1": "33721a59fe602c4f126fd8e8c93a6598da3657ca"
    },
    "hf/base/generation_config.json": {
        "path": "carr-library/docs/evidence/hy-mt3-7b-feasibility-20261204/actual-77d04c/originals/hf/base/generation_config.json",
        "bytes": 217,
        "sha256": "f786ed6734246caf78549360455c8bd56f6a8dae891a8e276235edb4a02bef47",
        "git_blob_sha1": "6029032f51d6ae962d02e6e291144c1a512ddf94"
    },
    "hf/base/special_tokens_map.json": {
        "path": "carr-library/docs/evidence/hy-mt3-7b-feasibility-20261204/actual-77d04c/originals/hf/base/special_tokens_map.json",
        "bytes": 431,
        "sha256": "c6571f2ee67c36fa93d7f688ee6fd43f5b84784e895f3e6a4eb8c2657379758e",
        "git_blob_sha1": "69616c3ce4f112e9b3b7e24bc0b3cfb6e8a85ad0"
    },
    "hf/base/tokenizer_config.json": {
        "path": "carr-library/docs/evidence/hy-mt3-7b-feasibility-20261204/actual-77d04c/originals/hf/base/tokenizer_config.json",
        "bytes": 37763,
        "sha256": "1fffdb809549222938f4a732645dd984c7c0b2973d592c2d01e05425274317da",
        "git_blob_sha1": "35aaca5bec41602707a6a10c46faa419ddb2b6ab"
    },
    "hf/gguf/Hy-MT3-7B-Q8_0.gguf": {
        "path": "carr-library/docs/evidence/hy-mt3-7b-feasibility-20261204/actual-77d04c/originals/hf/gguf/Hy-MT3-7B-Q8_0.gguf",
        "bytes": 135,
        "sha256": "42c683ed8f4e7d5fd26fc6ce7d73024b019a2232e3415b471da2a5b1e15303ce",
        "git_blob_sha1": "1c139e2b2e90345aa9d71a78292ec1c1a5061a78"
    },
    "hf/gguf/LICENSE.txt": {
        "path": "carr-library/docs/evidence/hy-mt3-7b-feasibility-20261204/actual-77d04c/originals/hf/gguf/LICENSE.txt",
        "bytes": 9673,
        "sha256": "974b62424d5627567283a4808181293e3ea53894cea7e75341d8e9f5f1b874cc",
        "git_blob_sha1": "7a3099d9e85efe74232548b47874c3fafe71c96c"
    },
    "hf/gguf/README.md": {
        "path": "carr-library/docs/evidence/hy-mt3-7b-feasibility-20261204/actual-77d04c/originals/hf/gguf/README.md",
        "bytes": 21327,
        "sha256": "1403a13dc3fcf02af77bc90894bb9b424ba39c663812d7400b36201b98f2da4b",
        "git_blob_sha1": "35287e2b457916b76fb3c65d30f715fe38035b32"
    },
    "inspection.json": {
        "path": "carr-library/docs/evidence/hy-mt3-7b-feasibility-20261204/actual-77d04c/originals/inspection.json",
        "bytes": 83897,
        "sha256": "9bfcd45380f69d9e0de251f31d6b242e9c42abfdda9c1d4553f5189642f32cc3",
        "git_blob_sha1": "f4db665fa18ad56b9fac6d649181b7a6114bddee"
    },
    "prior-hymt2-gguf.json": {
        "path": "carr-library/packaging/hymt3-header-inspection/prior-hymt2-gguf.json",
        "bytes": 7551,
        "sha256": "5bdd1cb4766dd741748919befbb285e823b03d9c5638f1fee2ffe9c1f2ea8d0a",
        "git_blob_sha1": "bb9cfa7c3013a1045d8819fd35d6cdccc287eb14"
    }
}

require, retain, decode = originals.require, gguf.retain, originals.decode


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_nlink, stat.S_IFMT(info.st_mode))


def checked_directory(path):
    path = Path(path)
    require(path.is_absolute() and ".." not in path.parts, "Require an absolute ordinary directory.")
    for item in (path, *path.parents):
        info = item.lstat()
        require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "An owned path contains a nonordinary directory.")
    return path


def plain_file(path):
    path = Path(path)
    checked_directory(path.parent)
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, "st_file_attributes", 0) & 0x400,
            "An input must remain a single-link ordinary file.")
    return info


def checkpoint(cancelled):
    if cancelled():
        raise InterruptedError("The inert header observation was cancelled or exceeded its total allowance.")


def hash_reader(stream, row, cancelled):
    checkpoint(cancelled)
    stream.seek(0)
    digest, count = hashlib.sha256(), 0
    while True:
        checkpoint(cancelled)
        block = stream.read(min(1024**2, row["bytes"] - count + 1))
        checkpoint(cancelled)  # Final data and EOF remain inside the total allowance.
        if not block:
            break
        count += len(block)
        require(count <= row["bytes"], "An authenticated input grew beyond its exact size.")
        digest.update(block)
    require(count == row["bytes"] and digest.hexdigest() == row["sha256"],
            "The whole input differs from its fixed exact bytes/SHA256.")
    stream.seek(0)
    return dict(bytes=count, sha256=digest.hexdigest())


@contextmanager
def authenticated_reader(path, row, *, cancelled=lambda: False, record=None):
    """Retain one original descriptor; full SHA admission precedes caller parsing."""
    require(type(row.get("bytes")) is int and 0 < row["bytes"] <= MAX_FILE,
            "The fixed input exceeds the unchanged 10 GiB allowance.")
    stream, first, before = None, None, None
    if record is not None:
        record.update(status="OPENING", closed=False, before=None, after=None)
    try:
        before = plain_file(path)
        require(before.st_size == row["bytes"], "The original input size changed before opening.")
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
        try:
            stream = os.fdopen(fd, "rb")
        except BaseException as error:
            try:
                os.close(fd)
            except BaseException as later:
                retain(error, later, "Unadopted descriptor close")
            raise
        require(identity(os.fstat(stream.fileno())) == identity(before),
                "The input identity changed during opening.")
        admitted = hash_reader(stream, row, cancelled)
        if record is not None:
            record.update(status="WHOLE_FILE_AUTHENTICATED", before=admitted)
        yield stream
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                final_hash = hash_reader(stream, row, cancelled)
                require(identity(os.fstat(stream.fileno())) == identity(before)
                        and identity(plain_file(path)) == identity(before),
                        "The original descriptor or pathname changed while held.")
                if record is not None:
                    record["after"] = final_hash
            except BaseException as error:
                first = retain(first, error, "Final held-input verification")
            try:
                stream.close()
                if record is not None:
                    record["closed"] = True
            except BaseException as error:
                first = retain(first, error, "Original input descriptor close")
        if record is not None:
            record["status"] = "PASS" if first is None and record["closed"] else "FAIL"
    if first is not None:
        raise first.with_traceback(first.__traceback__)


def source_identity():
    expected = os.environ.get("GITHUB_SHA", "")
    require(len(expected) == 40 and all(c in "0123456789abcdef" for c in expected),
            "The observer requires its literal selected source commit.")
    tool = shutil.which("git")
    require(tool is not None and Path(tool).is_absolute() and Path(tool).is_file(),
            "The existing absolute host Git tool is unavailable.")
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith("GIT_")
           and key.upper() not in {"GH_READ_TOKEN", "GITHUB_TOKEN", "GH_TOKEN", "ACTIONS_RUNTIME_TOKEN"}}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0",
               GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    def git(*args):
        result = subprocess.run([tool, "--no-replace-objects", "-c", "core.fsmonitor=false",
            "-C", str(ROOT), *args], env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20, check=True)
        require(len(result.stdout) <= 1024**2 and len(result.stderr) <= 1024**2,
                "The read-only source inventory exceeds its original allowance.")
        return result.stdout.decode("utf-8").strip()
    require(git("rev-parse", "HEAD") == expected, "The observer source commit changed.")
    require(git("rev-parse", "HEAD^1") == PARENT
            and git("rev-parse", "HEAD^1^{tree}") == PARENT_TREE,
            "The observer must be a direct child of its reviewed metadata proof tree.")
    require(git("rev-parse", "HEAD^:carr-library/src")
            == git("rev-parse", "HEAD:carr-library/src") == PRODUCT_SOURCE,
            "The observer changed the complete application source tree.")
    require(git("rev-parse", "HEAD:carr-library/scripts/res09_quality_cases.py") == CORPUS_BLOB,
            "The unchanged complete 96-pair corpus differs.")
    require(not git("status", "--porcelain=v1", "--untracked-files=all", "--ignored=matching"),
            "The observer source contains changed or extra files.")
    return dict(commit=expected, tree=git("rev-parse", "HEAD^{tree}"), clean=True)


def fixed_metadata(raw):
    require(set(raw) == set(INPUTS), "The complete fixed original metadata inventory differs.")
    for name, row in INPUTS.items():
        value = raw[name]
        require(type(value) is bytes and len(value) == row["bytes"]
                and hashlib.sha256(value).hexdigest() == row["sha256"]
                and originals.git_blob(value) == row["git_blob_sha1"],
                "An original metadata/proof byte identity differs.")
    report = decode(raw["inspection.json"])
    require(report.get("schema") == "resonance-hymt3-read-only-input-inspection/1"
            and report.get("status") == "INSPECTED_NOT_EXECUTED"
            and report.get("source") == dict(commit=METADATA_CONTROL, tree=METADATA_TREE, clean=True)
            and report.get("quality") == "NOT_ACCEPTED" and report.get("model_download") == "NOT_RUN"
            and report.get("gguf_header_and_tensors") == "NOT_OBSERVED",
            "The accepted original metadata inspection authority changed.")
    md = report["result"]["metadata"]
    generation, tokenizer = decode(raw["hf/base/generation_config.json"]), decode(raw["hf/base/tokenizer_config.json"])
    require(md["model_pointer"]["bytes"] == MODEL_BYTES
            and md["model_pointer"]["sha256"] == MODEL_SHA256
            and generation["eos_token_id"] == [127960, 127967]
            and "bos_token_id" not in generation
            and md["generation_bos"]["declaration"] == "ABSENT",
            "The exact original pointer or generation declaration changed.")
    controls = [{"token_id": int(key), "original": value}
                for key, value in sorted(tokenizer["added_tokens_decoder"].items(), key=lambda item: int(item[0]))]
    require(len(controls) == 209 and [row["token_id"] for row in controls] == list(gguf.SPECIAL_IDS)
            and controls == md["original_special_tokens"], "The complete original 209 controls changed.")
    return report, controls


def remaining(deadline, *, clock=time.monotonic):
    value = deadline - clock()
    if value <= 0:
        raise TimeoutError("The fixed complete-model acquisition deadline expired.")
    return min(SOCKET_SECONDS, value)


def checked_url(url, *, initial=False):
    parsed = urllib.parse.urlsplit(url)
    require(type(url) is str and len(url) <= 16384 and parsed.scheme == "https"
            and parsed.hostname in REDIRECT_HOSTS and parsed.username is None
            and parsed.password is None and parsed.port in (None, 443) and not parsed.fragment,
            "The fixed model acquisition left its reviewed HTTPS host set.")
    if initial:
        require(url == MODEL_URL, "Only the fixed immutable Hy-MT3 GGUF URL is admitted.")
    return parsed


def _connect(parsed, timeout):
    connection = http.client.HTTPSConnection(parsed.hostname, port=443, timeout=timeout,
                                             context=ssl.create_default_context())
    return connection


def _receive(response, transport, output, expected, deadline, report, cancelled, *, clock=time.monotonic):
    digest, count = hashlib.sha256(), 0
    while True:
        checkpoint(cancelled)
        timeout = remaining(deadline, clock=clock)
        # CPython closes the response-owned socket after exact Content-Length.
        # A closed HTTPResponse still supplies a nonblocking empty read1().
        if not response.isclosed():
            transport.settimeout(timeout)
        block = response.read1(min(1024**2, expected["bytes"] - count + 1))
        remaining(deadline, clock=clock)  # A late final EOF/data is never admitted.
        if not block:
            break
        require(type(block) is bytes, "The full-model response is not bytes.")
        count += len(block)
        report["received_bytes"] = count
        require(count <= expected["bytes"], "The model response exceeded its exact byte bound.")
        require(output.write(block) == len(block), "The model output write was incomplete.")
        digest.update(block)
        require(shutil.disk_usage(Path(output.name).parent).free >= RESERVE,
                "The model acquisition crossed the unchanged free-space floor.")
    output.flush()
    os.fsync(output.fileno())
    checkpoint(cancelled)
    remaining(deadline, clock=clock)
    require(count == expected["bytes"] and digest.hexdigest() == expected["sha256"],
            "The full model download failed its fixed byte/SHA256 admission.")
    report.update(received_bytes=count, sha256=digest.hexdigest(), whole_file_authenticated=True)


def download_model(path, *, cancelled=lambda: False, report, clock=time.monotonic, connect=_connect):
    expected = dict(bytes=MODEL_BYTES, sha256=MODEL_SHA256)
    require(type(MODEL_BYTES) is int and 0 < MODEL_BYTES <= MAX_FILE,
            "The fixed model exceeds the unchanged 10 GiB file cap.")
    checked_directory(Path(path).parent)
    require(not os.path.lexists(path), "The new model destination already exists.")
    require(shutil.disk_usage(Path(path).parent).free >= MODEL_BYTES + RESERVE + MAX_ORIGINALS,
            "The complete model plus original reserve does not fit before acquisition.")
    report.update(status="ACQUIRING", input_url=MODEL_URL, expected=expected,
                  received_bytes=0, whole_file_authenticated=False, redirect_hosts=[],
                  socket_seconds=SOCKET_SECONDS, acquisition_seconds=ACQUIRE_SECONDS)
    deadline, target = clock() + ACQUIRE_SECONDS, MODEL_URL
    for hop in range(5):
        checkpoint(cancelled)
        parsed = checked_url(target, initial=(hop == 0))
        connection, response, output, first, redirected = None, None, None, None, None
        try:
            connection = connect(parsed, remaining(deadline, clock=clock))
            connection.connect()
            transport = connection.sock  # Borrowed only; response/connection own it.
            require(transport is not None, "The fixed HTTPS connection has no owned transport.")
            transport.settimeout(remaining(deadline, clock=clock))
            request_target = urllib.parse.urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
            connection.request("GET", request_target, headers={
                "Accept-Encoding": "identity", "User-Agent": "Resonance-inert-GGUF-observer/1",
                "Connection": "close"})
            transport.settimeout(remaining(deadline, clock=clock))
            response = connection.getresponse()
            remaining(deadline, clock=clock)
            if response.status in (301, 302, 303, 307, 308):
                require(hop < 4, "The fixed model exceeded its original redirect allowance.")
                redirected = urllib.parse.urljoin(target, response.getheader("Location", ""))
                redirect = checked_url(redirected)
                report["redirect_hosts"].append(redirect.hostname)
            else:
                require(response.status == 200
                        and response.getheader("Content-Encoding", "identity") == "identity"
                        and response.getheader("Content-Range") is None,
                        "Require one complete identity-encoded model response.")
                length = response.getheader("Content-Length")
                require(length is None or (length.isascii() and length.isdigit()
                                           and int(length) == MODEL_BYTES),
                        "The complete response declared the wrong model size.")
                output = Path(path).open("xb")
                _receive(response, transport, output, expected, deadline, report, cancelled, clock=clock)
        except BaseException as error:
            first = error
        for resource, label in ((output, "Model output close"), (response, "Model response close"),
                                (connection, "Model connection close")):
            if resource is not None:
                try:
                    resource.close()
                except BaseException as error:
                    first = retain(first, error, label)
        if first is not None:
            report["status"] = "FAIL"
            raise first.with_traceback(first.__traceback__)
        if redirected is None:
            report["status"] = "WHOLE_FILE_AUTHENTICATED"
            return
        target = redirected
    raise ValueError("The complete-model redirect allowance was exhausted.")


def json_bytes(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode("utf-8") + b"\n"
    require(len(raw) <= MAX_ORIGINALS, "The inert JSON original exceeds its unchanged byte allowance.")
    return raw


def retain_bytes(store, name, raw):
    require(name not in store and type(raw) is bytes
            and len(raw) + sum(len(value) for value in store.values()) <= MAX_ORIGINALS,
            "The complete original evidence exceeds its unchanged byte allowance.")
    store[name] = raw


def write_original(path, raw):
    stream, first = None, None
    try:
        stream = Path(path).open("xb")
        require(stream.write(raw) == len(raw), "An original evidence write was incomplete.")
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        first = error
    if stream is not None:
        try:
            stream.close()
        except BaseException as error:
            first = retain(first, error, "Original evidence output close")
    if first is not None:
        raise first.with_traceback(first.__traceback__)


def observe(output_root, *, output=None, source=source_identity, acquire=download_model,
            parser=gguf.inspect, clock=time.monotonic):
    first, held, evidence, report = None, ExitStack(), {}, {}
    source_before, work, model_record, download = None, None, {}, {}
    deadline = clock() + TOTAL_SECONDS
    cancelled = lambda: clock() >= deadline
    try:
        source_before = source()
        helper_path = ROOT / SOURCE_HELPER[0]
        require(Path(originals.__file__).absolute() == helper_path,
                "The original framing helper has a different import origin.")
        helper_stream = held.enter_context(authenticated_reader(helper_path,
            dict(bytes=SOURCE_HELPER[3], sha256=SOURCE_HELPER[2]), cancelled=cancelled))
        helper_raw = helper_stream.read(SOURCE_HELPER[3] + 1)
        require(originals.git_blob(helper_raw) == SOURCE_HELPER[1]
                and hashlib.sha256(helper_raw).hexdigest() == SOURCE_HELPER[2],
                "The unchanged framing helper bytes differ.")
        candidate = Path(output_root)
        require(candidate.is_absolute() and ".." not in candidate.parts
                and not candidate.is_relative_to(ROOT) and not ROOT.is_relative_to(candidate),
                "Keep the inert model/evidence work outside the exact source tree.")
        checked_directory(candidate.parent)
        require(not os.path.lexists(candidate), "Choose a fresh external inert-observation directory.")
        candidate.mkdir(mode=0o700)
        work = candidate
        raw = {}
        for name, row in INPUTS.items():
            stream = held.enter_context(authenticated_reader(ROOT / row["path"], row, cancelled=cancelled))
            raw[name] = stream.read(row["bytes"] + 1)
            retain_bytes(evidence, "fixed/" + name, raw[name])
        inspection, controls = fixed_metadata(raw)
        model = work / MODEL_NAME
        acquire(model, cancelled=cancelled, report=download)
        require(download.get("status") == "WHOLE_FILE_AUTHENTICATED"
                and download.get("whole_file_authenticated") is True
                and download.get("received_bytes") == MODEL_BYTES
                and download.get("sha256") == MODEL_SHA256,
                "A download must supply exact original whole-file authority before parsing.")
        with authenticated_reader(model, dict(bytes=MODEL_BYTES, sha256=MODEL_SHA256),
                                  cancelled=cancelled, record=model_record) as stream:
            observed = parser(stream, MODEL_BYTES, cancelled=cancelled)
            retain_bytes(evidence, "gguf-observation.json", json_bytes(observed))
            comparison = gguf.compare_prior(observed, decode(raw["prior-hymt2-gguf.json"]),
                                             prior_file_bytes=PREVIOUS_MODEL_BYTES)
            retain_bytes(evidence, "prior-observation-comparison.json", json_bytes(comparison))
            actual = {row["id"]: row for row in observed["all209_control_observations"]}
            control_comparison = [dict(id=row["token_id"], original_hf=row["original"],
                actual_gguf=actual[row["token_id"]],
                piece_equal=(row["original"]["content"] == actual[row["token_id"]]["piece"]))
                for row in controls]
            retain_bytes(evidence, "control-comparison.json", json_bytes(dict(
                all209_originals_compared=True, rows=control_comparison,
                declared_native_roles=observed["declared_runtime_roles"],
                native_effective_eog="NOT_OBSERVED", role_overrides=[],
                generation_configuration=decode(raw["hf/base/generation_config.json"]),
                inference_recipe="NOT_SELECTED", quality="NOT_ACCEPTED")))
        require(model_record.get("status") == "PASS" and model_record.get("closed") is True,
                "The exact original model reader did not finish verification and close.")
    except BaseException as error:
        first = error
    try:
        held.close()
    except BaseException as error:
        first = retain(first, error, "Fixed original source reader cleanup")
    source_after = None
    try:
        source_after = source()
        require(source_before == source_after, "The exact inert observer source changed.")
    except BaseException as error:
        first = retain(first, error, "Final exact source admission")
    report.update(schema="resonance-hymt3-inert-gguf-inspection/1",
        status="OBSERVED_NOT_EXECUTED" if first is None else "FAIL",
        status_scope="OBSERVATION_AND_INPUT_CLOSE_BEFORE_EVIDENCE_DELIVERY",
        source_before=source_before, source_after=source_after,
        metadata_authority=dict(control=METADATA_CONTROL, tree=METADATA_TREE,
            run=METADATA_RUN, job=METADATA_JOB, proof=PARENT),
        model=dict(name=MODEL_NAME, bytes=MODEL_BYTES, sha256=MODEL_SHA256),
        download=download, held_model=model_record,
        whole_file_sha_before_parse_required=True, model_retained_only_in_job_work=True,
        runtime_execution="NOT_RUN", tensor_execution="NOT_RUN", embedded_template_execution="NEVER",
        model_inference="NOT_RUN", quality="NOT_ACCEPTED", original_directional_pairs=96,
        corpus_git_blob_sha1=CORPUS_BLOB,
        old_model_reacquisition="NOT_RUN", header_rewritten=False, role_overrides=[],
        limits=dict(model_file_bytes=MAX_FILE, header_bytes=gguf.MAX_HEADER,
            acquisition_seconds=ACQUIRE_SECONDS, total_seconds=TOTAL_SECONDS,
            socket_seconds=SOCKET_SECONDS, retained_original_bytes=MAX_ORIGINALS),
        originals={name: dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
                   for name, raw in evidence.items()})
    if first is not None:
        report["error"] = originals.error_record(first)
    try:
        retain_bytes(evidence, "inspection.json", json_bytes(report))
    except BaseException as error:
        first = retain(first, error, "Final inert observation receipt")
    # All input/model descriptors have been settled before any original is emitted.
    for name, raw in evidence.items():
        if work is not None:
            try:
                destination = work / "observations" / name
                destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                write_original(destination, raw)
            except BaseException as error:
                first = retain(first, error, "Closed original evidence retention")
        try:
            originals.emit_original(name, raw, output)
        except BaseException as error:
            first = retain(first, error, "Original evidence framing")
    try:
        originals.emit_frame(dict(kind="gguf-inspection-complete",
            status="OBSERVED_NOT_EXECUTED" if first is None else "FAIL",
            source=source_after, files=len(evidence), model_inference="NOT_RUN",
            runtime_executed=False, quality="NOT_ACCEPTED"), output)
    except BaseException as error:
        first = retain(first, error, "Final inert observation frame")
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    return report


def main():
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument("--output", required=True)
    args = arguments.parse_args()
    require(os.environ.get("GITHUB_REPOSITORY") == originals.REPOSITORY
            and os.environ.get("GITHUB_REF") == BRANCH,
            "Use only the exact reviewed inert-observation receiver.")
    observe(args.output)


if __name__ == "__main__":
    main()
