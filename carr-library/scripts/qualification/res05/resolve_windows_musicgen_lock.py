"""Resolve only primary metadata for the reviewed Windows MusicGen dependency set.

No wheel, source archive, model, runtime or generated audio is downloaded.
This stage produces a reviewable candidate lock; native installation, complete
wheel dependency checks, stock imports and MusicGen inference remain separate.
"""
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
import argparse
import hashlib
import json
import re
import ssl
import urllib.parse
import urllib.request


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def metadata(url, *, method="GET"):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                        urllib.request.HTTPSHandler(context=context))
    request = urllib.request.Request(url, method=method, headers={
        "Accept-Encoding": "identity", "User-Agent": "Resonance-MusicGen-Metadata/1"})
    with opener.open(request, timeout=30) as response:
        require(response.url.startswith("https://"), "Metadata left HTTPS.")
        if method == "HEAD":
            return int(response.headers["Content-Length"])
        raw = response.read(8 * 1024**2 + 1)
    require(len(raw) <= 8 * 1024**2, "Metadata exceeds its bounded allowance.")
    return raw


def release(item):
    name, version = item
    url = "https://pypi.org/pypi/" + name + "/" + version + "/json"
    raw = metadata(url)
    data = json.loads(raw)
    require(canonical(data["info"]["name"]) == name and data["info"]["version"] == version,
            "The selected exact release identity changed.")
    return item, {"data": data, "url": url, "sha256": digest(raw)}


def supported_tags():
    tags = [("cp311", "cp311", "win_amd64"), ("cp311", "abi3", "win_amd64"),
            ("cp311", "none", "win_amd64")]
    tags.extend(("cp3" + str(minor), "abi3", "win_amd64") for minor in range(10, 1, -1))
    generic = ["py311", "py3"] + ["py3" + str(minor) for minor in range(10, -1, -1)]
    tags.extend((tag, "none", "win_amd64") for tag in generic)
    tags.append(("cp311", "none", "any"))
    tags.extend((tag, "none", "any") for tag in generic)
    return {tag: position for position, tag in enumerate(tags)}


TAGS = supported_tags()


def wheel_priority(filename):
    if not filename.endswith(".whl"):
        return None
    parts = filename[:-4].rsplit("-", 3)
    if len(parts) != 4:
        return None
    matches = [TAGS[(python, abi, platform)]
               for python in parts[1].split(".")
               for abi in parts[2].split(".")
               for platform in parts[3].split(".")
               if (python, abi, platform) in TAGS]
    return min(matches) if matches else None


def artifact(name, version, value, row, *, kind, exception=None):
    parsed = urllib.parse.urlsplit(row["url"])
    require(parsed.scheme == "https" and parsed.hostname == "files.pythonhosted.org"
            and not parsed.username and not parsed.password, "Unexpected dependency artifact host.")
    require(type(row["size"]) is int and row["size"] > 0
            and re.fullmatch(r"[0-9a-f]{64}", row["digests"]["sha256"]),
            "Invalid primary artifact identity.")
    return {"name": name, "version": version, "filename": row["filename"], "kind": kind,
            "url": row["url"], "bytes": row["size"], "sha256": row["digests"]["sha256"],
            "metadata_url": value["url"], "metadata_sha256": value["sha256"],
            "requires_python": row.get("requires_python"),
            "yanked": bool(row.get("yanked")), "yanked_reason": row.get("yanked_reason"),
            "explicit_yanked_pin": exception}


