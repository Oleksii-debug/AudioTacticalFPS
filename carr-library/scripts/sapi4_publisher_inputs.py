"""Observe only original-publisher SAPI4 inputs. Never execute or install payloads."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HOSTS = frozenset({"supportcontent.nuance.com", "download.microsoft.com", "activex.microsoft.com"})
INPUTS = (
    ("nuance-runtime", "https://supportcontent.nuance.com/kbfiles/4280-spchapi.exe",
     "https://nuance.custhelp.com/app/answers/detail/a_id/3838/", "RUNTIME_ONLY"),
    ("microsoft-runtime-historical", "https://download.microsoft.com/download/speechSDK/Install/4.0a/WIN98/EN-US/SPCHAPI.EXE",
     "HISTORICAL_PUBLISHER_LOCATOR_AVAILABILITY_UNVERIFIED", "RUNTIME_ONLY"),
    ("microsoft-truvoice-historical", "https://activex.microsoft.com/activex/controls/agent2/tv_enua.exe",
     "HISTORICAL_PUBLISHER_LOCATOR_AVAILABILITY_UNVERIFIED", "VOICE_LICENSE_NOT_CLEARED"),
)
MAX_DOWNLOAD = 64 * 1024 * 1024
MAX_LISTING = 2 * 1024 * 1024
MAX_TEXT = 64 * 1024
MAX_REPORT = 5 * 1024 * 1024
ARCHIVE_URL = "https://web.archive.org/web/20160418213854id_/https://download.microsoft.com/download/speechSDK/Install/4.0a/WIN98/EN-US/SAPI4SDKSUITE.exe"
SDK_URL = "https://download.microsoft.com/download/speechSDK/Install/4.0a/WIN98/EN-US/SAPI4SDKSUITE.exe"
INPUTS += (("microsoft-sdk-archived-20160418", ARCHIVE_URL,
            "https://learn.microsoft.com/en-us/answers/questions/5766454/i-wanted-to-download-the-sapi4-sdk-suite-for-a-hob",
            "ARCHIVED_PUBLISHER_ORIGIN_DISCOVERY_NOT_ENDORSEMENT"),)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_url(value, *, allow_archive=False):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or (parsed.hostname not in HOSTS and not (
            allow_archive and parsed.hostname == "web.archive.org"))
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError("Only literal original-publisher HTTPS origins are permitted")
    if parsed.hostname == "web.archive.org":
        decoded = urllib.parse.unquote(parsed.path)
        accepted = {"/web/20160418213854/" + SDK_URL,
                    "/web/20160418213854id_/" + SDK_URL,
                    "/web/20160418213854/" + SDK_URL.replace("https://", "https:/", 1)}
        if decoded not in accepted or parsed.query:
            raise ValueError("Only the single recorded Microsoft SDK archive capture is permitted")
    return parsed


def public_url(value):
    p = safe_url(value, allow_archive=True)
    return {"origin": "https://" + p.netloc, "path": p.path,
            "query_sha256": digest(p.query.encode("utf-8")) if p.query else None}


class PublisherRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, hops, *, archive=False):
        self.hops = hops
        self.archive = archive

    def redirect_request(self, request, fp, code, msg, headers, new_url):
        parsed = safe_url(new_url, allow_archive=self.archive)
        if self.archive and parsed.hostname != "web.archive.org" and new_url != SDK_URL:
            raise ValueError("Archive redirect leaves the recorded publisher object")
        if len(self.hops) >= 5:
            raise ValueError("Publisher redirect limit exceeded")
        self.hops.append({"status": code, "destination": public_url(new_url)})
        return super().redirect_request(request, fp, code, msg, headers, new_url)


def download(url, target, report):
    archive = url == ARCHIVE_URL
    safe_url(url, allow_archive=archive)
    hops = []
    report["redirects"] = hops
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=context), PublisherRedirect(hops, archive=archive))
    request = urllib.request.Request(url, headers={
        "User-Agent": "Resonance-SAPI4-Publisher-Metadata/1", "Accept-Encoding": "identity"})
    deadline = time.monotonic() + 90
    with opener.open(request, timeout=20) as response:
        safe_url(response.geturl(), allow_archive=archive)
        report["final_url"] = public_url(response.geturl())
        report["http_status"] = response.status
        if response.status != 200:
            raise ValueError("Publisher response is not HTTP 200")
        length = response.headers.get("Content-Length")
        if length is not None and (not length.isdecimal() or not 0 < int(length) <= MAX_DOWNLOAD):
            raise ValueError("Invalid or oversized publisher Content-Length")
        report["content_type"] = response.headers.get("Content-Type", "")[:200]
        report["declared_bytes"] = int(length) if length is not None else None
        total = 0
        checksum = hashlib.sha256()
        with target.open("xb") as output:
            while True:
                if time.monotonic() > deadline:
                    raise TimeoutError("Publisher body deadline exceeded")
                block = response.read(64 * 1024)
                if not block:
                    break
                total += len(block)
                if total > MAX_DOWNLOAD:
                    raise ValueError("Publisher body exceeds byte bound")
                output.write(block)
                checksum.update(block)
        if total == 0 or (length is not None and total != int(length)):
            raise ValueError("Publisher body length mismatch")
    report.update(bytes=total, sha256=checksum.hexdigest(), acquisition="OBSERVED")
    return target


def run_bounded(argv, limit, timeout=30):
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    buffers = [bytearray(), bytearray()]
    errors = []
    def read_pipe(index, pipe):
        try:
            while True:
                part = pipe.read(16384)
                if not part:
                    return
                if len(buffers[index]) + len(part) > limit:
                    errors.append("output bound exceeded")
                    process.kill()
                    return
                buffers[index].extend(part)
        except BaseException as error:
            errors.append(type(error).__name__)
            process.kill()
        finally:
            pipe.close()
    readers = [threading.Thread(target=read_pipe, args=(i, pipe), daemon=True)
               for i, pipe in enumerate((process.stdout, process.stderr))]
    for reader in readers:
        reader.start()
    try:
        returncode = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
        errors.append("tool deadline exceeded")
        returncode = process.returncode
    for reader in readers:
        reader.join(timeout=5)
    if errors or any(reader.is_alive() for reader in readers):
        raise RuntimeError("Bounded metadata tool refused: " + ", ".join(errors))
    return returncode, bytes(buffers[0]), bytes(buffers[1])


def regular(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError("Expected an ordinary metadata/input file")
    if getattr(path.stat(), "st_file_attributes", 0) & 0x400:
        raise ValueError("Reparse input refused")
    return path


def file_identity(path):
    regular(path)
    checksum = hashlib.sha256()
    total = 0
    with path.open("rb") as stream:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            total += len(block)
            checksum.update(block)
    return {"bytes": total, "sha256": checksum.hexdigest()}


def signature(powershell, script, path):
    code, raw, err = run_bounded(
        [str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive",
         "-File", str(script), str(path)], MAX_TEXT)
    if code:
        return {"status": "PROBE_ERROR", "exit_code": code,
                "stderr_sha256": digest(err), "stderr_bytes": len(err)}
    result = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(result, dict) or not isinstance(result.get("status"), str):
        raise ValueError("Invalid Authenticode observation")
    return result


def archive_entries(raw):
    text = raw.decode("utf-8-sig")
    entries = []
    names = set()
    for section in re.split(r"\r?\n\r?\n", text.strip()):
        fields = {}
        for line in section.splitlines():
            if " = " in line:
                key, value = line.split(" = ", 1)
                if key in fields:
                    raise ValueError("Duplicate archive field")
                fields[key] = value
        if "Path" not in fields:
            continue
        name = fields["Path"]
        normalized = name.replace("\\", "/")
        parts = PurePosixPath(normalized).parts
        if (not name or len(name) > 1024 or normalized.startswith("/")
                or any(part in ("", ".", "..") for part in normalized.split("/"))
                or any(ord(char) < 32 for char in name)
                or any(char in name for char in ':*?"<>|')
                or name.startswith(("-", "@"))
                or fields.get("Symbolic Link") or fields.get("Hard Link")):
            raise ValueError("Unsafe or linked archive member")
        if normalized.casefold() in names:
            raise ValueError("Duplicate archive member")
        names.add(normalized.casefold())
        is_folder = fields.get("Folder") == "+" or "D" in fields.get("Attributes", "")
        size = fields.get("Size", "0")
        if not size.isdecimal() or int(size) > 128 * 1024 * 1024:
            raise ValueError("Unbounded archive member")
        entries.append({"path": name, "bytes": int(size), "directory": is_folder})
    if not entries or len(entries) > 4096 or sum(x["bytes"] for x in entries) > 512 * 1024 * 1024:
        raise ValueError("Archive inventory bound exceeded")
    return entries


def header_facts(data):
    """Expose ABI names/numeric facts only; do not publish original SDK source."""
    text = data.decode("ascii", "replace")
    interfaces = ("ITTSEnumW", "ITTSCentralW", "ITTSNotifySinkW",
                  "ITTSBufNotifySink", "IAudioFile", "IAudio")
    names = {"IID_" + name for name in interfaces}
    names.update(("CLSID_TTSEnumerator", "CLSID_AudioDestFile"))
    guids = []
    for match in re.finditer(r"DEFINE_GUID\s*\(\s*(\w+)\s*,([^;]+?)\)\s*;", text):
        if match.group(1) not in names:
            continue
        values = [value.strip() for value in match.group(2).split(",")]
        if len(values) != 11 or not all(re.fullmatch(r"(?:0[xX][0-9a-fA-F]+|\d+)[uUlL]*", x)
                                        for x in values):
            continue
        guids.append({"name": match.group(1),
                      "numeric_fields": [int(re.sub(r"[uUlL]+$", "", x), 0) for x in values]})
    declarations = []
    for name in interfaces:
        pattern = r"DECLARE_INTERFACE_?\s*\(\s*" + re.escape(name) + r"(?:\s*,[^)]*)?\)\s*\{(.*?)\};"
        for match in re.finditer(pattern, text, re.S):
            methods = []
            for method in re.finditer(r"STDMETHOD(?:_\s*\([^,]+,\s*(\w+)\s*\)|\s*\(\s*(\w+)\s*\))",
                                      match.group(1)):
                methods.append(method.group(1) or method.group(2))
            declarations.append({"interface": name, "method_names_in_source_order": methods})
    return {"guids": guids, "interfaces": declarations,
            "layout_compilation": "NOT_RUN", "original_source_text": "NOT_PUBLISHED"}


def inspect_archive(seven_zip, source, work, depth=0, *, sdk=False):
    code, listing, errors = run_bounded(
        [str(seven_zip), "l", "-slt", "-ba", "-sccUTF-8", "--", str(source)], MAX_LISTING)
    result = {"listing_exit": code, "listing_bytes": len(listing), "listing_sha256": digest(listing),
              "stderr_bytes": len(errors), "stderr_sha256": digest(errors)}
    if code:
        result["status"] = "FORMAT_NOT_LISTED"
        return result
    entries = archive_entries(listing)
    result["members"] = entries
    result["metadata_text"] = []
    result["sdk_headers"] = []
    candidates = [x for x in entries if not x["directory"] and (
        Path(x["path"].replace("\\", "/")).suffix.lower() == ".inf"
        or (re.search(r"licen[cs]e|eula|copying|copyright|redist|readme|agreement|terms",
                      Path(x["path"].replace("\\", "/")).name, re.I)
            and Path(x["path"].replace("\\", "/")).suffix.lower() in
            (".txt", ".rtf", ".md", ".htm", ".html", ".inf")))]
    if len(candidates) > 8 or any(x["bytes"] > MAX_TEXT for x in candidates):
        raise ValueError("License/installation text exceeds observation bounds")
    for member in candidates:
        code, data, err = run_bounded(
            [str(seven_zip), "x", "-so", "-y", "-bd", "-bsp0", "-spd", "--",
             str(source), member["path"]], MAX_TEXT)
        if code or len(data) != member["bytes"]:
            raise ValueError("Metadata extraction does not match listed member")
        result["metadata_text"].append({
            "path": member["path"], "bytes": len(data), "sha256": digest(data),
            "base64": base64.b64encode(data).decode("ascii"),
            "interpretation": "ORIGINAL_BYTES_NOT_LICENSE_CLEARANCE"})
    if sdk:
        headers = [x for x in entries if not x["directory"]
                   and Path(x["path"].replace("\\", "/")).name.lower() == "speech.h"]
        if len(headers) > 2 or any(x["bytes"] > 1024 * 1024 for x in headers):
            raise ValueError("SDK header observation bound exceeded")
        for member in headers:
            code, data, err = run_bounded(
                [str(seven_zip), "x", "-so", "-y", "-bd", "-bsp0", "-spd", "--",
                 str(source), member["path"]], 1024 * 1024)
            if code or len(data) != member["bytes"]:
                raise ValueError("SDK header extraction differs from listed identity")
            result["sdk_headers"].append({
                "path": member["path"], "bytes": len(data), "sha256": digest(data),
                "abi_facts": header_facts(data),
                "original_header_publication": "WITHHELD_PENDING_ORIGINAL_SDK_TERMS",
                "interpretation": "DECLARATION_FACTS_ONLY_NOT_COMPILED_OR_EXECUTED"})
    cabinets = [x for x in entries if not x["directory"] and (
        x["path"].lower().endswith(".cab") or (sdk and
        Path(x["path"].replace("\\", "/")).name.lower() in ("sapi4sdk.exe", "msttsl.exe", "spchapi.exe")))]
    result["nested_containers"] = []
    if depth < (2 if sdk else 1):
        if len(cabinets) > (4 if sdk else 2):
            raise ValueError("Nested cabinet observation bound exceeded")
        for index, cabinet in enumerate(cabinets):
            if cabinet["bytes"] > MAX_DOWNLOAD:
                raise ValueError("Nested cabinet exceeds byte bound")
            code, data, err = run_bounded(
                [str(seven_zip), "x", "-so", "-y", "-bd", "-bsp0", "-spd", "--",
                 str(source), cabinet["path"]], MAX_DOWNLOAD)
            if code or len(data) != cabinet["bytes"] or not data.startswith((b"MSCF", b"MZ")):
                raise ValueError("Nested cabinet identity/format mismatch")
            nested = work / ("nested-" + str(depth) + "-" + str(index))
            nested.mkdir()
            path = nested / "container.bin"
            with path.open("xb") as stream:
                stream.write(data)
            result["nested_containers"].append({
                "path": cabinet["path"], "bytes": len(data), "sha256": digest(data),
                "inspection": inspect_archive(seven_zip, path, nested, depth=depth + 1, sdk=sdk)})
    result["status"] = "METADATA_OBSERVED_NO_EXECUTION"
    result["license_clearance"] = "NOT_DETERMINED"
    return result


SIGNATURE_SCRIPT = r'''param([Parameter(Mandatory=$true)][string]$InputFile)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$s = Get-AuthenticodeSignature -LiteralPath $InputFile
$cert = $s.SignerCertificate
$timestamp = $s.TimeStamperCertificate
[ordered]@{
  status = [string]$s.Status
  signer_subject = if ($cert) { $cert.Subject } else { $null }
  signer_thumbprint = if ($cert) { $cert.Thumbprint } else { $null }
  issuer = if ($cert) { $cert.Issuer } else { $null }
  not_before = if ($cert) { $cert.NotBefore.ToUniversalTime().ToString('o') } else { $null }
  not_after = if ($cert) { $cert.NotAfter.ToUniversalTime().ToString('o') } else { $null }
  timestamp_subject = if ($timestamp) { $timestamp.Subject } else { $null }
} | ConvertTo-Json -Compress
'''


def self_check():
    checks = 0
    for _, url, _, _ in INPUTS:
        safe_url(url, allow_archive=url == ARCHIVE_URL)
        checks += 1
    for url in ("http://supportcontent.nuance.com/a", "https://evil.example/a",
                "https://supportcontent.nuance.com.evil.example/a",
                "https://user@supportcontent.nuance.com/a",
                "https://download.microsoft.com:8443/a"):
        try:
            safe_url(url)
        except ValueError:
            checks += 1
        else:
            raise AssertionError("Unsafe URL admitted")
    for url in (ARCHIVE_URL.replace("20160418213854", "20160418213855"),
                ARCHIVE_URL.replace("SAPI4SDKSUITE.exe", "other.exe")):
        try:
            safe_url(url, allow_archive=True)
        except ValueError:
            checks += 1
        else:
            raise AssertionError("Other archived payload admitted")
    good = b"Path = license.txt\nSize = 4\nFolder = -\n"
    assert archive_entries(good) == [{"path": "license.txt", "bytes": 4, "directory": False}]
    checks += 1
    for bad in (b"Path = ../license.txt\nSize = 4\n", good + b"\n" + good,
                b"Path = license.txt\nSize = 9999999999\n",
                b"Path = license.txt\nSize = 4\nSymbolic Link = target\n"):
        try:
            archive_entries(bad)
        except ValueError:
            checks += 1
        else:
            raise AssertionError("Unsafe archive listing admitted")
    code, out, err = run_bounded([sys.executable, "-I", "-c", "print('bounded')"], 128)
    assert code == 0 and out.strip() == b"bounded" and not err
    checks += 1
    try:
        run_bounded([sys.executable, "-I", "-c", "print('x'*10000)"], 128)
    except RuntimeError:
        checks += 1
    else:
        raise AssertionError("Metadata process output bound not enforced")
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--archive-only", action="store_true")
    args = parser.parse_args()
    selected = tuple(item for item in INPUTS if not args.archive_only or item[1] == ARCHIVE_URL)
    report = {
        "schema": "resonance-sapi4-original-publisher-observation/1",
        "status": "INPUT_OBSERVATION_ONLY",
        "controller_commit": os.environ.get("GITHUB_SHA"),
        "image_version": os.environ.get("ImageVersion"),
        "self_checks": self_check(),
        "runtime_execution": "NOT_RUN",
        "synthesis": "NOT_RUN",
        "installation": "NOT_RUN",
        "redistribution": "NOT_CLEARED",
        "voice_rights_boundary": "Agent-provided engines are subject to Agent API/visible-character terms and installer addendum; direct-COM rights are not inferred.",
        "primary_rights_source": "https://github.com/MicrosoftDocs/win32/blob/bc82a65f74ef2c4f2f44a3d7db5f7cfebfdc3583/desktop-src/lwef/using-speech-engines-with-microsoft-agent.md",
        "archive_capture": {"timestamp": "20160418213854", "original_url": SDK_URL,
                            "locator": ARCHIVE_URL, "rights": "NOT_INFERRED_FROM_AVAILABILITY"},
        "configured_input_count": len(INPUTS),
        "selected_input_names": [item[0] for item in selected],
        "inputs": [],
    }
    if os.name != "nt":
        raise RuntimeError("Use the isolated native Windows metadata observer")
    seven_zip = regular(Path(r"C:\Program Files\7-Zip\7z.exe"))
    powershell = regular(Path(shutil.which("pwsh") or "ABSENT"))
    if Path(r"C:\Program Files\PowerShell").resolve() not in powershell.resolve().parents:
        raise ValueError("PowerShell must be the hosted image's installed executable")
    with tempfile.TemporaryDirectory(prefix="resonance-sapi4-publisher-") as directory:
        work = Path(directory)
        signature_script = work / "observe-signature.ps1"
        signature_script.write_text(SIGNATURE_SCRIPT, encoding="utf-8")
        code, version, errors = run_bounded([str(seven_zip)], MAX_TEXT)
        report["metadata_tools"] = {
            "7zip": {"path": str(seven_zip), **file_identity(seven_zip),
                     "signature": signature(powershell, signature_script, seven_zip),
                     "version_stdout_sha256": digest(version), "exit_code": code,
                     "version_text": version.decode("utf-8", "replace")[:2000]},
            "powershell": {"path": str(powershell), **file_identity(powershell)},
            "provenance": "Hosted windows-2022 image tool; observed identity, not a newly qualified product dependency",
            "runner_documentation_blob": "7f4224027c3b21b63e8da08d8b4dc4bd0a3f50a0",
        }
        for name, url, provenance, role in selected:
            item = {"name": name, "requested_url": url, "locator_source": provenance, "role": role}
            report["inputs"].append(item)
            stage = work / name
            stage.mkdir()
            try:
                payload = download(url, stage / "publisher-input.exe", item)
                regular(payload)
                with payload.open("rb") as stream:
                    prefix = stream.read(2)
                if prefix != b"MZ":
                    raise ValueError("Publisher body is not a PE installer container")
                item["authenticode"] = signature(powershell, signature_script, payload)
                item["archive"] = inspect_archive(seven_zip, payload, stage, sdk=(url == ARCHIVE_URL))
                if file_identity(payload) != {"bytes": item["bytes"], "sha256": item["sha256"]}:
                    raise ValueError("Publisher input changed during observation")
            except urllib.error.HTTPError as error:
                item.update(acquisition="HTTP_REFUSED", http_status=error.code)
            except Exception as error:
                item.update(observation="INCOMPLETE", error_type=type(error).__name__,
                            error_message=(str(error)[:300] if isinstance(error, (ValueError, TimeoutError))
                                           else "Transport/tool observation incomplete; no retry performed"))
    raw = (json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("utf-8")
    if len(raw) > MAX_REPORT:
        raise ValueError("Report exceeds bounded metadata inventory")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open("xb") as stream:
        stream.write(raw)
    print("SAPI4_METADATA_BYTES=" + str(len(raw)))
    print("SAPI4_METADATA_SHA256=" + digest(raw))
    encoded = base64.b64encode(raw).decode("ascii")
    for index, offset in enumerate(range(0, len(encoded), 16384)):
        print("SAPI4_METADATA_BASE64_" + str(index) + "=" + encoded[offset:offset + 16384])
    print("SAPI4_METADATA_BASE64_END")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
