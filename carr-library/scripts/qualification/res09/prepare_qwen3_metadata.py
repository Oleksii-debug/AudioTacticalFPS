"""Resolve only fixed official Qwen3 metadata and two converter wheel records.

No weight or wheel body is acquired, installed or imported here. The ten small
official config/tokenizer/license files are read as data and checked against the
exact immutable tree. Stock b6000 conversion remains a separately reviewed step.
"""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import ssl
import time
from urllib.error import HTTPError
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

MODEL = "Qwen/Qwen3-4B-Instruct-2507"
REVISION = "cdbee75f17c01a7cc42f958dc650907174af0554"
ALIAS = "qwen3-4b-instruct-2507-q8_0"
UPSTREAM = "4762ad7316dcdec20016ab5985fb46a27902204d"
SEED_BLOB = "26b573954a5da3ef9cad00c7c4fb6fa1c6972b10"
SEED_LOCK = "962b8a2135d2a31c0d9047efede46365a5f009e213eda993d7c0903df86f69fc"
WEIGHTS = {
    "model-00001-of-00003.safetensors": (3957900840, "75311d91bb08cf0b882913da464a1e722a31fb44db35208663487efb7a3d8ed6"),
    "model-00002-of-00003.safetensors": (3987450520, "0b48adbb1f60e901153d91907ba11ce63bd4b8b584482e730f48808d055dfba1"),
    "model-00003-of-00003.safetensors": (99630640, "7dd39ccca5e4de123c74c14af44c9bf2eb75df33b4614382af0134528e060d5d"),
}
SMALL = {".gitattributes", "LICENSE", "README.md", "config.json", "generation_config.json",
         "merges.txt", "model.safetensors.index.json", "tokenizer.json", "tokenizer_config.json", "vocab.json"}
HOSTS = {"huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co",
         "cas-bridge.xethub.hf.co", "us.aws.cdn.hf.co", "download.pytorch.org", "download-r2.pytorch.org", "pypi.org"}
TORCH_FILE = "torch-2.2.1+cpu-cp312-cp312-linux_x86_64.whl"


def require(value, message):
    if not value:
        raise RuntimeError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON metadata key.")
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON metadata.")))


def git_blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def allowed(url):
    item = urlsplit(url)
    require(item.scheme == "https" and item.hostname in HOSTS
            and not item.username and not item.password and not item.fragment
            and item.port in (None, 443), "Metadata URL left its fixed HTTPS authorities; rejected host: "
            + (item.hostname if re.fullmatch(r"[A-Za-z0-9.-]{1,253}", item.hostname or "") else "<invalid>"))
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
        self.requests = []

    def read(self, url, maximum, method="GET"):
        require(method in ("GET", "HEAD"), "Unexpected metadata operation.")
        first = allowed(url)
        for _ in range(6):
            require(time.monotonic() < self.deadline, "Metadata recovery exceeded its finite deadline.")
            request = Request(allowed(url), method=method,
                              headers={"User-Agent": "Resonance-Qwen3-official-metadata/1", "Accept-Encoding": "identity"})
            try:
                response = self.opener.open(request, timeout=min(30, max(1, self.deadline - time.monotonic())))
            except HTTPError as error:
                if error.code not in (301, 302, 303, 307, 308):
                    error.close()
                    raise RuntimeError("A fixed official metadata request failed.") from None
                location = error.headers.get("Location", "")
                error.close()
                require(location, "A metadata redirect has no destination.")
                url = allowed(urljoin(url, location))
                continue
            with response:
                require(response.status == 200 and response.headers.get("Content-Encoding", "identity") == "identity",
                        "Unexpected metadata response.")
                require('rel="next"' not in response.headers.get("Link", ""), "Official inventory is unexpectedly paginated.")
                headers = dict(response.headers.items())
                raw = b"" if method == "HEAD" else response.read(maximum + 1)
            require(len(raw) <= maximum, "Official metadata exceeds its finite bound.")
            self.bytes += len(raw)
            require(self.bytes <= 48 * 1024**2, "Small metadata exceeds its aggregate read bound.")
            self.requests.append({"url": first, "final_host": urlsplit(url).hostname, "method": method,
                                  "bytes": len(raw), "sha256": sha256(raw).hexdigest()})
            return raw, {key.lower(): value for key, value in headers.items()}
        raise RuntimeError("Too many official metadata redirects.")


