"""Recover one exact installed-owner ZIP through local, data-only validators.

The original GitHub artifact, four unchanged MCP fetch response texts and one
lossless JSON serialization of the actual fetch_file structured result are inputs. This adapter never downloads, supplies credentials, invokes materialize,
loads an application/model, runs tests, or creates a reader-workflow result.
"""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import sys
import time
import types

HELPER = {
    "blob": "b19dde8b4611126449350df3c661abc5a5f941cd",
    "bytes": 78137,
    "sha256": "46cd32dc18c790231461327c7c10f2a46a5f5eead0b5a0974b4729a100480b06"
}
METADATA_VALIDATOR = {
    "baseline": {"blob": "246c4d1e4c137d03d727f71650c78af8fdb175b3", "bytes": 3796,
                 "sha256": "526ce4a061354c6378e153d483cdb9d06a56ccac3242f0d0a30de7be2cc2e89e"},
    "derived": {"blob": "da3b287ad71076d2995024509ca4b3e101b62462", "bytes": 5375,
                "sha256": "ed40ace22d0ec476b6b05280fb616a75b0c9def6880d8d7c4e8ea67ea7fccc79"},
}
INPUT_SCHEMA = "resonance-madlad7-v2-direct-local-zip-inputs/2"
RESULT_SCHEMA = "resonance-madlad7-v2-direct-local-original-zip/2"
TRANSPORT = "DIRECT_LOCAL_ORIGINAL_ZIP"
MAX_INPUT = 256 * 1024
API_NAMES = ("run", "jobs", "artifact", "commit", "workflow")


def require(value, message):
    if not value:
        raise RuntimeError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def source_bytes(path, maximum):
    path = Path(path).absolute()
    for item in (path, *path.parents):
        before = item.lstat()
        require(not stat.S_ISLNK(before.st_mode)
                and not getattr(before, "st_file_attributes", 0) & 0x400,
                "A local source path is linked.")
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and 0 < before.st_size <= maximum, "A local source is not a bounded ordinary file.")
    stamp = lambda value: (value.st_dev, value.st_ino, value.st_size,
                           value.st_mtime_ns, value.st_ctime_ns)
    with path.open("rb") as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "A local source changed before reading.")
        raw = stream.read(maximum + 1)
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "A local source changed while reading.")
    require(len(raw) == before.st_size and stamp(path.lstat()) == stamp(before),
            "A local source changed after reading.")
    return path, raw


def pinned_helper(path):
    path, raw = source_bytes(path, HELPER["bytes"])
    require({"blob": git_blob(raw), "bytes": len(raw), "sha256": sha(raw)} == HELPER,
            "The immutable original data helper differs.")
    module = types.ModuleType("_pinned_installed_artifact_data_only")
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module, path, raw


