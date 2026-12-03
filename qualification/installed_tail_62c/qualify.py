"""Continue only the uncompleted installed tail against a retained, exact owner wheel.

Qualification controller only. Existing delivery, installer, native runtime,
source-wheel, launcher and Inno admission remain the authorities.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET

SOURCE = "a18472fb7d2625087ace215071aeb494c0f673cd"
TREE = "3b1d30d622569beb96d4e4c12ac7056b05e83d35"
EXPECTED_CASES = 614
SELECTORS = [
    "tests/audio/test_book_duration_cli.py",
    "tests/audio/test_book_plans.py",
    "tests/storage/test_book_audio_backup.py",
    "tests/ui/test_book_batch_dialog.py",
    "tests/conversion/test_calibre_selection.py",
    "tests/conversion/test_calibre_process_ownership.py",
    "tests/assistant/test_typed_local_tools.py",
    "tests/assistant/test_scheduling.py",
    "tests/assistant/test_scheduling_cli.py",
    "tests/assistant/test_scheduling_handlers.py",
    "tests/storage/test_scoped_locator_capacity.py",
    "tests/packaging/test_library_corpus_benchmark.py",
    "tests/audio/test_book_batch.py",
    "tests/e2e/test_google_translation_gateway.py",
    "tests/ui/test_translation_dialog.py",
    "tests/test_delivery_contract.py",
    "tests/ui/test_export_destination_approval.py",
    "tests/citations/test_regeneration.py",
    "tests/conversion/test_conversion.py",
    "tests/conversion/test_selected_adapters.py",
    "tests/conversion/test_office_selection.py",
    "tests/audio/test_publication_fsync.py",
    "tests/conversion/test_selected_adapters_native.py::test_real_existing_ocr_bridge_reads_every_selected_image_frame",
    "tests/conversion/test_selected_adapters_native.py::test_cancel_settles_existing_ocr_family_before_removing_its_private_files",
    "tests/storage/test_legacy_ui_preferences.py",
    "tests/ingest/test_worker_publication_boundary.py",
    "tests/conversion/test_conversion_ui.py",
    "tests/search/test_semantic_cache.py",
    "tests/search/test_semantic_cache_boundary.py"
]
FIXTURE_BLOBS = {
    "tests/audio/test_book_duration_cli.py": "0f7583d194af701beb3dfeb76baa23027e4fa1f3",
    "tests/audio/test_book_plans.py": "9dd9d4b64197a7969b746552ba73a70b8a8a2680",
    "tests/storage/test_book_audio_backup.py": "b0fb0c782c7bf27c6a505fd09e191d0464bca410",
    "tests/ui/test_book_batch_dialog.py": "9791f482a577760d3d368a7209c75357a4451403",
    "tests/conversion/test_calibre_selection.py": "99a31379d3ebca0fc35491db199dac9c9be5d0c6",
    "tests/conversion/test_calibre_process_ownership.py": "a29265e5f97c700c755148217ece4b5fd4bfd16d",
    "tests/assistant/test_typed_local_tools.py": "babaac57f352b950dcf3ceaa3babeb2c4e5d4612",
    "tests/assistant/test_scheduling.py": "afa69500852894f3e6bd0944302db9c45228dab0",
    "tests/assistant/test_scheduling_cli.py": "759982edb1b1d5c69fbe60aef2a02658a1d807b7",
    "tests/assistant/test_scheduling_handlers.py": "00420469ef90487fc3faa8922d10cab00e11e6d8",
    "tests/storage/test_scoped_locator_capacity.py": "489dec6a00fb8e4ae16611fefb84616a5ec77592",
    "tests/packaging/test_library_corpus_benchmark.py": "80b2261523153ee2add868c53eb8848953d7c65a",
    "tests/audio/test_book_batch.py": "be753d2e0c9069e27298cf4dfbb3e726608b3c82",
    "tests/e2e/test_google_translation_gateway.py": "0e7d19254039f8160928ee7842462b3108c2df2d",
    "tests/ui/test_translation_dialog.py": "4a32b02d4234b2959c19013770f5b37e8f3b50a8",
    "tests/test_delivery_contract.py": "0072001867029aa950515865572d22d2a6b8288a",
    "tests/ui/test_export_destination_approval.py": "0e047df3557f0374797b97bdde843f865923a1ed",
    "tests/citations/test_regeneration.py": "0f6ae4698c4d908c9d24e07c68611c2c41ee10f4",
    "tests/conversion/test_conversion.py": "ba877b3a6b8cf5e67a57a09d83b2c6a2e84b9fac",
    "tests/conversion/test_selected_adapters.py": "0d07412d22bc535a2e3348045e9d023969a14a2b",
    "tests/conversion/test_office_selection.py": "9ce6ac8f01821fe315f39c4a99d3cc80f89e1812",
    "tests/audio/test_publication_fsync.py": "a7167081ba7a3878398c1ec48feac181b1840eae",
    "tests/conversion/test_selected_adapters_native.py": "7a36325add9bcf8c5bd29258846b83f33037ce4b",
    "tests/storage/test_legacy_ui_preferences.py": "497229358de6af055e9cd7860f905bdf530f7e0f",
    "tests/ingest/test_worker_publication_boundary.py": "d25115fc38941535341d2c255e1729b671408d52",
    "tests/conversion/test_conversion_ui.py": "96d5ff5aa80573c69845975e1ea7a915cfb8c41f",
    "tests/search/test_semantic_cache.py": "a396017b48e8423a41e58477ca2874d474b328d5",
    "tests/search/test_semantic_cache_boundary.py": "be38323b642ee8e6c2bdb367e80514cd8a82f546"
}
ORIGIN_MODULES = [
    "carr_library.acquisition.service",
    "carr_library.acquisition.transport",
    "carr_library.acquisition.providers",
    "carr_library.ui.acquisition_dialog",
    "carr_library.extract.ocr_runtime",
    "carr_library.ingest.streamed_text",
    "carr_library.ingest.streamed_ingest",
    "carr_library.citations.streamed_text_attestation",
    "carr_library.streamed_import_cli",
    "carr_library.pending_backup",
    "carr_library.ui.import_center",
    "carr_library.reader.source_file",
    "carr_library.ui.source_launch",
    "carr_library.reader.appearance",
    "carr_library.ui.reader_appearance",
    "carr_library.reader.pacing",
    "carr_library.ui.paced_reading",
    "carr_library.reader.book_source",
    "carr_library.assistant.translation_structure",
    "carr_library.translation_cli",
    "carr_library.assistant.translation_local",
    "carr_library.audio.book_cli",
    "carr_library.audio.measured_audio",
    "carr_library.audio.playlist",
    "carr_library.ui.playback_queue",
    "carr_library.assistant.templates",
    "carr_library.ui.assistant_templates",
    "carr_library.assistant.transcription",
    "carr_library.assistant.transcription_model",
    "carr_library.ingest.source_profiles",
    "carr_library.backup_capacity",
    "carr_library.ui.backup_capacity",
    "carr_library.large_import_cli",
    "carr_library.ui.translation_sources",
    "carr_library.audio.book_audio",
    "carr_library.audio.book_batch",
    "carr_library.audio.book_plan",
    "carr_library.audio.book_store",
    "carr_library.audio.book_export",
    "carr_library.ui.book_batch_dialog",
    "carr_library.conversion.calibre",
    "carr_library.assistant.local_tools",
    "carr_library.assistant.scheduling",
    "carr_library.assistant.schedule_model",
    "carr_library.reader.speech_normalization",
    "carr_library.ui.speech_preparation",
    "carr_library.transcription_cli",
    "carr_library.transcription_exports",
    "carr_library.audio.playback_devices",
    "carr_library.audio.recording_monitor",
    "carr_library.legacy_transcription",
    "carr_library.legacy_transcription_schema",
    "carr_library.legacy_transcription_values",
    "carr_library.ui.legacy_transcription",
    "carr_library.audio.playback_processing",
    "carr_library.ui.playback_controls",
    "carr_library.reader.live_speech",
    "carr_library.reader.media_overlay",
    "carr_library.ui.live_reading",
    "carr_library.ui.media_overlay_dialog",
    "carr_library.incremental_backup",
    "carr_library.incremental_backup_cli",
    "carr_library.ui.incremental_backup_dialog",
    "carr_library.sync.vault",
    "carr_library.sync.service",
    "bootstrap.vendor.cairn_extractors.hasher"
]
MAX_JSON = 2 * 1024 * 1024


def require(value, message):
    if not value:
        raise RuntimeError(message)


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_report(path, data):
    raw = (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    require(len(raw) <= MAX_JSON, "Qualification report exceeds its bound.")
    with Path(path).open("xb") as stream:
        stream.write(raw)
    return data


def source(checkout):
    checkout = Path(checkout).resolve(strict=True)
    def git(*args):
        return subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(checkout.parent), *args],
            text=True, timeout=30).strip()
    require(git("rev-parse", "HEAD") == SOURCE and git("rev-parse", "HEAD^{tree}") == TREE,
            "Checkout is not the frozen owner source.")
    require(git("diff", "--name-only", "HEAD", "--") == "",
            "Tracked source or test files changed.")
    for relative, expected in FIXTURE_BLOBS.items():
        raw = (checkout / relative).read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        require(actual == expected, "Remaining fixture differs: " + relative)
    return checkout


def inputs(path):
    path = Path(path)
    require(path.stat().st_size <= 65536, "Owner input record exceeds its bound.")
    data = json.loads(path.read_bytes())
    require(type(data) is dict and data.get("schema") == 1
            and data.get("source_commit") == SOURCE and data.get("source_tree") == TREE
            and data.get("owner_run") == 47154539914
            and data.get("owner_job") == 144424827641
            and data.get("owner_status") == "SUCCESS",
            "A completed exact owner qualification is required.")
    for name in ("core_manifest_sha256", "owner_local_manifest_sha256"):
        require(type(data.get(name)) is str and re.fullmatch("[0-9a-f]{64}", data[name]),
                "Missing observed owner manifest identity.")
    require(data["core_manifest_sha256"] != data["owner_local_manifest_sha256"],
            "Transfer and owner-local identities must remain distinct.")
    archive = data.get("archive")
    require(type(archive) is dict and type(archive.get("id")) is int and archive["id"] > 0
            and type(archive.get("bytes")) is int and 0 < archive["bytes"] < 2 * 1024**3
            and type(archive.get("sha256")) is str and re.fullmatch("[0-9a-f]{64}", archive["sha256"])
            and archive.get("name") == "Resonance-Windows-" + SOURCE[:12] + ".zip",
            "The exact retained owner archive is required.")
    artifact = data.get("actions_artifact")
    require(type(artifact) is dict and type(artifact.get("id")) is int and artifact["id"] > 0
            and artifact.get("name") == "Resonance-Windows-core-semantic-ocr-" + SOURCE
            and artifact.get("run_id") == data["owner_run"] and artifact.get("head_sha") == SOURCE
            and artifact.get("repository_id") == 1341777614
            and type(artifact.get("bytes")) is int and 0 < artifact["bytes"] < 2 * 1024**3
            and type(artifact.get("sha256")) is str and re.fullmatch("[0-9a-f]{64}", artifact["sha256"]),
            "The exact completed owner Actions artifact is required.")
    members = data.get("artifact_members")
    required = {"Universal-Research-Library-Application-" + SOURCE[:12] + ".zip",
                "Universal-Research-Library-Sources-" + SOURCE[:12] + ".zip",
                "delivery-verification.json", "START_HERE_UK.txt"}
    require(type(members) is dict and set(members) == required,
            "The owner artifact must contain exactly its two archives and two delivery documents.")
    for value in members.values():
        require(type(value) is dict and type(value.get("bytes")) is int
                and 0 < value["bytes"] < 2 * 1024**3
                and type(value.get("sha256")) is str and re.fullmatch("[0-9a-f]{64}", value["sha256"]),
                "Every owner artifact member requires its exact retained size and digest.")
    return data


class AssetRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, request, fp, code, message, headers, newurl):
        value = urllib.parse.urlsplit(newurl)
        print(json.dumps({"actions_redirect": {"status": code, "host": (value.hostname or "")[:253]}}), flush=True)
        require(value.scheme == "https" and value.username is None and value.password is None
                and value.port in (None, 443) and not value.fragment
                and (value.hostname in {"pipelines.actions.githubusercontent.com",
                                        "results-receiver.actions.githubusercontent.com"}
                     or re.fullmatch(r"productionresultssa[0-9]+\.blob\.core\.windows\.net",
                                     value.hostname or "") is not None),
                "Unexpected Actions artifact redirect.")
        redirected = super().redirect_request(request, fp, code, message, headers, newurl)
        if redirected is not None:
            redirected.remove_header("Authorization")
        return redirected


def unpack_artifact(archive, destination, facts, members, delivery):
    """Read only the four pinned owner members after verifying the outer ZIP.

    The Actions container may use data descriptors; its raw SHA is authoritative.
    Each inner delivery ZIP then passes the existing stricter delivery verifier.
    """
    require(not destination.exists(), "Artifact extraction requires a fresh destination.")
    with delivery._file(archive) as held:
        digest, size = delivery._stream(held, lambda: False, limit=facts["bytes"])
        require((digest, size) == (facts["sha256"], facts["bytes"]),
                "Actions artifact bytes differ from the completed owner digest.")
        held.seek(0)
        end = zipfile._EndRecData(held)
        require(end is not None and end[zipfile._ECD_SIZE] <= 16384
                and end[zipfile._ECD_ENTRIES_TOTAL] == 4
                and end[zipfile._ECD_ENTRIES_THIS_DISK] == 4
                and not end[zipfile._ECD_DISK_NUMBER] and not end[zipfile._ECD_DISK_START],
                "Unexpected or oversized owner artifact directory.")
        held.seek(0)
        with zipfile.ZipFile(held) as packed:
            rows = packed.infolist()
            require(len(rows) == 4 and {row.filename for row in rows} == set(members),
                    "Owner artifact member inventory changed.")
            for row in rows:
                require(row.orig_filename == row.filename and not row.is_dir()
                        and stat.S_IFMT(row.external_attr >> 16) in (0, stat.S_IFREG)
                        and not row.external_attr & (stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT)
                        and not row.flag_bits & (1 | 0x40 | 0x2000)
                        and row.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        and row.file_size == members[row.filename]["bytes"],
                        "Unexpected linked, encrypted, normalized or resized artifact member.")
            destination.mkdir()
            for row in rows:
                # Names are exact reviewed root basenames, never untrusted paths.
                target = destination / row.filename
                with packed.open(row) as member, target.open("xb") as output:
                    digest, size = delivery._stream(member, lambda: False,
                                                   destination=output, limit=row.file_size)
                require((digest, size) == (members[row.filename]["sha256"], members[row.filename]["bytes"]),
                        "Owner artifact member checksum differs from the retained receipt.")
    return {name: destination / name for name in members}


def acquire(checkout, record, work, evidence):
    checkout = source(checkout)
    data = inputs(record)
    work, evidence = Path(work).absolute(), Path(evidence).absolute()
    require(not work.exists() and work.parent.is_dir(), "Choose a fresh private qualification directory.")
    work.mkdir()
    evidence.mkdir(parents=True, exist_ok=True)
    artifact = data["actions_artifact"]
    archive = work / ("owner-actions-" + str(artifact["id"]) + ".zip")
    token = os.environ.get("CARR_GITHUB_READ_TOKEN")
    require(bool(token), "Read-only GitHub Actions authorization is required.")
    request = urllib.request.Request(
        "https://api.github.com/repos/Oleksii-debug/AudioTacticalFPS/actions/artifacts/"
        + str(artifact["id"]) + "/zip",
        headers={"Accept": "application/vnd.github+json", "Authorization": "Bearer " + token,
                 "Accept-Encoding": "identity", "X-GitHub-Api-Version": "2022-11-28",
                 "User-Agent": "Resonance-installed-continuation"})
    digest, length = hashlib.sha256(), 0
    opener = urllib.request.build_opener(AssetRedirect())
    with opener.open(request, timeout=120) as response, archive.open("xb") as output:
        require(response.status == 200, "Actions artifact response was not successful.")
        while chunk := response.read(1024 * 1024):
            length += len(chunk)
            require(length <= artifact["bytes"], "Actions artifact exceeds its exact byte bound.")
            digest.update(chunk)
            output.write(chunk)
    require(length == artifact["bytes"] and digest.hexdigest() == artifact["sha256"],
            "Retained Actions artifact differs from the completed owner receipt.")
    delivery = load(checkout / "packaging/create_delivery.py", "_tail_delivery")
    retained = unpack_artifact(archive, work / "retained-delivery", artifact,
                               data["artifact_members"], delivery)
    application = retained["Universal-Research-Library-Application-" + SOURCE[:12] + ".zip"]
    sources = retained["Universal-Research-Library-Sources-" + SOURCE[:12] + ".zip"]
    with application.open("rb") as stream:
        end = zipfile._EndRecData(stream)
        require(end is not None and end[zipfile._ECD_SIZE] <= 32 * delivery.CHUNK
                and end[zipfile._ECD_ENTRIES_TOTAL] <= delivery.MAX_FILES + 1,
                "Application ZIP directory exceeds existing delivery bounds.")
        stream.seek(0)
        with zipfile.ZipFile(stream) as packed:
            manifests = [row for row in packed.infolist()
                         if row.filename == delivery.PREFIX + delivery.MANIFEST]
            require(len(manifests) == 1 and manifests[0].file_size <= delivery.MAX_MANIFEST,
                    "Missing or oversized unique sealed manifest.")
            raw = packed.read(manifests[0])
    require(hashlib.sha256(raw).hexdigest() == data["core_manifest_sha256"],
            "Owner core manifest differs from its retained identity.")
    manifest = delivery._manifest(raw, SOURCE)
    require(manifest.get("source_tree") == TREE, "Retained core names another source tree.")
    delivery._require_transferable_runtime_inventory(manifest)
    expected = {delivery.PREFIX + name: value for name, value in manifest["files"].items()}
    expected[delivery.PREFIX + delivery.MANIFEST] = hashlib.sha256(raw).hexdigest()
    verified = delivery.verify_archives(application, sources, raw, SOURCE)
    require(len(manifest["files"]) == 4354, "The completed owner core inventory changed.")
    extracted = work / "extracted"
    extracted.mkdir()
    for kind, path in (("application", application), ("sources", sources)):
        checked, pinned = verified[kind], data["artifact_members"][path.name]
        require((checked["sha256"], checked["bytes"]) == (pinned["sha256"], pinned["bytes"]),
                "Verified delivery ZIP differs from the retained owner identity.")
        with delivery._file(path) as held, zipfile.ZipFile(held) as packed:
            require(delivery._stamp(os.fstat(held.fileno())) == checked["_verified_stamp"],
                    "Verified ZIP was replaced before extraction.")
            for row in packed.infolist():
                target = extracted.joinpath(*row.filename.split("/"))
                target.parent.mkdir(parents=True, exist_ok=True)
                with packed.open(row) as member, target.open("xb") as output:
                    actual, size = delivery._stream(member, lambda: False,
                                                   destination=output, limit=row.file_size)
                require(size == row.file_size and actual == expected[row.filename],
                        "Extracted member differs from its seal.")
            require(delivery._stamp(os.fstat(held.fileno())) == checked["_verified_stamp"],
                    "Verified ZIP changed while extracting.")
    core = extracted / delivery.PREFIX.rstrip("/")
    installer = load(checkout / "packaging/install_windows.py", "_tail_installer")
    installer.verify(core, manifest_bytes=raw)
    require(manifest.get("bundled_python") is True and manifest.get("bundled_model") is True
            and manifest.get("bundled_ocr") is True and manifest.get("bundled_launcher") is False
            and manifest.get("bundled_audio_runtime") is False,
            "Expected the reviewed semantic/OCR transfer-core profile.")
    wheel_names = [name for name in manifest["files"] if name.startswith("wheelhouse/") and name.endswith(".whl")]
    app_names = [name for name in wheel_names if name.startswith("wheelhouse/universal_research_library-")]
    require(len(wheel_names) == 56 and len(app_names) == 1, "Expected one owner application wheel plus 55 dependencies.")
    app = core / app_names[0]
    packaging_name = "wheelhouse/packaging-26.4-py3-none-any.whl"
    require(packaging_name in manifest["files"] and sha(core / packaging_name) == manifest["files"][packaging_name],
            "The verified owner packaging wheel is required for source admission.")
    # Source admission runs before any application installation. Use this exact
    # already-sealed pure-Python tool wheel, never a separately resolved version.
    sys.path.insert(0, str(core / packaging_name))
    wheel = load(checkout / "packaging/source_wheel.py", "_tail_source_wheel")
    proof = wheel.verify_application_wheel(app, checkout.parent, SOURCE)
    require(proof["source_tree"] == TREE and proof["wheel_sha256"] == manifest["files"][app_names[0]],
            "Owner wheel/source binding differs.")
    require(json.loads((core / "application-source.json").read_bytes()) == proof,
            "Retained source-wheel proof differs from fresh verification.")
    require((core / "python-provenance.json").read_bytes() ==
            (checkout / "packaging/windows-python.json").read_bytes(), "Pinned standalone Python changed.")
    dependencies = work / "dependency-wheels"
    dependencies.mkdir()
    for name in wheel_names:
        if name not in app_names:
            target = dependencies / Path(name).name
            shutil.copyfile(core / name, target)
            require(sha(target) == manifest["files"][name], "Copied dependency changed.")
    result = dict(status="PASS", source_commit=SOURCE, source_tree=TREE,
                  owner_run=data["owner_run"], owner_job=data["owner_job"],
                  actions_artifact=artifact, artifact_members=data["artifact_members"],
                  delivery_archives={kind: {key: value[key] for key in
                      ("sha256", "bytes", "entries", "payload_bytes")} for kind, value in verified.items()},
                  rejected_release_attempt={"run_id": 47150848033, "http_status": 403,
                                            "cause": "NOT_CONFIRMED"},
                  core_manifest_sha256=hashlib.sha256(raw).hexdigest(),
                  owner_local_manifest_sha256=data["owner_local_manifest_sha256"],
                  core=str(core), controller_packaging_wheel=str(core / packaging_name),
                  application_wheel=str(app), application_wheel_sha256=proof["wheel_sha256"],
                  dependency_wheels=55, rebuilt_application_wheel=False)
    write_report(evidence / "input-admission.json", result)
    print(json.dumps(result, sort_keys=True))


def audit(checkout, record, core, bundle, evidence):
    checkout = source(checkout)
    data = inputs(record)
    core, bundle, evidence = map(Path, (core, bundle, evidence))
    installer = load(checkout / "packaging/install_windows.py", "_tail_installer_audit")
    original = (core / "bundle-manifest.json").read_bytes()
    require(hashlib.sha256(original).hexdigest() == data["core_manifest_sha256"], "Core manifest changed.")
    installer.verify(core, manifest_bytes=original)
    raw = (bundle / "bundle-manifest.json").read_bytes()
    installer.verify(bundle, manifest_bytes=raw)
    before, after = installer._manifest(core, original), installer._manifest(bundle, raw)
    ignored = {"files", "bundled_launcher", "bundled_native_runtime", "bundled_audio_runtime"}
    require({k: v for k, v in before.items() if k not in ignored} ==
            {k: v for k, v in after.items() if k not in ignored},
            "Augmentation changed the core source/profile.")
    require(all(after.get(name) is True for name in ignored - {"files"}), "Complete local profile is missing.")
    require(all(after["files"].get(name) == value for name, value in before["files"].items()),
            "Augmentation changed an original sealed core payload.")
    added = sorted(set(after["files"]) - set(before["files"]))
    require({"ResearchLibrary.exe", "native-launcher-build.json"} <= set(added)
            and all(name in {"ResearchLibrary.exe", "native-launcher-build.json"}
                    or name.startswith(("audio-runtime/", "native-runtime/")) for name in added),
            "Augmentation includes unrelated files.")
    app_names = [name for name in before["files"]
                 if name.startswith("wheelhouse/universal_research_library-") and name.endswith(".whl")]
    require(len(app_names) == 1 and sha(bundle / app_names[0]) == before["files"][app_names[0]],
            "The application wheel must remain byte-identical.")
    result = dict(status="PASS", source_commit=SOURCE, source_tree=TREE,
                  core_manifest_sha256=hashlib.sha256(original).hexdigest(),
                  owner_local_manifest_sha256=data["owner_local_manifest_sha256"],
                  qualification_bundle_manifest_sha256=hashlib.sha256(raw).hexdigest(),
                  original_core_payloads_unchanged=len(before["files"]), added_files=added,
                  application_wheel_sha256=before["files"][app_names[0]],
                  profile="private-complete-launcher-audio-native", redistribution="NOT_AUTHORIZED",
                  owner_delivery_replaced=False)
    write_report(evidence / "augmented-bundle.json", result)
    print(json.dumps(result, sort_keys=True))


def remaining(checkout, bundle, evidence):
    checkout = source(checkout)
    bundle, evidence = Path(bundle).resolve(strict=True), Path(evidence).resolve(strict=True)
    qa = load(checkout / "scripts/installed_qualification.py", "_tail_installed_qualification")
    package, binding = qa.admit_installed(bundle, SOURCE, checkout)
    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime(bundle_root=bundle)
    require(native_handle is not None, "The owned native runtime is required.")
    os.environ["PATH"] = str(bundle / "ocr") + os.pathsep + os.environ.get("PATH", "")
    os.environ["TESSDATA_PREFIX"] = str(bundle / "ocr/tessdata")
    os.environ["CARR_TEST_MODEL_DIR"] = str(bundle / "models/minilm")
    os.environ["CARR_OCR_DIR"] = str(bundle / "ocr")
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    from carr_library.audio.runtime import resolve_ffmpeg
    ffmpeg = resolve_ffmpeg()
    require(ffmpeg.samefile(bundle / "audio-runtime/ffmpeg.exe"),
            "Remaining native audio tests must use the sealed local FFmpeg.")
    os.environ["CARR_FFMPEG"] = str(ffmpeg)
    for name in ORIGIN_MODULES:
        component = importlib.import_module(name)
        require(Path(component.__file__).resolve(strict=True).is_relative_to(bundle / ".venv"),
                "Required component is outside the installed bundle: " + name)
    import pytest

    class ExactTail:
        def __init__(self):
            self.nodes = []
            self.rejected = []
        def pytest_collection_finish(self, session):
            self.nodes = [item.nodeid.replace("\\", "/") for item in session.items]
            require(len(self.nodes) == EXPECTED_CASES and len(set(self.nodes)) == EXPECTED_CASES,
                    "Expected exactly 614 distinct remaining installed cases.")
            require({node.split("::")[0] for node in self.nodes} == set(FIXTURE_BLOBS),
                    "The complete remaining module inventory differs.")
            require(all(any(node == requested or node.startswith(requested + "::")
                                or node.startswith(requested + "[") for requested in SELECTORS)
                        for node in self.nodes), "Collection escaped the exact remaining selection.")
            require(all(any(node == requested or node.startswith(requested + "::")
                                or node.startswith(requested + "[") for node in self.nodes)
                        for requested in SELECTORS), "A remaining selector collected no cases.")
        def pytest_deselected(self, items):
            self.rejected.extend(item.nodeid for item in items)
        def pytest_runtest_logreport(self, report):
            if report.failed or report.skipped or hasattr(report, "wasxfail"):
                self.rejected.append(report.nodeid + ":" + report.when)

    policy = ExactTail()
    os.chdir(checkout)
    report = evidence / "remaining-installed.xml"
    status = pytest.main(["-o", "addopts=", "-o", "pythonpath=", "-o", "xfail_strict=true",
                          "--import-mode=importlib", "--junitxml=" + str(report), *SELECTORS],
                         plugins=[policy])
    require(status == 0 and not policy.rejected, "Remaining installed cases failed, skipped or were deselected.")
    cases = list(ET.parse(report).iter("testcase"))
    require(len(cases) == EXPECTED_CASES and all(
        case.find(kind) is None for case in cases for kind in ("failure", "error", "skipped")),
        "The complete installed-tail XML must be successful.")
    for name in ORIGIN_MODULES:
        component = importlib.import_module(name)
        require(Path(component.__file__).resolve(strict=True).is_relative_to(bundle / ".venv"),
                "Required component left the installed bundle: " + name)
    origins = qa.installed_modules(package, checkout,
        required=("carr_library.audio.book_audio", "carr_library.audio.book_batch",
                  "carr_library.audio.book_plan", "carr_library.conversion",
                  "carr_library.assistant.scheduling", "carr_library.semantic"))
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel.GetModuleHandleW.restype = wintypes.HMODULE
    kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    kernel.GetModuleFileNameW.restype = wintypes.DWORD
    # This tail need not naturally import every optional native prerequisite.
    # Record that observation before exercising the two admitted DLLs explicitly;
    # the qualification load is not evidence that the application used both.
    before_explicit_probe = {}
    for name in ("msvcp140.dll", "msvcp140_1.dll"):
        module = kernel.GetModuleHandleW(name)
        if module:
            actual = ctypes.create_unicode_buffer(32768)
            length = kernel.GetModuleFileNameW(module, actual, len(actual))
            require(0 < length < len(actual)
                    and Path(actual.value).samefile(bundle / "native-runtime/bin" / name),
                    "A native DLL was already loaded outside the owned bundle.")
            before_explicit_probe[name] = str(Path(actual.value))
        else:
            before_explicit_probe[name] = None
    from carr_library.native_runtime import verify_native_runtime
    verify_native_runtime(bundle / "native-runtime")
    # Full absolute paths and LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR |
    # LOAD_LIBRARY_SEARCH_DEFAULT_DIRS exclude PATH/current-directory lookup.
    # Retain the actual native handles until this qualification process exits.
    native_probe_handles = {
        name: ctypes.WinDLL(str(bundle / "native-runtime/bin" / name), winmode=0x1100)
        for name in ("msvcp140.dll", "msvcp140_1.dll")
    }
    modules = {}
    for name in ("msvcp140.dll", "msvcp140_1.dll"):
        module = kernel.GetModuleHandleW(name)
        require(bool(module), "Native workflow did not load required DLL: " + name)
        require(module == native_probe_handles[name]._handle,
                "The observed native module differs from its admitted explicit load.")
        actual = ctypes.create_unicode_buffer(32768)
        length = kernel.GetModuleFileNameW(module, actual, len(actual))
        require(0 < length < len(actual)
                and Path(actual.value).samefile(bundle / "native-runtime/bin" / name),
                "Native DLL loaded outside the owned bundle.")
        modules[name] = str(Path(actual.value))
    verifier = load(checkout / "packaging/install_windows.py", "_tail_final_verifier")
    verifier.verify(bundle)
    source(checkout)
    result = dict(status="PASS", **binding, source_tree=TREE,
                  cases=EXPECTED_CASES, modules=28, selectors=SELECTORS,
                  collected_nodeids=policy.nodes, failed=0, skipped=0, deselected=0, xfail=0,
                  installed_module_sha256=origins, private_native_dll_paths=modules,
                  native_modules_before_explicit_probe=before_explicit_probe,
                  explicit_native_probe={"status": "PASS", "loaded_absolute_paths": modules,
                                         "application_use_claim": False},
                  sealed_payload_after_tests="PASS", original_run=47123209908,
                  original_full_suite_status="TIMED_OUT", original_full_suite_reclassified=False)
    write_report(evidence / "remaining-installed.json", result)
    print(json.dumps({key: value for key, value in result.items()
                      if key not in {"installed_module_sha256", "collected_nodeids"}}, sort_keys=True))


def collect(evidence):
    evidence = Path(evidence)
    selected = ("input-admission.json", "augmented-bundle.json", "remaining-installed.json",
                "standard-installer/result.json")
    captured = []
    def stamp(info):
        clock = getattr(info, "st_birthtime_ns", info.st_ctime_ns) if os.name == "nt" else info.st_ctime_ns
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, clock
    def regular(info):
        return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and not getattr(info, "st_file_attributes", 0) & 0x400)
    for name in selected:
        path = evidence / name
        if not path.exists():
            captured.append((name, None))
            continue
        initial = path.lstat()
        require(regular(initial) and initial.st_size <= MAX_JSON, "Unsafe or oversized report.")
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            require(regular(before) and stamp(before) == stamp(initial), "Report changed before reading.")
            raw = stream.read(MAX_JSON + 1)
            after = os.fstat(stream.fileno())
        final = path.lstat()
        require(len(raw) <= MAX_JSON and len(raw) == initial.st_size
                and regular(after) and regular(final)
                and stamp(initial) == stamp(after) == stamp(final), "Report changed during bounded reading.")
        captured.append((name, raw))
    for name, raw in captured:
        if raw is None:
            print(json.dumps({"report": name, "status": "NOT_CREATED"}), flush=True)
            continue
        encoded = base64.b64encode(raw).decode("ascii")
        print(json.dumps({"report": name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                          "encoding": "base64", "parts": (len(encoded) + 16383) // 16384}), flush=True)
        for index, offset in enumerate(range(0, len(encoded), 16384)):
            print(json.dumps({"report": name, "part": index, "data": encoded[offset:offset + 16384]}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("acquire", "audit", "remaining", "collect"))
    parser.add_argument("--checkout", type=Path)
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--core", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    if args.phase == "acquire":
        acquire(args.checkout, args.inputs, args.work, args.evidence)
    elif args.phase == "audit":
        audit(args.checkout, args.inputs, args.core, args.bundle, args.evidence)
    elif args.phase == "remaining":
        remaining(args.checkout, args.bundle, args.evidence)
    else:
        collect(args.evidence)


if __name__ == "__main__":
    main()
