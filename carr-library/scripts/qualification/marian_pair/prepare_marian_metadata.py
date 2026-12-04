"""Acquire only official Marian metadata and immutable wheel records as data.

No weight/wheel body, package installation, model import, conversion or inference.
Large model files are inspected only through their small official LFS pointers.
"""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
import json
from pathlib import Path
import re
import ssl
import time
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

MODELS = {
    "en-uk": {"repository": "Helsinki-NLP/opus-mt-en-uk",
              "revision": "634fdc4b28bf0c8a1d4359cbbcfb29190a09dc0e",
              "weight_bytes": 305081481,
              "weight_sha256": "1fc8dc07ff5880253c0a51946f28ee4977efb84fa4e4586258994845b7384780",
              "beams": 4},
    "uk-en": {"repository": "Helsinki-NLP/opus-mt-uk-en",
              "revision": "1b9a2a0d1aa2a329d8476d2be5c7b0b27d5397b0",
              "weight_bytes": 305081481,
              "weight_sha256": "db67251736c28c6c703ce2ad11fbf2134f0d95b7ef053352d9e9df0f1b7ec633",
              "beams": 6},
}
SMALL = frozenset({".gitattributes", "README.md", "config.json", "generation_config.json",
                   "source.spm", "target.spm", "tokenizer_config.json", "vocab.json"})
LARGE = frozenset({"pytorch_model.bin", "tf_model.h5"})
INPUT_FILES = (SMALL - {".gitattributes"}) | {"pytorch_model.bin"}
SEED_BLOB = "26b573954a5da3ef9cad00c7c4fb6fa1c6972b10"
SEED_LOCK = "962b8a2135d2a31c0d9047efede46365a5f009e213eda993d7c0903df86f69fc"
EXTRA_LINUX = {"sacremoses": "0.1.1", "click": "8.1.8", "joblib": "1.5.2"}
WINDOWS_VERSIONS = {
    "certifi": "2026.11.20",
    "charset-normalizer": "3.5.3",
    "ctranslate2": "4.9.1",
    "filelock": "4.3.2",
    "fsspec": "2026.9.0",
    "hf-xet": "1.8.0",
    "huggingface-hub": "0.36.2",
    "idna": "3.20",
    "numpy": "1.26.4",
    "packaging": "26.4",
    "pyyaml": "6.0.4",
    "regex": "2026.12.2",
    "requests": "2.34.2",
    "safetensors": "0.8.0",
    "sentencepiece": "0.2.3",
    "setuptools": "84.2.1",
    "tokenizers": "0.22.2",
    "tqdm": "4.70.1",
    "transformers": "4.57.6",
    "typing-extensions": "4.16.0",
    "urllib3": "2.8.0",
    "sacremoses": "0.1.1",
    "click": "8.1.8",
    "joblib": "1.5.2",
    "colorama": "0.4.6"
}
APACHE_URL = "https://www.apache.org/licenses/LICENSE-2.0.txt"
HOSTS = frozenset({
    "huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs-us-1.hf.co",
    "cdn-lfs-eu-1.hf.co", "cas-bridge.xethub.hf.co", "us.aws.cdn.hf.co",
    "pypi.org", "www.apache.org",
})
METADATA_URLS = {APACHE_URL}
for _model in MODELS.values():
    _prefix = "https://huggingface.co/" + _model["repository"] + "/"
    _api = "https://huggingface.co/api/models/" + _model["repository"]
    METADATA_URLS.update({_api + "/revision/" + _model["revision"],
                         _api + "/tree/" + _model["revision"] + "?recursive=false"})
    METADATA_URLS.update(_prefix + "raw/" + _model["revision"] + "/" + _name
                        for _name in SMALL | LARGE)
    METADATA_URLS.update(_prefix + "resolve/" + _model["revision"] + "/" + _name
                        for _name in SMALL)
METADATA_URLS.update("https://pypi.org/pypi/" + name + "/" + version + "/json"
                     for name, version in WINDOWS_VERSIONS.items())


class MetadataRefusal(RuntimeError):
    """Only fixed public source messages may be emitted to the public report."""


