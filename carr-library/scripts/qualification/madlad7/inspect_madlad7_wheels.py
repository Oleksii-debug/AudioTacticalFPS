"""Data-only diagnosis of the four exact MADLAD7 wheel-admission inputs.

The existing acquisition and audit implementations remain byte-exact. No target
site is extracted, no wheel code or model is imported, and no model is fetched.
"""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import types
import zipfile

HELPER = ("prepare_madlad7_runtime.py", "bf7ffadff0c2e78d93362eb5f0dd6b956c631dd4",
          44892, "4b826f1832cfdfda09994e463cb44618180f180397c6901ed24a0aab85a3a1d2")
AUDITOR = ("wheel_admission.py", "ac847a4319d2a62d86cfa328c3ef0ff1c9e25245",
           39005, "22a8e878c9f43423d812a4a69b0a3812c3632a3b75ae5d69e4a76bb7fbeccb62")
MAX_REPORT = 4 * 1024**2


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pinned_source(row):
    name, git_sha, size, checksum = row
    path = Path(__file__).resolve(strict=True).with_name(name)
    require(not path.is_symlink() and path.stat().st_nlink == 1, "ordinary pinned source required")
    raw = path.read_bytes()
    require(len(raw) == size and hashlib.sha256(raw).hexdigest() == checksum
            and hashlib.sha1(b"blob " + str(size).encode("ascii") + b"\0" + raw).hexdigest() == git_sha,
            "inspection source identity changed")
    return path, raw


def literal_refusals(raw):
    result = set()
    for node in ast.walk(ast.parse(raw)):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "require" and len(node.args) >= 2
                and isinstance(node.args[1], ast.Constant) and type(node.args[1].value) is str):
            result.add(node.args[1].value)
        if (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)
                and node.exc.args and isinstance(node.exc.args[0], ast.Constant)
                and type(node.exc.args[0].value) is str):
            result.add(node.exc.args[0].value)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    helper_path, helper_raw = pinned_source(HELPER)
    _, auditor_raw = pinned_source(AUDITOR)
    fixed_messages = literal_refusals(helper_raw) | literal_refusals(auditor_raw)
    helper = types.ModuleType("_madlad7_exact_wheel_inspection_runtime")
    helper.__file__ = str(helper_path)
    exec(compile(helper_raw, str(helper_path), "exec"), helper.__dict__)
    root, evidence = args.root.absolute(), args.evidence.absolute()
    helper.plain(root.parent, directory=True)
    helper.plain(evidence, directory=True)
    require(not root.exists() and not root.is_symlink()
            and not evidence.is_relative_to(root) and not root.is_relative_to(evidence),
            "new wheel-only root and external evidence required")
    root.mkdir(mode=0o700)
    report = {"schema": "resonance-madlad7-four-wheel-inspection/1",
        "inspection": "INCOMPLETE", "original_admission": "NOT_REACHED",
        "model_acquisition": "NOT_RUN", "model_import": "NOT_RUN", "inference": "NOT_RUN",
        "extraction": "NOT_RUN", "sources": {"helper": HELPER[1], "auditor": AUDITOR[1]},
        "phase": "host", "active_input": None, "acquired": {}, "wheels": {},
        "error": None}
    def refusal(error):
        message = str(error)
        return {"error_type": type(error).__name__,
                "fixed_source_predicate": message if message in fixed_messages else None,
                "unmatched_exception_text_retained": False}
    def attempt(function):
        try:
            return {"status": "PASS", "value": function()}
        except Exception as error:
            return {"status": "REFUSED", **refusal(error)}
    try:
        report["host"] = helper.host()
        deadline = time.monotonic() + 180
        report["phase"] = "four_pinned_wheel_acquisitions"
        for row in helper.WHEELS:
            report["active_input"] = row["filename"]
            report["acquired"][row["filename"]] = helper.fetch(row, root / row["filename"], deadline)
        python_version = ".".join(map(str, sys.version_info[:3]))
        report["phase"] = "unchanged_audited_wheels"
        original = attempt(lambda: helper.audited_wheels(root, python_version))
        if original["status"] == "PASS":
            api, target, original_audit = original.pop("value")
            original.update(target_files=len(target),
                target_sha256=hashlib.sha256(helper.canonical(target)).hexdigest(),
                dependency_closure=original_audit["dependency_closure"],
                totals=original_audit["totals"])
        report["original_admission"] = original
        # These are read-only localization calls on the same four already pinned
        # archives. No policy is patched and the original refusal remains above.
        api = helper.auditor()
        totals, audits = {"members": 0, "expanded": 0}, []
        for row in helper.WHEELS:
            report["phase"] = "original_archive_and_metadata"
            report["active_input"] = row["filename"]
            path = root / row["filename"]
            with zipfile.ZipFile(path) as archive:
                names = archive.infolist()
                raw_names_equal = all(item.orig_filename == item.filename for item in names)
                name_rows = [{"filename": item.filename, "original_filename": item.orig_filename}
                             for item in names if item.orig_filename != item.filename]
            observed = attempt(lambda: api.audit_archive(path, row, totals))
            if observed["status"] == "PASS":
                value = observed.pop("value")
                audits.append(value)
                files = value["files"]
                observed.update({key: field for key, field in value.items() if key != "files"})
                observed.update(file_count=len(files),
                    expanded_bytes=sum(field["bytes"] for field in files.values()),
                    complete_file_inventory_sha256=hashlib.sha256(helper.canonical(files)).hexdigest())
            observed.update(raw_member_names_equal=raw_names_equal,
                            normalized_member_names=name_rows)
            report["wheels"][row["filename"]] = observed
        report["active_input"] = None
        report["totals"] = totals
        report["geometry"] = {"member_count_pass": totals["members"] <= 16000,
                              "expanded_bytes_pass": totals["expanded"] <= helper.MAX_SITE}
        if len(audits) == len(helper.WHEELS):
            report["phase"] = "original_dependency_closure"
            report["dependency_closure"] = attempt(lambda: helper.closure(audits, python_version))
            report["phase"] = "original_target_map"
            target = attempt(lambda: api.target_map(audits))
            if target["status"] == "PASS":
                value = target.pop("value")
                target.update(file_count=len(value),
                    complete_target_sha256=hashlib.sha256(helper.canonical(value)).hexdigest())
            report["target_map"] = target
        else:
            report["dependency_closure"] = {"status": "NOT_REACHED_ARCHIVE_REFUSED"}
            report["target_map"] = {"status": "NOT_REACHED_ARCHIVE_REFUSED"}
        report["phase"] = "complete"
        report["inspection"] = "COMPLETE"
    except BaseException as error:
        report["error"] = refusal(error)
        raise
    finally:
        report["source_after"] = {row[0]: hashlib.sha256(pinned_source(row)[1]).hexdigest()
                                  for row in (HELPER, AUDITOR)}
        identity = helper.write_new(evidence / "four-wheel-inspection.json", report, limit=MAX_REPORT)
        compact = {"inspection": report["inspection"], "phase": report["phase"],
                   "original_admission": report["original_admission"],
                   "dependency_closure": report.get("dependency_closure"),
                   "report": identity, "model_import": "NOT_RUN", "inference": "NOT_RUN"}
        encoded = json.dumps(compact, ensure_ascii=True, sort_keys=True, allow_nan=False)
        require(len(encoded.encode("ascii")) <= 65536, "compact inspection summary exceeds bound")
        print(encoded, flush=True)


if __name__ == "__main__":
    main()
