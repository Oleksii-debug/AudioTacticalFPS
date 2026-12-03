"""Strict receipt and current-file admission for the owned Pack46 alternative.

This module performs no installation and grants no trust. PowerShell must first
observe current-run ordinary Windows Authenticode and kernel-policy success.
Real endpoint topology and WASAPI/NVDA outcomes remain separate native gates.
"""
from hashlib import sha256
from pathlib import Path, PureWindowsPath
import re
import json
import zipfile


PREPARATION = "ordinary_signed_vbcable_pack46_x64_driver"
ARCHIVE_URL = "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip"
ARCHIVE_BYTES = 1324680
ARCHIVE_SHA256 = "bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90"
PINS = {
    "vbMmeCable64_win10.inf": (11361, "cecf9181b6c85842d707330efc594824a749a1d9e01db46eba0e60e72f0a66ee"),
    "vbaudio_cable64_win10.cat": (12993, "5d24c17858b49ad83bb856c66c24c5c2aecdb89cbaae2f8179c15d351124fa9f"),
    "vbaudio_cable64_win10.sys": (144632, "7ebcbbe7004d185f7b29613cd27fdc2dd71c1712224b767a74d2f66bdc33a7ef"),
    "vbaudio_cable64arm_win10.sys": (152824, "85c217af826c2e1d478b52afc7c2248889c8478030d44e8134bd4c23b8915216"),
    "readme.txt": (3846, "f865f3e78e37006d48e56c93f51eff4ca79acda9969854400d79bfa3db38a8d5"),
}
INF, CAT, SYS, ARM, README = PINS
CLASS_GUID = "{4d36e96c-e325-11ce-bfc1-08002be10318}"
ROOT = Path(__file__).resolve().parents[1]
PROCESS_SOURCES = (
    "src/carr_library/__init__.py", "src/carr_library/offline_policy.py",
    "src/carr_library/audio/__init__.py", "src/carr_library/audio/capture_types.py",
    "src/carr_library/audio/cleanup.py", "src/carr_library/audio/windows_job.py",
    "src/carr_library/audio/capture_process.py",
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def text(value):
    return type(value) is str and bool(value.strip()) and not any(ord(c) < 32 for c in value)


def path(value):
    require(text(value), "A VBCABLE prerequisite path is missing.")
    result = PureWindowsPath(value)
    require(result.is_absolute() and re.fullmatch(r"[A-Za-z]:", result.drive) is not None
            and ".." not in result.parts and "*" not in value and "?" not in value,
            "A VBCABLE prerequisite requires a literal local absolute path.")
    return result


def hex_text(value, count):
    return type(value) is str and re.fullmatch(r"[0-9a-fA-F]{" + str(count) + "}", value) is not None


def file_record(value, expected_path, pin=None):
    require(type(value) is dict and set(value) == {"path", "bytes", "sha256"}
            and type(value.get("bytes")) is int and 0 <= value["bytes"] <= 16 * 1024 * 1024
            and hex_text(value.get("sha256"), 64) and path(value.get("path")) == expected_path,
            "The VBCABLE file observation is missing, unbounded or outside its exact location.")
    if pin is not None:
        require((value["bytes"], value["sha256"]) == pin, "The exact pinned VBCABLE bytes differ.")


def process_result(value, log, source_commit):
    require(type(value) is dict and set(value) == {"exit_code", "stdout", "stderr", "owner"}
            and type(value.get("exit_code")) is int and value["exit_code"] == 0,
            "The actual owned prerequisite command did not succeed normally.")
    file_record(value["stdout"], log)
    file_record(value["stderr"], PureWindowsPath(str(log) + ".stderr"))
    require(0 < value["stdout"]["bytes"] <= 1024 * 1024
            and value["stderr"]["bytes"] <= 1024 * 1024,
            "The owned command output is empty or exceeds its evidence bound.")
    owner = value.get("owner")
    require(type(owner) is dict and set(owner) ==
            {"source_commit", "script_sha256", "source_files", "request", "receipt", "owned_family_cleanup"}
            and owner["source_commit"] == source_commit and hex_text(owner["script_sha256"], 64)
            and owner["owned_family_cleanup"] == "SETTLED", "The current-source command family did not settle.")
    file_record(owner["request"], PureWindowsPath(str(log) + ".request.json"))
    file_record(owner["receipt"], PureWindowsPath(str(log) + ".process.json"))
    require(0 < owner["request"]["bytes"] <= 65536 and 0 < owner["receipt"]["bytes"] <= 65536,
            "The owned command request or completion receipt exceeds its bound.")
    sources = owner["source_files"]
    require(type(sources) is list and len(sources) == len(PROCESS_SOURCES)
            and all(type(row) is dict and set(row) == {"path", "bytes", "sha256"}
                    and row["path"] in PROCESS_SOURCES and type(row["bytes"]) is int
                    and 0 < row["bytes"] <= 1024 * 1024 and hex_text(row["sha256"], 64) for row in sources)
            and {row["path"] for row in sources} == set(PROCESS_SOURCES),
            "The existing source process-owner closure is missing or changed.")


def validate_receipt(audio, runtime):
    expected = {
        "schema": 1, "status": "PASS", "preparation": PREPARATION,
        "official_source": "https://vb-audio.com/Cable/",
        "license_source": "https://vb-audio.com/Services/licensing.htm",
        "initial_state": "ABSENT", "capture_backend": "wasapi-loopback",
        "signing_policy": "UNCHANGED", "trust_store_changes": "NOT_RUN",
        "default_audio_route_changes": "NOT_RUN", "physical_hearing": "NOT_RUN",
        "kernel_policy_status": "PASS", "install_started": True, "error": None,
        "kernel_verification_scope": "CURRENT_HOST_KERNEL_POLICY",
        "explicit_os_target_qualification": "NOT_QUALIFIED",
    }
    require(type(audio) is dict and all(type(audio.get(k)) is type(v) and audio.get(k) == v
                                       for k, v in expected.items()),
            "The guarded VBCABLE preparation contract is incomplete or changed.")
    require("destination" not in audio, "VBCABLE has no UDP capture route.")
    require(all(text(runtime.get(k)) and audio.get(k) == runtime[k]
                for k in ("run_id", "run_attempt")), "The VBCABLE receipt belongs to another CI attempt.")
    require(hex_text(audio.get("source_commit"), 40), "The VBCABLE preparation source identity is missing.")
    work = path(audio.get("work_directory"))
    windows = path(audio.get("windows_directory"))
    package = work / "audio" / "package"
    require(path(runtime.get("executable")) == work / "portable" / "nvda.exe",
            "NVDA and VBCABLE must share their exact owned work directory.")
    archive = audio.get("archive")
    require(type(archive) is dict and set(archive) == {"source", "file"} and archive["source"] == ARCHIVE_URL,
            "The official full VBCABLE archive is missing.")
    file_record(archive["file"], work / "audio" / "VBCABLE_Driver_Pack46.zip", (ARCHIVE_BYTES, ARCHIVE_SHA256))
    files = audio.get("files")
    require(type(files) is list and len(files) == len(PINS)
            and all(type(row) is dict and set(row) == {"name", "file"} and row["name"] in PINS for row in files)
            and {row["name"] for row in files} == set(PINS), "The complete pinned VBCABLE source closure is missing.")
    by_name = {row["name"]: row["file"] for row in files}
    for name, pin in PINS.items():
        file_record(by_name[name], package / name, pin)
    inventory = audio.get("package_inventory")
    require(type(inventory) is list and len(inventory) == 31, "The full Pack46 inventory was not retained.")
    names = set()
    for row in inventory:
        require(type(row) is dict and set(row) == {"name", "bytes", "sha256"} and text(row["name"])
                and re.fullmatch(r"[A-Za-z0-9_. -]+", row["name"]) is not None
                and row["name"] not in (".", "..") and not row["name"].endswith((".", " "))
                and type(row["bytes"]) is int and 0 <= row["bytes"] <= 16 * 1024 * 1024
                and hex_text(row["sha256"], 64) and row["name"].lower() not in names,
                "The complete VBCABLE inventory has an unsafe, duplicate or unbounded file.")
        names.add(row["name"].lower())
    require(sum(row["bytes"] for row in inventory) <= 32 * 1024 * 1024
            and all(any(row == dict(name=name, bytes=pin[0], sha256=pin[1]) for row in inventory)
                    for name, pin in PINS.items()), "The full inventory omitted or changed a required source member.")
    signatures = audio.get("signatures")
    require(type(signatures) is list and len(signatures) == 3
            and all(type(row) is dict and row.get("status") == "Valid"
                    and row.get("signature_type") in ("Authenticode", "Catalog")
                    and text(row.get("subject")) and hex_text(row.get("thumbprint"), 40) for row in signatures)
            and {row.get("file") for row in signatures} == {CAT, SYS, ARM},
            "The catalog and both declared binaries require ordinary valid signatures.")
    tool = audio.get("signtool")
    require(type(tool) is dict and type(tool.get("bytes")) is int and 64 <= tool["bytes"] <= 16 * 1024 * 1024
            and hex_text(tool.get("sha256"), 64) and tool.get("machine") == "x64"
            and type(tool.get("original_filename")) is str and tool["original_filename"].lower() == "signtool.exe"
            and text(tool.get("file_version")) and text(tool.get("product_version")),
            "The actual installed SDK verifier identity is missing.")
    tool_path = path(tool.get("path"))
    require(len(tool_path.parts) >= 7 and tuple(p.lower() for p in tool_path.parts[-6:-3]) ==
            ("windows kits", "10", "bin") and re.fullmatch(r"10\.0\.\d+\.\d+", tool_path.parts[-3]) is not None
            and tuple(p.lower() for p in tool_path.parts[-2:]) == ("x64", "signtool.exe"),
            "SignTool is outside a bounded installed x64 SDK location.")
    signature = tool.get("signature")
    require(type(signature) is dict and signature.get("status") == "Valid"
            and signature.get("signature_type") in ("Authenticode", "Catalog")
            and signature.get("organization") == "Microsoft Corporation"
            and text(signature.get("subject")) and text(signature.get("issuer"))
            and hex_text(signature.get("thumbprint"), 40), "The installed verifier lacks ordinary Microsoft trust.")
    require(type(audio.get("host_os_version")) is str
            and re.fullmatch(r"2:10\.0\.\d+", audio["host_os_version"]) is not None,
            "The actual Windows verification host version is missing.")
    checks = audio.get("kernel_verifications")
    require(type(checks) is list and len(checks) == 4, "Every current-run kernel catalog/member verdict is required.")
    for index, (name, catalog) in enumerate(((CAT, None), (INF, CAT), (SYS, CAT), (ARM, CAT))):
        check = checks[index]
        require(type(check) is dict and check.get("file") == name and check.get("catalog") == catalog,
                "The current kernel verification plan changed.")
        require("os_policy" in check and check["os_policy"] is None,
                "Current-host kernel checks must not claim an explicit target-OS argument.")
        file_record(check.get("file_evidence"), package / name, PINS[name])
        args = ["verify", "/kp", "/v"]
        if catalog is None:
            require(check.get("catalog_evidence") is None, "A standalone catalog check was replaced.")
        else:
            file_record(check.get("catalog_evidence"), package / catalog, PINS[catalog])
            args += ["/c", by_name[catalog]["path"]]
        args += [by_name[name]["path"]]
        require(check.get("arguments") == args, "Actual ordinary kernel verification arguments differ.")
        process_result(check.get("result"), work / f"vbcable-kernel-{index}.log", audio["source_commit"])
    process_result(audio.get("installation"), work / "vbcable-install.log", audio["source_commit"])
    owner = audio.get("ownership")
    require(type(owner) is dict and type(owner.get("schema")) is int and owner["schema"] == 1
            and type(owner.get("device_id")) is str
            and re.fullmatch(r"ROOT\\[A-Z0-9_-]{1,128}\\[A-Z0-9_-]{1,128}", owner["device_id"]) is not None
            and owner.get("hardware_ids") == ["VBAudioVACWDM"] and owner.get("service") == "VBAudioVACMME"
            and owner.get("class_guid") == CLASS_GUID and owner.get("driver_version") == "3.5.2.0"
            and type(owner.get("driver_key")) is str
            and re.fullmatch(re.escape(CLASS_GUID) + r"\\[0-9]{4}", owner["driver_key"], re.IGNORECASE) is not None
            and all(type(owner.get(k)) is int and owner[k] == v
                    for k, v in (("service_type", 1), ("service_start", 3), ("service_error_control", 1)))
            and owner.get("driver_state") == "Running", "Actual device/service/software-key ownership is incomplete.")
    initial = audio.get("initial_device_ids")
    require(type(initial) is list and len(initial) <= 4096 and all(text(value) for value in initial)
            and len(set(initial)) == len(initial) and owner["device_id"] not in initial,
            "The adapter was not proved absent from the original native inventory.")
    state = owner.get("device_status")
    require(type(state) is dict and state.get("PNPDeviceID") == owner["device_id"]
            and type(state.get("ConfigManagerErrorCode")) is int and state["ConfigManagerErrorCode"] == 0
            and audio.get("device_ids") == [owner["device_id"]] and audio.get("device_status") == [state],
            "The exact owned native adapter is not healthy.")
    installed = owner.get("package")
    require(type(installed) is dict and type(installed.get("published_inf")) is str
            and re.fullmatch(r"oem[0-9]{1,4}\.inf", installed["published_inf"]) is not None
            and installed.get("provider") == "VB-Audio Software" and installed.get("version") == "3.5.2.0",
            "The actual published driver package identity differs.")
    original = path(installed.get("original_inf"))
    store = windows / "System32" / "DriverStore" / "FileRepository"
    require(original.name.lower() == INF.lower() and original.parent.parent == store
            and re.fullmatch(r"vbmmecable64_win10\.inf_amd64_[0-9a-f]{16}", original.parent.name, re.IGNORECASE) is not None,
            "The actual INF is outside the x64 DIRID13 package.")
    file_record(installed.get("published_file"), windows / "INF" / installed["published_inf"], PINS[INF])
    installed_files = installed.get("files")
    # The admitted original path above is amd64; ARM remains mandatory in
    # the full staging and signing closure, not in this installed image set.
    require(type(installed_files) is list and len(installed_files) == 3
            and all(type(row) is dict and set(row) == {"name", "file"} and row["name"] in (INF, CAT, SYS)
                    for row in installed_files) and {row["name"] for row in installed_files} == {INF, CAT, SYS},
            "The actual x64 DriverStore package closure is incomplete or unexpected.")
    for row in installed_files:
        file_record(row["file"], original.parent / row["name"], PINS[row["name"]])
    require(path(owner.get("service_image")) == original.parent / SYS and text(owner.get("service_image_raw")),
            "The resolved native service image is not the owned package image.")
    raw = owner["service_image_raw"]
    if raw.startswith('"') and raw.endswith('"'):
        raw = raw[1:-1]
    require('"' not in raw, "The native kernel image contains unexpected arguments.")
    if raw.startswith("\\??\\"):
        raw = raw[4:]
    if raw.lower().startswith("\\systemroot\\"):
        raw = str(windows / raw[12:])
    elif raw.lower().startswith("%systemroot%\\"):
        raw = str(windows / raw[13:])
    elif raw.lower().startswith("system32\\"):
        raw = str(windows / raw)
    require(path(raw) == path(owner["service_image"]), "The literal native service image cannot resolve to its recorded file.")
    require("render_capture" in runtime, "VBCABLE requires a real owned WASAPI render selection.")


def actual_file(record):
    value = Path(record["path"])
    resolved = value.resolve(strict=True)
    require(value.absolute() == resolved and value.is_file() and not value.is_symlink(),
            "A current VBCABLE evidence file moved or became a link.")
    require(value.stat().st_size == record["bytes"]
            and sha256(value.read_bytes()).hexdigest() == record["sha256"],
            "Current VBCABLE prerequisite bytes differ from their native preparation evidence.")


def validate_files(audio, runner_temp, system_root, program_files_x86, os_policy):
    """Bind the admitted receipt to this runner's actual retained file bytes."""
    work = Path(audio["work_directory"]).resolve(strict=True)
    require(work.is_relative_to(runner_temp)
            and Path(audio["windows_directory"]).resolve(strict=True) == system_root,
            "The VBCABLE work or Windows directory belongs to another runner.")
    checks = audio["kernel_verifications"]
    require(len(checks) == 4 and all("os_policy" in row and row["os_policy"] is None for row in checks)
            and audio.get("host_os_version") == os_policy,
            "VBCABLE kernel verification did not observe this running Windows host.")
    tool = audio["signtool"]
    require(path(tool["path"]).parent.parent.parent ==
            PureWindowsPath(program_files_x86) / "Windows Kits" / "10" / "bin",
            "The native verifier is outside this runner's installed SDK.")
    actual_file({key: tool[key] for key in ("path", "bytes", "sha256")})
    actual_file(audio["archive"]["file"])
    records = [row["file"] for row in audio["files"]]
    records += [row["file"] for row in audio["ownership"]["package"]["files"]]
    records.append(audio["ownership"]["package"]["published_file"])
    for row in audio["kernel_verifications"]:
        records += [row["result"]["stdout"], row["result"]["stderr"]]
    records += [audio["installation"]["stdout"], audio["installation"]["stderr"]]
    for record in records:
        actual_file(record)
    commands = [(row["result"], audio["signtool"]["path"], row["arguments"])
                for row in audio["kernel_verifications"]]
    commands.append((audio["installation"], audio["devcon"]["used"]["path"],
                     ["install", str(PureWindowsPath(audio["work_directory"]) / "audio" / "package" / INF), "VBAudioVACWDM"]))
    for result, executable, arguments in commands:
        owner = result["owner"]
        actual_file(owner["request"])
        actual_file(owner["receipt"])
        require(sha256((ROOT / "scripts/windows_prerequisite_command.py").read_bytes()).hexdigest() ==
                owner["script_sha256"], "The owned command bridge source changed after preparation.")
        for row in owner["source_files"]:
            actual_file(dict(path=str(ROOT / row["path"]), bytes=row["bytes"], sha256=row["sha256"]))
        request = json.loads(Path(owner["request"]["path"]).read_text(encoding="utf-8"))
        observed = json.loads(Path(owner["receipt"]["path"]).read_text(encoding="utf-8"))
        require(request.get("source_commit") == audio["source_commit"] and request.get("executable") == executable
                and request.get("arguments") == arguments and request.get("work_directory") == audio["work_directory"]
                and request.get("log_path") == result["stdout"]["path"],
                "The actual owned command request differs from its admitted verification or installation.")
        require(observed.get("schema") == 1 and observed.get("kind") == "carr-owned-prerequisite-command"
                and observed.get("status") == "COMPLETE" and observed.get("owned_family_cleanup") == "SETTLED"
                and observed.get("source_commit") == owner["source_commit"]
                and observed.get("script_sha256") == owner["script_sha256"]
                and observed.get("source_files") == owner["source_files"]
                and observed.get("request_sha256") == owner["request"]["sha256"]
                and type(observed.get("exit_code")) is int and observed["exit_code"] == result["exit_code"]
                and observed.get("stdout") == result["stdout"] and observed.get("stderr") == result["stderr"],
                "The actual owned-family completion receipt differs from its admitted command evidence.")
    # Compare every retained full-package member with the actual pinned ZIP,
    # not just a caller-supplied inventory of the four installed driver files.
    inventory = {row["name"]: row for row in audio["package_inventory"]}
    package = work / "audio" / "package"
    with zipfile.ZipFile(audio["archive"]["file"]["path"]) as archive:
        members = [member for member in archive.infolist() if not member.is_dir()]
        require(len(members) == 31 and {member.filename for member in members} == set(inventory),
                "The retained full-package inventory differs from the original signed archive.")
        for member in members:
            expected = inventory[member.filename]
            require(member.file_size == expected["bytes"] and member.file_size <= 16 * 1024 * 1024,
                    "An original package member exceeds its recorded bound.")
            with archive.open(member) as source:
                payload = source.read(member.file_size + 1)
            require(len(payload) == expected["bytes"] and sha256(payload).hexdigest() == expected["sha256"],
                    "A full-package member differs from the exact original archive.")
            actual_file(dict(path=str(package / member.filename), bytes=expected["bytes"], sha256=expected["sha256"]))