def require(value, message):
    if not value:
        raise MetadataRefusal(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON metadata key.")
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(
                          MetadataRefusal("Nonfinite JSON metadata.")))


def git_blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def allowed(url):
    item = urlsplit(url)
    require(item.scheme == "https" and item.hostname in HOSTS
            and not item.username and not item.password and not item.fragment
            and item.port in (None, 443), "Metadata left its fixed HTTPS authority.")
    return url


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Reader:
    def __init__(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_default_certs()
        self.opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect())
        self.deadline = time.monotonic() + 300
        self.bytes = 0
        self.attempts = 0
        self.requests = []
        self.last_fixed_url = None

    def read(self, url, maximum):
        require(url in METADATA_URLS, "Only fixed metadata routes are admitted; no weight or wheel body.")
        require(type(maximum) is int and 0 < maximum <= 8 * 1024**2, "Invalid metadata read bound.")
        self.last_fixed_url = url
        try:
            return self._read(url, maximum)
        except MetadataRefusal:
            raise
        except Exception as error:
            # URLError/SSL/native transport text may contain a signed redirect.
            raise MetadataRefusal("Metadata transport failed (" + type(error).__name__ + ").") from None

    def _read(self, url, maximum):
        first = allowed(url)
        for _ in range(6):
            self.attempts += 1
            require(self.attempts <= 128, "Metadata request-count allowance exceeded.")
            require(time.monotonic() < self.deadline, "Metadata recovery exceeded its finite deadline.")
            request = Request(allowed(url), method="GET",
                              headers={"User-Agent": "Resonance-Marian-official-metadata/1",
                                       "Accept-Encoding": "identity"})
            try:
                response = self.opener.open(request, timeout=min(30, max(1, self.deadline - time.monotonic())))
            except HTTPError as error:
                if error.code not in (301, 302, 303, 307, 308):
                    error.close()
                    raise MetadataRefusal("A fixed official metadata request failed (HTTP "
                                          + str(error.code) + ").") from None
                location = error.headers.get("Location", "")
                error.close()
                require(location, "A metadata redirect has no destination.")
                url = allowed(urljoin(url, location))
                continue
            with response:
                require(response.status == 200
                        and response.headers.get("Content-Encoding", "identity") == "identity",
                        "Unexpected metadata response.")
                require('rel="next"' not in response.headers.get("Link", ""),
                        "Official inventory is unexpectedly paginated.")
                length = response.headers.get("Content-Length")
                if length is not None:
                    require(length.isascii() and length.isdigit() and int(length) <= maximum,
                            "Declared metadata body exceeds its finite bound.")
                raw = response.read(maximum + 1)
            require(len(raw) <= maximum, "Official metadata exceeds its finite bound.")
            self.bytes += len(raw)
            require(self.bytes <= 48 * 1024**2, "Metadata exceeds its aggregate read bound.")
            self.requests.append({"url": first, "final_host": urlsplit(url).hostname,
                                  "method": "GET", "bytes": len(raw), "sha256": sha256(raw).hexdigest()})
            return raw
        raise MetadataRefusal("Too many official metadata redirects.")


