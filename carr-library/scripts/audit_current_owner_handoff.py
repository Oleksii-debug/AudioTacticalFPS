"""Audit two exact successful original archives and copy the 12 handoff files.

This is a read-only delivery audit. It never builds/installs the application,
downloads third-party runtimes, executes the CMD, or modifies a release.
"""
from __future__ import annotations
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import ssl
import stat
import subprocess
import sys
import time
import types
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from zipfile import ZipFile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
REPOSITORY_ID = 1341777614
API_ROOT = "https://api.github.com/repos/" + REPOSITORY
APPLICATION = "2985a76d2a7495c550cc59941cdc5fc7d5539cd6"
APPLICATION_TREE = "822e9fce0023fdd1226003e25c6e01a350c73cc9"
CONTROLLER = "6610a824b7d027b2415f38c6898e272ac62e2383"
CONTROLLER_TREE = "e53ea6cf3395c2003388a472950c29547fa34025"
AUDIT_BRANCH = "refs/heads/res14/owner-handoff-audit-20261210-a617"
EXPECTED_QUALIFICATION = json.loads(r'''{"schema":1,"status":"PASS","bootstrap_source_commit":"6610a824b7d027b2415f38c6898e272ac62e2383","application_source_commit":"2985a76d2a7495c550cc59941cdc5fc7d5539cd6","qualification_run":48436051758,"recipe_sha256":"db61fc4fe578f6c69c82aa4dab05e9cdfad5713cf1a76e81631b4e01f20f869f","core_manifest_sha256":"847f4c71bf1c07028eb0bbec0919146d24fde151599ec1909a9e40bdd15d2e46","local_manifest_sha256":"f994c93742a24fda8e0df171eaafb1e19cd817203440d62c12b3ca29ff8cdc74","owner_cmd":"PASS","installed_launchers":"PASS","installed_desktop":"PASS","persistent_native_audio":"PASS","unchanged_handoff":"PASS","handoff_files":{"core-bundle-manifest.json":{"bytes":548000,"sha256":"847f4c71bf1c07028eb0bbec0919146d24fde151599ec1909a9e40bdd15d2e46"},"core-installation-binding.json":{"bytes":890,"sha256":"a49505b50076cd81027b5e13140c72d4aa102913aacde55a808c4a3dbe9c3ff6"},"local-bundle-manifest.json":{"bytes":549037,"sha256":"f994c93742a24fda8e0df171eaafb1e19cd817203440d62c12b3ca29ff8cdc74"},"native-runtime-manifest.json":{"bytes":987,"sha256":"94155f10497eafa75172839297fc7c76f140ea0aebebdcf10a5bf5218dcb1948"},"owner-bootstrap-tools.json":{"bytes":1507,"sha256":"a400b7153892f894204a2c357b11bb6c5657ea1000b2202272250be59ff7af41"},"owner-bootstrap.json":{"bytes":2679,"sha256":"db61fc4fe578f6c69c82aa4dab05e9cdfad5713cf1a76e81631b4e01f20f869f"},"OWNER_SETUP.txt":{"bytes":8058,"sha256":"a9b6cc95e84d72b6c162698185ffca6e5294c5e5ea44ce01b774a2c4916ca7f3"},"SetupResonance.cmd":{"bytes":7873,"sha256":"dd114282d458c30c268fad883422528e242671cb8584d461688ceace013ffedb"},"SetupResonance.cmd.in":{"bytes":7826,"sha256":"477388e0e86ca475e9c47e799316a2d69908039ab6042640839b16ffdd9b02f3"},"setup_owner.py":{"bytes":62809,"sha256":"633a363e6a64f5f635e3f7cb1d6802b4c4fce10a4a74798a12d9249427930b6c"},"universal_research_library-0.2.0.dev3-py3-none-any.whl":{"bytes":3170928,"sha256":"eab5c13a20653940d079ef1a15c1be3c9569e96c7bcab002a6087641f5a95d24"},"windows-qualification.json":{"bytes":685,"sha256":"efacc437dccbf2512b5919054425a592afc873f05a4307bf0661ebcd4091fd58"}},"ukrainian_voice_registration":"PASS","three_speaker_synthesis":"PASS","prior_voice_profile":"PRESERVED_UNCHANGED","windows_bootstrap_source":"PASS","declined_cmd_consent":"PASS","start_menu_shortcut":"PASS","exact_piper_crt":"PASS","outer_semantic_launcher":"PASS","installed_semantic_suite":"PASS","third_party_handoff":"NONE","physical_listening":"NOT_RUN","signed_release":"NOT_CLAIMED"}''')
NATIVE = dict(run=48436051758, job=148775011743, artifact=16351680098,
    source=APPLICATION, branch="resonance/res14-owner-local-current-8780-20261209",
    workflow=".github/workflows/res14-owner-local-package.yml",
    name="res14-owner-local-package-evidence-" + APPLICATION,
    bytes=3891275, sha256="8b7a8bd62d7827b103f45f159587d689e9ccd9fe0df911d0bd8131605cad2b3c",
    required_steps=tuple(range(5, 14)))