def choose_wheel(name, version, value, *, hashes=None, yanked=None):
    candidates = []
    for row in value["data"]["urls"]:
        if row["packagetype"] != "bdist_wheel":
            continue
        priority = wheel_priority(row["filename"])
        if priority is None or (hashes is not None and row["digests"]["sha256"] not in hashes):
            continue
        exception = None
        if row.get("yanked"):
            if not (yanked and name == yanked["name"] and version == yanked["version"]
                    and row["filename"] == yanked["filename"]
                    and row.get("yanked_reason") == yanked["reason"]):
                continue
            exception = yanked["basis"]
        candidates.append((priority, row["filename"], row, exception))
    require(candidates, "No reviewed stock CPython3.11 Windows wheel: " + name + "==" + version)
    _, _, row, exception = min(candidates, key=lambda item: (item[0], item[1]))
    return artifact(name, version, value, row, kind="wheel", exception=exception)


def read_core_lock(path):
    raw = path.read_bytes()
    require(len(raw) <= 1024 * 1024, "Core lock exceeds its existing bound.")
    logical, pending = [], ""
    for original in raw.decode("utf-8").splitlines():
        line = original.strip()
        if not line or line.startswith("#"):
            continue
        if line.endswith("\\"):
            pending += line[:-1] + " "
        else:
            logical.append(pending + line)
            pending = ""
    require(not pending, "Incomplete core dependency line.")
    result = {}
    for line in logical:
        parts = line.split()
        item = re.fullmatch(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+]+)", parts[0])
        require(item is not None, "The existing core lock has an unexpected requirement.")
        name, version = canonical(item[1]), item[2]
        hashes = []
        for field in parts[1:]:
            found = re.fullmatch(r"--hash=sha256:([0-9a-f]{64})", field)
            require(found is not None, "The existing core lock has an unexpected option.")
            hashes.append(found[1])
        require(name not in result and hashes, "The existing core pin is incomplete or repeated.")
        result[name] = {"version": version, "hashes": hashes}
    require(len(result) == 18, "The existing controller core must retain18 pins.")
    return result, digest(raw)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(dict(attrs))