def fixed_model(reader, direction):
    fixed = MODELS[direction]
    repository, revision = fixed["repository"], fixed["revision"]
    prefix = "https://huggingface.co/" + repository + "/"
    api = "https://huggingface.co/api/models/" + repository
    info = decode(reader.read(api + "/revision/" + revision, 2 * 1024**2))
    require(info.get("sha") == revision and info.get("private") is False and info.get("gated") is False
            and info.get("cardData", {}).get("license") == "apache-2.0",
            "Official model revision or public Apache license metadata differs.")
    tree = decode(reader.read(api + "/tree/" + revision + "?recursive=false", 2 * 1024**2))
    require(type(tree) is list and len(tree) == 10
            and {item.get("path") for item in tree} == SMALL | LARGE
            and all(item.get("type") == "file" for item in tree),
            "The complete official ten-file model tree differs.")
    records, data = [], {}
    for item in sorted(tree, key=lambda value: value["path"]):
        name, size, oid = item["path"], item["size"], item["oid"]
        require(type(size) is int and size > 0 and type(oid) is str
                and re.fullmatch("[0-9a-f]{40}", oid), "Invalid official file metadata.")
        lfs = item.get("lfs")
        require(name not in LARGE or type(lfs) is dict, "Large weights must remain LFS pointer data.")
        raw = reader.read(prefix + "raw/" + revision + "/" + name,
                          1024 if lfs else 8 * 1024**2)
        require(git_blob(raw) == oid, "Immutable official Git member bytes differ.")
        if lfs:
            match = re.fullmatch(rb"version https://git-lfs.github.com/spec/v1\noid sha256:([0-9a-f]{64})\nsize ([0-9]+)\n?", raw)
            require(match and int(match[2]) == size == lfs.get("size")
                    and match[1].decode() == lfs.get("oid"), "Official LFS pointer/tree identity differs.")
            digest = match[1].decode()
            if name == "pytorch_model.bin":
                require((size, digest) == (fixed["weight_bytes"], fixed["weight_sha256"]),
                        "Previously reviewed official PyTorch weight identity changed.")
            elif name == "tf_model.h5":
                require(250 * 1024**2 < size < 400 * 1024**2,
                        "Excluded TensorFlow weight metadata differs.")
            else:
                require(name in SMALL and size <= 8 * 1024**2,
                        "Auxiliary model data exceeds its metadata allowance.")
                body = reader.read(prefix + "resolve/" + revision + "/" + name, size)
                require(len(body) == size and sha256(body).hexdigest() == digest,
                        "Small official LFS data differs from its published pin.")
                data[name] = body
        else:
            require(name in SMALL and len(raw) == size, "Unexpected non-LFS weight or small-file size.")
            data[name], digest = raw, sha256(raw).hexdigest()
        records.append({"path": name, "bytes": size, "sha256": digest, "git_blob": oid,
                        "lfs": bool(lfs), "url": prefix + "resolve/" + revision + "/" + name,
                        "payload_read": name in SMALL, "selected_for_conversion": name in INPUT_FILES})
    require(set(data) == SMALL and sum(len(value) for value in data.values()) <= 16 * 1024**2,
            "Complete official auxiliary data is missing or oversized.")
    config, generation = decode(data["config.json"]), decode(data["generation_config.json"])
    expected = {"architectures": ["MarianMTModel"], "model_type": "marian", "d_model": 512,
                "encoder_layers": 6, "decoder_layers": 6,
                "encoder_attention_heads": 8, "decoder_attention_heads": 8,
                "encoder_ffn_dim": 2048, "decoder_ffn_dim": 2048,
                "max_position_embeddings": 512, "vocab_size": 61587,
                "eos_token_id": 0, "pad_token_id": 61586, "decoder_start_token_id": 61586,
                "share_encoder_decoder_embeddings": True, "static_position_embeddings": True}
    require(all(config.get(key) == value for key, value in expected.items()) and not config.get("auto_map"),
            "Official Marian architecture/configuration differs.")
    require(generation.get("num_beams") == fixed["beams"] and generation.get("max_length") == 512
            and generation.get("renormalize_logits") is True
            and generation.get("eos_token_id") == 0 and generation.get("pad_token_id") == 61586,
            "Official Marian generation recipe metadata differs.")
    tokenizer = decode(data["tokenizer_config.json"])
    source, target = direction.split("-")
    require(tokenizer == {"source_lang": source, "target_lang": target},
            "Official bilingual tokenizer direction differs.")
    vocab = decode(data["vocab.json"])
    require(type(vocab) is dict and len(vocab) == 61587
            and all(type(value) is int for value in vocab.values())
            and set(vocab.values()) == set(range(61587))
            and vocab.get("</s>") == 0 and vocab.get("<pad>") == 61586 and "<unk>" in vocab,
            "Complete Marian vocabulary mapping differs.")
    readme = data["README.md"].decode("utf-8")
    require(re.search(r"(?m)^license: apache-2\.0\s*$", readme)
            and "opus-mt-" + direction in readme, "Official model card identity/license differs.")
    contract = {"repository": repository, "revision": revision, "license": "Apache-2.0",
                "files": {row["path"]: {"bytes": row["bytes"], "kind": "sha256", "digest": row["sha256"]}
                          for row in records if row["path"] in INPUT_FILES}}
    return {"repository": repository, "revision": revision, "license": "Apache-2.0",
            "assets": records, "config": config, "generation_config": generation,
            "tokenizer_config": tokenizer, "vocabulary_size": len(vocab), "model_card": readme}, contract