def fixed_model(reader):
    prefix = "https://huggingface.co/" + MODEL + "/"
    api = "https://huggingface.co/api/models/" + MODEL
    metadata, _ = reader.read(api + "/revision/" + REVISION, 2 * 1024**2)
    info = decode(metadata)
    require(info.get("sha") == REVISION and info.get("private") is False and info.get("gated") is False
            and info.get("cardData", {}).get("license") == "apache-2.0",
            "Official model revision or public Apache license metadata differs.")
    raw_tree, _ = reader.read(api + "/tree/" + REVISION + "?recursive=false", 2 * 1024**2)
    tree = decode(raw_tree)
    require(type(tree) is list and len(tree) == 13
            and {item.get("path") for item in tree} == SMALL | set(WEIGHTS)
            and all(item.get("type") == "file" for item in tree),
            "The complete official model tree differs from the reviewed13 ordinary files.")
    records, data = [], {}
    for item in sorted(tree, key=lambda value: value["path"]):
        name, size, oid = item["path"], item["size"], item["oid"]
        require(type(size) is int and size > 0 and re.fullmatch("[0-9a-f]{40}", oid),
                "Invalid official file metadata.")
        lfs = item.get("lfs")
        raw, _ = reader.read(prefix + "raw/" + REVISION + "/" + name, 1024 if lfs else 32 * 1024**2)
        require(git_blob(raw) == oid, "Immutable official Git member bytes differ.")
        if lfs:
            match = re.fullmatch(rb"version https://git-lfs.github.com/spec/v1\noid sha256:([0-9a-f]{64})\nsize ([0-9]+)\n?", raw)
            require(match and int(match[2]) == size == lfs.get("size")
                    and match[1].decode() == lfs.get("oid"), "Official LFS pointer/tree identity differs.")
            digest = match[1].decode()
            if name in WEIGHTS:
                require((size, digest) == WEIGHTS[name], "A previously reviewed official weight pointer changed.")
            else:
                require(size <= 32 * 1024**2, "An auxiliary model asset is unexpectedly large.")
                body, _ = reader.read(prefix + "resolve/" + REVISION + "/" + name, size)
                require(len(body) == size and sha256(body).hexdigest() == digest,
                        "Small official LFS asset differs from its published pin.")
                data[name] = body
        else:
            require(name in SMALL and len(raw) == size, "A weight is not a pinned safetensors LFS object.")
            data[name], digest = raw, sha256(raw).hexdigest()
        records.append({"path": name, "bytes": size, "sha256": digest, "git_blob": oid,
                        "lfs": bool(lfs), "url": prefix + "resolve/" + REVISION + "/" + name,
                        "payload_read": name in SMALL})
    require(set(data) == SMALL and sum(row["bytes"] for row in records if row["path"] in WEIGHTS) == 8044982000,
            "The complete official metadata or exact weight total changed.")
    config = decode(data["config.json"])
    expected = {"architectures": ["Qwen3ForCausalLM"], "model_type": "qwen3", "hidden_size": 2560,
                "num_hidden_layers": 36, "num_attention_heads": 32, "num_key_value_heads": 8,
                "head_dim": 128, "rope_theta": 5000000, "max_position_embeddings": 262144,
                "vocab_size": 151936, "tie_word_embeddings": True, "torch_dtype": "bfloat16"}
    require(all(config.get(key) == value for key, value in expected.items())
            and not config.get("auto_map"), "The official stock architecture/configuration differs.")
    tokenizer = decode(data["tokenizer_config.json"])
    require(tokenizer.get("tokenizer_class") == "Qwen2Tokenizer"
            and tokenizer.get("add_bos_token", False) is False and not tokenizer.get("auto_map")
            and tokenizer.get("eos_token") == "<|im_end|>"
            and tokenizer["added_tokens_decoder"]["151644"]["content"] == "<|im_start|>"
            and tokenizer["added_tokens_decoder"]["151645"]["content"] == "<|im_end|>",
            "The official tokenizer/control token contract differs.")
    encoded = decode(data["tokenizer.json"])
    require(encoded.get("model", {}).get("type") == "BPE"
            and {row["content"]: row["id"] for row in encoded["added_tokens"]}.get("<|im_end|>") == 151645,
            "The complete BPE tokenizer identity differs.")
    index = decode(data["model.safetensors.index.json"])
    require(type(index.get("weight_map")) is dict and 100 < len(index["weight_map"]) < 2000
            and set(index["weight_map"].values()) == set(WEIGHTS), "The safetensors shard index differs.")
    readme, license_text = data["README.md"].decode("utf-8"), data["LICENSE"].decode("utf-8")
    require(re.search(r"(?m)^license: apache-2\.0\s*$", readme)
            and "Apache License" in license_text and "Version 2.0" in license_text
            and "Qwen3-4B-Instruct-2507" in readme,
            "Retain the exact official model card and Apache license.")
    return {"repository": MODEL, "revision": REVISION, "alias": ALIAS, "license": "Apache-2.0",
            "assets": records, "config": config, "tokenizer_config": tokenizer,
            "safetensors_tensor_count": len(index["weight_map"]),
            "safetensors_tensor_bytes": index.get("metadata", {}).get("total_size"),
            "model_card": readme, "license_text": license_text}


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []

    def handle_starttag(self, tag, attributes):
        if tag == "a":
            value = dict(attributes).get("href")
            if value:
                self.links.append(value)


