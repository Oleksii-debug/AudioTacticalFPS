"""Explicit Windows preparation of the sealed P8 resource, without inference.

Use "plan" to inspect the fixed inputs. "prepare" requires a new external output
directory, a separate new evidence directory and explicit Apache-2.0 acceptance.
The application environment and default model are never changed. Keep the
evidence/notices with any copied or redistributed derived resource.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import ctypes
import gc
from hashlib import sha1, sha256
import importlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import ssl
import stat
import struct
import subprocess
import sys
import tempfile
from time import monotonic, sleep
import urllib.error
import urllib.parse
import urllib.request
import zipfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parent.parent
LOCK_PATH = ROOT / "packaging/p8-setup/source-lock.json"
LOCK_SHA256 = "9fea293d978da7546358ad6eb4e8d7fc957b79646d057c779d950062673473c0"
SCHEMA = "carr-p8-windows-explicit-preparation/1"
CHUNK = 1024 * 1024
MODEL_HOSTS = frozenset({
    "huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs-us-1.huggingface.co",
    "cdn-lfs-eu-1.huggingface.co", "cas-bridge.xethub.hf.co",
    "us.aws.cdn.hf.co", "us.gcp.cdn.hf.co",
})
WHEEL_HOSTS = frozenset({"files.pythonhosted.org"})
UNSAFE_NAME = re.compile(r'[<>:"|?*\x00-\x1f]')
DEVICE_NAME = re.compile(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)")


class PreparationError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise PreparationError(message)


def decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "Duplicate preparation JSON member.")
            result[key] = value
        return result
    def constant(_):
        raise PreparationError("Nonfinite preparation JSON value.")
    return json.loads(raw.decode("utf-8", errors="strict"),
                      object_pairs_hook=pairs, parse_constant=constant)


def canonical(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2,
                       allow_nan=False) + "\n").encode("utf-8")


def remaining(deadline):
    value = deadline - monotonic()
    require(value > 0, "The fixed preparation deadline expired.")
    return value


def safe_error(exc):
    result = {"type": type(exc).__name__}
    if isinstance(exc, PreparationError) or (type(exc).__name__ == "PreparationError"
            and type(exc).__module__ == "p8_verified_transform"):
        result["message"] = str(exc)[:1000]
    return result


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def plain_file(path, *, maximum, exact=None):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not stat.S_ISLNK(info.st_mode)
            and info.st_nlink == 1
            and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "Preparation needs regular unlinked files.")
    require(0 <= info.st_size <= maximum and (exact is None or info.st_size == exact),
            "A preparation file differs from its fixed byte bound.")
    return info


def directory_chain(path):
    path = Path(path)
    require(path.is_absolute() and ".." not in path.parts, "Use an absolute directory without parent traversal.")
    for item in (*reversed(path.parents), path):
        info = item.lstat()
        require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                "Preparation directories must not be links or reparse points.")
    return path


def hash_file(path, deadline, *, maximum, exact=None):
    before = plain_file(path, maximum=maximum, exact=exact)
    digest = sha256()
    total = 0
    with path.open("rb") as stream:
        require(identity(os.fstat(stream.fileno())) == identity(before),
                "A preparation file changed while opening it.")
        while True:
            remaining(deadline)
            block = stream.read(min(CHUNK, maximum - total + 1))
            if not block:
                break
            total += len(block)
            require(total <= maximum, "A preparation file grew past its bound.")
            digest.update(block)
        require(identity(os.fstat(stream.fileno())) == identity(before),
                "A preparation file changed while reading it.")
    require(identity(path.lstat()) == identity(before) and total == before.st_size,
            "A preparation path changed while reading it.")
    return {"bytes": total, "sha256": digest.hexdigest()}


def read_small(path, maximum):
    before = plain_file(path, maximum=maximum)
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
        require(identity(os.fstat(stream.fileno())) == identity(before),
                "Preparation metadata changed while reading it.")
    require(len(raw) == before.st_size and identity(path.lstat()) == identity(before),
            "Preparation metadata is incomplete or changed.")
    return raw


def verify_pin(actual, row):
    require(actual["sha256"] == row["sha256"]
            and (row.get("bytes") is None or actual["bytes"] == row["bytes"]),
            "A preparation body differs from its sealed identity.")


def load_lock():
    raw = read_small(LOCK_PATH, 128 * 1024)
    require(sha256(raw).hexdigest() == LOCK_SHA256, "The P8 preparation source lock changed.")
    lock = decode(raw)
    require(lock["schema"] == "carr-p8-windows-explicit-preparation-source-lock/1",
            "Unexpected P8 preparation lock schema.")
    return lock, raw


def source_inventory(lock, deadline):
    result = {}
    directory_chain(ROOT)
    for row in lock["source_files"]:
        path = ROOT / row["path"]
        directory_chain(path.parent)
        actual = hash_file(path, deadline, maximum=row["bytes"], exact=row["bytes"])
        verify_pin(actual, row)
        result[row["path"]] = actual
    result["packaging/p8-setup/source-lock.json"] = hash_file(
        LOCK_PATH, deadline, maximum=128 * 1024)
    require(result["packaging/p8-setup/source-lock.json"]["sha256"] == LOCK_SHA256,
            "The P8 preparation lock changed during source verification.")
    result["packaging/prepare_p8_windows.py"] = hash_file(
        Path(__file__).absolute(), deadline, maximum=256 * 1024)
    return result


def load_local(name, relative):
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, "The fixed local preparation module is unavailable.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def windows_python():
    require(os.name == "nt" and sys.platform == "win32"
            and platform.python_implementation() == "CPython"
            and tuple(sys.version_info[:3]) == (3, 11, 18)
            and struct.calcsize("P") == 8 and platform.machine().upper() in ("AMD64", "X86_64"),
            "P8 explicit preparation requires the existing Windows x64 CPython3.11.18 runtime.")


def external_new(path):
    path = Path(path)
    require(path.is_absolute() and ".." not in path.parts, "Select a new absolute external directory.")
    directory_chain(path.parent)
    require(not path.exists() and not path.is_symlink(), "Refusing to replace an existing output or attempt.")
    installation = (ROOT.parent.parent
                    if ROOT.name.casefold() == "p8-setup" and ROOT.parent.name.casefold() == "tools"
                    else ROOT)
    require(not path.is_relative_to(installation) and not installation.is_relative_to(path),
            "P8 preparation must use an external directory outside the application/source tree.")
    require(not UNSAFE_NAME.search(path.name) and path.name == path.name.rstrip(" .")
            and not DEVICE_NAME.match(path.name), "The external directory name is not Windows-safe.")
    return path


def checkpoint(path, value, maximum=16 * 1024 * 1024):
    raw = canonical(value)
    require(len(raw) <= maximum, "The preparation receipt exceeds its fixed metadata bound.")
    temporary = path.with_name(path.name + ".next")
    require(not temporary.exists(), "A prior receipt checkpoint was not consumed.")
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    if path.exists():
        plain_file(path, maximum=maximum)
    os.replace(temporary, path)


def checked_url(url, hosts):
    try:
        value = urllib.parse.urlsplit(url)
        valid = (value.scheme == "https" and value.hostname in hosts
                 and value.username is None and value.password is None
                 and value.port in (None, 443) and not value.fragment)
    except ValueError:
        valid = False
    require(valid, "Unexpected fixed preparation download destination.")
    return value.hostname


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def public_response(url, hosts, deadline, record, opener=None):
    opener = opener or urllib.request.build_opener(
        urllib.request.ProxyHandler({}), NoRedirect(),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    current = url
    for step in range(6):
        host = checked_url(current, hosts)
        record["requests_started"] += 1
        request = urllib.request.Request(current, method="GET", headers={
            "User-Agent": "carr-p8-fixed-windows-preparation/1",
            "Accept-Encoding": "identity", "Accept": "*/*"})
        try:
            response = opener.open(request, timeout=min(20, remaining(deadline)))
        except urllib.error.HTTPError as exc:
            if exc.code not in (301, 302, 303, 307, 308):
                record["response_status"] = exc.code
                exc.close()
                raise PreparationError("The fixed public body request failed.") from None
            location = exc.headers.get("Location")
            exc.close()
            require(step < 5 and type(location) is str and location,
                    "The public body exceeded its redirect bound.")
            current = urllib.parse.urljoin(current, location)
            next_host = checked_url(current, hosts)
            record["redirects"].append({"from_host": host, "to_host": next_host})
            continue
        try:
            record["final_host"] = checked_url(response.geturl(), hosts)
            record["response_status"] = response.status
            return response
        except BaseException:
            response.close()
            raise
    raise PreparationError("The fixed public body exceeded its redirect bound.")


def download(row, destination, deadline, record, budget, maximum_total, *, reader=False, save=lambda: None):
    hosts = WHEEL_HOSTS if reader else MODEL_HOSTS
    checked_url(row["url"], hosts)
    maximum = row["maximum_bytes"]
    record.update(status="STARTED", requests_started=0, redirects=[], bytes_received=0)
    partial = destination.with_name(destination.name + ".partial")
    digest = sha256()
    save()
    try:
        require(not destination.exists() and not partial.exists(), "A first download body already exists.")
        with partial.open("xb") as stream:
            with public_response(row["url"], hosts, deadline, record) as response:
                require(response.status == 200, "Expected one complete HTTP200 body.")
                require(response.headers.get("Content-Encoding") in (None, "identity"),
                        "The public body used a transformed content encoding.")
                length = response.headers.get("Content-Length")
                if length is not None:
                    require(length.isascii() and length.isdecimal() and int(length) <= maximum,
                            "The public body Content-Length exceeds its bound.")
                    if row.get("bytes") is not None:
                        require(int(length) == row["bytes"], "The public body Content-Length differs from its pin.")
                while True:
                    remaining(deadline)
                    block = response.read(min(CHUNK, maximum - record["bytes_received"] + 1))
                    if not block:
                        break
                    record["bytes_received"] += len(block)
                    budget["bytes"] += len(block)
                    require(record["bytes_received"] <= maximum and budget["bytes"] <= maximum_total,
                            "A public body exceeds its per-file or aggregate byte bound.")
                    stream.write(block)
                    digest.update(block)
                stream.flush()
                os.fsync(stream.fileno())
        actual = {"bytes": record["bytes_received"], "sha256": digest.hexdigest()}
        verify_pin(actual, row)
        if row.get("git_blob"):
            raw = read_small(partial, row["maximum_bytes"])
            git = sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
            require(git == row["git_blob"], "An immutable metadata Git blob differs.")
        remaining(deadline)
        os.rename(partial, destination)
        record.update(actual, status="VERIFIED")
    except BaseException as exc:
        record.update(status="ERROR", sha256=digest.hexdigest(), error=safe_error(exc))
        save()
        raise
    save()


def wheel_inventory(path, *, maximum_members, maximum_expanded):
    seen, total, rows = set(), 0, []
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        require(0 < len(entries) <= maximum_members, "The private reader wheel exceeds its member bound.")
        for entry in entries:
            name = entry.filename
            require(entry.orig_filename == name and name and "\\" not in name
                    and not name.startswith("/") and not entry.flag_bits & 1,
                    "The private reader wheel has an unsafe raw member name or encryption.")
            parts = PurePosixPath(name).parts
            require(parts and all(p not in ("", ".", "..") and not UNSAFE_NAME.search(p)
                    and p == p.rstrip(" .") and not DEVICE_NAME.match(p) for p in parts),
                    "The private reader wheel contains a nonportable member.")
            key = name.rstrip("/").casefold()
            require(key not in seen, "The private reader wheel repeats a Windows member path.")
            seen.add(key)
            kind = (entry.external_attr >> 16) & 0o170000
            require(kind in (0, stat.S_IFREG, stat.S_IFDIR), "A private reader wheel member is a link.")
            require(0 <= entry.file_size <= maximum_expanded and entry.compress_type
                    in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED), "Unsupported private reader wheel member.")
            total += entry.file_size
            require(total <= maximum_expanded, "The private reader wheel expands beyond its fixed bound.")
            rows.append({"name": name, "bytes": entry.file_size, "crc32": "%08x" % entry.CRC})
    return {"members": len(rows), "expanded_bytes": total, "entries": rows}


def scratch_size(*roots, deadline=None):
    deadline = monotonic() + 10 if deadline is None else deadline
    total, count = 0, 0
    for root in roots:
        if not root.exists():
            continue
        directory_chain(root)
        for current, dirs, files in os.walk(root, followlinks=False):
            for name in dirs:
                remaining(deadline)
                try:
                    directory_chain(Path(current) / name)
                except FileNotFoundError:
                    # The owned pip/receipt writer may finish a private rename.
                    continue
            for name in files:
                remaining(deadline)
                try:
                    info = plain_file(Path(current) / name, maximum=6 * 1024 ** 3)
                except FileNotFoundError:
                    continue
                total += info.st_size
                count += 1
                require(count <= 50000, "The private preparation exceeded its fixed file count.")
    return total


def clean_environment(temporary):
    allowed = {"systemroot", "windir", "systemdrive", "comspec", "number_of_processors",
               "processor_architecture", "processor_identifier"}
    result = {key: value for key, value in os.environ.items() if key.casefold() in allowed}
    system = next((v for k, v in result.items() if k.casefold() == "systemroot"), None)
    require(system is not None and Path(system).is_absolute(), "The Windows system root is unavailable.")
    result.update(PATH=str(Path(sys.executable).parent) + os.pathsep + str(Path(system) / "System32"),
                  TEMP=str(temporary), TMP=str(temporary), OMP_NUM_THREADS="2",
                  OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
                  PIP_CONFIG_FILE=os.devnull, PIP_DISABLE_PIP_VERSION_CHECK="1",
                  PIP_NO_INDEX="1", PIP_NO_CACHE_DIR="1")
    return result


def verify_worker_job(lock):
    sys.path.insert(0, str(ROOT / "src"))
    from carr_library.audio import windows_job
    api = windows_job._kernel()
    expected = windows_job._job_limits(api, lock["bounds"]["job_committed_memory_bytes"],
                                       lock["bounds"]["cpu_count"])
    return windows_job._verify_job_limits(api, None, expected)


def verify_reader(reader, lock):
    sys.path.insert(0, str(reader))
    expected = lock["reader"]["versions"]
    modules = {"onnx": "onnx", "numpy": "numpy", "protobuf": "google.protobuf",
               "typing_extensions": "typing_extensions", "ml_dtypes": "ml_dtypes"}
    observed = {}
    for name, module_name in modules.items():
        module = importlib.import_module(module_name)
        location = Path(module.__file__).absolute()
        require(location.is_relative_to(reader) and importlib.metadata.version(name) == expected[name],
                "The private reader resolved outside its exact isolated wheel inventory.")
        observed[name] = {"version": importlib.metadata.version(name),
                          "module": str(location.relative_to(reader))}
    require(not any(name == "onnxruntime" or name.startswith("torch") for name in sys.modules),
            "The graph-only worker imported an inference package.")
    return importlib.import_module("onnx"), observed


def install_reader(wheels, reader, work, lock, deadline, report, save):
    """Use the existing pip installer with local authenticated wheels only."""
    remaining(deadline)
    require(not reader.exists(), "A private reader environment already exists.")
    requirements = work / "reader-requirements.txt"
    lines = [str((wheels / row["local"]).absolute().as_uri()) + " --hash=sha256:" + row["sha256"]
             for row in lock["reader"]["files"]]
    requirements.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    command = [sys.executable, "-I", "-m", "pip", "--isolated",
               "--disable-pip-version-check", "install", "--no-index", "--no-deps",
               "--no-cache-dir", "--no-compile", "--no-user", "--ignore-installed",
               "--no-warn-script-location", "--only-binary=:all:", "--require-hashes",
               "--target", str(reader), "--report", str(work / "reader-install.json"),
               "-r", str(requirements)]
    report["reader_install"] = {"status": "STARTED", "network": False,
                                "application_environment_changed": False,
                                "maximum_seconds": lock["reader"]["installer_seconds"]}
    save()
    with (work / "reader-install.stdout").open("xb") as stdout, (
            work / "reader-install.stderr").open("xb") as stderr:
        process = subprocess.Popen(command, cwd=work, env=clean_environment(work / "temporary"),
                                   stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            result = process.wait(timeout=min(lock["reader"]["installer_seconds"], remaining(deadline)))
        except BaseException:
            # The outer private JobProcess retains this child and every descendant.
            # Its bounded family cleanup runs before any resource can be published.
            report["reader_install"]["status"] = "ERROR"
            save()
            raise
    report["reader_install"].update(status="COMPLETE" if result == 0 else "ERROR", exit_code=result)
    save()
    require(result == 0, "The fixed offline private reader installation failed.")
    directory_chain(reader)


def verify_metadata(metadata, lock, core):
    def read(name):
        row = next(r for r in lock["metadata"] if r["local"] == name)
        return read_small(metadata / name, row["maximum_bytes"])
    core.validate_config(core.decode(read("official-config.json")),
                         core.decode(read("publisher-config.json")),
                         core.decode(read("official-logit-config.json")))
    official = core.top_header(read("official-README.md"))
    publisher = core.top_header(read("publisher-README.md"))
    require(official.get("license") == "apache-2.0"
            and publisher.get("license") == "apache-2.0"
            and publisher.get("base_model") == lock["official_repository"],
            "The immutable license or base-model declarations differ.")
    for name, row in (("source-graph.lfs", lock["input_resources"][0]),
                      ("official-tokenizer.lfs", lock["input_resources"][1])):
        pointer = ("version https://git-lfs.github.com/spec/v1\noid sha256:"
                   + row["sha256"] + "\nsize " + str(row["bytes"]) + "\n").encode("ascii")
        require(read(name) == pointer, "An immutable publisher LFS pointer differs.")
    return {"official_license": official["license"], "publisher_license": publisher["license"],
            "publisher_base_model": publisher["base_model"], "scoring_tokens": {"no": 2152, "yes": 9693},
            "historical_api_bodies_refetched": False, "status": "VERIFIED"}


def admit_resource(stage, lock, deadline):
    directory_chain(stage)
    rows = lock["output"]["files"]
    require({p.name for p in stage.iterdir()} == {r["local"] for r in rows},
            "The derived resource must contain exactly its two sealed files.")
    actual = {}
    for row in rows:
        result = hash_file(stage / row["local"], deadline,
                           maximum=row["maximum_bytes"], exact=row["bytes"])
        verify_pin(result, row)
        actual[row["local"]] = result
    require(sum(r["bytes"] for r in actual.values()) == lock["output"]["total_bytes"],
            "The derived resource byte total differs.")
    return actual


def transform_resource(source_graph, stage, lock, core, onnx, report, deadline, save):
    graph_row, tokenizer_row = lock["input_resources"]
    report["source_graph_before"] = hash_file(source_graph, deadline,
        maximum=graph_row["bytes"], exact=graph_row["bytes"])
    verify_pin(report["source_graph_before"], graph_row)
    model = onnx.load_model(str(source_graph), format="protobuf", load_external_data=False)
    destination = stage / "model_no_yes.onnx"
    temporary = stage / "model_no_yes.onnx.partial"
    try:
        report["original_graph"] = core.graph_inventory(onnx, model, deadline)
        report["observed_output_tail"] = core.observed_tail(model)
        save()
        changed = core.compact_head(onnx, model, deadline)
        require(changed.pop("original_graph") == report["original_graph"],
                "The original graph inventory changed before transformation.")
        report["transformation"] = changed
        expected = next(r for r in lock["output"]["files"] if r["local"] == destination.name)
        require(model.ByteSize() == expected["bytes"], "The derived protobuf size differs from the existing resource.")
        require(not destination.exists() and not temporary.exists(), "A derived resource already exists.")
        remaining(deadline)
        onnx.save_model(model, str(temporary), save_as_external_data=False)
        remaining(deadline)
        derived = hash_file(temporary, deadline, maximum=expected["bytes"], exact=expected["bytes"])
        verify_pin(derived, expected)
        os.rename(temporary, destination)
    finally:
        del model
        gc.collect()
    onnx.checker.check_model(str(destination), full_check=False)
    remaining(deadline)
    report["source_graph_after"] = hash_file(source_graph, deadline,
        maximum=graph_row["bytes"], exact=graph_row["bytes"])
    require(report["source_graph_before"] == report["source_graph_after"],
            "The original publisher graph changed during transformation.")
    report["resource_files"] = admit_resource(stage, lock, deadline)
    report["windows_output_equals_first_derived_bytes"] = True
    save()


def worker(request_path):
    windows_python()
    lock, lock_raw = load_lock()
    request_path = Path(request_path).absolute()
    directory_chain(request_path.parent)
    request = decode(read_small(request_path, 128 * 1024))
    require(set(request) == {"schema", "lock_sha256", "evidence", "stage", "deadline", "accepted_apache_2_0"},
            "Unexpected private worker request fields.")
    require(request["schema"] == SCHEMA and request["lock_sha256"] == LOCK_SHA256
            and request["accepted_apache_2_0"] is True
            and type(request["deadline"]) in (int, float), "The private worker request identity differs.")
    deadline = request["deadline"]
    require(0 < remaining(deadline) <= lock["bounds"]["hard_seconds"],
            "The private worker deadline differs from its fixed maximum.")
    evidence, stage = Path(request["evidence"]), Path(request["stage"])
    directory_chain(evidence)
    directory_chain(stage)
    require(request_path == evidence / "worker-request.json" and evidence != stage
            and not evidence.is_relative_to(stage) and not stage.is_relative_to(evidence),
            "The private worker directories overlap.")
    work, metadata = evidence / "work", evidence / "metadata"
    for item in (work, metadata, evidence / "notices"):
        item.mkdir(mode=0o700, exist_ok=False)
    (work / "temporary").mkdir(mode=0o700)
    wheels, reader = work / "wheels", work / "reader"
    source_graph = work / lock["input_resources"][0]["local"]
    wheels.mkdir(mode=0o700)
    began = monotonic()
    report = {
        "schema": SCHEMA, "status": "PREPARATION_ONLY", "execution_status": "STARTED",
        "stage": "source_verification", "first_error": None, "secondary_errors": [],
        "bounds": lock["bounds"], "reader_pin": lock["reader"]["versions"],
        "source_lock_sha256": LOCK_SHA256, "accepted_apache_2_0": True, "downloads": [],
        "model_budget": {"bytes": 0}, "reader_budget": {"bytes": 0},
        "model_calls": 0, "native_model_operator_executions": 0,
        "quality_evaluations": 0, "quality_acceptance": "NOT_ASSESSED",
        "production_activation": False, "prior_results_replaced": False,
        "resource_manifest_sha256": lock["output"]["manifest_sha256"],
        "permanent_sources": {"official_revision": lock["official_revision"],
                              "publisher_revision": lock["source_revision"]},
    }
    receipt = evidence / "worker-receipt.json"
    def save():
        report["elapsed_seconds"] = round(monotonic() - began, 6)
        checkpoint(receipt, report, lock["bounds"]["maximum_receipt_bytes"])
    save()
    try:
        report["source_before"] = source_inventory(lock, deadline)
        report["process_bounds"] = verify_worker_job(lock)
        core = load_local("p8_verified_transform", "src/carr_library/p8_resource_transform.py")
        registry = load_local("p8_verified_registry", "src/carr_library/semantic_p8_registry.py")
        registry.assert_sealed()
        require(registry.manifest_identity() == lock["output"]["manifest_sha256"]
                and registry.manifest()["files"] == lock["output"]["files"],
                "The private preparation differs from the current sealed product resource.")
        report["stage"] = "fixed_acquisition"
        acquisition_deadline = min(deadline, monotonic() + lock["bounds"]["acquisition_seconds"])
        save()
        def acquire(row, destination, is_reader=False):
            entry = {"pin": row, "receipt": {}}
            report["downloads"].append(entry)
            budget = report["reader_budget"] if is_reader else report["model_budget"]
            maximum = (lock["reader"]["maximum_download_bytes"] if is_reader
                       else lock["bounds"]["maximum_model_and_metadata_download_bytes"])
            download(row, destination, acquisition_deadline, entry["receipt"],
                     budget, maximum, reader=is_reader, save=save)
        for row in lock["reader"]["files"]:
            acquire(row, wheels / row["local"], True)
        for row in lock["metadata"]:
            acquire(row, metadata / row["local"])
        report["metadata_verification"] = verify_metadata(metadata, lock, core)
        acquire(lock["input_resources"][0], source_graph)
        acquire(lock["input_resources"][1], stage / "tokenizer.json")
        report["tokenizer_contract"] = core.verify_tokenizer(
            read_small(stage / "tokenizer.json", lock["input_resources"][1]["bytes"]))
        remaining(acquisition_deadline)
        report["stage"] = "private_reader_install"
        report["wheel_inventory"] = {}
        expanded = members = 0
        for row in lock["reader"]["files"]:
            item = wheel_inventory(wheels / row["local"],
                maximum_members=lock["reader"]["maximum_members"],
                maximum_expanded=lock["reader"]["maximum_expanded_bytes"])
            expanded += item["expanded_bytes"]
            members += item["members"]
            require(expanded <= lock["reader"]["maximum_expanded_bytes"]
                    and members <= lock["reader"]["maximum_members"],
                    "The fixed reader inventory exceeds its aggregate expansion bound.")
            report["wheel_inventory"][row["local"]] = item
        report["scratch_bytes"] = scratch_size(evidence, stage, deadline=deadline)
        require(report["scratch_bytes"] <= lock["bounds"]["scratch_bytes"],
                "The preparation scratch bound was exceeded.")
        save()
        install_reader(wheels, reader, work, lock, deadline, report, save)
        onnx, report["reader_versions"] = verify_reader(reader, lock)
        report["stage"] = "exact_graph_transform"
        save()
        transform_deadline = min(deadline, monotonic() + lock["bounds"]["transform_seconds"])
        transform_resource(source_graph, stage, lock, core, onnx, report, transform_deadline, save)
        notices = evidence / "notices"
        license_source = ROOT / lock["license"]["full_text_source"]
        license_raw = read_small(license_source, 128 * 1024)
        require(sha256(license_raw).hexdigest() == lock["license"]["full_text_sha256"],
                "The Apache-2.0 license text changed.")
        (notices / "APACHE_2_LICENSE.txt").write_bytes(license_raw)
        notice = (
            "P8 local derived Qwen3 scoring resource.\n"
            "Official author: " + lock["official_repository"] + " at " + lock["official_revision"] + "\n"
            "Source ONNX publisher: " + lock["source_repository"] + " at " + lock["source_revision"] + "\n"
            "Both immutable model cards declare Apache-2.0. Their complete exact bodies are retained in ../metadata/.\n"
            "Changes: the original quantized graph is restricted to last-position no/yes logits by the recorded exact transform.\n"
            "No inference, quality approval or default activation is implied by preparation.\n"
            "Retain this notice, the license, both model cards and derivation receipt when copying the derived resource.\n")
        (notices / "DERIVATION_NOTICE.txt").write_bytes(notice.encode("utf-8"))
        (evidence / "source-lock.json").write_bytes(lock_raw)
        checkpoint(evidence / "resource-manifest.json", registry.manifest())
        report["stage"] = "complete"
        report["execution_status"] = "COMPLETE"
    except BaseException as exc:
        report["execution_status"] = "ERROR"
        report["first_error"] = {"stage": report["stage"], **safe_error(exc)}
    finally:
        if source_graph.exists() and "source_graph_before" in report and "source_graph_after" not in report:
            try:
                row = lock["input_resources"][0]
                report["source_graph_after"] = hash_file(source_graph, min(deadline, monotonic() + 20),
                    maximum=row["bytes"], exact=row["bytes"])
                require(report["source_graph_before"] == report["source_graph_after"],
                        "The original publisher graph changed during the failed transformation.")
            except BaseException as exc:
                report["secondary_errors"].append({"stage": "source_graph_after", **safe_error(exc)})
                report["execution_status"] = "ERROR"
        try:
            report["source_after"] = source_inventory(lock, deadline)
            require(report.get("source_before") == report["source_after"],
                    "The preparation source changed during the private worker.")
            report["source_unchanged"] = True
        except BaseException as exc:
            error = {"stage": "source_after", **safe_error(exc)}
            if report["first_error"] is None:
                report["first_error"] = error
            else:
                report["secondary_errors"].append(error)
            report["execution_status"] = "ERROR"
        try:
            report["scratch_bytes"] = scratch_size(evidence, stage, deadline=deadline)
            require(report["scratch_bytes"] <= lock["bounds"]["scratch_bytes"],
                    "The preparation scratch bound was exceeded.")
        except BaseException as exc:
            report["secondary_errors"].append({"stage": "scratch_after", **safe_error(exc)})
            report["execution_status"] = "ERROR"
        save()
    return 0 if report["execution_status"] == "COMPLETE" else 2


def bounded_close(process, report):
    report["cleanup"] = {"attempts": [], "status": "UNCONFIRMED"}
    for _ in range(2):
        began = monotonic()
        try:
            require(process.close() is True, "The owned preparation job did not confirm shutdown.")
            report["cleanup"]["attempts"].append({"confirmed": True,
                                                  "elapsed_seconds": round(monotonic() - began, 6)})
            report["cleanup"]["status"] = "QUIESCENT"
            return True
        except BaseException as exc:
            error = safe_error(exc)
            report["cleanup"]["attempts"].append({"confirmed": False,
                "elapsed_seconds": round(monotonic() - began, 6), "error": error})
            if not isinstance(exc, Exception):
                # Process-control signals are fatal even if the bounded retry
                # later confirms quiescence. A successful close retry must not
                # turn an interrupted preparation into a publishable success.
                report["cleanup"]["process_control"] = error
                report["execution_status"] = "ERROR"
                recorded = {"stage": "worker_cleanup", **error}
                if report.get("first_error") is None:
                    report["first_error"] = recorded
                else:
                    report.setdefault("secondary_errors", []).append(recorded)
    return False


def plan():
    lock, _ = load_lock()
    source_inventory(lock, monotonic() + 45)
    return {"schema": SCHEMA, "status": "INERT_PLAN", "network_requests": 0,
            "model_calls": 0, "production_activation": False,
            "license": lock["license"], "python": lock["python"],
            "reader": lock["reader"], "metadata": lock["metadata"],
            "input_resources": lock["input_resources"], "output": lock["output"],
            "bounds": lock["bounds"], "source_lock_sha256": LOCK_SHA256,
            "usage": "prepare --output ABSOLUTE_NEW_PAIR_DIRECTORY --evidence ABSOLUTE_NEW_EVIDENCE_DIRECTORY --accept-apache-2.0",
            "private_reader": "Five pinned wheels installed into a new target directory; existing application packages unchanged.",
            "memory_metric": "Windows job committed memory; no claim of an equivalent reserved virtual-address limit.",
            "quality_acceptance": "NOT_ASSESSED"}


def prepare(output, evidence, *, accepted=False):
    require(accepted is True, "Explicit Apache-2.0 acceptance is required before preparation.")
    windows_python()
    lock, _ = load_lock()
    began = monotonic()
    deadline = began + lock["bounds"]["hard_seconds"]
    source_before = source_inventory(lock, deadline)
    output, evidence = external_new(output), external_new(evidence)
    require(output != evidence and not output.is_relative_to(evidence)
            and not evidence.is_relative_to(output), "Output and evidence must be separate directories.")
    require(output.parent.stat().st_dev == evidence.parent.stat().st_dev,
            "Output and evidence must use the same local volume for bounded staging.")
    require(shutil.disk_usage(output.parent).free >= lock["bounds"]["scratch_bytes"] + 256 * 1024 ** 2,
            "P8 preparation needs six GiB of scratch plus a 256 MiB reserve on the selected volume.")
    evidence.mkdir(mode=0o700)
    stage = Path(tempfile.mkdtemp(prefix=".carr-p8-", dir=output.parent))
    directory_chain(evidence)
    directory_chain(stage)
    report = {
        "schema": SCHEMA, "status": "PREPARATION_ONLY", "execution_status": "STARTED",
        "first_error": None, "secondary_errors": [], "source_lock_sha256": LOCK_SHA256,
        "accepted_apache_2_0": True, "source_before": source_before, "bounds": lock["bounds"],
        "output": str(output), "evidence": str(evidence), "private_stage": str(stage),
        "published": False, "model_calls": 0, "quality_evaluations": 0,
        "quality_acceptance": "NOT_ASSESSED", "production_activation": False,
        "prior_results_replaced": False,
    }
    receipt = evidence / "preparation-receipt.json"
    def save():
        report["elapsed_seconds"] = round(monotonic() - began, 6)
        checkpoint(receipt, report, lock["bounds"]["maximum_receipt_bytes"])
    save()
    process = None
    try:
        checkpoint(evidence / "worker-request.json", {
            "schema": SCHEMA, "lock_sha256": LOCK_SHA256, "evidence": str(evidence),
            "stage": str(stage), "deadline": deadline, "accepted_apache_2_0": True})
        temporary = evidence / "parent-temporary"
        temporary.mkdir(mode=0o700)
        sys.path.insert(0, str(ROOT / "src"))
        from carr_library.audio.windows_job import JobProcess
        command = [str(Path(sys.executable).absolute()), "-I", "-S",
                   str(Path(__file__).absolute()), "--_worker", str(evidence / "worker-request.json")]
        with (evidence / "worker.stdout").open("xb") as stdout, (
                evidence / "worker.stderr").open("xb") as stderr:
            process = JobProcess(command, cwd=evidence, env=clean_environment(temporary),
                                 stdout=stdout, stderr=stderr,
                                 memory_limit_bytes=lock["bounds"]["job_committed_memory_bytes"],
                                 cpu_count=lock["bounds"]["cpu_count"])
            report["process_bounds"] = process.resource_limits
            report["worker_pid"] = process.pid
            save()
            next_size_check = monotonic()
            while process.poll() is None:
                remaining(deadline)
                if monotonic() >= next_size_check:
                    total = scratch_size(evidence, stage, deadline=deadline)
                    require(total <= lock["bounds"]["scratch_bytes"], "The bounded preparation exceeded six GiB of scratch.")
                    for path in (evidence / "worker.stdout", evidence / "worker.stderr",
                                 evidence / "work/reader-install.stdout", evidence / "work/reader-install.stderr"):
                        if path.exists():
                            plain_file(path, maximum=lock["bounds"]["maximum_log_bytes"])
                    next_size_check = monotonic() + 1
                sleep(min(.1, remaining(deadline)))
            report["worker_exit_code"] = process.returncode
        remaining(deadline)
        original = decode(read_small(evidence / "worker-receipt.json", lock["bounds"]["maximum_receipt_bytes"]))
        report["worker_receipt"] = hash_file(evidence / "worker-receipt.json", deadline,
                                            maximum=lock["bounds"]["maximum_receipt_bytes"])
        if original.get("first_error") is not None:
            report["first_error"] = original["first_error"]
        require(bounded_close(process, report), "The owned private preparation process did not confirm cleanup.")
        require(report["cleanup"].get("process_control") is None,
                "The owned private preparation process was interrupted during cleanup; publication is prohibited.")
        require(report["worker_exit_code"] == 0 and original.get("execution_status") == "COMPLETE"
                and original.get("source_unchanged") is True,
                "The first private preparation worker failed; its original receipt remains preserved.")
        report["source_after"] = source_inventory(lock, deadline)
        require(source_before == report["source_after"], "The preparation source changed before publication.")
        report["resource_files"] = admit_resource(stage, lock, deadline)
        report["resource_manifest_sha256"] = lock["output"]["manifest_sha256"]
        report["source_unchanged"] = True
        save()
        remaining(deadline)
        require(not output.exists() and not output.is_symlink(), "The selected resource destination appeared during preparation.")
        publication = load_local("p8_verified_publication", "src/carr_library/file_publication.py")
        publication.publish_directory_no_replace(stage, output)
        # Publication is the commit point. Record it before later receipt I/O.
        report["published"] = True
        report["execution_status"] = "COMPLETE"
        save()
    except BaseException as exc:
        if report["first_error"] is None:
            report["first_error"] = safe_error(exc)
        else:
            report["secondary_errors"].append(safe_error(exc))
        report["execution_status"] = "ERROR"
        cleanup_owner = getattr(exc, "cleanup_owner", None)
        if cleanup_owner is not None:
            cleanup_owner.quiescent_event.wait(10)
            report["constructor_cleanup"] = {"quiescent": cleanup_owner.quiescent,
                "maximum_additional_wait_seconds": 10}
    finally:
        if process is not None and "cleanup" not in report:
            bounded_close(process, report)
        try:
            if "source_after" not in report:
                report["source_after"] = source_inventory(lock, monotonic() + 5)
                report["source_unchanged"] = report["source_after"] == source_before
        except BaseException as exc:
            report["secondary_errors"].append({"stage": "source_after", **safe_error(exc)})
        save()
    return report


def interactive_arguments():
    plan()
    lock, _ = load_lock()
    print("Локальні ресурси пошуку / Local retrieval resources: " + lock["official_repository"])
    print("Модель і вихідні відомості / Model and metadata: "
          + str(lock["bounds"]["maximum_model_and_metadata_download_bytes"]) + " bytes maximum.")
    print("Приватні допоміжні пакети / Private preparation packages: "
          + str(lock["reader"]["maximum_download_bytes"]) + " bytes maximum.")
    print("Потрібне вільне місце / Required free space: 6 GiB + 256 MiB.")
    print("Ліцензія / License: Apache-2.0 — " + str(ROOT / lock["license"]["full_text_source"]))
    print("Файли моделі буде підготовлено окремо. Профіль пошуку залишається неактивним.\n"
          "Model files are prepared separately. The search profile remains inactive.")
    output = input("Нова зовнішня папка ресурсів; Enter — скасувати:\n"
                   "New external resource folder; Enter to cancel:\n> ").strip()
    if not output:
        return None
    evidence = input("Нова зовнішня папка доказів і ліцензій; Enter — скасувати:\n"
                     "New external evidence and license folder; Enter to cancel:\n> ").strip()
    if not evidence:
        return None
    output, evidence = external_new(Path(output)), external_new(Path(evidence))
    require(output != evidence and not output.is_relative_to(evidence)
            and not evidence.is_relative_to(output), "Output and evidence must be separate directories.")
    print("Ресурси / Resources: " + str(output))
    print("Докази й ліцензії / Evidence and licenses: " + str(evidence))
    print("Збережіть обидві папки разом. / Keep both folders together.")
    if input("Прийняти Apache-2.0 та підготувати? Введіть YES:\n"
             "Accept Apache-2.0 and prepare? Enter YES:\n> ").strip() != "YES":
        return None
    return output, evidence


def verify_parent_import_scope():
    """The bundled preparation must not borrow a preloaded application module."""
    source = ROOT / "src"
    for name in ("carr_library", "carr_library.audio", "carr_library.offline_policy",
                 "carr_library.audio.windows_job", "carr_library.audio.cleanup",
                 "carr_library.audio.capture_types"):
        module = sys.modules.get(name)
        if module is None:
            continue
        relative = name.replace(".", "/")
        package = name in ("carr_library", "carr_library.audio")
        expected = source / (relative + ("/__init__.py" if package else ".py"))
        require(Path(getattr(module, "__file__", "")).absolute() == expected,
                "Restart preparation with its exact sealed source environment.")
        if package:
            require(list(getattr(module, "__path__", ())) == [str(expected.parent)],
                    "The preparation package search path differs from its sealed source.")


def parent_main(arguments):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    commands.add_parser("plan", help="Show fixed sources and limits without network or model calls.")
    commands.add_parser("interactive", help="Review the two new external folders and confirm preparation.")
    prepare_parser = commands.add_parser("prepare", help="Prepare one exact local resource in new external directories.")
    prepare_parser.add_argument("--output", required=True, type=Path)
    prepare_parser.add_argument("--evidence", required=True, type=Path)
    prepare_parser.add_argument("--accept-apache-2.0", dest="accept_apache_2_0", action="store_true")
    args = parser.parse_args(arguments)
    try:
        if args.operation == "plan":
            print(json.dumps(plan(), ensure_ascii=False, indent=2, allow_nan=False))
            return 0
        if args.operation == "interactive":
            try:
                selected = interactive_arguments()
            except EOFError:
                selected = None
            if selected is None:
                print("Скасовано / Cancelled.")
                return 0
            report = prepare(*selected, accepted=True)
        else:
            report = prepare(args.output, args.evidence, accepted=args.accept_apache_2_0)
        summary = {key: report.get(key) for key in (
            "schema", "status", "execution_status", "published", "output", "evidence",
            "first_error", "cleanup", "resource_files", "quality_acceptance",
            "production_activation", "model_calls")}
        print(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False))
        return 0 if report["execution_status"] == "COMPLETE" else 2
    except BaseException as exc:
        print(json.dumps({"schema": SCHEMA, "status": "PREPARATION_ONLY",
                          "execution_status": "ERROR", "first_error": safe_error(exc),
                          "model_calls": 0, "quality_acceptance": "NOT_ASSESSED",
                          "production_activation": False}, allow_nan=False))
        return 2


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    if len(arguments) == 2 and arguments[0] == "--_worker":
        # The existing isolated owned child remains unchanged. Its parent holds
        # the installation lease for the complete worker and cleanup lifetime.
        return worker(arguments[1])
    try:
        lock, _ = load_lock()
        source_inventory(lock, monotonic() + 45)
        verify_parent_import_scope()
        leases = load_local("p8_parent_installation_lease", "src/carr_library/installation_lease.py")
        return leases.installed_entrypoint(parent_main)(arguments)
    except SystemExit:
        raise
    except BaseException as exc:
        print(json.dumps({"schema": SCHEMA, "status": "PREPARATION_ONLY",
                          "execution_status": "ERROR", "first_error": safe_error(exc),
                          "model_calls": 0, "quality_acceptance": "NOT_ASSESSED",
                          "production_activation": False}, allow_nan=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