OWNER = dict(run=48436399145, job=148776249519, artifact=16349644817,
    source=CONTROLLER, branch="resonance/res14-owner-bootstrap-qualified-current-8780-20261209",
    workflow=".github/workflows/res14-owner-bootstrap.yml",
    name="resonance-owner-setup-" + CONTROLLER + "-app-" + APPLICATION,
    bytes=3541260, sha256="f87e9f4d6a81bf7b29fc0de985c6c6ee653a797a5ed41accd8103a101adb4998",
    required_steps=tuple(range(4, 18)))
PROOFS = ("core-bundle-manifest.json", "core-installation-binding.json",
          "local-bundle-manifest.json", "native-runtime-manifest.json",
          "windows-qualification.json")
SOURCE_FILES = ("setup_owner.py", "SetupResonance.cmd.in", "OWNER_SETUP.txt",
                "owner-bootstrap-tools.json")

def require(condition, message):
    if not condition:
        raise ValueError(message)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def pairs(values):
    result = {}
    for key, value in values:
        require(key not in result, "Duplicate JSON key")
        result[key] = value
    return result

def decode(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=pairs)

def git(repository, *arguments):
    result = subprocess.run(["git", "--no-replace-objects", "-C", str(repository), *arguments],
        check=True, capture_output=True, timeout=30,
        env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL=""))
    return result.stdout

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def request_bytes(url, *, token, maximum, exact=None):
    """Bound the transfer and never forward API credentials through a redirect."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    deadline = time.monotonic() + 180
    authorized = True
    for _ in range(6):
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or "").lower()
        require(parsed.scheme == "https" and parsed.port in (None, 443)
            and parsed.username is None and parsed.password is None and not parsed.fragment,
            "Unexpected artifact transport")
        require(host in ("api.github.com", "github.com", "objects.githubusercontent.com",
                         "release-assets.githubusercontent.com")
            or host.endswith(".blob.core.windows.net"), "Unexpected artifact redirect origin")
        headers = {"User-Agent": "Resonance-Exact-Handoff-Audit", "Accept-Encoding": "identity"}
        if authorized:
            require(url.startswith(API_ROOT + "/"), "API scope mismatch")
            headers.update(Authorization="Bearer " + token,
                Accept="application/vnd.github+json", **{"X-GitHub-Api-Version": "2022-11-28"})
        response = None
        try:
            try:
                response = opener.open(urllib.request.Request(url, headers=headers), timeout=20)
            except urllib.error.HTTPError as error:
                if error.code not in (301, 302, 303, 307, 308):
                    raise RuntimeError("GitHub transfer returned HTTP " + str(error.code)) from None
                response = error
            if response.status in (301, 302, 303, 307, 308):
                location = response.headers.get("Location")
                require(isinstance(location, str) and 0 < len(location) <= 16384,
                        "Missing bounded redirect")
                url = urllib.parse.urljoin(url, location)
                authorized = False
                continue
            require(response.status == 200, "GitHub transfer was not successful")
            require(response.headers.get("Content-Encoding") in (None, "identity"),
                    "Encoded transfer differs from original bytes")
            if exact is not None:
                require(response.headers.get("Content-Length") in (None, str(exact)),
                        "Original archive length changed")
            data = bytearray()
            while True:
                require(time.monotonic() < deadline, "Artifact transfer deadline exceeded")
                block = response.read1(min(65536, maximum - len(data) + 1))
                if not block:
                    break
                data.extend(block)
                require(len(data) <= maximum, "Artifact transfer exceeds its bound")
            if exact is not None:
                require(len(data) == exact, "Original archive length differs")
            return bytes(data)
        finally:
            if response is not None:
                response.close()
    raise ValueError("Too many artifact redirects")

def api(path, token):
    permitted = {"/actions/runs/" + str(row["run"]) for row in (NATIVE, OWNER)}
    permitted |= {"/actions/runs/" + str(row["run"]) + "/jobs?filter=latest&per_page=100"
                  for row in (NATIVE, OWNER)}
    permitted |= {"/actions/artifacts/" + str(row["artifact"]) for row in (NATIVE, OWNER)}
    require(path in permitted, "Unexpected metadata request")
    return decode(request_bytes(API_ROOT + path, token=token, maximum=2 * 1024 * 1024))

def admit_run(row, token):
    run = api("/actions/runs/" + str(row["run"]), token)
    require(run["id"] == row["run"] and run["repository"]["id"] == REPOSITORY_ID
        and run["head_repository"]["id"] == REPOSITORY_ID
        and run["head_sha"] == row["source"] and run["head_branch"] == row["branch"]
        and run["path"] == row["workflow"] and run["event"] == "push"
        and run["run_attempt"] == 1 and run["status"] == "completed"
        and run["conclusion"] == "success", "Exact run identity or success differs")
    jobs = api("/actions/runs/" + str(row["run"]) + "/jobs?filter=latest&per_page=100", token)
    require(jobs["total_count"] == len(jobs["jobs"]) <= 100, "Job list is incomplete")
    actual = [job for job in jobs["jobs"] if job["id"] == row["job"]]
    require(len(actual) == 1 and actual[0]["run_id"] == row["run"]
        and actual[0]["status"] == "completed" and actual[0]["conclusion"] == "success",
        "Exact native job is not successful")
    steps = {step["number"]: step for step in actual[0]["steps"]}
    require(all(steps[number]["status"] == "completed" and
                steps[number]["conclusion"] == "success" for number in row["required_steps"]),
            "A required actual execution step did not pass")
    meta = api("/actions/artifacts/" + str(row["artifact"]), token)
    require(meta["id"] == row["artifact"] and meta["name"] == row["name"]
        and meta["expired"] is False and meta["size_in_bytes"] == row["bytes"]
        and meta["digest"] == "sha256:" + row["sha256"]
        and meta["workflow_run"]["id"] == row["run"]
        and meta["workflow_run"]["head_sha"] == row["source"]
        and meta["workflow_run"]["head_repository_id"] == REPOSITORY_ID
        and meta["workflow_run"]["repository_id"] == REPOSITORY_ID,
        "Exact original artifact metadata differs")
    require(datetime.fromisoformat(meta["expires_at"].replace("Z", "+00:00")) >
            datetime.now(timezone.utc), "Original artifact is expired")
    raw = request_bytes(API_ROOT + "/actions/artifacts/" + str(row["artifact"]) + "/zip",
        token=token, maximum=row["bytes"], exact=row["bytes"])
    require(sha(raw) == row["sha256"], "Original artifact SHA256 differs")
    return raw

def read_zip(raw):
    files, aliases = {}, set()
    with ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        require(len(entries) <= 256 and sum(item.file_size for item in entries) <= 128 * 1024**2,
                "Archive member or unpacked size bound exceeded")
        for item in entries:
            name = item.filename.rstrip("/") if item.is_dir() else item.filename
            require(name and item.orig_filename == item.filename and "\\" not in name
                and PurePosixPath(name).as_posix() == name and not name.startswith("/")
                and all(part not in ("", ".", "..") and part.rstrip(" .") == part
                        and not PureWindowsPath(part).is_reserved()
                        and not any(char in '<>:"|?*' or ord(char) < 32 or 127 <= ord(char) < 160
                                    for char in part) for part in name.split("/"))
                and name.casefold() not in aliases and not item.flag_bits & 1,
                "Aliased or invalid archive member")
            aliases.add(name.casefold())
            mode = stat.S_IFMT(item.external_attr >> 16)
            if item.is_dir():
                require(mode in (0, stat.S_IFDIR) and item.file_size == 0, "Invalid directory member")
            else:
                require(mode in (0, stat.S_IFREG), "Nonregular archive member")
                files[name] = archive.read(item)  # Reads every member and validates its CRC.
                require(len(files[name]) == item.file_size, "Archive member size differs")
    return files

def unique_basename(files, name):
    matches = [raw for path, raw in files.items() if PurePosixPath(path).name == name]
    require(len(matches) == 1, "Native proof basename is absent or ambiguous")
    return matches[0]

def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result

def main():
    require(os.environ.get("GITHUB_REF") == AUDIT_BRANCH and
            os.environ.get("GITHUB_EVENT_NAME") == "push", "Exact audit push required")
    root = Path.cwd()
    source, application = root / "handoff-audit-source", root / "handoff-application"
    require(git(source, "rev-parse", "HEAD").decode().strip() == os.environ["GITHUB_SHA"],
            "Audit checkout identity differs")
    require(git(source, "rev-parse", CONTROLLER + "^{tree}").decode().strip() == CONTROLLER_TREE,
            "Original controller tree differs")
    require(git(application, "rev-parse", "HEAD").decode().strip() == APPLICATION and
            git(application, "rev-parse", "HEAD^{tree}").decode().strip() == APPLICATION_TREE,
            "Exact application checkout differs")
    output = root / "owner-handoff-output"
    output.mkdir()
    evidence, package = output / "evidence", output / "package"
    evidence.mkdir()
    package.mkdir()
    token = os.environ["GH_TOKEN"]
    native_raw, owner_raw = admit_run(NATIVE, token), admit_run(OWNER, token)
    native, original = read_zip(native_raw), read_zip(owner_raw)
    qualification_name = "bootstrap-results/bootstrap-qualification.json"
    qualification = decode(original[qualification_name])
    require(qualification == EXPECTED_QUALIFICATION, "Final native qualification postimage differs")
    inventory = qualification["handoff_files"]
    require(len(inventory) == 12 and set(original) ==
            {"owner-package/" + name for name in inventory} | {qualification_name},
            "Original owner ZIP inventory differs")
    for name, record in inventory.items():
        raw = original["owner-package/" + name]
        require(len(raw) == record["bytes"] and sha(raw) == record["sha256"],
                "Original handoff file identity differs")
        if name in SOURCE_FILES:
            require(raw == git(source, "show", CONTROLLER + ":carr-library/packaging/" + name),
                    "Handoff helper differs from its qualified controller")
        with (package / name).open("xb") as stream:
            stream.write(raw)
    # Import only the byte-matched stdlib helper, then run its own real admission.
    helper = module(package / "setup_owner.py", "qualified_owner_admission")
    _, recipe, _, captured = helper._admit(package)
    require(recipe["source_commit"] == APPLICATION and recipe["source_tree"] == APPLICATION_TREE
        and recipe["bootstrap_source_commit"] == CONTROLLER
        and recipe["third_party_payloads"] == "OWNER_LOCAL_DOWNLOAD_ONLY"
        and recipe["signed_release"] == "NOT_CLAIMED", "Qualified recipe binding differs")
    wheel = recipe["application_wheel"]
    for name in (*PROOFS, wheel):
        require(captured[name] == unique_basename(native, name),
                "Owner payload differs from the actual native prerequisite")
    verifier_path = application / "carr-library/packaging/source_wheel.py"
    require(verifier_path.read_bytes() == git(application, "show",
        APPLICATION + ":carr-library/packaging/source_wheel.py"), "Wheel verifier source differs")
    verifier = module(verifier_path, "qualified_source_wheel")
    wheel_review = verifier.verify_application_wheel(package / wheel, application, APPLICATION)
    require(wheel_review["source_tree"] == APPLICATION_TREE
        and wheel_review["wheel_sha256"] == inventory[wheel]["sha256"],
        "Canonical application wheel source verification differs")
    actual = {path.name: {"bytes": path.stat().st_size, "sha256": sha(path.read_bytes())}
              for path in package.iterdir()}
    require(actual == inventory, "Copy/admission changed the exact handoff")
    (evidence / "bootstrap-qualification.json").write_bytes(original[qualification_name])
    guide = (
        "РЕЗОНАНС — ПЕРЕВІРЕНИЙ КОМПЛЕКТ WINDOWS x64\n\n"
        "1. Розпакуйте весь ZIP в окрему нову папку.\n"
        "2. Відкрийте SetupResonance.cmd клавішею Enter.\n"
        "3. Введіть латинськими великими літерами YES і натисніть Enter.\n"
        "4. Дочекайтеся дев'яти кроків. Програма відкриється українською.\n"
        "5. Надалі натисніть клавішу Windows, введіть Резонанс та відкрийте ярлик.\n\n"
        "Потрібні Windows x64, інтернет для першого налаштування та щонайменше 4 ГіБ "
        "вільного місця. Python і Git встановлювати вручну не потрібно. "
        "Налаштування готує OCR, FFmpeg, три українські голоси та локальний змістовий пошук. "
        "Інші додаткові моделі налаштовуються окремо. Попередні інсталяції не замінюються.\n\n"
        "У папці інсталятора мають залишатися всі 12 файлів. Цю додаткову інструкцію "
        "й звіти не копіюйте до неї. Повна штатна інструкція OWNER_SETUP.txt уже є всередині ZIP.\n\n"
        "Підтверджені автоматичне встановлення та нативні перевірки Windows. "
        "Прослуховування людиною, перевірка на вашому комп'ютері та підписаний фінальний реліз "
        "не заявляються. Цей комплект не означає закриття всіх початкових планів.\n")
    (evidence / "START_HERE_UK.txt").write_text(guide, encoding="utf-8")
    report = dict(schema=1, status="PASS", audit_source=os.environ["GITHUB_SHA"],
        audit_run=int(os.environ["GITHUB_RUN_ID"]), application_source=APPLICATION,
        controller_source=CONTROLLER, original_native=NATIVE, original_owner=OWNER,
        original_zip_sha256="PASS", all_original_member_crc="PASS",
        exact_13_file_owner_archive="PASS", exact_12_file_flat_handoff="PASS",
        unchanged_file_bijection="PASS", original_source_helpers="PASS",
        actual_package_admission="PASS", canonical_wheel_source=wheel_review,
        unchanged_prerequisite_proofs="PASS", unchanged_native_qualification=qualification,
        rebuilt_application=False, third_party_handoff="NONE", physical_listening="NOT_RUN",
        manual_nvda="NOT_RUN", signed_release="NOT_CLAIMED", whole_plan_closure="NOT_CLAIMED")
    (evidence / "independent-review.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True, sort_keys=True), flush=True)

if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("FAIL: exact handoff audit: " + type(error).__name__, flush=True)
        raise SystemExit(1) from None