def canonical_name(value):
    return re.sub(r"[-_.]+", "-", value).lower()


def select_wheel(package, name, version, platform):
    require(canonical_name(package["info"]["name"]) == name and package["info"]["version"] == version,
            "Exact package version metadata differs.")
    candidates = [row for row in package["urls"] if row["packagetype"] == "bdist_wheel"
                  and not row["yanked"] and row["filename"].endswith(".whl")]
    stem = name.replace("-", "_") + "-" + version.replace("-", "_") + "-"
    candidates = [row for row in candidates if row["filename"].startswith(stem)]
    pure = [row for row in candidates if re.fullmatch(
        r"(?:py3|py2\.py3)-none-any\.whl", row["filename"][len(stem):])]
    if platform == "linux-extra":
        selected = pure
    elif platform == "windows":
        native = [row for row in candidates if row["filename"][len(stem):] == "cp311-cp311-win_amd64.whl"]
        abi3 = []
        for row in candidates:
            match = re.fullmatch(r"cp3([0-9]+)-abi3-win_amd64\.whl", row["filename"][len(stem):])
            if match and 7 <= int(match[1]) <= 11:
                abi3.append(row)
        selected = native or abi3 or pure
    else:
        raise MetadataRefusal("Unexpected wheel metadata target.")
    require(len(selected) == 1, "Exact compatible wheel is absent or ambiguous.")
    row = selected[0]
    parsed = urlsplit(row["url"])
    require(parsed.scheme == "https" and parsed.hostname == "files.pythonhosted.org"
            and not parsed.username and not parsed.password and not parsed.fragment and not parsed.query
            and parsed.port in (None, 443)
            and type(row["size"]) is int and 0 < row["size"] <= 64 * 1024**2
            and re.fullmatch("[0-9a-f]{64}", row["digests"]["sha256"]),
            "Official wheel artifact metadata differs.")
    return {"name": name, "version": version, "filename": row["filename"], "url": row["url"],
            "bytes": row["size"], "sha256": row["digests"]["sha256"],
            "requires_python": row.get("requires_python") or package["info"].get("requires_python"),
            "requires_dist": package["info"].get("requires_dist") or [],
            "license": package["info"].get("license_expression") or package["info"].get("license"),
            "metadata_only": True}


def lock_text(rows):
    require(len(rows) == len({row["name"] for row in rows}), "Duplicate package name in fixed lock.")
    return "".join(row["name"] + "==" + row["version"] + " --hash=sha256:" + row["sha256"] + "\n"
                   for row in sorted(rows, key=lambda value: value["name"]))


def wheels(reader, seed_path):
    raw = seed_path.read_bytes()
    require(git_blob(raw) == SEED_BLOB, "The exact previously executed27-wheel seed changed.")
    seed = decode(raw)
    require(seed["count"] == len(seed["files"]) == 27 and seed["bytes"] == 266054507
            and seed["lock_sha256"] == SEED_LOCK, "Original M2M conversion lock differs.")
    linux = [dict(row) for row in seed["files"]]
    seed_lock = "".join(row["name"] + " @ " + row["url"] + " --hash=sha256:"
                        + row["sha256"] + "\n" for row in sorted(linux, key=lambda value: value["name"]))
    require(sha256(seed_lock.encode()).hexdigest() == SEED_LOCK,
            "Seed direct-URL lock content and declared hash differ.")
    seed_versions = {row["name"]: row["version"] for row in linux}
    require(seed_versions["torch"] == "2.9.1+cpu"
            and all(seed_versions.get(name) == version
                    for name, version in WINDOWS_VERSIONS.items()
                    if name not in {*EXTRA_LINUX, "colorama"}), "Reused runtime version differs.")
    packages = {}
    for name, version in sorted(WINDOWS_VERSIONS.items()):
        packages[name] = decode(reader.read("https://pypi.org/pypi/" + name + "/" + version + "/json",
                                             4 * 1024**2))
    for name, version in sorted(EXTRA_LINUX.items()):
        linux.append(select_wheel(packages[name], name, version, "linux-extra"))
    windows = [select_wheel(packages[name], name, version, "windows")
               for name, version in sorted(WINDOWS_VERSIONS.items())]
    require(len(linux) == 30 and len(windows) == 25 and all(row["name"] != "torch" for row in windows),
            "Pinned pair environment file count differs.")
    return sorted(linux, key=lambda row: row["name"]), windows


