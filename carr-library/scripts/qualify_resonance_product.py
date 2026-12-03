"""Bind actual Windows product observations to the unchanged transferable core."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))
import resonance_product as product


def require(condition, message):
    if not condition:
        raise ValueError(message)


def qualify(base, installed, evidence, commit, online_delivery):
    require(sys.platform == "win32", "Actual native Windows product execution is required.")
    product.common.source(commit)
    verifier = product.common.module("install_windows")

    def read(name):
        return verifier._read_metadata(evidence, evidence / name, 16 * 1024 * 1024)

    def record(name):
        return verifier._decode_metadata(read(name))

    def console(name, predicate):
        values = []
        for line in read(name).decode("utf-8-sig").splitlines():
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                values.append(value)
        require(any(predicate(value) for value in values), "Missing actual successful observation: " + name)

    raw = verifier._read_metadata(base, base / "bundle-manifest.json", verifier.MAX_MANIFEST)
    manifest = verifier._manifest(base, raw)
    product.profile(manifest)
    require(manifest.get("source_commit") == commit, "The core source differs from the selected commit.")
    require(raw == (evidence / "bundle-manifest.json").read_bytes(), "The core changed after assembly.")
    verifier.verify(base, manifest_bytes=raw)
    derived_raw = verifier._read_metadata(installed, installed / "bundle-manifest.json", verifier.MAX_MANIFEST)
    derived = verifier._manifest(installed, derived_raw)
    require(derived.get("source_commit") == commit and derived.get("bundled_native_runtime") is True,
            "The owner-local installed profile is missing its exact native supplement.")
    omitted = {"files", "bundled_native_runtime"}
    require({k: v for k, v in derived.items() if k not in omitted}
            == {k: v for k, v in manifest.items() if k not in omitted}
            and {k: v for k, v in derived["files"].items() if not k.startswith("native-runtime/")}
            == manifest["files"], "The installed profile changed original core bytes or profile fields.")
    require((installed / ".venv/.installation-complete").is_file(), "The installed activation gate is incomplete.")
    verifier.verify(installed, manifest_bytes=derived_raw)
    setup = record("owner-local-setup.json")
    require(setup.get("status") == "PASS" and setup.get("source_commit") == commit
            and setup.get("base_manifest_sha256") == hashlib.sha256(raw).hexdigest()
            and setup.get("derived_manifest_sha256") == hashlib.sha256(derived_raw).hexdigest()
            and Path(setup.get("installed_root", "")).resolve() == installed.resolve()
            and setup.get("original_bundle_unchanged") is True,
            "The actual owner-local setup receipt differs from this base and installation.")
    selection = record("source-selection.json")
    require(selection.get("source_commit") == commit
            and selection.get("source_tree") == manifest.get("source_tree")
            and selection.get("selected_ref") == "resonance/product-work-20261203",
            "The workflow did not freeze and record this exact checkout before building.")
    shortcut = record("installed-shortcut.json")
    require(shortcut.get("status") == "PASS" and shortcut.get("source_commit") == commit
            and shortcut.get("ishelllinkw_readback") == "PASS" and shortcut.get("new_link_file") is True
            and shortcut.get("setup_report_sha256") == hashlib.sha256(read("owner-local-setup.json")).hexdigest()
            and Path(shortcut.get("installed_root", "")).resolve() == installed.resolve()
            and Path(shortcut.get("target", "")).resolve() == (installed / "ResearchLibrary.exe").resolve()
            and Path(shortcut.get("working_directory", "")).resolve() == installed.resolve()
            and shortcut.get("shortcut_path") == setup.get("shortcut")
            and shortcut.get("shortcut_sha256") == setup.get("shortcut_sha256")
            and shortcut.get("shortcut_bytes") == setup.get("shortcut_bytes")
            and setup.get("shortcut_status") == "PASS" and setup.get("shortcut_created") is True,
            "The fresh installed Start-menu shortcut did not pass actual Windows read-back.")
    for gate in ("native_preparation", "offline_install", "installed_payload_integrity"):
        require(setup.get(gate) == "PASS", "The setup did not complete " + gate)
    online = product.common.module("online_setup")
    kit_root = online_delivery / "extracted" / "Universal-Research-Library"
    kit = online.verify_kit(kit_root)
    require(kit.get("source_commit") == commit
            and kit.get("manifest_sha256") == hashlib.sha256(raw).hexdigest(),
            "The tested online kit differs from the exact selected core.")
    kit_raw, kit_manifest, _ = online._profile(kit, verifier, kit_root / "payload")
    require(kit_raw == raw and kit_manifest == manifest, "The online kit changed the original core manifest.")
    online_result = record("owner-local-setup.json.online.json")
    require(type(online_result.get("schema")) is int and online_result["schema"] == 1
            and online_result.get("status") == "PASS"
            and online_result.get("source_commit") == commit
            and online_result.get("manifest_sha256") == hashlib.sha256(raw).hexdigest()
            and type(online_result.get("dependency_count")) is int
            and online_result["dependency_count"] == 55
            and online_result.get("exact_core_reconstruction") == "PASS"
            and online_result.get("kit_unchanged") == "PASS"
            and bool(online_result.get("setup_decoder_pe"))
            and Path(online_result.get("installed_root", "")).resolve() == installed.resolve()
            and Path(online_result.get("native_setup_report", "")).resolve()
                == (evidence / "owner-local-setup.json").resolve(),
            "The extracted online installer did not confirm this exact fresh installation.")
    reconstructed = Path(online_result.get("core_root", "")).resolve()
    require(reconstructed != base.resolve() and reconstructed != installed.resolve()
            and not (reconstructed / ".venv").exists(),
            "The online installer did not preserve a separate sealed reconstructed core.")
    require(verifier._read_metadata(reconstructed, reconstructed / "bundle-manifest.json",
                                    verifier.MAX_MANIFEST) == raw,
            "The reconstructed core differs from the original Windows-tested manifest.")
    verifier.verify(reconstructed, manifest_bytes=raw)
    build = verifier._decode_metadata(verifier._read_metadata(
        online_delivery, online_delivery / "online-kit-build.json", 16 * 1024 * 1024))
    archive_name = "Resonance-Windows-Online-Setup-" + commit[:12] + ".zip"
    delivery = product.common.module("create_delivery")
    inventory = {delivery.PREFIX + name: item["sha256"] for name, item in kit["files"].items()}
    inventory[delivery.PREFIX + "online-kit.json"] = online.checked(kit_root / "online-kit.json")["sha256"]
    archive = delivery._verify_archive(online_delivery / archive_name, inventory, lambda: False)
    archive.pop("_verified_stamp")
    archive = dict(name=archive_name, **archive)
    require(build.get("status") == "ASSEMBLED_NOT_QUALIFIED"
            and build.get("source_commit") == commit
            and build.get("manifest_sha256") == hashlib.sha256(raw).hexdigest()
            and build.get("archive") == archive
            and type(build.get("third_party_binary_payloads")) is int
            and build["third_party_binary_payloads"] == 0
            and build.get("native_payload_transferred") is False,
            "The downloadable online ZIP differs from the exact extracted and executed kit.")
    require(read("installed-gates-passed.txt").decode("ascii").strip() == "PASS",
            "The strict installed gate runner did not complete.")
    console("production-native-checks.txt", lambda v: v.get("status") == "PASS" and v.get("windows_execution") == "PASS")
    console("production-self-test.txt", lambda v: v.get("status") == "PASS" and bool(v.get("checks")))
    console("shipped-launchers.txt", lambda v: v.get("status") == "PASS" and v.get("checks", 0) >= 4)
    console("core-launchers.txt", lambda v: v.get("status") == "PASS" and v.get("original_core_unchanged") is True)
    desktop, ocr, launcher = (record(name) for name in (
        "installed-desktop.json", "native-ocr-controls.json", "installed-native-launcher.json"))
    require(desktop.get("status") == "PASS" and bool(desktop.get("checks")), "The actual installed desktop did not pass.")
    require(ocr.get("result") == "PASS" and bool(ocr.get("checks")), "The actual installed OCR did not pass.")
    require(launcher.get("status") == "passed" and launcher.get("actual_installed_app_self_test_verified") is True,
            "The actual installed EXE launcher did not pass.")
    nvda = record("nvda/result.json")
    require(nvda.get("status") == "PASS" and nvda.get("automated_nvda") == "EXECUTED"
            and nvda.get("source_commit") == commit and nvda.get("mode") == "installed"
            and bool(nvda.get("observed_speech")) and bool(nvda.get("product_module_sha256")),
            "The actual installed NVDA source-reading flow did not pass.")
    audio = nvda.get("loopback_render_audio", {})
    require(type(audio.get("packet_count")) is int and audio["packet_count"] >= 10
            and type(audio.get("nonzero_packets")) is int and audio["nonzero_packets"] >= 10
            and type(audio.get("captured_bytes")) is int and audio["captured_bytes"] > 0
            and audio.get("capture_error") is None
            and audio.get("wav_sha256") == hashlib.sha256(read("nvda/synthetic-reader-output.wav")).hexdigest(),
            "The actual NVDA flow did not render non-silent native audio.")
    endpoint = record("nvda-audio.json")
    require(endpoint.get("status") == "PASS" and endpoint.get("cleanup") == "PASS"
            and endpoint.get("signing_policy") == "UNCHANGED",
            "The owned normal signed audio endpoint did not complete and clean up.")
    reports = ("source-selection.json", "installed-shortcut.json",
               "owner-local-setup.json", "owner-local-setup.json.online.json",
               "production-native-checks.txt", "production-self-test.txt",
               "installed-desktop.json", "shipped-launchers.txt", "core-launchers.txt",
               "installed-native-launcher.json", "installed-contracts.txt", "native-ocr-controls.json",
               "nvda-audio.json", "nvda/result.json")
    receipt = dict(schema=1, status="PASS", platform=sys.platform, source_commit=commit,
                   manifest_sha256=hashlib.sha256(raw).hexdigest(),
                   derived_manifest_sha256=hashlib.sha256(derived_raw).hexdigest(), dependency_count=55,
                   online_installer_archive=archive, source_selection=selection,
                   evidence_sha256={name: hashlib.sha256(read(name)).hexdigest() for name in reports},
                   manual_nvda="NOT_RUN", physical_audio="NOT_RUN", publisher_signature="NOT_RUN",
                   **{gate: "PASS" for gate in product.GATES})
    (evidence / "derived-bundle-manifest.json").write_bytes(derived_raw)
    with (evidence / "qualification.json").open("xb") as stream:
        stream.write(product.encoded(receipt))
    product.qualified_manifest(evidence, commit)
    print(json.dumps(receipt))
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "installed", "evidence", "online-delivery"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    args = parser.parse_args(argv)
    qualify(args.base, args.installed, args.evidence, args.source_commit, args.online_delivery)


if __name__ == "__main__":
    main()
