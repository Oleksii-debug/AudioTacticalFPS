"""Fixed native Hy-MT3 translation investigation, not product admission.

Run exactly the existing 32 synthetic cases in both directions. Reference
translations and checklists are retained for later review, never sent to the
model. The application, previous evidence and production admission stay intact.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack
import ctypes
import hashlib
import http.client
import io
import json
import os
from pathlib import Path, PurePosixPath
import runpy
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

PRODUCT = "8090f6d3b5edfff9bbc0870c8898456e9a6fe815"
PRODUCT_TREE = "9df4b94b3ddb2e6f8decfc8be7c18bec17c9198e"
PINS = {
    "packaging/qwen-owner-inputs.json": "581cb5f9c7ef759eb5d397500c96a5b36b9f25d7",
    "packaging/native-runtime/source-lock.json": "f6452ed7bd1c13da81b04835edf546038e4ee1b6",
    "scripts/windows_companion_process.py": "b5ebe9e69ac0374a6708114f57648bf0804c38e0",
    "scripts/res09_quality_cases.py": "d77768b0b158f978cb94d514e5902cb31966c126",
    "src/carr_library/assistant/translation_qwen.py": "ebf4672138a88bb9d1d7c84ae875f74b7478342d",
    "src/carr_library/audio/capture_process.py": "5f51c4c5ae0d1f6a067ce2ba5c690df4cafcaa27",
    "src/carr_library/audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
    "src/carr_library/audio/capture_types.py": "a94b63e644f800b80b0cb507d52377c8416052bb",
    "src/carr_library/audio/cleanup.py": "f73a023a1078cce32138bfe0d8ba88076f40da4c",
    "src/carr_library/audio/__init__.py": "fa4f87daacff1691f322fa3f67ea92bf0983dd50",
    "src/carr_library/__init__.py": "e1c00d8eef35e3406c7bf4240adea8fd61a2793f",
    "src/carr_library/offline_policy.py": "8af7970729ebdbad82c2ebc6888b78efd140bbe5"
}
MODEL_REPOSITORY = "tencent/Hy-MT3-7B-GGUF"
MODEL_REVISION = "4447cb3fa166b0a9b7219fe942a7fa979ac46423"
MODEL_NAME = "Hy-MT3-7B-Q4_K_M.gguf"
MODEL_ID = "hy-mt3-7b-q4_k_m"
MODEL_BYTES = 5145531232
MODEL_SHA256 = "e08a5098918c6615e1a84fbe714637237bfdc832e17761bdde4bb65878eb17c9"
PORT, SECONDS, MAX_WIRE = 18089, 1800, 2 * 1024**2
RUNTIME_INPUTS_BLOB = "e9ff89171b0fff61ee18405c5f87587eb0c4119b"
RUNTIME_FILES = 36
BOS, ASSISTANT, EOS, SECOND_EOS = 127958, 127962, 127960, 127967
SECOND_STOP = "<|extra_5|>"
SAMPLERS = ["penalties", "temperature", "top_k", "top_p"]
MAX_OUTPUT, CONTEXT = 4096, 8192
DOWNLOAD_HOSTS = frozenset(("github.com", "release-assets.githubusercontent.com",
    "objects.githubusercontent.com", "huggingface.co", "cdn-lfs.huggingface.co",
    "cdn-lfs.hf.co", "cas-bridge.xethub.hf.co", "conda.anaconda.org",
    "us.aws.cdn.hf.co", "us.gcp.cdn.hf.co", "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co"))

def require(condition, message):
    if not condition:
        raise ValueError(message)

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()

def unique(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, "Duplicate JSON field.")
        value[key] = item
    return value

def decode(raw):
    require(type(raw) is bytes and 0 < len(raw) <= 1024**2, "Bounded nonempty response required.")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Non-finite JSON.")))

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode("utf-8")

def save(path, value):
    raw = canonical(value) + b"\n"
    with path.open("xb") as stream:
        stream.write(raw)
    return {"member": path.name, "bytes": len(raw), "sha256": digest(raw)}

def checked_sources(product):
    require(product.is_dir(), "The pinned source checkout is absent.")
    repo = product.parent
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args],
            text=True, encoding="utf-8").strip()
    require(git("rev-parse", "HEAD") == PRODUCT and git("rev-parse", "HEAD^{tree}") == PRODUCT_TREE,
        "Use the exact original product tree.")
    require(git("diff", "--name-only") == "" and git("diff", "--cached", "--name-only") == "",
        "Tracked original product source changed.")
    values = {}
    for name, expected in PINS.items():
        path = product / name
        raw = path.read_bytes()
        require(blob(raw) == expected, "Pinned source bytes changed: " + name)
        values[name] = raw
    return values

def load_source(raw, path):
    namespace = {"__file__": str(path), "__name__": "fixed_trial_source"}
    exec(compile(raw, str(path), "exec"), namespace)
    return namespace

def checked_redirect(url):
    parts = urllib.parse.urlsplit(url)
    require(parts.scheme == "https" and parts.hostname in DOWNLOAD_HOSTS
        and parts.port in (None, 443) and parts.username is None
        and parts.password is None and not parts.fragment and len(url) <= 16384,
        "Unexpected fixed original-input redirect origin: " + parts.scheme[:16] + "://" + str(parts.hostname)[:253])
    return url

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def acquire(url, target, expected, *, exact=None, maximum=None):
    maximum = exact if exact is not None else maximum
    require(type(maximum) is int and maximum > 0, "Exact acquisition bound required.")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    deadline = time.monotonic() + 900
    for hop in range(5):
        checked_redirect(url)
        request = urllib.request.Request(url, headers={"User-Agent": "Resonance-fixed-local-trial/1"})
        try:
            response = opener.open(request, timeout=60)
        except urllib.error.HTTPError as error:
            if error.code not in (301, 302, 303, 307, 308):
                raise RuntimeError("Original input HTTP " + str(error.code)) from None
            location = error.headers.get("Location", "")
            error.close()
            require(type(location) is str and 0 < len(location) <= 16384,
                "The original input redirect has no bounded destination.")
            url = urllib.parse.urljoin(url, location)
            continue
        with response, target.open("xb") as stream:
            require(response.status == 200, "Original input did not return complete bytes.")
            length = response.headers.get("Content-Length")
            require(length is None or length.isdecimal() and int(length) <= maximum,
                "Original input exceeds its byte allowance.")
            count, checksum = 0, hashlib.sha256()
            while True:
                require(time.monotonic() < deadline, "Original input acquisition deadline.")
                block = response.read(1024**2)
                if not block:
                    break
                count += len(block)
                require(count <= maximum, "Original input exceeds its byte allowance.")
                checksum.update(block)
                stream.write(block)
        require((exact is None or count == exact) and checksum.hexdigest() == expected,
            "Original input size or SHA256 differs.")
        return {"bytes": count, "sha256": expected}
    raise RuntimeError("Too many original-input redirects.")

def stage_server(raw, destination, pin):
    require(len(raw) == pin["bytes"] and digest(raw) == pin["sha256"],
        "The independently pinned b6100 runtime archive differs.")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = archive.infolist()
        require(len(members) == len(pin["files"]) and
            {item.filename for item in members} == set(pin["files"]) and
            len({item.filename.casefold() for item in members}) == len(members),
            "Original server ZIP inventory changed.")
        destination.mkdir()
        for item in members:
            expected = pin["files"][item.filename]
            require(item.orig_filename == item.filename and
                len(PurePosixPath(item.filename).parts) == 1 and
                not item.is_dir() and not item.flag_bits & 1 and
                stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG) and
                item.file_size == expected["bytes"], "Invalid original server member.")
            raw_file = archive.read(item)
            require(len(raw_file) == expected["bytes"] and digest(raw_file) == expected["sha256"],
                "An original server member differs.")
            with (destination / item.filename).open("xb") as stream:
                stream.write(raw_file)


def runtime_inputs():
    """An independently reviewed original ZIP inventory, never prepared output."""
    require(type(RUNTIME_INPUTS_BLOB) is str and len(RUNTIME_INPUTS_BLOB) == 40
        and type(RUNTIME_FILES) is int and RUNTIME_FILES > 0,
        "Runtime authority remains closed until its independent inventory is reviewed.")
    path = Path(__file__).with_name("hymt3-runtime-inputs.json")
    raw = path.read_bytes()
    require(0 < len(raw) <= 65536 and blob(raw) == RUNTIME_INPUTS_BLOB,
        "The independently pinned runtime input authority changed.")
    value = decode(raw)
    require(type(value) is dict and set(value) == {"url", "bytes", "sha256", "files"}
        and value["url"] == "https://github.com/ggml-org/llama.cpp/releases/download/b6100/llama-b6100-bin-win-cpu-x64.zip"
        and type(value["bytes"]) is int and value["bytes"] == 14492758
        and value["sha256"] == "131a55fa81969165bbfef15a7f95466655b6ae4b201a088ee316b52074c60bd2"
        and type(value["files"]) is dict and len(value["files"]) == RUNTIME_FILES,
        "The independent original runtime archive identity differs.")
    return value

def checked_inventory(sources, inventory):
    """Rebind prepared records to independent pinned inputs before native use."""
    require(type(inventory) is dict, "A complete native inventory is required.")
    for name in ("packaging/qwen-owner-inputs.json", "packaging/native-runtime/source-lock.json"):
        require(blob(sources[name]) == PINS[name], "Pinned input authority changed.")
    lock = decode(sources["packaging/qwen-owner-inputs.json"])
    native = decode(sources["packaging/native-runtime/source-lock.json"])
    expected, folded = {}, set()
    def add(name, size, checksum):
        path = PurePosixPath(name)
        require(type(name) is str and not path.is_absolute() and path.as_posix() == name
            and all(part not in ("", ".", "..") for part in path.parts)
            and "\\" not in name and ":" not in name and name.casefold() not in folded,
            "Independent native destination is invalid or ambiguous.")
        require(type(checksum) is str and len(checksum) == 64 and
            all(character in "0123456789abcdef" for character in checksum),
            "Independent native checksum is invalid.")
        folded.add(name.casefold())
        expected[name] = {"bytes": size, "sha256": checksum}
    for name, pin in runtime_inputs()["files"].items():
        add("server/" + name, pin["bytes"], pin["sha256"])
    for pin in native["selected_original_files"].values():
        destination = pin["destination"]
        name = ("server/" + PurePosixPath(destination).name
            if destination.startswith("bin/") else destination)
        add(name, pin["size"], pin["sha256"])
    extra = lock["native_extra"]
    add("server/" + extra["destination"], extra["bytes"], extra["sha256"])
    for name, checksum in native["host_python"]["dll_sha256"].items():
        # The original host lock pins the digest, not the length. Its fixed
        # digest independently binds the bytes; the measured length is bounded.
        add("server/" + name, None, checksum)
    add("model/" + MODEL_NAME, MODEL_BYTES, MODEL_SHA256)
    require(len(expected) == RUNTIME_FILES + 9 and set(inventory) == set(expected),
        "Prepared inventory differs from the independent native input set.")
    checked = {}
    for name, pin in expected.items():
        row = inventory[name]
        require(type(row) is dict and set(row) == {"bytes", "sha256"} and
            type(row["bytes"]) is int and row["bytes"] > 0 and
            row["sha256"] == pin["sha256"], "Prepared native bytes lack independent authority: " + name)
        require(row["bytes"] == pin["bytes"] if pin["bytes"] is not None else row["bytes"] <= 1024**2,
            "Prepared native length differs from the independent bound: " + name)
        checked[name] = {"bytes": row["bytes"], "sha256": pin["sha256"]}
    return checked

def checked_preparation(sources, raw):
    prepared = decode(raw)
    require(type(prepared) is dict and set(prepared) == {"schema", "source", "source_tree",
        "inputs", "model_revision", "files", "product_admission", "installed_product"} and
        prepared["schema"] == "hymt3-local-quality-trial-inputs/1" and
        prepared["source"] == PRODUCT and prepared["source_tree"] == PRODUCT_TREE and
        prepared["model_revision"] == MODEL_REVISION and prepared["product_admission"] is False and
        prepared["installed_product"] == "NOT_RUN", "The preparation identity changed.")
    return checked_inventory(sources, prepared["files"])

def confirmed_stop(child, stop, owners):
    result = stop(child)
    require(result is True and getattr(child, "_carr_family_quiescent", False) is True and
        child.poll() is not None and ("127.0.0.1", child.pid) not in owners(PORT),
        "The exact native family has not confirmed shutdown.")

def prepare(product, work):
    sources = checked_sources(product)
    lock = json.loads(sources["packaging/qwen-owner-inputs.json"])
    native = json.loads(sources["packaging/native-runtime/source-lock.json"])
    require(not work.exists() and work.parent.is_dir(), "Use a fresh trial work directory.")
    require(shutil.disk_usage(work.parent).free >= MODEL_BYTES + 3 * 1024**3,
        "Insufficient measured free space for one fixed model and native inputs.")
    work.mkdir()
    reports = work / "evidence"
    reports.mkdir()
    inputs = work / "inputs"
    inputs.mkdir()
    root = work / "Кандидат Hy-MT3 — Ω"
    root.mkdir()
    (root / "model").mkdir()
    records = {}
    for key, filename in (("runtime", "server.zip"), ("native_package", "native.conda")):
        pin = runtime_inputs() if key == "runtime" else lock[key]
        records[filename] = acquire(pin["url"], inputs / filename, pin["sha256"], exact=pin["bytes"])
    host = native["host_python"]
    records["python.tar.gz"] = acquire(host["url"], inputs / "python.tar.gz",
        host["archive_sha256"], maximum=512 * 1024**2)
    records[MODEL_NAME] = acquire("https://huggingface.co/" + MODEL_REPOSITORY +
        "/resolve/" + MODEL_REVISION + "/" + MODEL_NAME, root / "model" / MODEL_NAME,
        MODEL_SHA256, exact=MODEL_BYTES)
    stage_server((inputs / "server.zip").read_bytes(), root / "server", runtime_inputs())
    # Copy only exact original bytes into fixed destinations; never extract paths.
    import zstandard
    wanted = dict(native["selected_original_files"])
    extra = lock["native_extra"]
    wanted[extra["path"]] = {"size": extra["bytes"], "sha256": extra["sha256"],
        "destination": "bin/" + extra["destination"]}
    found = set()
    with zipfile.ZipFile(inputs / "native.conda") as archive:
        count = total = 0
        for info in archive.infolist():
            if not info.filename.endswith(".tar.zst"):
                continue
            with archive.open(info) as compressed, zstandard.ZstdDecompressor().stream_reader(compressed) as stream:
                with tarfile.open(fileobj=stream, mode="r|") as tar:
                    for member in tar:
                        count += 1
                        total += member.size
                        require(count <= 10000 and total <= 64 * 1024**2, "Native archive bound exceeded.")
                        if member.name not in wanted:
                            continue
                        pin = wanted[member.name]
                        require(member.isfile() and member.name not in found and member.size == pin["size"],
                            "Invalid selected original native member.")
                        raw = tar.extractfile(member).read(pin["size"] + 1)
                        require(len(raw) == pin["size"] and digest(raw) == pin["sha256"],
                            "Original native member hash differs.")
                        destination = (root / "server" / Path(pin["destination"]).name
                            if pin["destination"].startswith("bin/") else root / pin["destination"])
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        with destination.open("xb") as output:
                            output.write(raw)
                        found.add(member.name)
    require(found == set(wanted), "Original native selection incomplete.")
    vc_found = set()
    count = total = 0
    with tarfile.open(inputs / "python.tar.gz", "r:gz") as archive:
        for member in archive:
            count += 1
            total += member.size
            require(count <= 10000 and total <= 512 * 1024**2, "Original Python archive bound exceeded.")
            name = PurePosixPath(member.name).name
            if name not in host["dll_sha256"]:
                continue
            require(member.isfile() and name not in vc_found and 0 < member.size <= 1024**2,
                "Ambiguous original host C++ member.")
            raw = archive.extractfile(member).read(member.size + 1)
            require(len(raw) == member.size and digest(raw) == host["dll_sha256"][name],
                "Original host C++ member differs.")
            with (root / "server" / name).open("xb") as output:
                output.write(raw)
            vc_found.add(name)
    require(vc_found == set(host["dll_sha256"]), "Original host C++ members incomplete.")
    inventory = {}
    for path in sorted(root.rglob("*")):
        if path.is_dir():
            continue
        with path.open("rb", buffering=0) as stream:
            inventory[path.relative_to(root).as_posix()] = {
                "bytes": os.fstat(stream.fileno()).st_size, "sha256": hashlib.file_digest(stream, "sha256").hexdigest()}
    inventory = checked_inventory(sources, inventory)
    save(work / "prepared.json", {"schema": "hymt3-local-quality-trial-inputs/1", "source": PRODUCT,
        "source_tree": PRODUCT_TREE, "inputs": records, "model_revision": MODEL_REVISION,
        "files": inventory, "product_admission": False, "installed_product": "NOT_RUN"})
    save(reports / "acquisition.json", {"source": PRODUCT, "model_revision": MODEL_REVISION,
        "inputs": records, "distribution": "PRIVATE_LOCAL_TRIAL_ONLY", "execution": "NOT_RUN"})

def wire(adapter, text, source, target):
    # Exact official single-user Hy-MT3 prompt. No Qwen system, JSON grammar,
    # hidden reference, answer repair or special-token string is sent.
    names = {"en": "English", "uk": "Ukrainian"}
    require(type(source) is str and type(target) is str and source in names
        and target in names and source != target, "Select the two explicit opposite directions.")
    require(type(text) is str and text.strip() and "\0" not in text
        and not adapter["_CONTROL"].search(text), "The selected text is empty or has reserved model tokens.")
    instruction = ("Translate the following text into " + names[target]
        + ". Resolve ambiguous meanings using the surrounding sentence and passage, preserving the same objects, actions and relationships without adding unstated context. Note that you should only output the translated result without any additional explanation:\n\n" + text)
    require(len(instruction.encode("utf-8", errors="strict")) + 64 <= 2048,
        "Trial prompt exceeds unchanged allowance.")
    # b6100 tokenize_mixed adds BOS only to a string or a first string member.
    # The explicit first ID prevents duplicate automatic BOS independently of
    # original GGUF add_bos metadata. Check actual loaded control IDs first.
    return {"model": MODEL_ID, "prompt": [BOS, instruction, ASSISTANT], "stream": False,
        "temperature": 0.0, "seed": 42, "top_k": 20, "top_p": 0.6, "min_p": 0.0,
        "repeat_penalty": 1.05, "repeat_last_n": -1, "samplers": list(SAMPLERS),
        "n_predict": MAX_OUTPUT, "cache_prompt": True, "ignore_eos": False,
        "stop": [SECOND_STOP], "preserved_tokens": [SECOND_STOP],
        "response_fields": list(adapter["_RESPONSE_FIELDS"])}

def rendered_prompt(body):
    require(type(body["prompt"]) is list and len(body["prompt"]) == 3
        and type(body["prompt"][0]) is int and body["prompt"][0] == BOS
        and type(body["prompt"][1]) is str and type(body["prompt"][2]) is int
        and body["prompt"][2] == ASSISTANT, "The exact single-user prompt shape changed.")
    return "<|startoftext|>" + body["prompt"][1] + "<|extra_0|>"

def validated_response(adapter, raw, body, source):
    value = decode(raw)
    ended = ((value.get("stop_type"), value.get("stopping_word")) in
        (("eos", ""), ("word", SECOND_STOP))) if type(value) is dict else False
    require(type(value) is dict and set(value) == set(body["response_fields"]) and
        value["model"] == MODEL_ID and type(value["index"]) is int and value["index"] == 0 and
        value["stop"] is True and ended and value["truncated"] is False and
        value["prompt"] == rendered_prompt(body),
        "Trial response is not a complete exact-source native receipt.")
    counts = value["tokens_evaluated"], value["tokens_predicted"]
    require(all(type(n) is int and n > 0 for n in counts) and counts[0] <= 2048 and
        counts[1] <= MAX_OUTPUT and sum(counts) <= CONTEXT, "Trial token bound changed.")
    settings = value["generation_settings"]
    expected = {"max_tokens": MAX_OUTPUT, "n_predict": MAX_OUTPUT, "seed": 42, "top_k": 20,
        "temperature": 0.0, "top_p": 0.6, "min_p": 0.0, "repeat_penalty": 1.05,
        "repeat_last_n": CONTEXT, "samplers": list(SAMPLERS), "preserved_tokens": [SECOND_EOS],
        "ignore_eos": False, "stream": False, "stop": [SECOND_STOP]}
    require(type(settings) is dict, "Missing trial generation settings.")
    for key, wanted in expected.items():
        actual = settings.get(key)
        if type(wanted) is float:
            require(type(actual) in (int, float) and abs(actual - wanted) < 0.000001,
                "Unexpected trial sampling setting: " + key)
        else:
            require(type(actual) is type(wanted) and actual == wanted,
                "Unexpected trial generation setting: " + key)
    result = value["content"]
    require(type(result) is str and result.strip() and "\0" not in result
        and not adapter["_CONTROL"].search(result), "Trial translation is not plain nonempty text.")
    result.encode("utf-8", errors="strict")
    def ids(text):
        return adapter["Counter"](token for token in adapter["_IDENTIFIER"].findall(text)
            if "_" in token or any(char.isdigit() for char in token))
    require(ids(source) == ids(result), "Trial changed an exact identifier.")
    return result, {"input": counts[0], "output": counts[1]}

def validate_special_tokens(value):
    require(type(value) is dict and set(value) == {"tokens"}
        and type(value["tokens"]) is list and all(type(token) is int for token in value["tokens"])
        and value["tokens"] == [BOS, ASSISTANT, EOS, SECOND_EOS],
        "The actual loaded official template or ending token IDs differ.")

def request(route, body=None, timeout=1):
    connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=timeout)
    try:
        connection.request("GET" if body is None else "POST", route,
            body=None if body is None else canonical(body),
            headers={} if body is None else {"Content-Type": "application/json"})
        response = connection.getresponse()
        raw = response.read(1024**2 + 1)
        require(len(raw) <= 1024**2, "Native response byte allowance exceeded.")
        return response.status, raw
    finally:
        connection.close()

def file_identity(path):
    value = path.stat(follow_symlinks=False)
    require(stat.S_ISREG(value.st_mode) and not path.is_symlink(), "Regular original file required.")
    return value.st_dev, value.st_ino, value.st_size

def hash_held(path, stream, original, expected):
    held_stat = os.fstat(stream.fileno())
    require(file_identity(path) == original and
        (held_stat.st_dev, held_stat.st_ino, held_stat.st_size) == original and
        held_stat.st_size == expected["bytes"],
        "The original native file identity changed.")
    os.lseek(stream.fileno(), 0, os.SEEK_SET)
    checksum, count = hashlib.sha256(), 0
    while True:
        block = os.read(stream.fileno(), 1024**2)
        if not block:
            break
        count += len(block)
        require(count <= expected["bytes"], "The retained native file grew.")
        checksum.update(block)
    require(count == expected["bytes"] and checksum.hexdigest() == expected["sha256"]
        and file_identity(path) == original and
        (os.fstat(stream.fileno()).st_dev, os.fstat(stream.fileno()).st_ino, os.fstat(stream.fileno()).st_size) == original,
        "The retained original native bytes changed.")

def run(product, work):
    require(os.name == "nt" and sys.version_info[:3] == (3, 11, 9) and
        sys.flags.isolated and sys.flags.utf8_mode and ctypes.sizeof(ctypes.c_void_p) == 8,
        "The exact isolated Windows x64 control interpreter is required.")
    sources = checked_sources(product)
    adapter = load_source(sources["src/carr_library/assistant/translation_qwen.py"],
        product / "src/carr_library/assistant/translation_qwen.py")
    corpus = load_source(sources["scripts/res09_quality_cases.py"], product / "scripts/res09_quality_cases.py")
    require(len(corpus["CASES"]) == 32 and len({row[0] for row in corpus["CASES"]}) == 32,
        "The complete frozen corpus is required.")
    ownership = load_source(sources["scripts/windows_companion_process.py"],
        product / "scripts/windows_companion_process.py")
    sys.path.insert(0, str(product / "src"))
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    root, evidence = work / "Кандидат Hy-MT3 — Ω", work / "evidence"
    inventory = checked_preparation(sources, (work / "prepared.json").read_bytes())
    state = work / "native-state"
    state.mkdir()
    report = {"schema": "hymt3-local-quality-trial/1", "status": "FAIL", "source": PRODUCT,
        "source_tree": PRODUCT_TREE, "model_repository": MODEL_REPOSITORY, "model_revision": MODEL_REVISION,
        "model_sha256": MODEL_SHA256, "model_bytes": MODEL_BYTES, "wire_protocol": "hymt3-b6100-context-greedy/1",
        "product_admission": False, "installed_product": "NOT_RUN", "linguistic_quality": "NOT_REVIEWED",
        "human_review": "NOT_RUN", "loaded_weight_values": "NOT_ATTESTED", "cases": [], "owned_cleanup": "NOT_RUN", "native_bytes_unchanged": False}
    child = None
    readers, reader_errors = [], []
    wire_path = evidence / "wire.jsonl"
    def drain(pipe, destination):
        try:
            with destination.open("xb") as output:
                remaining = 2 * 1024**2
                while True:
                    block = pipe.read(4096)
                    if not block:
                        break
                    if remaining:
                        kept = block[:remaining]
                        output.write(kept)
                        remaining -= len(kept)
        except Exception as error:
            reader_errors.append(type(error).__name__ + ": " + str(error))
        finally:
            pipe.close()
    primary = None
    with ExitStack() as stack:
        held = []
        require({path.relative_to(root).as_posix() for path in root.rglob("*") if not path.is_dir()}
            == set(inventory), "Prepared native inventory changed.")
        for name, expected in inventory.items():
            path = root / name
            stream = stack.enter_context(path.open("rb", buffering=0))
            original = file_identity(path)
            hash_held(path, stream, original, expected)
            held.append((path, stream, original, expected))
        try:
            ownership["refuse_occupied_port"](PORT)
            environment = {key: value for key, value in os.environ.items()
                if not key.upper().startswith(("LLAMA_", "GGML_", "GGUF_", "HF_", "HTTP_", "HTTPS_", "ALL_PROXY"))
                and key.upper() not in ("FFREPORT", "SSLKEYLOGFILE")}
            system_root = environment.get("SystemRoot") or environment.get("SYSTEMROOT")
            require(bool(system_root), "Original Windows system path is absent.")
            environment.update(PATH=os.pathsep.join((str(root / "server"), str(Path(system_root) / "System32"))),
                HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1",
                TMP=str(state), TEMP=str(state), TMPDIR=str(state))
            argv = [str(root / "server/llama-server.exe"), "--host", "127.0.0.1", "--port", str(PORT),
                "--model", "model/" + MODEL_NAME, "--alias", MODEL_ID, "--ctx-size", str(CONTEXT),
                "--parallel", "1", "--threads", "2", "--n-gpu-layers", "0", "--seed", "42", "--n-predict", str(MAX_OUTPUT)]
            started = time.monotonic()
            deadline = started + SECONDS
            child = start_owned_process(argv, cwd=root, env=environment)
            report.update(pid=child.pid, command=argv)
            for name in ("stdout", "stderr"):
                thread = threading.Thread(target=drain, args=(getattr(child, name), evidence / ("server-" + name + ".log")), daemon=True)
                thread.start()
                readers.append(thread)
            def alive():
                require(time.monotonic() < deadline and child.poll() is None and not reader_errors and
                    ownership["listener_owners"](PORT) == {("127.0.0.1", child.pid)},
                    "The exact native owner, diagnostics or aggregate deadline changed.")
            startup = started + 180
            while True:
                require(child.poll() is None and time.monotonic() < startup and not reader_errors,
                    "The candidate did not reach native readiness in180seconds.")
                owners = ownership["listener_owners"](PORT)
                require(not owners or owners == {("127.0.0.1", child.pid)}, "Foreign listener encountered.")
                if owners:
                    status, raw = request("/health")
                    if status == 200:
                        require(decode(raw) == {"status": "ok"}, "Unexpected loaded-health response.")
                        break
                    require(status == 503, "Unexpected loading status.")
                time.sleep(0.05)
            alive()
            status, raw = request("/v1/models")
            models = decode(raw)
            require(status == 200 and models.get("object") == "list" and len(models.get("data", [])) == 1 and
                models["data"][0].get("id") == MODEL_ID and models["data"][0].get("owned_by") == "llamacpp",
                "The candidate model declaration differs.")
            report["model_declaration"] = models
            token_body = {"content": "<|startoftext|><|extra_0|><|eos|><|extra_5|>",
                "add_special": False, "parse_special": True, "with_pieces": False}
            status, token_raw = request("/tokenize", token_body)
            require(status == 200, "The actual loaded tokenizer was not observed.")
            token_record = decode(token_raw)
            validate_special_tokens(token_record)
            report["actual_special_tokens"] = {"request": token_body, "bytes": len(token_raw),
                "sha256": digest(token_raw), "utf8": token_raw.decode("utf-8"), "response": token_record}
            alive()
            with wire_path.open("xb") as output:
                wire_bytes = 0
                def record(value):
                    nonlocal wire_bytes
                    raw_record = canonical(value) + b"\n"
                    wire_bytes += len(raw_record)
                    require(wire_bytes <= MAX_WIRE, "Bounded synthetic wire exceeded.")
                    output.write(raw_record)
                    output.flush()
                for source, target, field in (("en", "uk", 1), ("uk", "en", 2)):
                    for case in corpus["CASES"]:
                        alive()
                        text = case[field]
                        body = wire(adapter, text, source, target)
                        row = {"id": case[0], "direction": source + "-" + target,
                            "source": text, "reference": case[2 if field == 1 else 1],
                            "checklist": case[3], "status": "FAIL", "linguistic_quality": "NOT_REVIEWED"}
                        record({"kind": "request", "id": case[0], "direction": row["direction"],
                            "body": body, "sha256": digest(canonical(body))})
                        before = time.monotonic()
                        try:
                            status, raw = request("/completion", body, timeout=min(90, deadline - before))
                            record({"kind": "response", "id": case[0], "direction": row["direction"],
                                "status": status, "bytes": len(raw), "sha256": digest(raw),
                                "utf8": raw.decode("utf-8", errors="backslashreplace")})
                            require(status == 200, "Native completion was not successful.")
                            translated, tokens = validated_response(adapter, raw, body, text)
                            row.update(status="COMPLETE_RECEIPT", translation=translated, tokens=tokens)
                        except Exception as error:
                            row["error"] = type(error).__name__ + ": " + str(error)
                        row["seconds"] = round(time.monotonic() - before, 3)
                        report["cases"].append(row)
                        print(json.dumps({"trial_case": row}, ensure_ascii=True), flush=True)
                        alive()
            require(len(report["cases"]) == 64 and all(row["status"] == "COMPLETE_RECEIPT" for row in report["cases"]),
                "One or more complete native translation receipts failed.")
            report.update(status="COMPLETE_MECHANICAL_TRIAL", elapsed_seconds=round(time.monotonic() - started, 3))
        except BaseException as error:
            primary = error
            report["error"] = type(error).__name__ + ": " + str(error)
        finally:
            try:
                if child is not None:
                    confirmed_stop(child, stop_owned_process, ownership["listener_owners"])
                for reader in readers:
                    reader.join(timeout=2)
                    require(not reader.is_alive(), "A native diagnostic reader did not settle.")
                require(not reader_errors, "A native diagnostic reader failed.")
                report["owned_cleanup"] = "PASS"
                for item in held:
                    hash_held(*item)
                checked_sources(product)
                report["native_bytes_unchanged"] = True
            except BaseException as error:
                report["status"] = "FAIL"
                report["cleanup_error"] = type(error).__name__ + ": " + str(error)
                if primary is None:
                    primary = error
            record = save(evidence / "qualification.json", report)
            print(json.dumps({"trial_receipt": record, "status": report["status"],
                "actual_posts": len(report["cases"]), "linguistic_quality": "NOT_REVIEWED",
                "product_admission": False}, ensure_ascii=True), flush=True)
    if primary is not None:
        raise primary
    return report

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "run"))
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    product, work = args.product.resolve(strict=True), args.work.absolute()
    if args.phase == "prepare":
        prepare(product, work)
    else:
        run(product, work)

if __name__ == "__main__":
    main()