def write_new(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists(), "Metadata output must be new.")
    args.output.mkdir(parents=True)
    reader, stage = Reader(), "model-en-uk"
    report = {"schema": "resonance-marian-official-pair-metadata/1", "status": "FAIL",
              "model_weight_download": "NOT_RUN", "wheel_payload_download": "NOT_RUN",
              "installation": "NOT_RUN", "conversion": "NOT_RUN", "native": "NOT_RUN",
              "quality": "NOT_REVIEWED", "models": {}, "input_contract": None}
    try:
        contracts = {}
        for direction in ("en-uk", "uk-en"):
            stage = "model-" + direction
            report["models"][direction], contracts[direction] = fixed_model(reader, direction)
        report["input_contract"] = {"schema": "resonance-marian-official-inputs/1",
                                    "status": "PINNED", "models": contracts}
        stage = "apache-license"
        apache = reader.read(APACHE_URL, 32768)
        license_text = apache.decode("utf-8")
        require("Apache License" in license_text and "Version 2.0, January 2004" in license_text
                and "END OF TERMS AND CONDITIONS" in license_text
                and 10000 <= len(apache) <= 15000, "Canonical Apache license text differs.")
        report["apache_license"] = {"url": APACHE_URL, "bytes": len(apache),
                                    "sha256": sha256(apache).hexdigest(), "text": license_text}
        stage = "wheel-metadata"
        linux, windows = wheels(reader, args.seed.resolve(strict=True))
        for label, rows, python in (("conversion", linux, "CPython3.12 Linux x86_64"),
                                    ("runtime", windows, "CPython3.11 Windows amd64")):
            lock = lock_text(rows)
            report[label + "_wheels"] = {
                "status": "METADATA_ONLY", "python": python, "count": len(rows), "files": rows,
                "bytes": sum(row["bytes"] for row in rows), "lock_sha256": sha256(lock.encode()).hexdigest(),
                "wheel_dependency_closure": "MUST_BE_VERIFIED_FROM_ACTUAL_WHEELS_BEFORE_IMPORT"}
            write_new(args.output / ("marian-" + label + "-wheels.lock"), lock.encode("utf-8"))
        stage = "write-contract"
        write_new(args.output / "marian-official-inputs.json",
                  (json.dumps(report["input_contract"], sort_keys=True, indent=2) + "\n").encode("utf-8"))
        write_new(args.output / "APACHE-2.0.txt", apache)
        report["status"] = "OFFICIAL_METADATA_ADMITTED_NO_RUNTIME"
    except BaseException as error:
        report["error_stage"] = stage
        report["error_type"] = type(error).__name__
        if isinstance(error, MetadataRefusal):
            report["error_detail"] = str(error)
    finally:
        report["requests"] = reader.requests
        report["last_fixed_metadata_url"] = reader.last_fixed_url
        raw = (json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("utf-8")
        require(len(raw) <= 1024 * 1024, "Public metadata report allowance exceeded.")
        write_new(args.output / "marian-input-metadata.json", raw)
        text = raw.decode("utf-8").replace("#", "\\u0023").replace("::", "\\u003a\\u003a")
        require(decode(text.encode("utf-8")) == report, "Metadata log transport changed the report.")
        print("MARIAN_METADATA_BEGIN", flush=True)
        print(text, flush=True)
        print("MARIAN_METADATA_END", flush=True)
    return 0 if report["status"] == "OFFICIAL_METADATA_ADMITTED_NO_RUNTIME" else 1


if __name__ == "__main__":
    raise SystemExit(main())
