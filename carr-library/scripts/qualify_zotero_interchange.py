"""Run actual Zotero RIS/CSL interchange in a new disposable profile.

The caller supplies the pinned, already acquired Zotero executable. No network
acquisition, application installation, existing profile, Word COM, or GUI mock
is used here. The Windows workflow enforces outbound program firewall rules.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import uuid

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(APP_ROOT / "src"), str(APP_ROOT)]

from carr_library.application import LibraryApp
from carr_library.ui.academic_library_dialog import AcademicController


PLUGIN_ID = "resonance-qualification@sceneria.invalid"
PRIVATE_NOTE = "SYNTHETIC_PRIVATE_NOTE_MUST_STAY_LOCAL"
FIELDS = ("title", "authors", "edition", "year", "publisher", "url")


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def select_fields(reference):
    return {name: list(getattr(reference, name)) if name == "authors"
            else getattr(reference, name) for name in FIELDS}


def prepare(work):
    work.mkdir(parents=True, exist_ok=False)
    for child in ("inputs", "exports", "originals", "profile", "data", "plugin", "temp"):
        (work / child).mkdir()
    source_sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=APP_ROOT, text=True).strip()
    subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "src"],
        cwd=APP_ROOT, check=True)
    app = LibraryApp(work / "source-library")
    workspace = app.create_workspace("Synthetic Zotero interchange")
    controller = AcademicController(app, workspace)
    foreign = AcademicController(app, app.create_workspace("Unselected private workspace"))
    foreign.create({"title": "SYNTHETIC_FOREIGN_REFERENCE_NOT_SELECTED", "notes": PRIVATE_NOTE})
    fixtures = (
        ("1", "2024", "en", "First edition contains the exact archival sentence alpha.",
         "exact archival sentence alpha"),
        ("2", "2026", "uk", "Друге видання містить точне архівне речення бета.",
         "точне архівне речення бета"),
    )
    references, anchors, originals = [], [], []
    topic = app.create_topic(workspace, "Exact edition quotations")
    for edition, year, language, text, query in fixtures:
        original = work / "originals" / ("edition-" + edition + ".txt")
        original.write_bytes(text.encode("utf-8"))
        imported = app.import_file(workspace, original,
            title="Synthetic archive — Архів", authors=("Koval, Olena",),
            edition=edition, language=language)
        assert imported["state"] == "complete" and imported["verified"]
        [hit] = app.search(workspace, query)
        assert hit.edition_id == imported["edition"] and hit.quote == query and hit.verified
        evidence_id = app.save_hit(workspace, topic, hit.ref, hit.revision, PRIVATE_NOTE)
        saved = next(row for row in app.evidence(workspace, topic) if row.evidence_id == evidence_id)
        record = controller.create({**controller.from_book(imported["edition"]),
            "year": year, "publisher": "Sceneria synthetic test publisher",
            "url": "https://example.invalid/resonance/edition-" + edition,
            "notes": PRIVATE_NOTE})
        references.append(select_fields(record))
        anchors.append({"query": query, "hit": asdict(hit), "evidence_id": evidence_id,
            "saved_anchor": asdict(saved.anchor),
            "reference_id": record.id, "edition_id": imported["edition"],
            "asset": imported["asset"]})
        originals.append({"name": original.name, "sha256": digest(original),
            "asset": imported["asset"]})
    for name, fmt in (("source.ris", "ris"), ("source.json", "csl-json")):
        controller.export_to(work / "inputs" / name, format=fmt, include_notes=False)
        wire = (work / "inputs" / name).read_text(encoding="utf-8")
        assert PRIVATE_NOTE not in wire and "SYNTHETIC_FOREIGN_REFERENCE" not in wire
    config = {"schema": "resonance-zotero-input/1", "nonce": uuid.uuid4().hex,
        "candidate_sha": source_sha,
        "source_tree": subprocess.check_output(["git", "rev-parse", "HEAD:carr-library/src"],
            cwd=APP_ROOT, text=True).strip(),
        "workspace": workspace, "topic": topic, "references": references,
        "anchors": anchors, "originals": originals,
        "profile_directory": str(work / "profile"), "data_directory": str(work / "data"),
        "input_hashes": {name: digest(work / "inputs" / name)
            for name in ("source.ris", "source.json")}}
    write_json(work / "config.json", config)
    plugin_source = APP_ROOT / "scripts" / "zotero_qualification" / "bootstrap.js"
    shutil.copyfile(plugin_source, work / "plugin" / "bootstrap.js")
    write_json(work / "plugin" / "manifest.json", {"manifest_version": 2,
        "name": "Resonance isolated interchange qualification", "version": "1.0",
        "description": "Disposable synthetic interoperability qualification only",
        "homepage_url": "https://github.com/Oleksii-debug/AudioTacticalFPS",
        "applications": {"zotero": {"id": PLUGIN_ID,
            "update_url": "https://example.invalid/resonance-qualification-no-updates.json",
            "strict_min_version": "7.0", "strict_max_version": "7.0.*"}}})
    extensions = work / "profile" / "extensions"
    extensions.mkdir()
    # Zotero's documented development proxy, restricted to this fresh profile.
    (extensions / PLUGIN_ID).write_text(str(work / "plugin") + "\n", encoding="utf-8")
    prefs = {
        "extensions.zotero.firstRun2": False,
        "extensions.zotero.firstRunGuidance": False,
        "extensions.zotero.useDataDir": True,
        "extensions.zotero.dataDir": str(work / "data"),
        "extensions.zotero.resonanceQualificationRoot": str(work),
        "extensions.zotero.automaticScraperUpdates": False,
        "extensions.zotero.sync.autoSync": False,
        "extensions.zotero.httpServer.enabled": False,
        "extensions.zotero.automaticSnapshots": False,
        "extensions.zotero.downloadAssociatedFiles": False,
        "extensions.zotero.retractions.enabled": False,
        "app.update.enabled": False,
        "extensions.update.enabled": False,
        "extensions.autoDisableScopes": 0,
        "extensions.startupScanScopes": 15,
    }
    (work / "profile" / "prefs.js").write_text("".join(
        f"user_pref({json.dumps(name)}, {json.dumps(value)});\n"
        for name, value in prefs.items()), encoding="utf-8")
    return config


def launch(executable, work, phase, timeout):
    phase_path = work / "phase.json"
    if phase_path.exists():
        phase_path.unlink()
    write_json(phase_path, {"phase": phase})
    args = [str(executable), "-no-remote", "-profile", str(work / "profile"),
        "-offline", "-purgecaches", "-ZoteroDebugText"]
    env = dict(os.environ, MOZ_HEADLESS="1", TMP=str(work / "temp"),
        TEMP=str(work / "temp"), TMPDIR=str(work / "temp"))
    started = time.monotonic()
    with (work / (phase + "-stdout.txt")).open("wb") as stdout, \
            (work / (phase + "-stderr.txt")).open("wb") as stderr:
        if os.name == "nt":
            from carr_library.audio.windows_job import JobProcess
            process = JobProcess(args, stdout=stdout, stderr=stderr, env=env)
        else:
            process = subprocess.Popen(args, stdout=stdout, stderr=stderr, env=env,
                start_new_session=True)
        try:
            returncode = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                process.kill()
            else:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=20)
            raise RuntimeError("Native Zotero phase timed out: " + phase) from None
        finally:
            if os.name == "nt":
                process.close()
    failure = work / "native-failure.json"
    if failure.exists():
        raise RuntimeError("Native Zotero failure: " + failure.read_text(encoding="utf-8"))
    assert returncode == 0, (phase, returncode)
    report = read_json(work / ("native-" + phase + ".json"))
    assert report["status"] == "PASS" and report["phase"] == phase
    return {"phase": phase, "exit_code": returncode,
        "elapsed_seconds": round(time.monotonic() - started, 3), "pid": process.pid}


def verify(work, config, launches, executable):
    reports = [read_json(work / ("native-" + phase + ".json"))
        for phase in ("import", "reopen")]
    assert launches[0]["pid"] != launches[1]["pid"], "A genuine application restart is required"
    assert all(report["nonce"] == config["nonce"]
        and report["candidate_sha"] == config["candidate_sha"]
        and report["actual_saved_items"] == 4 for report in reports)
    assert reports[0]["items"] == reports[1]["items"], "Native persisted identities changed"
    assert reports[0]["translators"] == reports[1]["translators"], "Bundled translators changed"
    expected = sorted(config["references"], key=lambda row: row["edition"])
    app = LibraryApp(work / "source-library")
    results = []
    for report in reports:
        for output in report["exports"]:
            path = work / "exports" / output["name"]
            assert digest(path) == output["sha256"] and path.stat().st_size == output["bytes"]
            data = path.read_bytes()
            assert PRIVATE_NOTE.encode() not in data and b"SYNTHETIC_FOREIGN_REFERENCE" not in data
            target = AcademicController(app, app.create_workspace("Received " + output["name"]))
            preview = target.preview(data, output["format"])
            assert len(preview.entries) == 2
            receipt = target.import_selected(preview, (0, 1))
            assert len(receipt.imported_ids) == 2 and not receipt.skipped_indices
            current = AcademicController(LibraryApp(app.root), target.workspace)
            actual = sorted([select_fields(current.get(identity))
                for identity in receipt.imported_ids], key=lambda row: row["edition"])
            assert actual == expected, (output["name"], actual, expected)
            assert all(current.get(identity).edition_id is None
                and current.get(identity).notes == "" for identity in receipt.imported_ids), \
                "Imported bibliographic metadata must not invent an exact local source link"
            results.append({"name": output["name"], "format": output["format"],
                "sha256": digest(path), "exact_metadata": True, "distinct_editions": 2,
                "reopened": True, "private_notes_excluded": True,
                "unverified_source_link_not_invented": True})
    for first in reports[0]["exports"]:
        later = next(value for value in reports[1]["exports"]
            if value["name"] == first["name"].replace("-import.", "-reopen."))
        assert first["sha256"] == later["sha256"], "Native export bytes changed after restart"
    for original in config["originals"]:
        path = work / "originals" / original["name"]
        assert digest(path) == original["sha256"]
        assert digest(app.assets.resolve(original["asset"])) == original["sha256"]
    controller = AcademicController(app, config["workspace"])
    for anchor in config["anchors"]:
        [hit] = app.search(config["workspace"], anchor["query"])
        # A fresh search allocates a fresh result handle. Every source field,
        # including revision, edition, locator, quotation and citation, is exact.
        assert {k: v for k, v in asdict(hit).items() if k != "ref"} == {
            k: v for k, v in anchor["hit"].items() if k != "ref"}
        reference = controller.get(anchor["reference_id"])
        assert reference.edition_id == anchor["edition_id"] and reference.notes == PRIVATE_NOTE
        row = next(item for item in app.evidence(config["workspace"], config["topic"])
            if item.evidence_id == anchor["evidence_id"])
        assert asdict(row.anchor) == anchor["saved_anchor"] and row.note == PRIVATE_NOTE
        assert app.copy(config["workspace"], hit.ref, hit.revision, field="quote") == anchor["query"]
    for name, expected_hash in config["input_hashes"].items():
        assert digest(work / "inputs" / name) == expected_hash
    result = {"schema": "resonance-zotero-qualification/1", "status": "PASS",
        "candidate_sha": config["candidate_sha"], "source_tree": config["source_tree"],
        "nonce": config["nonce"], "zotero_version": reports[0]["zotero_version"],
        "platform": reports[0]["platform"], "executable_sha256": digest(executable),
        "plugin_sha256": digest(work / "plugin" / "bootstrap.js"),
        "driver_sha256": digest(Path(__file__)), "launches": launches,
        "native_process_restarted": True, "native_saved_items": 4,
        "native_export_roundtrips": results, "source_quotations_unchanged": 2,
        "original_assets_unchanged": 2,
        "zotero_bibliographies_generated": len(reports[0]["bibliographies"])
            + len(reports[1]["bibliographies"]),
        "supported_scope": "Actual Zotero 7.0.15 RIS/CSL metadata interchange, two editions, durable restart and source-bound quotation preservation",
        "word_com": "NOT_RUN", "physical_keyboard_nvda": "NOT_RUN",
        "native_egress": "See separate Windows process-firewall receipt; not measured by this driver",
        "personal_profile_access": False}
    write_json(work / "qualification.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zotero", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    executable = args.zotero.resolve(strict=True)
    work = args.work.resolve()
    if work.exists() or work.is_relative_to(APP_ROOT):
        parser.error("--work must be a new directory outside the product source")
    if not 30 <= args.timeout <= 300:
        parser.error("--timeout must be between 30 and 300 seconds")
    config = prepare(work)
    launches = [launch(executable, work, phase, args.timeout) for phase in ("import", "reopen")]
    result = verify(work, config, launches, executable)
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