def rest_metadata_validator(helper, helper_raw, original_api_json):
    """Derive exact REST reads and authentic fetch_file workflow representation."""
    text = helper_raw.decode("utf-8", errors="strict")
    nodes = [node for node in ast.parse(text).body
             if isinstance(node, ast.FunctionDef) and node.name == "execution_metadata"]
    require(len(nodes) == 1, "The original metadata validator definition is ambiguous.")
    node = nodes[0]
    original = "".join(text.splitlines(keepends=True)[node.lineno - 1:node.end_lineno])
    original_raw = original.encode("utf-8")
    require({"blob": git_blob(original_raw), **helper.identity(original_raw)} ==
                METADATA_VALIDATOR["baseline"], "The complete original metadata validator differs.")
    transforms = (('"/git/commits/" + actual["qualifier"]', '"/commits/" + actual["qualifier"] + "?per_page=1"'),
     ('commit["tree"]["sha"]', 'commit["commit"]["tree"]["sha"]'),
     ('"artifact": "/actions/artifacts/" + str(artifact["id"]),',
      '"artifact": "/actions/runs/" + str(actual["run_id"]) + "/artifacts?per_page=100",'),
     ('    run, jobs, found, commit, workflow = (values[key] for key in paths)\n',
      '    run, jobs, artifact_collection, commit, workflow = (values[key] for key in paths)\n'
      '    require(type(artifact_collection) is dict\n'
      '            and integer(artifact_collection.get("total_count"), 1, 100)\n'
      '            and type(artifact_collection.get("artifacts")) is list\n'
      '            and len(artifact_collection["artifacts"]) == artifact_collection["total_count"]\n'
      '            and all(type(item) is dict and integer(item.get("id"), 1, 2**53 - 1)\n'
      '                    for item in artifact_collection["artifacts"])\n'
      '            and len({item["id"] for item in artifact_collection["artifacts"]}) ==\n'
      '                artifact_collection["total_count"],\n'
      '            "The complete run-artifacts collection is missing, partial or ambiguous.")\n'
      '    matching = [item for item in artifact_collection["artifacts"] if item["id"] == artifact["id"]]\n'
      '    require(len(matching) == 1, "The admitted artifact is not unique in the complete run collection.")\n'
      '    found = matching[0]\n'),
     ('    return {"metadata_originals": observed,\n',
      '    return {"metadata_originals": observed,\n'
      '            "artifact_metadata_selection": {\n'
      '                "representation": "UNCHANGED_FULL_RUN_ARTIFACTS_COLLECTION",\n'
      '                "path": paths["artifact"], "total_count": artifact_collection["total_count"],\n'
      '                "selected_artifact_id": found["id"], "matching_count": len(matching)},\n'),
     ('    require(workflow["type"] == "file" and workflow["path"] == WORKFLOW\n'
      '            and workflow["sha"] == producer["workflow_blob"] and workflow["encoding"] == "base64",\n'
      '            "The installed producer workflow is not in the admitted commit.")\n',
      '    require(type(workflow) is dict and set(workflow) ==\n'
      '                {"content", "encoding", "sha", "display_url", "display_title"}\n'
      '            and workflow["display_url"] == "https://github.com/" + REPOSITORY\n'
      '                + "/blob/" + actual["qualifier"] + "/" + WORKFLOW\n'
      '            and workflow["display_title"] == WORKFLOW.rsplit("/", 1)[-1]\n'
      '            and workflow["sha"] == producer["workflow_blob"]\n'
      '            and workflow["encoding"] == "base64" and type(workflow["content"]) is str,\n'
      '            "The complete actual fetch_file response does not bind the immutable workflow.")\n'))
    derived = original
    for before, after in transforms:
        require(derived.count(before) == 1 and after not in derived,
                "A metadata source transform is not exact and unique.")
        derived = derived.replace(before, after)
    inverse = derived
    for before, after in reversed(transforms):
        require(inverse.count(after) == 1, "A metadata source inverse is not unique.")
        inverse = inverse.replace(after, before)
    require(inverse == original, "A metadata change escaped the six declared regions.")
    raw = derived.encode("utf-8")
    require({"blob": git_blob(raw), **helper.identity(raw)} == METADATA_VALIDATOR["derived"],
            "The complete derived metadata validator differs.")
    namespace = dict(helper.execution_metadata.__globals__)
    namespace["api_json"] = original_api_json
    exec(compile(raw, "<exact-REST-and-collection-metadata-validator>", "exec"), namespace)
    return namespace["execution_metadata"], raw


def public_input_manifest(helper, value, authority):
    require(type(value) is dict and set(value) == {"schema", "authority", "download", "api"}
            and value["schema"] == INPUT_SCHEMA, "The local input provenance is incomplete.")
    require(helper.row(value["authority"], maximum=MAX_INPUT) == value["authority"],
            "The exact original authority byte identity differs.")
    download = value["download"]
    fields = {"tool", "repo_full_name", "artifact_id", "file_id", "file_name", "mime_type"}
    require(type(download) is dict and set(download) == fields
            and download["tool"] == "mcp__codex_apps__github_download_workflow_artifact"
            and download["repo_full_name"] == helper.REPOSITORY
            and type(download["artifact_id"]) is int
            and download["artifact_id"] == authority["artifact"]["id"]
            and type(download["file_id"]) is str and 0 < len(download["file_id"]) <= 512
            and all(ord(c) >= 32 and ord(c) != 127 for c in download["file_id"])
            and type(download["file_name"]) is str and "/" not in download["file_name"]
            and "\\" not in download["file_name"]
            and download["file_name"].lower().endswith(".zip")
            and download["mime_type"] in ("application/zip", "application/octet-stream"),
            "The local original ZIP has no exact safe MCP download provenance.")
    helper.relative(download["file_name"])
    require(type(value["api"]) is dict and set(value["api"]) == set(API_NAMES),
            "All five actually retrieved API documents are required.")
    actual, artifact = authority["actual"], authority["artifact"]
    paths = {
        "run": "/actions/runs/" + str(actual["run_id"]),
        "jobs": "/actions/runs/" + str(actual["run_id"]) + "/jobs?per_page=100",
        "artifact": "/actions/runs/" + str(actual["run_id"]) + "/artifacts?per_page=100",
        # Complete returned page for commit identity, not all changed-file patches.
        "commit": "/commits/" + actual["qualifier"] + "?per_page=1",
        "workflow": "/contents/" + helper.WORKFLOW + "?ref=" + actual["qualifier"],
    }
    for name, request_path in paths.items():
        item = value["api"][name]
        if name == "workflow":
            require(type(item) is dict and set(item) ==
                        {"path", "bytes", "sha256", "tool", "arguments", "representation"}
                    and item["path"] == "api/workflow.json"
                    and item["tool"] == "mcp__codex_apps__github_fetch_file"
                    and item["arguments"] == {"repository_full_name": helper.REPOSITORY,
                        "path": helper.WORKFLOW, "ref": actual["qualifier"], "encoding": "base64"}
                    and item["representation"] == "LOSSLESS_MCP_FETCH_FILE_STRUCTURED_CONTENT_JSON",
                    "The original workflow connector object has another request or representation.")
        else:
            require(type(item) is dict and set(item) ==
                        {"path", "bytes", "sha256", "tool", "requested_url", "representation"}
                    and item["path"] == "api/" + name + ".json"
                    and item["tool"] == "mcp__codex_apps__github_fetch"
                    and item["requested_url"] == helper.API + request_path
                    and item["representation"] == "UNCHANGED_MCP_RESPONSE_TEXT",
                    "An original API document has another request or representation.")
        helper.row(item, maximum=1024**2)
        require(item["bytes"] > 0, "An original API document is empty.")
    return paths


