"""Read two immutable public Qwen3 notice files as data; never execute model code."""
from __future__ import annotations
import base64
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import time
import urllib.parse
import urllib.request

REVISION = "7c41481f57cb95916b40956ab2f0b139b296d974"
REPOSITORY = "Qwen/Qwen3-8B-GGUF"
FILES = ("LICENSE", "README.md")
MAX_BYTES = 64 * 1024
DEADLINE = time.monotonic() + 120

def require(value, message):
    if not value:
        raise ValueError(message)

def allowed(value):
    url = urllib.parse.urlsplit(value)
    require(url.scheme == "https" and url.hostname == "huggingface.co"
            and not url.username and not url.password and url.port in (None, 443)
            and not url.fragment, "Notice read left the fixed public HTTPS host.")
    return value

class Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self):
        self.count = 0
    def redirect_request(self, request, response, code, message, headers, newurl):
        self.count += 1
        require(self.count <= 4, "Notice redirect count exceeded its bound.")
        return super().redirect_request(request, response, code, message, headers, allowed(newurl))

def main():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use the isolated no-bytecode UTF-8 source collector.")
    require(os.environ.get("GITHUB_REPOSITORY") == "Oleksii-debug/AudioTacticalFPS",
            "Unexpected repository.")
    for name in ("universal-research-library", "carr-library"):
        require(not list(importlib.metadata.distributions(name=name)),
                "The application must remain uninstalled.")
    output = Path(os.environ["RUNNER_TEMP"]) / "qwen3-original-notices"
    output.mkdir(exist_ok=False)
    receipt = dict(schema="res09-qwen3-original-notices/1", status="FAIL",
        repository=REPOSITORY, revision=REVISION, collector_commit=os.environ["GITHUB_SHA"],
        application_build="NOT_RUN", application_install="NOT_RUN",
        model_download="NOT_RUN", runtime_execution="NOT_RUN", files=[])
    try:
        for name in FILES:
            url = allowed("https://huggingface.co/" + REPOSITORY + "/raw/" + REVISION + "/" + name)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Redirects())
            request = urllib.request.Request(url, headers={"Accept-Encoding": "identity"})
            data = bytearray()
            with opener.open(request, timeout=25) as response:
                require(response.status == 200 and response.headers.get("Content-Encoding", "identity") == "identity",
                        "The original notice must be a complete unencoded response.")
                final_url = allowed(response.geturl())
                while True:
                    require(time.monotonic() < DEADLINE, "Notice acquisition exceeded its deadline.")
                    part = response.read(min(16384, MAX_BYTES + 1 - len(data)))
                    if not part:
                        break
                    data.extend(part)
                    require(len(data) <= MAX_BYTES, "The original notice exceeded its byte bound.")
            raw = bytes(data)
            require(raw and b"\x00" not in raw, "The original notice is empty or contains NUL.")
            text = raw.decode("utf-8")
            if name == "LICENSE":
                require("Apache License" in text and "Alibaba" in text,
                        "The fixed license does not identify its expected publisher and license.")
            else:
                require("Qwen3" in text, "The fixed model card identifies another family.")
            with (output / name).open("xb") as stream:
                require(stream.write(raw) == len(raw), "The original notice could not be retained.")
            row = dict(path=name, url=url, final_url=final_url, bytes=len(raw),
                sha256=hashlib.sha256(raw).hexdigest(),
                git_blob_sha1=hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest(),
                base64=base64.b64encode(raw).decode("ascii"))
            receipt["files"].append(row)
            print("QWEN3_ORIGINAL_NOTICE " + json.dumps(row, ensure_ascii=True), flush=True)
        require(len(receipt["files"]) == 2, "The fixed notice inventory is incomplete.")
        receipt["status"] = "COLLECTED"
    except BaseException as error:
        receipt["error_type"] = type(error).__name__
        raise
    finally:
        with (output / "collection.json").open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(receipt, ensure_ascii=True, indent=2) + "\n")
        print("QWEN3_NOTICE_COLLECTION " + json.dumps(receipt, ensure_ascii=True), flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
