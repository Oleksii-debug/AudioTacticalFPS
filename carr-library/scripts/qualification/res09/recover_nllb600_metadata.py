"""Recover official immutable NLLB input identities without acquiring model payloads.

Only the official metadata tree and five bounded text/config files are read.
No checkpoint, tokenizer binary, wheel, model code or inference is downloaded.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import urllib.parse
import urllib.request

REPOSITORY = "facebook/nllb-200-distilled-600M"
REVISION = "f8d333a098d19b4fd9a8b18f94170487ad3f821d"
LFS = {
    "pytorch_model.bin": (2460457927, "c266c2cfd19758b6d09c1fc31ecdf1e485509035f6b51dfe84f1ada83eefcc42"),
    "sentencepiece.bpe.model": (4852054, "14bb8dfb35c0ffdea7bc01e56cea38b9e3d5efcdcb9c251d6b40538e1aab555a"),
    "tokenizer.json": (17331176, "e316b82de11d0f951f370943b3c438311629547285129b0b81dadabd01bca665"),
}
TEXT = ("README.md", "config.json", "generation_config.json",
        "special_tokens_map.json", "tokenizer_config.json")
MAX_JSON = 1024 * 1024
MAX_TEXT = 128 * 1024
SECONDS = 180


def require(value, message):
    if not value:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for name, value in pairs:
        require(name not in result, "Duplicate JSON key.")
        result[name] = value
    return result


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def authority(url):
    parsed = urllib.parse.urlsplit(url)
    require(parsed.scheme == "https" and parsed.hostname == "huggingface.co"
            and parsed.port in (None, 443) and parsed.username is None
            and parsed.password is None and not parsed.fragment,
            "Only the official HTTPS metadata authority is admitted.")
    return url


class OfficialRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        authority(new_url)
        return super().redirect_request(request, response, code, message, headers, new_url)


def read_url(url, limit, deadline):
    authority(url)
    require(time.monotonic() < deadline, "Metadata recovery deadline.")
    request = urllib.request.Request(url, headers={
        "Accept-Encoding": "identity", "User-Agent": "Resonance-NLLB-metadata/1"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), OfficialRedirect())
    with opener.open(request, timeout=20) as response:
        authority(response.url)
        require(response.status == 200, "The official metadata request did not succeed.")
        raw = bytearray()
        while block := response.read(min(65536, limit - len(raw) + 1)):
            require(time.monotonic() < deadline, "Metadata recovery deadline.")
            raw.extend(block)
            require(len(raw) <= limit, "Metadata exceeded its fixed byte budget.")
    require(raw, "Empty official metadata response.")
    return bytes(raw)


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(sys.flags.isolated and sys.dont_write_bytecode,
            "Use isolated Python with -I -B.")
    output = args.output.absolute()
    require(output.parent.resolve(strict=True) == output.parent
            and not output.exists() and not output.is_symlink(), "Use a new ordinary metadata directory.")
    output.mkdir()
    deadline = time.monotonic() + SECONDS
    prefix = "https://huggingface.co"
    identity_url = prefix + "/api/models/" + REPOSITORY + "/revision/" + REVISION
    identity_raw = read_url(identity_url, MAX_JSON, deadline)
    identity = decode(identity_raw)
    require(identity.get("id") == REPOSITORY and identity.get("sha") == REVISION
            and identity.get("private") is False and identity.get("gated") is False,
            "Official repository revision or access state changed.")
    require(identity.get("cardData", {}).get("license") == "cc-by-nc-4.0",
            "The official model-card license declaration changed.")
    tree_url = prefix + "/api/models/" + REPOSITORY + "/tree/" + REVISION
    tree_raw = read_url(tree_url, MAX_JSON, deadline)
    tree = decode(tree_raw)
    require(type(tree) is list and len(tree) == 9, "The immutable official file tree changed.")
    expected = set(LFS) | set(TEXT) | {".gitattributes"}
    require({row.get("path") for row in tree} == expected
            and all(row.get("type") == "file" for row in tree),
            "Unexpected file, directory or remote-code payload in the official revision.")
    files = {}
    for row in tree:
        require(type(row.get("size")) is int and row["size"] > 0
                and re.fullmatch(r"[0-9a-f]{40}", row.get("oid", "")),
                "Incomplete official Git file identity.")
        files[row["path"]] = row
    assets = {}
    for name, (size, checksum) in LFS.items():
        row = files[name]
        require(row["size"] == size and row.get("lfs", {}).get("size") == size
                and row["lfs"].get("oid") == checksum,
                "A published LFS checkpoint/tokenizer identity changed: " + name)
        assets[name] = {"bytes": size, "authority": "sha256", "digest": checksum,
                        "git_pointer_blob": row["oid"], "payload_acquired": False}
    content = {}
    for name in TEXT:
        row = files[name]
        require(row.get("lfs") is None and row["size"] <= MAX_TEXT,
                "A small metadata file became a model payload.")
        url = prefix + "/" + REPOSITORY + "/raw/" + REVISION + "/" + name
        raw = read_url(url, MAX_TEXT, deadline)
        git_blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        require(len(raw) == row["size"] and git_blob == row["oid"],
                "Official metadata bytes differ from the immutable Git tree: " + name)
        raw.decode("utf-8")
        content[name] = raw
        with (output / name).open("xb") as stream:
            stream.write(raw)
        assets[name] = {"bytes": len(raw), "authority": "git_blob", "digest": git_blob,
                        "measured_sha256": hashlib.sha256(raw).hexdigest(), "payload_acquired": True}
    require(sum(len(raw) for raw in content.values()) <= MAX_TEXT,
            "Combined metadata exceeded the small-file budget.")
    config, tokenizer = decode(content["config.json"]), decode(content["tokenizer_config.json"])
    require(config.get("architectures") == ["M2M100ForConditionalGeneration"]
            and config.get("model_type") == "m2m_100"
            and config.get("max_position_embeddings") == 1024
            and config.get("vocab_size") == 256206
            and "auto_map" not in config and "auto_map" not in tokenizer
            and tokenizer.get("tokenizer_class") == "NllbTokenizer",
            "Official stock model/tokenizer contract changed.")
    require(re.search(r'(?m)^license:\s*"cc-by-nc-4\.0"\s*$',
                      content["README.md"].decode("utf-8")) is not None,
            "The original model card does not retain its exact declared license.")
    for name, raw in (("official-revision.json", identity_raw), ("official-tree.json", tree_raw)):
        with (output / name).open("xb") as stream:
            stream.write(raw)
    receipt = {
        "schema": 1, "status": "IMMUTABLE_METADATA_PASS", "repository": REPOSITORY,
        "revision": REVISION, "license_declaration": "CC-BY-NC-4.0",
        "inputs": assets, "files": len(assets), "total_bytes": sum(row["bytes"] for row in assets.values()),
        "small_file_bytes_acquired": sum(len(raw) for raw in content.values()),
        "source_urls": {"revision": identity_url, "tree": tree_url},
        "metadata_sha256": {"revision": hashlib.sha256(identity_raw).hexdigest(),
                            "tree": hashlib.sha256(tree_raw).hexdigest()},
        "checkpoint_acquisition": "NOT_RUN", "tokenizer_binary_acquisition": "NOT_RUN",
        "installation": "NOT_RUN", "conversion": "NOT_RUN", "inference": "NOT_RUN",
        "quality": "NOT_REVIEWED", "owner_distribution": "NOT_AUTHORIZED_BY_THIS_RECEIPT",
    }
    write_json(output / "nllb-input-metadata.json", receipt)
    print("NLLB_EXACT_METADATA_BEGIN")
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    print("NLLB_EXACT_METADATA_END")
    print("NLLB_MODEL_CARD_BEGIN")
    print(content["README.md"].decode("utf-8"))
    print("NLLB_MODEL_CARD_END")


if __name__ == "__main__":
    main()
