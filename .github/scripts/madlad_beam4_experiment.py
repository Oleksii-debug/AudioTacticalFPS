"""One isolated MADLAD beam-width experiment; no product or quality-oracle edits.

The exact original service and application probe run unchanged. A constructor
proxy only forwards translate_batch with beam_size=4 instead of the original 2.
Historical and new raw outputs are retained for review, never replaced or scored
as a professional quality pass.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import importlib.metadata
from io import BytesIO
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from zipfile import ZipFile

PRODUCT_SHA = "0eb9fa05721885e83b79dd007ed70ddc49909e71"
PRODUCT_TREE = "a6251f000dc59b0acb5873bf5fdfd40048a9c731"
HISTORICAL_SHA = "d809b88a0fb10ad445434c73e93b191e86458d98"
ARCHIVE_SHA = "ea96d3c0febc1fa9c2b3482512f31f2861ed02e88355aba2a41ef97fb832d815"
TRIAGE_SHA = "c8a1d534a64fca480341058a5c69c775d47e87fd095efd959b21222fdaaf8ed1"
HISTORY = "docs/acceptance/res09-madlad-runtime-20261203"
SOURCE_BLOBS = {
    "scripts/res09_madlad_diagnostic.py": "d6c482b18576baf26df6a320f9ae0f97f24bbfda",
    "scripts/res09_local_runtime_probe.py": "48dfc841f65baae52cedc31f51641d00eeddbe2f",
    "scripts/res09_quality_cases.py": "d77768b0b158f978cb94d514e5902cb31966c126",
    "scripts/res09_historical_audit/verify_comparison.py": "799e98d67c60def48a86eaf6324928a05f047a1d",
}
MODULE_PATHS = {
    **{name: "src/" + name.replace(".", "/") + ".py" for name in (
        "carr_library.providers", "carr_library.assistant.translation",
        "carr_library.assistant.translation_state", "carr_library.assistant.translation_structure",
        "carr_library.assistant.translation_local", "carr_library.assistant.translation_literals")},
    "res09_local_runtime_probe": "scripts/res09_local_runtime_probe.py",
    "res09_quality_cases": "scripts/res09_quality_cases.py",
}
MODEL_ROOT = "https://huggingface.co/Nextcloud-AI/madlad400-3b-mt-ct2-int8/resolve/aa32bbdeba7880eff2096ec044cb155a340a9400/"
MODEL_LIMITS = {"model.bin": 2950208329, "spiece.model": 4427844, "config.json": 16384,
                "shared_vocabulary.json": 8000000, "README.md": 100000}
DIRECTIONS = ("en-uk", "uk-en")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Ambiguous JSON record.")
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))


def write(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


def git(product, *arguments):
    return subprocess.check_output(["git", "-C", str(product.parent), *arguments],
                                   timeout=20, text=True).strip()


def source_identity(product):
    require(git(product, "rev-parse", "HEAD") == PRODUCT_SHA
            and git(product, "rev-parse", "HEAD^{tree}") == PRODUCT_TREE,
            "Use the separate exact unchanged product checkout.")
    require(not git(product, "status", "--porcelain"), "The product source checkout changed.")
    for name, expected in SOURCE_BLOBS.items():
        raw = (product / name).read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        require(actual == expected, "The frozen service, probe or oracle changed: " + name)
        compile(raw, str(product / name), "exec")
    return {name: file_hash(product / path) for name, path in MODULE_PATHS.items()}


def historical(product):
    """Read held, originally pinned evidence; do not invoke a model or HTTP."""
    raw = (product / HISTORY / "original-model-evidence.zip").read_bytes()
    require(len(raw) == 336764 and digest(raw) == ARCHIVE_SHA, "Historical evidence bytes changed.")
    triage_raw = (product / HISTORY / "quality-triage.json").read_bytes()
    require(len(triage_raw) == 67038 and digest(triage_raw) == TRIAGE_SHA, "Historical triage changed.")
    triage = decode(triage_raw)
    require(triage["product_sha"] == HISTORICAL_SHA and triage["archive_sha256"] == ARCHIVE_SHA
            and triage["human_bilingual_review"] == "NOT_RUN"
            and triage["professional_linguistic_acceptance"] == "FAIL"
            and triage["automatic_reference_replacement"] is False,
            "Historical runtime and linguistic scope changed.")
    common = runpy.run_path(str(product / "scripts/res09_historical_audit/verify_comparison.py"))
    quality = runpy.run_path(str(product / "scripts/res09_quality_cases.py"))
    cases, reports = {}, {}
    with ZipFile(BytesIO(raw)) as archive:
        require(len(archive.infolist()) == len(set(archive.namelist())) == 34
                and sum(row.file_size for row in archive.infolist()) < 50 * 1024**2
                and archive.testzip() is None, "Historical ZIP inventory or CRC changed.")
        require(archive.read("product-commit.txt").decode().strip() == HISTORICAL_SHA,
                "The retained baseline belongs to another product.")
        before = archive.read("model-before.sha256")
        common["madlad_manifest"](before)
        require(before == archive.read("model-after.sha256")
                and digest(archive.read("model-notice.md")) == common["MADLAD_FILES"]["README.md"],
                "Historical model identity changed.")
        runtime = decode(archive.read("probe/runtime-evidence.json"))
        require(runtime["status"] == "APPLICATION_PATH_PASS"
                and [row["direction"] for row in runtime["directions"]] == list(DIRECTIONS),
                "The historical application receipt is incomplete.")
        for row in runtime["directions"]:
            direction, language = row["direction"], row["direction"].split("-")[0]
            review = row["quality_review"]
            require(row["posts"] == 40 and row["accepted_before_resume"] == 1
                    and len(row["files"]) == 6 and review["cases"] == 32,
                    "Historical request, resume, export or corpus scope changed.")
            for name, checksum in row["files"].items():
                require(Path(name).name == name
                        and digest(archive.read("probe/" + direction + "/" + name)) == checksum,
                        "Historical exported bytes changed.")
            review_raw = archive.read("probe/" + review["path"])
            require(digest(review_raw) == review["sha256"], "Historical review identity changed.")
            review_value = decode(review_raw)
            document = decode(archive.read("probe/" + direction + "/structured-translation.json"))
            common["bind_cases"](document["documents"], review_value["cases"])
            require(quality["collect_review"](document["documents"][0]["sections"], language) == review_value,
                    "The existing oracle does not reconstruct the original review.")
            for case in review_value["cases"]:
                cases[(direction, case["id"])] = case
        for name in ("server", "client"):
            reports[name] = decode(archive.read(name + "-install.json"))
    require(len(cases) == len(triage["cases"]) == 64, "The historical corpus must contain all 64 cases.")
    for row in triage["cases"]:
        require((row["direction"], row["id"]) in cases, "Unknown historical case.")
        original = cases[(row["direction"], row["id"])]
        require(all(row[field] == original[field] for field in original),
                "Triage no longer records the exact original derivative.")
    return {"runtime": runtime, "cases": cases, "triage": triage,
            "reports": reports, "model_hashes": common["MADLAD_FILES"]}


def requirements(report, *, only_wheels):
    """Reuse exact public package artifacts from the retained successful run."""
    require(report.get("version") == "1" and 1 <= len(report.get("install", [])) <= 128,
            "Unsupported original pip installation report.")
    lines, versions, names = [], {}, set()
    for row in report["install"]:
        metadata, download = row["metadata"], row["download_info"]
        name, version, url = metadata["name"], metadata["version"], download["url"]
        key = re.sub(r"[-_.]+", "-", name).lower()
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) is not None
                and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+!_-]*", version) is not None
                and key not in names, "Ambiguous original dependency name or version.")
        parsed = urllib.parse.urlsplit(url)
        require(parsed.scheme == "https" and parsed.hostname == "files.pythonhosted.org"
                and not parsed.username and not parsed.password and not parsed.fragment
                and "\n" not in url and "\r" not in url
                and (parsed.path.endswith(".whl") or (not only_wheels and parsed.path.endswith((".tar.gz", ".zip")))),
                "Use only the original public package artifact.")
        checksum = download["archive_info"]["hashes"]["sha256"]
        require(re.fullmatch(r"[0-9a-f]{64}", checksum) is not None, "Original package SHA256 is required.")
        names.add(key)
        versions[key] = version
        lines.append(name + " @ " + url + " --hash=sha256:" + checksum)
    return "\n".join(lines) + "\n", versions


def preflight(args):
    source = source_identity(args.product)
    baseline = historical(args.product)
    require(not args.stage.exists() and args.stage.parent.is_dir()
            and not args.evidence.exists() and args.evidence.parent.is_dir(),
            "Use new external stage and evidence directories.")
    for path in (args.stage, args.evidence):
        require(not path.is_relative_to(args.product.parent), "Keep all experiment data outside product source.")
        path.mkdir(mode=0o700)
    (args.stage / "home").mkdir()
    versions = {}
    for name in ("server", "client"):
        text, versions[name] = requirements(baseline["reports"][name], only_wheels=(name == "server"))
        (args.evidence / (name + "-requirements.txt")).write_text(text, encoding="utf-8")
        write(args.evidence / (name + "-versions.json"), versions[name])
    require(versions["server"]["ctranslate2"] == "4.9.1"
            and versions["server"]["sentencepiece"] == "0.2.3"
            and versions["server"]["pytest"] == "9.0.2", "The original inference/test profile changed.")
    write(args.evidence / "source-before.json", {
        "product_sha": PRODUCT_SHA, "product_tree": PRODUCT_TREE,
        "diagnostic_sha": os.environ["GITHUB_SHA"], "source_modules": source,
        "service_blob": SOURCE_BLOBS["scripts/res09_madlad_diagnostic.py"],
        "historical_product_sha": HISTORICAL_SHA, "historical_archive_sha256": ARCHIVE_SHA,
        "historical_case_count": 64, "historical_professional_quality": "FAIL",
        "human_bilingual_review": "NOT_RUN", "automatic_reference_replacement": False,
        "inference": "NOT_RUN", "wrapper_sha256": file_hash(Path(__file__)),
    })
    memory = {key.rstrip(":"): value for key, value, *_ in
              (line.split() for line in Path("/proc/meminfo").read_text().splitlines())}
    write(args.evidence / "resources-before.json", {"memory_kib": memory,
          "disk_free_bytes": shutil.disk_usage(args.stage).free, "platform": sys.platform,
          "python": sys.version, "inference": "NOT_RUN"})


def client_contract(args):
    import tomllib
    from packaging.requirements import Requirement
    project = tomllib.loads((args.product / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    declarations = list(project["dependencies"])
    for group in ("test", "sync", "trusted-client"):
        declarations.extend(project["optional-dependencies"][group])
    for text in declarations:
        required = Requirement(text)
        if required.marker is None or required.marker.evaluate():
            actual = importlib.metadata.version(required.name)
            require(required.specifier.contains(actual, prereleases=True),
                    "Original client environment does not meet current product: " + text)
    write(args.evidence / "client-current-dependencies.json", {
        "status": "PASS", "product_sha": PRODUCT_SHA,
        "versions": {row.metadata["Name"]: row.version for row in importlib.metadata.distributions()},
    })


def check_model(directory, expected):
    require(set(path.name for path in directory.iterdir()) == set(expected),
            "The model must contain exactly the original five files.")
    for name, checksum in expected.items():
        path = directory / name
        require(path.is_file() and not path.is_symlink() and file_hash(path) == checksum,
                "An original model input changed: " + name)
    return expected


def acquire(args):
    baseline = historical(args.product)
    require(shutil.disk_usage(args.stage).free >= 5 * 1024**3, "Five GiB free is required before acquisition.")
    model = args.stage / "model"
    model.mkdir()
    for name, maximum in MODEL_LIMITS.items():
        destination = model / name
        started, count, checksum = time.monotonic(), 0, hashlib.sha256()
        request = urllib.request.Request(MODEL_ROOT + name, headers={"User-Agent": "Resonance-MADLAD-beam-experiment"})
        with urllib.request.urlopen(request, timeout=60) as incoming, destination.open("xb") as outgoing:
            require(incoming.geturl().startswith("https://"), "A public model redirected away from HTTPS.")
            while block := incoming.read(1024**2):
                count += len(block)
                require(count <= maximum and time.monotonic() - started <= 900,
                        "A public model input exceeded its original byte or time allowance.")
                require(shutil.disk_usage(model).free >= 512 * 1024**2, "Preserve the experiment disk reserve.")
                checksum.update(block)
                outgoing.write(block)
        require(checksum.hexdigest() == baseline["model_hashes"][name],
                "The acquired model input differs from the original five hashes.")
        if name in ("model.bin", "spiece.model"):
            require(count == maximum, "The original model/tokenizer size changed.")
    write(args.evidence / "model-before.json", check_model(model, baseline["model_hashes"]))
    shutil.copyfile(model / "README.md", args.evidence / "model-notice.md")


def namespace(args):
    host = os.environ["HOST_NETNS"]
    current = os.readlink("/proc/self/ns/net")
    interfaces = {row["ifname"] for row in decode(subprocess.check_output(
        ["ip", "-json", "link", "show"], timeout=10))}
    status = dict(line.split(":\t", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":\t" in line)
    caps = {name: status[name].strip() for name in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb")}
    no_new_privs = status["NoNewPrivs"].strip()
    require(os.getuid() == os.geteuid() != 0 and os.getgid() == os.getegid() != 0
            and os.getgroups() == [] and current != host and interfaces == {"lo"}
            and no_new_privs == "1" and all(int(value, 16) == 0 for value in caps.values()),
            "Use the unprivileged loopback-only namespace with no capabilities or privilege regain.")
    routes = {}
    for family in ("-4", "-6"):
        routes[family] = subprocess.check_output(["ip", family, "route", "show", "default"],
                                                timeout=10, text=True).strip()
    require(not any(routes.values()), "The native namespace has an external default route.")
    connection = socket.socket()
    connection.settimeout(3)
    try:
        connection.connect(("1.1.1.1", 443))
    except OSError as error:
        denied = {"errno": error.errno, "message": str(error)}
    else:
        raise ValueError("An external native socket succeeded.")
    finally:
        connection.close()
    write(args.evidence / "namespace.json", {"status": "ENFORCED", "namespace": current,
        "host_namespace": host, "uid": os.getuid(), "gid": os.getgid(),
        "supplementary_groups": os.getgroups(), "no_new_privs": int(no_new_privs),
        "interfaces": sorted(interfaces), "capabilities": caps,
        "default_routes": routes, "external_socket": "DENIED", "denial": denied})


@contextmanager
def beam_four(module, observe):
    """Forward exact inputs/results; change only the original generic beam size."""
    original = module.Translator
    class Translator:
        def __init__(self, *args, **kwargs):
            self._inner = original(*args, **kwargs)
        def __getattr__(self, name):
            return getattr(self._inner, name)
        def translate_batch(self, *args, **kwargs):
            require(type(kwargs.get("beam_size")) is int and kwargs["beam_size"] == 2,
                    "Only the frozen generic beam_size=2 call may enter this experiment.")
            forwarded = dict(kwargs)
            forwarded["beam_size"] = 4
            result = self._inner.translate_batch(*args, **forwarded)
            observe({"baseline_beam_size": 2, "actual_beam_size": 4,
                     "max_input_length": forwarded.get("max_input_length"),
                     "max_decoding_length": forwarded.get("max_decoding_length"),
                     "return_end_token": forwarded.get("return_end_token")})
            return result
    module.Translator = Translator
    try:
        yield
    finally:
        module.Translator = original


def serve(args):
    source_identity(args.product)
    import ctranslate2
    import sentencepiece
    require(importlib.metadata.version("ctranslate2") == "4.9.1"
            and importlib.metadata.version("sentencepiece") == "0.2.3",
            "The original CT2/SentencePiece runtime versions changed.")
    baseline = historical(args.product)
    check_model(args.stage / "model", baseline["model_hashes"])
    write(args.evidence / "server-runtime.json", {"ctranslate2": ctranslate2.__version__,
        "sentencepiece": sentencepiece.__version__, "device": "cpu", "compute_type": "int8",
        "source_product_sha": PRODUCT_SHA, "beam_size": 4,
        "versions": {row.metadata["Name"]: row.version for row in importlib.metadata.distributions()}})
    with (args.evidence / "beam-calls.jsonl").open("x", encoding="utf-8") as log:
        calls = 0
        def observed(value):
            nonlocal calls
            calls += 1
            require(calls <= 4096, "The bounded experiment emitted too many inference units.")
            log.write(json.dumps({"call": calls, **value}, sort_keys=True) + "\n")
            log.flush()
        original_argv = sys.argv
        sys.argv = [str(args.product / "scripts/res09_madlad_diagnostic.py"),
                    "--model", str(args.stage / "model"),
                    "--evidence", str(args.evidence / "direct-smoke.json")]
        try:
            with beam_four(ctranslate2, observed):
                runpy.run_path(sys.argv[0], run_name="__main__")
        finally:
            sys.argv = original_argv


def compare_rows(baseline, current):
    require(len(baseline) == len(current) == 64 and set(baseline) == set(current),
            "Compare the complete original 64-case corpus.")
    rows = []
    for key, original in baseline.items():
        actual = current[key]
        require(all(original[field] == actual[field] for field in
                    ("id", "source", "source_sha256", "reference", "checklist")),
                "The experiment changed a source, reference or checklist.")
        require(digest(actual["derivative"].encode("utf-8")) == actual["derivative_sha256"],
                "The new derivative differs from its captured raw bytes.")
        rows.append({"direction": key[0], "id": key[1], "source": original["source"],
            "source_sha256": original["source_sha256"],
            "baseline_derivative": original["derivative"], "baseline_sha256": original["derivative_sha256"],
            "candidate_derivative": actual["derivative"], "candidate_sha256": actual["derivative_sha256"],
            "changed": original["derivative"] != actual["derivative"],
            "semantic_review": "NOT_RUN", "fluency_review": "NOT_RUN"})
    return rows


def compare(args):
    source = source_identity(args.product)
    baseline = historical(args.product)
    check_model(args.stage / "model", baseline["model_hashes"])
    write(args.evidence / "model-after.json", baseline["model_hashes"])
    isolation = decode((args.evidence / "namespace.json").read_bytes())
    require(isolation["status"] == "ENFORCED" and isolation["external_socket"] == "DENIED"
            and isolation["namespace"] != isolation["host_namespace"]
            and isolation["interfaces"] == ["lo"] and not any(isolation["default_routes"].values())
            and isolation["uid"] != 0 and isolation["gid"] != 0
            and isolation["supplementary_groups"] == [] and isolation["no_new_privs"] == 1
            and set(isolation["capabilities"]) == {"CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb"}
            and all(int(value, 16) == 0 for value in isolation["capabilities"].values()),
            "Actual native namespace enforcement was not established.")
    runtime = decode((args.evidence / "probe/runtime-evidence.json").read_bytes())
    require(runtime["status"] == "APPLICATION_PATH_PASS" and runtime["module_sha256"] == source
            and [row["direction"] for row in runtime["directions"]] == list(DIRECTIONS),
            "The exact unchanged application probe did not complete.")
    quality = runpy.run_path(str(args.product / "scripts/res09_quality_cases.py"))
    current = {}
    for row, previous in zip(runtime["directions"], baseline["runtime"]["directions"], strict=True):
        direction = row["direction"]
        require(row["posts"] == 40 and row["accepted_before_resume"] == 1 and len(row["files"]) == 6
                and row["source_sha256"] == previous["source_sha256"]
                and row["source_characters"] == previous["source_characters"]
                and row["negative_controls"] == previous["negative_controls"],
                "The full original request/resume/export/source scope changed.")
        folder = args.evidence / "probe" / direction
        for name, checksum in row["files"].items():
            require(Path(name).name == name and file_hash(folder / name) == checksum,
                    "Actual exported bytes differ from the product receipt.")
        review = row["quality_review"]
        require(review["cases"] == 32 and review["path"] == "quality-review-" + direction + ".json",
                "The complete original quality corpus must remain.")
        raw = (args.evidence / "probe" / review["path"]).read_bytes()
        require(digest(raw) == review["sha256"], "Actual review bytes changed.")
        actual = decode(raw)
        document = decode((folder / "structured-translation.json").read_bytes())
        require(quality["collect_review"](document["documents"][0]["sections"], direction.split("-")[0]) == actual,
                "The frozen quality oracle does not reconstruct the actual export.")
        for case in actual["cases"]:
            current[(direction, case["id"])] = case
    trace = args.evidence / "beam-calls.jsonl"
    require(0 < trace.stat().st_size <= 2 * 1024**2, "Bounded actual beam observations are required.")
    calls = [decode(line) for line in trace.read_text(encoding="utf-8").splitlines()]
    require(80 <= len(calls) <= 4096 and [row["call"] for row in calls] == list(range(1, len(calls) + 1))
            and all(row["baseline_beam_size"] == 2 and row["actual_beam_size"] == 4
                    and row["max_input_length"] == 0 and row["return_end_token"] is True
                    and 64 <= row["max_decoding_length"] <= 768 for row in calls),
            "The generic beam change or original decoding limits were not observed.")
    rows = compare_rows(baseline["cases"], current)
    triage = {(row["direction"], row["id"]): row for row in baseline["triage"]["cases"]}
    for row in rows:
        previous = triage[(row["direction"], row["id"])]
        row["historical_triage"], row["historical_triage_reason"] = previous["triage"], previous["triage_reason"]
    result = {"status": "EXPERIMENT_RECORDED", "application_path": "PASS",
        "product_sha": PRODUCT_SHA, "historical_product_sha": HISTORICAL_SHA,
        "historical_archive_sha256": ARCHIVE_SHA, "beam_size": 4, "baseline_beam_size": 2,
        "actual_provider_requests": 80, "exported_files": 12, "cases": rows,
        "changed_outputs": sum(row["changed"] for row in rows),
        "unchanged_outputs": sum(not row["changed"] for row in rows),
        "original_model_files_unchanged": True, "native_namespace": "ENFORCED",
        "service_and_oracle_unchanged": True, "automatic_reference_replacement": False,
        "reference_matching_is_quality": False, "historical_professional_linguistic_acceptance": "FAIL",
        "professional_linguistic_acceptance": "NOT_ESTABLISHED", "human_bilingual_review": "NOT_RUN",
        "api_loaded_weight_attestation": "NOT_ATTESTED", "distribution": "NOT_CLEARED",
        "causal_scope": "Historical raw-output comparison; hosts and complete application versions are separately identified."}
    write(args.evidence / "beam4-comparison.json", result)
    print(json.dumps({key: value for key, value in result.items() if key != "cases"}, ensure_ascii=True, sort_keys=True))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "client-contract", "acquire", "namespace", "serve", "compare"))
    for name in ("product", "stage", "evidence"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args(argv)
    args.product = args.product.resolve(strict=True)
    args.stage, args.evidence = args.stage.absolute(), args.evidence.absolute()
    require(sys.platform == "linux" and sys.version_info[:3] == (3, 11, 18),
            "Use ordinary Ubuntu with the fixed CPython 3.11.18 interpreter.")
    actions = {"preflight": preflight, "client-contract": client_contract, "acquire": acquire,
               "namespace": namespace, "serve": serve, "compare": compare}
    try:
        actions[args.action](args)
    except Exception as error:
        if args.evidence.is_dir():
            target = args.evidence / (args.action + "-failure.json")
            if not target.exists():
                write(target, {"status": "FAIL", "phase": args.action,
                               "error_type": type(error).__name__, "error": str(error)[:4096],
                               "human_bilingual_review": "NOT_RUN", "professional_quality": "NOT_ESTABLISHED"})
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