def torch_asset(item):
    raw = metadata(item["index_url"])
    parser = Links()
    parser.feed(raw.decode("utf-8"))
    expected = item["url"] + "#sha256=" + item["sha256"]
    links = [row for row in parser.links if urllib.parse.urljoin(
        item["index_url"], row.get("href", "")) == expected]
    require(len(links) == 1, "The exact official CPU wheel identity changed: " + item["name"])
    size = metadata(item["url"], method="HEAD")
    require(size == item["bytes"], "The reviewed CPU wheel's declared byte count changed.")
    return {key: item[key] for key in ("name", "version", "filename", "url", "bytes", "sha256")} | {
        "kind": "wheel", "metadata_url": item["index_url"], "metadata_sha256": digest(raw),
        "head_content_length": size, "wheel_body": "NOT_DOWNLOADED"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--core-lock", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw_spec = args.spec.read_bytes()
    spec = json.loads(raw_spec)
    require(spec["schema"] == "resonance-musicgen-windows-metadata-inputs/1",
            "Unexpected reviewed metadata specification.")
    versions = spec["runtime_versions"]
    require(len(versions) == 144 and versions["colorama"] == "0.4.6"
            and versions["torch"] == "2.1.0+cpu" and versions["numpy"] == "1.26.4",
            "The accepted runtime versions changed.")
    core, core_sha = read_core_lock(args.core_lock)
    require({name: pin["version"] for name, pin in core.items()} == spec["controller_core_versions"],
            "The selected18-pin controller core changed.")
    args.output.mkdir(parents=True, exist_ok=False)
    excluded = {"torch", "torchaudio", "torchvision", "audiocraft", "av"}
    requested = {(name, version) for name, version in versions.items() if name not in excluded}
    requested.update(spec["controller_tools"].items())
    requested.update(spec["extra_build_tools"].items())
    requested.update((name, pin["version"]) for name, pin in core.items())
    with ThreadPoolExecutor(max_workers=4) as pool:
        releases = dict(pool.map(release, sorted(requested)))
        torch = list(pool.map(torch_asset, spec["torch_assets"]))
    source_inputs = {row["name"]: row for row in spec["expected_source_builds"]}
    runtime = []
    for name, version in sorted(versions.items()):
        if name in excluded:
            continue
        value = releases[(name, version)]
        if name in source_inputs:
            expected = source_inputs[name]
            selected = [row for row in value["data"]["urls"]
                        if row["filename"] == expected["filename"] and row["packagetype"] == "sdist"]
            require(len(selected) == 1 and not selected[0].get("yanked")
                    and selected[0]["size"] == expected["bytes"]
                    and selected[0]["digests"]["sha256"] == expected["sha256"],
                    "The reviewed source-build input changed: " + name)
            row = artifact(name, version, value, selected[0], kind="sdist")
            row["windows_source_build"] = "REQUIRED; actual MSVC build NOT_RUN"
            row["stock_windows_wheel_available"] = any(
                file["packagetype"] == "bdist_wheel" and not file.get("yanked")
                and wheel_priority(file["filename"]) is not None for file in value["data"]["urls"])
        else:
            row = choose_wheel(name, version, value, yanked=spec["explicit_yanked_pin"])
        runtime.append(row)
    runtime.extend(torch)
    runtime.sort(key=lambda row: row["name"])
    require(len(runtime) == 142 and len({row["name"] for row in runtime}) == 142,
            "The exact142 artifact inputs are incomplete.")
    controller = [choose_wheel(name, pin["version"], releases[(name, pin["version"])],
                               hashes=set(pin["hashes"])) for name, pin in sorted(core.items())]
    tools = [choose_wheel(name, version, releases[(name, version)])
             for name, version in sorted(spec["controller_tools"].items())]
    extra = [choose_wheel(name, version, releases[(name, version)])
             for name, version in sorted(spec["extra_build_tools"].items())]
    lock = {
        "schema": "resonance-musicgen-windows-qualification/1",
        "application": spec["application"], "historical": spec["historical"],
        "runtime_versions": versions, "runtime_artifacts": runtime,
        "controller_core": controller, "controller_tools": tools, "extra_build_tools": extra,
        "controller_core_lock_sha256": core_sha, "metadata_spec_sha256": digest(raw_spec),
        "audiocraft_revision": spec["audiocraft_revision"],
        "model_revision": spec["model_revision"], "text_encoder_revision": spec["text_encoder_revision"],
        "windows_addition": spec["windows_addition"],
        "explicit_yanked_pin": spec["explicit_yanked_pin"],
        "built_distributions": {"av": "Exact upstream11 sdist and SDK; actual native PyAV qualification required",
                                "audiocraft": "Unmodified exact reviewed Git source"},
        "windows_wheel_dependency_closure": "NOT_RUN; require actual built-wheel metadata check and pip check",
        "windows_imports": "NOT_RUN", "model_acquisition": "NOT_RUN", "inference": "NOT_RUN",
        "payload_uploads": "NONE",
    }
    serialized = (json.dumps(lock, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    (args.output / "musicgen-windows-qualification-lock.json").write_bytes(serialized)
    receipt = {"status": "PRIMARY_METADATA_LOCK_CANDIDATE", "lock_sha256": digest(serialized),
               "lock_bytes": len(serialized), "runtime_distributions": 144,
               "runtime_artifact_inputs": 142, "source_builds_required": sorted(source_inputs),
               "controller_core": 18, "metadata_spec_sha256": digest(raw_spec),
               "wheel_bodies_downloaded": False, "source_archives_downloaded": False,
               "model_download": "NOT_RUN", "installation": "NOT_RUN",
               "native_imports": "NOT_RUN", "inference": "NOT_RUN"}
    (args.output / "metadata-receipt.json").write_text(
        json.dumps(receipt, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print("MUSICGEN_LOCK_JSON_BEGIN", flush=True)
    print(json.dumps(lock, ensure_ascii=False, sort_keys=True, separators=(",", ":")), flush=True)
    print("MUSICGEN_LOCK_JSON_END", flush=True)
    print(json.dumps(receipt, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
