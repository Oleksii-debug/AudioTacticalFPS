"""Read two exact original ACE configuration JSON files; execute no model."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import types
import unittest
import urllib.request

SUPPORT_BLOB = "93b374510fe07c2ed0e2da9f3c5d57e7149db49b"
INPUT_BLOB = "a8f2676d9368fabef8f0d921cc4f8ea2815104a7"
MODEL_SHA = "19671f406d603126926c1b7e2adc169acbcade22"
ROWS = (
    {
        "path": "vae/config.json", "bytes": 425,
        "sha256": "14e019904df567f26df750317a70e2bd08f9f8f3c40ff4a24c97d1cd3f20ccd2",
        "git_blob": "f49eb7b261dde15ed29c0fa1e790251dcecbd280",
        "url": "https://huggingface.co/ACE-Music/Ace-Step1.5/resolve/" + MODEL_SHA + "/vae/config.json?download=true",
    },
    {
        "path": "acestep-v15-turbo/config.json", "bytes": 1968,
        "sha256": "74745ff704ea49164c3d2d1c99fc0670f3fc635a869f0aec2d1311e6a52d400a",
        "git_blob": "6a0b5c09a654614302947fd1d7041f7ed0764d8c",
        "url": "https://huggingface.co/ACE-Music/Ace-Step1.5/resolve/" + MODEL_SHA + "/acestep-v15-turbo/config.json?download=true",
    },
)


def support(checkout):
    from hashlib import sha1
    path = Path(checkout) / ".github/scripts/inspect_acestep_silence_latent.py"
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > 65536:
        raise ValueError("Use the exact ordinary previously executed passive support.")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        raw = stream.read(65537)
        after = os.fstat(stream.fileno())
    def identity(value):
        return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)
    if not (identity(before) == identity(opened) == identity(after) == identity(path.lstat())):
        raise ValueError("The exact passive support changed while held.")
    if len(raw) != before.st_size or sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() != SUPPORT_BLOB:
        raise ValueError("The independently pinned passive support bytes changed.")
    name = "_resonance_exact_ace_passive_support"
    if name in sys.modules:
        raise ValueError("Do not replace another imported support module.")
    module = types.ModuleType(name)
    module.__file__ = str(path)
    sys.modules[name] = module
    try:
        # Execute only the independently pinned diagnostic source, never acquired data.
        exec(compile(raw, str(path), "exec", dont_inherit=True, optimize=sys.flags.optimize), module.__dict__)
    except BaseException:
        del sys.modules[name]
        raise
    return module


def unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate original configuration key.")
        result[name] = value
    return result


def nonfinite(value):
    raise ValueError("Nonfinite JSON configuration token: " + value)


def config_record(raw, row, api):
    api.checked_bytes(raw, row["bytes"], row["sha256"])
    if api.git_blob(raw) != row["git_blob"]:
        raise ValueError("The original configuration Git object identity changed.")
    text = raw.decode("utf-8")
    value = json.loads(text, object_pairs_hook=unique, parse_constant=nonfinite)
    if type(value) is not dict or not value:
        raise ValueError("One nonempty original JSON object is required.")
    return {"path": row["path"], "bytes": len(raw), "sha256": api.digest(raw),
            "git_blob": api.git_blob(raw), "raw_utf8": text, "parsed": value}


def original_inputs(checkout, api):
    raw = api.ordinary_bytes(Path(checkout) / "carr-library/packaging/acestep-cpu-inputs.json", 128 * 1024)
    if api.git_blob(raw) != INPUT_BLOB:
        raise ValueError("Use the unchanged independent original input lock.")
    value = json.loads(raw)
    if (value["product_sha"] != api.PRODUCT_SHA or value["source"]["revision"] != api.UPSTREAM_SHA
            or value["model"]["repository"] != "ACE-Music/Ace-Step1.5"
            or value["model"]["revision"] != MODEL_SHA):
        raise ValueError("The original application, upstream and model revisions changed.")
    for row in ROWS:
        found = [item for item in value["model"]["files"] if item["path"] == row["path"]]
        if found != [row]:
            raise ValueError("Only the two original independently pinned configuration files may be read.")
    if sum(row["bytes"] for row in ROWS) != 2393:
        raise ValueError("The combined original configuration byte bound changed.")


def acquire(row, api):
    request = urllib.request.Request(api.allowed_url(row["url"]), headers={
        "User-Agent": "Resonance-exact-ACE-config-observation/1", "Accept-Encoding": "identity"})
    with urllib.request.build_opener(api.FixedRedirects()).open(request, timeout=20) as response:
        api.allowed_url(response.geturl())
        if response.status != 200:
            raise ValueError("The exact original public configuration GET failed.")
        declared = response.headers.get("Content-Length")
        if declared is not None and int(declared) != row["bytes"]:
            raise ValueError("The original configuration advertised another size.")
        raw = response.read(row["bytes"] + 1)
    return config_record(raw, row, api)


def observe(checkout, output, api):
    report = {"schema": "resonance-acestep-original-config-observation/1", "status": "FAIL",
        "diagnostic_source_commit": os.environ.get("GITHUB_SHA"),
        "product_sha": api.PRODUCT_SHA, "source_revision": api.UPSTREAM_SHA,
        "model_revision": MODEL_SHA, "input_lock_git_blob": INPUT_BLOB,
        "original_five_stage_receipt_sha256": api.REFERENCE_SHA,
        "original_native_qualification_status": "FAIL", "new_inference": "NOT_RUN",
        "model_weights_acquired": False, "model_code_executed": False,
        "quality": "NOT_ATTESTED", "configurations": []}
    error = None
    try:
        original_inputs(checkout, api)
        for row in ROWS:
            report["configurations"].append(acquire(row, api))
        report["status"] = "ORIGINAL_CONFIGURATIONS_OBSERVED"
    except BaseException as caught:
        error = caught
        report["error"] = type(caught).__name__ + ": " + str(caught)[:4096]
    finally:
        api.write_new(Path(output) / "model-configs.json", report)
    if error is not None:
        raise error
    print(json.dumps({"status": report["status"], "bytes": 2393, "new_inference": "NOT_RUN"}))


API = None


def fixture(raw):
    return {"path": "fixture/config.json", "bytes": len(raw),
            "sha256": sha256(raw).hexdigest(), "git_blob": API.git_blob(raw)}


class Contracts(unittest.TestCase):
    def test_real_utf8_json_file_preserves_original_bytes(self):
        raw = '{"name":"Українська проба Ω","size":64}\r\n'.encode("utf-8")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_bytes(raw)
            value = config_record(API.ordinary_bytes(path, 4096), fixture(raw), API)
            self.assertEqual(value["raw_utf8"].encode("utf-8"), raw)
            self.assertEqual(value["parsed"], {"name": "Українська проба Ω", "size": 64})
            self.assertEqual(value["sha256"], sha256(raw).hexdigest())

    def test_valid_reformatted_json_cannot_borrow_original_hash(self):
        raw = b'{"channels":64}\n'
        changed = b'{ "channels": 64 }\n'
        with self.assertRaisesRegex(ValueError, "independently pinned"):
            config_record(changed, fixture(raw), API)

    def test_hash_correct_duplicate_keys_are_not_silently_overwritten(self):
        raw = b'{"channels":64,"channels":32}'
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            config_record(raw, fixture(raw), API)

    def test_size_and_git_object_are_independently_required(self):
        raw = b'{"channels":64}'
        for change in ({"bytes": len(raw) + 1}, {"git_blob": "0" * 40}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                config_record(raw, dict(fixture(raw), **change), API)

    def test_hash_correct_malformed_nonfinite_or_nonobject_json_is_refused(self):
        for raw in (b'{"x":', b'{"x":NaN}', b'[]', b'{}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                config_record(raw, fixture(raw), API)

    def test_result_publication_cannot_overwrite_original_observation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model-configs.json"
            API.write_new(path, {"status": "original"})
            before = path.read_bytes()
            with self.assertRaises(FileExistsError):
                API.write_new(path, {"status": "replacement"})
            self.assertEqual(path.read_bytes(), before)


def main():
    global API
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if not sys.flags.isolated or not sys.dont_write_bytecode or not sys.flags.utf8_mode:
        raise RuntimeError("Use the isolated UTF-8 bytecode-free control interpreter.")
    checkout, output = args.checkout.resolve(strict=True), args.output.resolve(strict=True)
    if output.is_relative_to(checkout) or checkout.is_relative_to(output):
        raise ValueError("Keep owned observation text outside exact source.")
    API = support(checkout)
    original_inputs(checkout, API)
    if args.self_test:
        result = unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Contracts))
        passed = result.wasSuccessful() and result.testsRun == 6 and not result.skipped
        report = {"status": "PASS" if passed else "FAIL", "tests": result.testsRun,
            "failures": len(result.failures), "errors": len(result.errors),
            "skipped": len(result.skipped), "acquisition": "NOT_RUN"}
        API.write_new(output / "source-contracts.json", report)
        print(json.dumps(report, sort_keys=True))
        return 0 if passed else 1
    observe(checkout, output, API)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