def copy_original(helper, source, destination, expected, deadline):
    before = helper.file_identity(source, maximum=helper.MAX_DOWNLOAD, deadline=deadline)
    require(before == expected, "The downloaded whole original ZIP does not match its actual authority.")
    stamp = helper.stamp(helper.ordinary(source))
    count, digest = 0, hashlib.sha256()
    with Path(source).open("rb") as incoming, Path(destination).open("xb") as outgoing:
        require(helper.stamp(os.fstat(incoming.fileno())) == stamp, "The original ZIP changed before copying.")
        while block := incoming.read(1024**2):
            count += len(block)
            require(count <= expected["bytes"], "The original ZIP grew during copying.")
            require(outgoing.write(block) == len(block), "The unchanged ZIP copy was incomplete.")
            digest.update(block)
            helper.remaining(deadline)
        outgoing.flush()
        require(helper.stamp(os.fstat(incoming.fileno())) == stamp, "The original ZIP changed during copying.")
    require(helper.stamp(helper.ordinary(source)) == stamp
            and {"bytes": count, "sha256": digest.hexdigest()} == expected
            and helper.file_identity(destination, maximum=helper.MAX_DOWNLOAD, deadline=deadline) == expected,
            "The complete original ZIP copy differs.")


def recover(authority_path, manifest_path, archive_path, helper_path, work, *, seconds=600):
    require(sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 12),
            "This separate local data adapter requires the declared CPython3.12 host.")
    require(type(seconds) is int and 1 <= seconds <= 600, "The local data deadline must be finite.")
    deadline = time.monotonic() + seconds
    helper, helper_path, helper_raw = pinned_helper(helper_path)
    adapter_path, adapter_raw = source_bytes(__file__, 128 * 1024)
    authority_path, authority_raw = source_bytes(authority_path, MAX_INPUT)
    manifest_path, manifest_raw = source_bytes(manifest_path, MAX_INPUT)
    authority = helper.admitted_authority(helper.decode(authority_raw))
    inputs = helper.decode(manifest_raw)
    api_paths = public_input_manifest(helper, inputs, authority)
    require(helper.identity(authority_raw) == inputs["authority"],
            "The exact original authority document differs from local input provenance.")
    archive_path = Path(archive_path).absolute()
    helper.ordinary(archive_path)
    work = Path(work).absolute()
    helper.ordinary(work.parent, directory=True)
    require(not os.path.lexists(work), "The local recovery output directory must be new.")
    expected_archive = helper.row(authority["artifact"], maximum=helper.MAX_DOWNLOAD)
    require(shutil.disk_usage(work.parent).free >=
                expected_archive["bytes"] + helper.MAX_EXPANDED + 64 * 1024**2,
            "Insufficient local space for the unchanged original ZIP and bounded originals.")
    source_inputs = {
        "adapter": (adapter_path, helper.identity(adapter_raw)),
        "helper": (helper_path, helper.identity(helper_raw)),
        "authority": (authority_path, helper.identity(authority_raw)),
        "input_manifest": (manifest_path, helper.identity(manifest_raw)),
    }
    api_raw = {}
    for name in API_NAMES:
        item = inputs["api"][name]
        path = manifest_path.parent.joinpath(*PurePosixPath(item["path"]).parts)
        api_raw[name] = helper.read_exact(path, item, deadline=deadline)
        source_inputs["api_" + name] = (path, helper.identity(api_raw[name]))
    work.mkdir(mode=0o700)
    evidence, metadata, source_dir = work / "evidence", work / "api", work / "recovery-source"
    evidence.mkdir(); metadata.mkdir(); source_dir.mkdir()
    helper.write_new(work / "authority.json", authority_raw)
    helper.write_new(work / "input-provenance.json", manifest_raw)
    helper.write_new(source_dir / "installed_owner_artifact.py", helper_raw)
    helper.write_new(source_dir / "recover_installed_owner_zip.py", adapter_raw)
    archive = work / "Resonance-MADLAD7-V2-Qualification.zip"
    phase = "original_execution_documents"
    try:
        requested = []
        by_path = {path: name for name, path in api_paths.items()}

        def original_api_json(path, *, opener, token, deadline):
            # Four exact fetch texts and the unmodified fetch_file object; no REST envelope is simulated.
            require(opener is None and token is None and path in by_path and path not in requested,
                    "The offline metadata validator requested an unbound or repeated document.")
            helper.remaining(deadline)
            requested.append(path)
            raw = api_raw[by_path[path]]
            require(len(raw) <= 1024**2, "An exact API original exceeds its existing bound.")
            value = helper.decode(raw)
            require(type(value) is dict, "An exact API original is not an object.")
            return value, raw

        # Run/job/artifact/commit predicates remain exact apart from the declared
        # REST paths/tree view and complete-list selection. Workflow membership uses
        # the authentic fetch_file immutable URL, SHA and complete base64 source.
        # All four response texts and the full structured object are retained.
        original_metadata_validator, metadata_validator_raw = rest_metadata_validator(
            helper, helper_raw, original_api_json)
        helper.write_new(source_dir / "execution_metadata_rest.py", metadata_validator_raw)
        observations = original_metadata_validator(
            authority, opener=None, token=None, deadline=deadline, output=metadata)
        require(requested == list(api_paths.values()), "The full five original documents were not consumed once.")
        phase = "complete_original_archive"
        copy_original(helper, archive_path, archive, expected_archive, deadline)
        phase = "complete_original_members"
        files, encodings, receipts = helper.extract_originals(archive, evidence, deadline=deadline)
        phase = "source_and_installed_core_receipts"
        helper.source_receipts(authority, files, receipts, evidence, deadline=deadline)
        helper.core_receipts(authority, receipts)
        phase = "complete_original_nested_kit"
        kit, guide, kit_receipts = helper.validate_kit(
            evidence / helper.KIT_MEMBER, receipts["kit-build.json"],
            qualifier=authority["actual"]["qualifier"], work=work, deadline=deadline)
        require(helper.row(kit) == files[helper.KIT_MEMBER], "The unchanged nested kit differs from its outer member.")
        phase = "complete_native_receipts"
        technical = helper.native_receipts(authority, files, receipts)
        phase = "whole_original_after_identity"
        actual_files = {}
        for path in sorted(evidence.rglob("*")):
            helper.ordinary(path, directory=path.is_dir())
            if path.is_dir():
                continue
            name = path.relative_to(evidence).as_posix()
            require(name in files, "An unexplained evidence output appeared.")
            actual_files[name] = helper.file_identity(path, maximum=helper.MAX_MEMBER, deadline=deadline)
        require(actual_files == files, "A complete original evidence file changed.")
        require(helper.file_identity(archive, maximum=helper.MAX_DOWNLOAD, deadline=deadline) == expected_archive
                and helper.file_identity(archive_path, maximum=helper.MAX_DOWNLOAD, deadline=deadline) == expected_archive,
                "An unchanged original outer ZIP changed.")
        require(helper.file_identity(Path(kit["path"]), maximum=helper.MAX_MEMBER, deadline=deadline) == helper.row(kit)
                and helper.file_identity(Path(guide["path"]), maximum=helper.MAX_RECEIPT, deadline=deadline) == helper.row(guide),
                "The unchanged original kit or guide changed.")
        for path, expected in source_inputs.values():
            require(helper.file_identity(path, maximum=1024**2, deadline=deadline) == expected,
                    "A local input or exact validator source changed.")
        require(helper.file_identity(source_dir / "installed_owner_artifact.py",
                                     maximum=helper.MAX_RECEIPT, deadline=deadline) == helper.identity(helper_raw)
                and helper.file_identity(source_dir / "recover_installed_owner_zip.py",
                                        maximum=helper.MAX_RECEIPT, deadline=deadline) == helper.identity(adapter_raw),
                "A retained local recovery source changed.")
        for name in API_NAMES:
            require(helper.file_identity(metadata / (name + ".json"),
                                         maximum=1024**2, deadline=deadline) ==
                    helper.identity(api_raw[name]), "A retained original API document changed.")
        require(helper.file_identity(work / "authority.json", maximum=MAX_INPUT, deadline=deadline) ==
                    helper.identity(authority_raw)
                and helper.file_identity(work / "input-provenance.json", maximum=MAX_INPUT, deadline=deadline) ==
                    helper.identity(manifest_raw), "A retained local authority or provenance document changed.")
        require(helper.file_identity(source_dir / "execution_metadata_rest.py",
                                     maximum=helper.MAX_RECEIPT, deadline=deadline) ==
                    helper.identity(metadata_validator_raw), "The retained derived metadata validator changed.")
        result = {
            "schema": RESULT_SCHEMA, "status": "DATA_ONLY_VERIFIED", "transport": TRANSPORT,
            "authority": authority,
            "local_host": {"python": sys.version, "version_info": list(sys.version_info[:3]),
                           "executable": sys.executable, "platform": sys.platform,
                           "scope": "LOCAL_DATA_RECOVERY_ONLY_NOT_INSTALLED_RUNTIME"},
            "validator_source": HELPER,
            "metadata_validator_source": METADATA_VALIDATOR,
            "adapter_source": {"blob": git_blob(adapter_raw), **helper.identity(adapter_raw)},
            "api_document_source": "UNCHANGED_MCP_FETCH_TEXT_AND_LOSSLESS_FETCH_FILE_OBJECT",
            "api": observations,
            "input_provenance": inputs,
            "local_inputs": {
                "authority": {"path": "authority.json", **helper.identity(authority_raw)},
                "manifest": {"path": "input-provenance.json", **helper.identity(manifest_raw)}},
            "original_archive": {"path": str(archive), **expected_archive},
            "evidence": str(evidence), "kit": kit, "guide": guide,
            "files": {name: {**row, "encoding": encodings[name]} for name, row in files.items()},
            "file_count": len(files), "original_bytes": sum(row["bytes"] for row in files.values()),
            "technical_originals": technical,
            "complete_local_after_identity": True,
            "whole_original_archive_preserved": True,
            "all_original_members_and_crc_verified": True,
            "all_original_text_bytes_preserved": True,
            "sole_binary_member": helper.KIT_MEMBER,
            "producer_windows_paths_resolved": False,
            "archive_recompressed": False,
            "binary_payload_emitted_as_text": False,
            "materialize_entrypoint_called": False,
            "network_or_token_entrypoint_called": False,
            "reader_workflow_executed_by_adapter": False,
            "reader_transport_tests_executed": False,
            "reader_chunk_or_job_metadata_manufactured": False,
            "application_model_native_or_source_tests_executed": False,
            "model_payload_acquired_or_copied": False,
            "publication_performed": False,
            "linguistic_acceptance": "SEPARATE_AUTHORITY_REQUIRED",
        }
        raw = helper.encoded(result) + b"\n"
        require(len(raw) <= helper.MAX_RECEIPT, "The full local recovery receipt exceeds its existing bound.")
        receipt_path = work / "direct-local-materialization.json"
        helper.write_new(receipt_path, raw)
        helper.remaining(deadline)
        return {"status": result["status"], "transport": TRANSPORT,
                "receipt_file": {"path": str(receipt_path), **helper.identity(raw)}}
    except BaseException as primary:
        try:
            failure = {"schema": RESULT_SCHEMA, "status": "FAILED", "transport": TRANSPORT,
                       "phase": phase, "error_type": type(primary).__name__, "authority": authority,
                       "materialize_entrypoint_called": False, "model_or_native_execution": "NOT_RUN"}
            helper.write_new(work / "direct-local-materialization-failure.json",
                             helper.encoded(failure) + b"\n")
        except BaseException as secondary:
            primary.add_note("Local failure preservation also failed: " + type(secondary).__name__)
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--authority", required=True)
    parser.add_argument("--api-manifest", required=True)
    parser.add_argument("--archive", required=True)
    parser.add_argument("--helper", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--seconds", type=int, default=600)
    args = parser.parse_args()
    result = recover(args.authority, args.api_manifest, args.archive, args.helper,
                     args.work, seconds=args.seconds)
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))


if __name__ == "__main__":
    main()