def wheels(reader, seed_path):
    raw = seed_path.read_bytes()
    require(git_blob(raw) == SEED_BLOB, "The complete previously executed27-wheel metadata changed.")
    seed = decode(raw)
    require(seed["count"] == len(seed["files"]) == 27 and seed["bytes"] == 266054507
            and seed["lock_sha256"] == SEED_LOCK, "The original conversion input lock differs.")
    kept = [dict(row) for row in seed["files"] if row["name"] not in ("torch", "ctranslate2")]
    require(len(kept) == 25 and sum(row["bytes"] for row in kept) == 53389670,
            "The exact25 reused converter wheels changed.")
    index_url = "https://download.pytorch.org/whl/cpu/torch/"
    index, _ = reader.read(index_url, 4 * 1024**2)
    parser = Links()
    parser.feed(index.decode("utf-8"))
    selected = [urljoin(index_url, value) for value in parser.links
                if unquote(urlsplit(value).path.rsplit("/", 1)[-1]) == TORCH_FILE]
    require(len(selected) == 1, "The official exact CPU Torch wheel is ambiguous or absent.")
    selected = urlsplit(selected[0])
    require(re.fullmatch("sha256=[0-9a-f]{64}", selected.fragment), "The official Torch wheel has no SHA256.")
    url = urlunsplit((selected.scheme, selected.netloc, selected.path, selected.query, ""))
    _, headers = reader.read(url, 0, "HEAD")
    size = int(headers.get("content-length", "0"))
    require(100 * 1024**2 < size < 300 * 1024**2, "The CPU Torch wheel size is unavailable or unexpected.")
    kept.append({"name": "torch", "version": "2.2.1+cpu", "filename": TORCH_FILE, "url": url,
                 "bytes": size, "sha256": selected.fragment.removeprefix("sha256=")})
    raw, _ = reader.read("https://pypi.org/pypi/protobuf/4.25.8/json", 2 * 1024**2)
    package = decode(raw)
    require(package["info"]["version"] == "4.25.8", "The exact protobuf release changed.")
    candidates = [row for row in package["urls"] if row["packagetype"] == "bdist_wheel" and not row["yanked"]
                  and re.fullmatch(r"protobuf-4\.25\.8-cp3[789]-abi3-manylinux2014_x86_64\.whl", row["filename"])]
    require(len(candidates) == 1, "The exact compatible protobuf wheel is absent or ambiguous.")
    row = candidates[0]
    require(urlsplit(row["url"]).scheme == "https" and urlsplit(row["url"]).hostname == "files.pythonhosted.org"
            and re.fullmatch("[0-9a-f]{64}", row["digests"]["sha256"])
            and 0 < row["size"] < 2 * 1024**2, "The official protobuf artifact metadata differs.")
    kept.append({"name": "protobuf", "version": "4.25.8", "filename": row["filename"], "url": row["url"],
                 "bytes": row["size"], "sha256": row["digests"]["sha256"]})
    result = sorted(kept, key=lambda row: row["name"])
    require(len(result) == len({row["name"] for row in result}) == 27, "Converter closure has duplicate names.")
    lock = "".join(row["name"] + "==" + row["version"] + " --hash=sha256:" + row["sha256"] + "\n"
                   for row in result)
    return result, lock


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
    reader = Reader()
    report = {"schema": "resonance-qwen3-official-input-metadata/1", "status": "FAIL",
              "model_payload_download": "NOT_RUN", "wheel_payload_download": "NOT_RUN",
              "installation": "NOT_RUN", "conversion": "NOT_RUN", "native": "NOT_RUN",
              "linguistic_quality": "NOT_REVIEWED", "upstream_converter_commit": UPSTREAM}
    try:
        report["model"] = fixed_model(reader)
        records, lock = wheels(reader, args.seed.resolve(strict=True))
        report["conversion"] = {"status": "METADATA_ONLY", "python": "CPython3.12 Linux x86_64",
            "files": records, "count": len(records), "bytes": sum(row["bytes"] for row in records),
            "lock_sha256": sha256(lock.encode("utf-8")).hexdigest(), "reused_seed_blob": SEED_BLOB,
            "upstream_constraint": "Stock b6000 torch~=2.2.1, numpy~=1.26.4, transformers>=4.45.1,<5, protobuf>=4.21,<5",
            "in_tree_gguf": "gguf0.17.1 from the exact converter commit; no external gguf package"}
        write_new(args.output / "qwen3-conversion-wheels.lock", lock.encode("utf-8"))
        report["status"] = "OFFICIAL_METADATA_ADMITTED_NO_RUNTIME"
    except BaseException as error:
        report["error"] = type(error).__name__ + ": " + str(error)
        raise
    finally:
        report["requests"] = reader.requests
        raw = (json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("utf-8")
        write_new(args.output / "qwen3-input-metadata.json", raw)
        text = raw.decode("utf-8").replace("#", "\\u0023").replace("::", "\\u003a\\u003a")
        require(decode(text.encode("utf-8")) == report, "Metadata log transport changed the report.")
        print("QWEN3_METADATA_BEGIN", flush=True)
        print(text, flush=True)
        print("QWEN3_METADATA_END", flush=True)


if __name__ == "__main__":
    main()
