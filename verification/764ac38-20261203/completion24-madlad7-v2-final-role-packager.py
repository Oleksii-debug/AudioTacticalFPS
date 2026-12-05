#!/usr/bin/env python3
"""Package seven complete installed evidence roles; never issue acceptance.

Offline data-only. Requires genuine successful admitted originals, complete
current audits, independent review identities and guarded private3 originals.
All original bodies remain full raw UTF8 strings or full base64 byte strings.
"""
from __future__ import annotations
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys


def require(condition, message):
    if not condition:
        raise ValueError(message)


def identity(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()}


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key.")
        result[key] = value
    return result


def bad_constant(value):
    raise ValueError("Nonfinite JSON constant.")


def parsed(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=bad_constant)


def relative(value):
    require(type(value) is str and value and "\\" not in value and ":" not in value
            and not any(ord(c) < 32 for c in value), "Ordinary relative input path required.")
    p = PurePosixPath(value)
    require(not p.is_absolute() and p.as_posix() == value
            and all(x not in ("", ".", "..") for x in p.parts), "Noncanonical input path.")
    return value


def ordinary(path, directory=False):
    path = Path(os.path.abspath(path))
    current = path
    while True:
        info = current.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Linked or reparse input refused.")
        if current.parent == current:
            break
        current = current.parent
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
            "Ordinary directory or singly linked file required.")
    return info


def stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def exact_row(value, *, path=True, maximum=None):
    fields = {"path", "bytes", "sha256", "git_blob"} if path else {"bytes", "sha256", "git_blob"}
    require(type(value) is dict and set(value) == fields, "Exact complete byte identity required.")
    require(type(value["bytes"]) is int and 0 <= value["bytes"] <= (maximum or MAX_CONTROL)
            and type(value["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", value["sha256"])
            and type(value["git_blob"]) is str and re.fullmatch("[0-9a-f]{40}", value["git_blob"]),
            "Finite complete byte identity required.")
    if path:
        relative(value["path"])
    return value


def raw_file(path, maximum):
    before = ordinary(path)
    require(before.st_size <= maximum, "Input exceeds its complete-file bound.")
    with Path(path).open("rb") as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "Input changed while opening.")
        raw = stream.read(maximum + 1)
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "Input changed while reading.")
    require(len(raw) == before.st_size and stamp(ordinary(path)) == stamp(before), "Input changed during read.")
    return raw, stamp(before)


def hash_large(path, expected, maximum):
    require(type(expected) is dict and set(expected) == {"bytes", "sha256"}
            and type(expected["bytes"]) is int and 0 < expected["bytes"] <= maximum,
            "Exact archive identity required.")
    before = ordinary(path)
    require(before.st_size == expected["bytes"], "Whole original archive size differs.")
    sha = hashlib.sha256()
    git = hashlib.sha1(b"blob " + str(before.st_size).encode("ascii") + b"\0")
    count = 0
    with Path(path).open("rb") as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "Archive changed while opening.")
        for block in iter(lambda: stream.read(MIB), b""):
            count += len(block)
            require(count <= maximum, "Archive exceeded its fixed bound.")
            sha.update(block)
            git.update(block)
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "Archive changed while hashing.")
    require(stamp(ordinary(path)) == stamp(before) and count == expected["bytes"]
            and sha.hexdigest() == expected["sha256"], "Whole original archive changed.")
    return {"bytes": count, "sha256": sha.hexdigest(), "git_blob": git.hexdigest()}, stamp(before)


class Inputs:
    def __init__(self, roots):
        self.roots = {key: Path(os.path.abspath(value)) for key, value in roots.items()}
        for root in self.roots.values():
            ordinary(root, True)
        self.cache = {}
        self.stamps = {}
        self.total = 0

    def read(self, origin, name, expected=None, maximum=None):
        key = origin, relative(name)
        maximum = maximum or MAX_CONTROL
        if key not in self.cache:
            raw, before = raw_file(self.roots[origin] / name, maximum)
            self.total += len(raw)
            require(self.total <= MAX_TOTAL_INPUT, "Complete selected inputs exceed the fixed total bound.")
            self.cache[key], self.stamps[key] = raw, before
        raw = self.cache[key]
        require(len(raw) <= maximum, "Cached input exceeds this caller's bound.")
        if expected is not None:
            observed = identity(raw)
            require(all(observed[key] == value for key, value in expected.items()), "Complete input identity differs.")
        return raw

    def pinned(self, origin, row, maximum=None):
        exact_row(row, maximum=maximum)
        return self.read(origin, row["path"], {k: row[k] for k in ("bytes", "sha256", "git_blob")}, maximum)

    def member(self, origin, name):
        raw = self.cache[(origin, name)]
        try:
            content = raw.decode("utf-8")
            require(content.encode("utf-8") == raw, "UTF8 did not round trip.")
            representation = "utf-8"
        except UnicodeDecodeError:
            content, representation = base64.b64encode(raw).decode("ascii"), "base64"
        result = {"origin": origin, "path": name, **identity(raw),
                  "representation": representation, "content": content}
        require(decode_member(result) == raw, "Envelope member differs from full input.")
        return result

    def verify_after(self):
        before, after = {}, {}
        for (origin, name), raw in sorted(self.cache.items()):
            path = self.roots[origin] / name
            current, current_stamp = raw_file(path, len(raw))
            require(current == raw and current_stamp == self.stamps[(origin, name)], "A complete input changed.")
            key = origin + ":" + name
            before[key], after[key] = identity(raw), identity(current)
        return before, after


def decode_member(member):
    require(member["representation"] in ("utf-8", "base64"), "Unknown raw representation.")
    raw = member["content"].encode("utf-8") if member["representation"] == "utf-8" else base64.b64decode(member["content"], validate=True)
    require(identity(raw) == {k: member[k] for k in ("bytes", "sha256", "git_blob")}, "Envelope byte identity differs.")
    return raw


def serialized_role(role, actual, archive, members):
    require(role in ROLE_SPECS and len({(x["origin"], x["path"]) for x in members}) == len(members),
            "Exact distinct role members required.")
    value = {"schema": "resonance-complete-installed-evidence-role/1", "role": role,
             "actual_authority": actual, "source_archive_identity": archive, "members": members}
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    require(0 < len(raw) <= MAX_ROLE, "Complete serialized role exceeds 8MiB; no data may be dropped.")
    decoded = parsed(raw)
    require(decoded == value and [decode_member(x) for x in decoded["members"]] == [decode_member(x) for x in members],
            "Serialized role did not preserve every complete member.")
    return raw

MIB = 1024 ** 2
MAX_ROLE = 8 * MIB
MAX_CONTROL = 16 * MIB
MAX_TOTAL_INPUT = 128 * MIB
REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
APP = "016373a0dbb7270d5f2da8ba45112a91b4d784fa"
APP_TREE = "a3f2de3c828f153484be9fb28efb37d6c1051203"
WHEEL_SHA256 = "24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46"
PLAN_BLOB = "1e29e1770ed806ad900863e2282f1abdd1571d26"
FINAL_HELPER_BLOB = "eeb50fc038afc2453c7aa600321793c43a7fffe1"
COVERAGE = dict(short_cases=64, directions=["en-to-uk", "uk-to-en"], note_sources=2,
    long_sources=2, source_parts=464, export_files=14, provider_posts=93,
    retained_wire=94, native_generation_calls=328, native_scoring_calls=2624)
AUDIT_OUTPUTS = ("recovery-provenance.json", "native-replay.json",
    "export-reconstruction.json", "runtime-ownership.json")
PUBLICATION_KEYS = ("receipt", "release", "assets", "semantic", "ready", "manifest", "source_admission")

SOURCE_PINS = {'helper': {'file': 'installed_owner_artifact.py',
            'blob': 'b19dde8b4611126449350df3c661abc5a5f941cd',
            'bytes': 78137,
            'sha256': '46cd32dc18c790231461327c7c10f2a46a5f5eead0b5a0974b4729a100480b06'},
 'adapter': {'file': 'recover_installed_owner_zip.py',
             'blob': 'bf029fcf931c27aa4d8052f4623d909268d1dc2b',
             'bytes': 23094,
             'sha256': '743bc24757639efc9db2468716321c7ccb800d69d4be2040abcb32a3cbba7b59'},
 'bridge': {'file': 'restore_installed_originals.js',
            'blob': '3cee54610fe6ccb68c508e72b53c09e6016f6d55',
            'bytes': 15165,
            'sha256': '69520106ef7a13d4a2b04f8cb202b3c8c3dab537d94a87deddd4fb0125d619b3'},
 'metadata': {'file': 'execution_metadata_page1.py',
              'blob': '1b97fc020acf4a85b942d4a17ac6e4e713cf41ed',
              'bytes': 5031,
              'sha256': '3f092582826059a1256b799e880f704ea2d4b7c5998aef33bf3cdb23da56d2bb'},
 'audit': {'file': 'installed_data_audit.json',
           'blob': 'f2a0d0c60b376a0845aad9dc3ecf1aeaaa82eae4',
           'bytes': 81825,
           'sha256': 'a0821e99c185e88f6ed31a904888458e5671e357d05a2fee7539c9858cb45684'},
 'geometry': {'file': 'frozen-request-geometry.json',
              'blob': '87c51b0af5e7844f04bd6a0d5db1714125b2b763',
              'bytes': 226434,
              'sha256': '5c2ec4dc58b32badf31847969f356f09bd65febc6eb73ef38281db52b2e77e56'},
 'corpus': {'file': 'res09_quality_cases.py',
            'blob': '38e65befbed5872258cb8a0da12fa882f98d9a25',
            'bytes': 13346,
            'sha256': '701c2ff0d0eb6376acd4a3d79c873d80df9befe9bde024bce8ca977d93a858fd'},
 'hash': {'file': 'sha256_source.js',
          'blob': 'a46ce1eb621bf9b576ccf80b27737636bbe4a4b4',
          'bytes': 2165,
          'sha256': '062f98c937f6c663d1e8a9f4292be7f1bade9b3c920b2c8534bbc6cdbf084ba9'},
 'invoker': {'file': 'invoke_installed_integrity.js',
             'blob': '901407abc11a955c230fcc06fb0282d90620937b',
             'bytes': 11334,
             'sha256': '2a0d11506d80f2d6fcc6d6c0614ad6ee654939e5d0ae9c8751b76a34e0fed772'}}

ROLE_SPECS = {'full64_source_output': {'final_path': 'carr-library/packaging/final-setup-evidence/translation/full64-source-output.json',
                          'originals': ['native/run/all64-review.json',
                                        'native/run/matrix/quality-review-en-uk.json',
                                        'native/run/matrix/quality-review-uk-en.json',
                                        'native/run/matrix/en-uk/structured-translation.json',
                                        'native/run/matrix/uk-en/structured-translation.json'],
                          'audits': []},
 'both_long_source_output': {'final_path': 'carr-library/packaging/final-setup-evidence/translation/both-long-source-output.json',
                             'originals': ['native/run/matrix/en-uk/bilingual.txt',
                                           'native/run/matrix/uk-en/bilingual.txt',
                                           'native/run/matrix/en-uk/structured-translation.json',
                                           'native/run/matrix/uk-en/structured-translation.json'],
                             'audits': ['export-reconstruction.json']},
 'all14_exports': {'final_path': 'carr-library/packaging/final-setup-evidence/translation/all14-exports.json',
                   'originals': ['native/run/matrix/en-uk/original.txt',
                                 'native/run/matrix/en-uk/translated.txt',
                                 'native/run/matrix/en-uk/bilingual.txt',
                                 'native/run/matrix/en-uk/translation.narration.json',
                                 'native/run/matrix/en-uk/structured-translation.json',
                                 'native/run/matrix/en-uk/structured-bilingual.html',
                                 'native/run/matrix/en-uk/translation-provenance.json',
                                 'native/run/matrix/uk-en/original.txt',
                                 'native/run/matrix/uk-en/translated.txt',
                                 'native/run/matrix/uk-en/bilingual.txt',
                                 'native/run/matrix/uk-en/translation.narration.json',
                                 'native/run/matrix/uk-en/structured-translation.json',
                                 'native/run/matrix/uk-en/structured-bilingual.html',
                                 'native/run/matrix/uk-en/translation-provenance.json'],
                   'audits': []},
 'actual_wire_and_runtime': {'final_path': 'carr-library/packaging/final-setup-evidence/translation/actual-wire-and-runtime.json',
                             'originals': ['source/source-contracts.json'],
                             'audits': ['authority-original.json',
                                        'local-recovery-receipt-original.json',
                                        'recovery-provenance.json',
                                        'native-replay.json',
                                        'runtime-ownership.json',
                                        'integrity-invocation.json']},
 'review_en_to_uk': {'final_path': 'carr-library/packaging/final-setup-evidence/translation/review-en-to-uk.json',
                     'originals': ['native/run/matrix/quality-review-en-uk.json',
                                   'native/run/matrix/en-uk/structured-translation.json'],
                     'audits': []},
 'review_uk_to_en': {'final_path': 'carr-library/packaging/final-setup-evidence/translation/review-uk-to-en.json',
                     'originals': ['native/run/matrix/quality-review-uk-en.json',
                                   'native/run/matrix/uk-en/structured-translation.json'],
                     'audits': []},
 'private_publication': {'final_path': 'carr-library/packaging/final-setup-evidence/translation/private-publication.json',
                         'originals': [],
                         'audits': []}}


def short_identity(pin):
    return {key: pin[key] for key in ("bytes", "sha256")} | {"git_blob": pin["blob"]}


def old_row_identity(row):
    require(type(row) is dict and set(row) == {"blob", "bytes", "sha256"},
            "Existing complete review identity required.")
    value = {"git_blob": row["blob"], "bytes": row["bytes"], "sha256": row["sha256"]}
    exact_row(value, path=False)
    return value


def admitted_authority(authority):
    require(type(authority) is dict and set(authority) == {"schema", "repository", "actual", "artifact", "producer"}
            and authority["schema"] == "resonance-madlad7-v2-installed-owner-artifact-authority/1"
            and authority["repository"] == REPOSITORY, "Current installed authority required.")
    actual, artifact, producer = authority["actual"], authority["artifact"], authority["producer"]
    require(type(actual) is dict and set(actual) == {"qualifier", "tree", "run_id", "job_id", "attempt"}
            and all(type(actual[k]) is str and re.fullmatch("[0-9a-f]{40}", actual[k]) for k in ("qualifier", "tree"))
            and all(type(actual[k]) is int and actual[k] > 0 for k in ("run_id", "job_id"))
            and type(actual["attempt"]) is int and actual["attempt"] == 1, "Actual installed run identity required.")
    require(type(artifact) is dict and set(artifact) == {"id", "name", "bytes", "sha256"}
            and type(artifact["id"]) is int and artifact["id"] > 0
            and type(artifact["bytes"]) is int and 0 < artifact["bytes"] <= 512 * MIB
            and type(artifact["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", artifact["sha256"])
            and artifact["name"] == "madlad7-v2-installed-owner-evidence-" + str(actual["run_id"]),
            "Exact genuine installed artifact identity required.")
    require(type(producer) is dict and set(producer) == {"workflow_path", "workflow_blob"}
            and producer["workflow_path"] == ".github/workflows/resonance-madlad7-v2-installed-owner.yml"
            and re.fullmatch("[0-9a-f]{40}", producer["workflow_blob"]), "Exact current producer required.")
    return authority


def control_inputs(inputs, contract):
    require(type(contract) is dict and set(contract) ==
            {"schema", "authority", "recovery_receipt", "integrity_invocation", "reviews", "publication"}
            and contract["schema"] == "resonance-installed-seven-role-inputs/1", "Exact seven-role input contract required.")
    require(contract["authority"]["path"] == "authority.json"
            and contract["recovery_receipt"]["path"] == "direct-local-materialization.json"
            and contract["integrity_invocation"]["path"] == "integrity-invocation.json",
            "Use the exact existing producer control files.")
    require(type(contract["reviews"]) is dict and set(contract["reviews"]) == {"root", "product", "integrity"},
            "Complete existing independent review rows required.")
    pub = contract["publication"]
    require(type(pub) is dict and set(pub) == set(PUBLICATION_KEYS) | {"additional"}
            and type(pub["additional"]) is list and len(pub["additional"]) <= 64,
            "Exact complete private-publication inputs required.")
    require(pub["receipt"]["path"] == "private-owner.json"
            and pub["semantic"]["path"] == "installed-semantic-acceptance-original.json"
            and pub["ready"]["path"] == "ready.json" and pub["manifest"]["path"] == "owner-manifest.json"
            and pub["source_admission"]["path"] == "source-admission.json", "Original private3 producer paths required.")
    publication_rows = [pub[key] for key in PUBLICATION_KEYS] + pub["additional"]
    require(len({relative(row["path"]).casefold() for row in publication_rows}) == len(publication_rows),
            "Private original paths must be distinct.")
    observed_publication_files = set()
    for path in inputs.roots["publication"].rglob("*"):
        ordinary(path, path.is_dir())
        if path.is_file():
            observed_publication_files.add(path.relative_to(inputs.roots["publication"]).as_posix())
    require(observed_publication_files == {row["path"] for row in publication_rows}
            and "inventory.json" in observed_publication_files,
            "Declare every complete private3 original and both full readbacks; no file may be omitted.")
    authority_raw = inputs.pinned("work", contract["authority"], 256 * 1024)
    recovery_raw = inputs.pinned("work", contract["recovery_receipt"])
    invocation_raw = inputs.pinned("audit", contract["integrity_invocation"])
    for row in contract["reviews"].values():
        inputs.pinned("review", row)
    for row in publication_rows:
        inputs.pinned("publication", row)
    return admitted_authority(parsed(authority_raw)), parsed(recovery_raw), parsed(invocation_raw), publication_rows


def admit_recovery_and_audits(inputs, contract, authority, recovery, invocation):
    require(recovery["schema"] == "resonance-madlad7-v2-direct-local-original-zip/1"
            and recovery["status"] == "DATA_ONLY_VERIFIED" and recovery["transport"] == "DIRECT_LOCAL_ORIGINAL_ZIP"
            and recovery["authority"] == authority, "Successful unchanged direct recovery required.")
    for key in ("complete_local_after_identity", "whole_original_archive_preserved",
                "all_original_members_and_crc_verified", "all_original_text_bytes_preserved"):
        require(recovery[key] is True, "Complete direct-original admission missing.")
    for key in ("archive_recompressed", "producer_windows_paths_resolved", "application_model_native_or_source_tests_executed",
                "publication_performed", "model_payload_acquired_or_copied"):
        require(recovery[key] is False, "Unexpected direct-recovery execution or byte replacement.")
    require(recovery["validator_source"] == {k: SOURCE_PINS["helper"][k] for k in ("blob", "bytes", "sha256")}
            and recovery["adapter_source"] == {k: SOURCE_PINS["adapter"][k] for k in ("blob", "bytes", "sha256")}
            and recovery["metadata_validator_source"]["derived"] ==
                {k: SOURCE_PINS["metadata"][k] for k in ("blob", "bytes", "sha256")},
            "Current exact recovery sources required.")
    require(type(recovery["files"]) is dict and recovery["file_count"] == len(recovery["files"])
            and 1 <= recovery["file_count"] <= 2001, "Complete original file map required.")
    require(recovery["original_bytes"] == sum(row["bytes"] for row in recovery["files"].values()),
            "Complete original byte count differs.")
    require(invocation["schema"] == "resonance-madlad7-v2-local-installed-integrity-invocation/1"
            and invocation["status"] == "PASS" and invocation["actual_authority"] == authority
            and invocation["transport"] == "DIRECT_LOCAL_ORIGINAL_ZIP"
            and invocation["numerical_reconstruction_runtime_status"] == "PASS",
            "Actual complete successful integrity invocation required.")
    require(invocation["all_originals_preserved"] is True and invocation["raw_originals_rewritten"] is False
            and invocation["source_contracts_or_model_or_native_invoked"] is False
            and invocation["whole_original_journal_is_not_this_review"] is True
            and invocation["linguistic_acceptance"] == "SEPARATE_REVIEW_REQUIRED",
            "Preserve original technical-review scope.")
    expected_pins = {k: v for k, v in SOURCE_PINS.items() if k != "invoker"}
    require(invocation["source_pins"] == expected_pins
            and invocation["source_before"] == invocation["source_after"] ==
                {k: {field: v[field] for field in ("bytes", "sha256")} for k, v in expected_pins.items()},
            "Every exact current audit source must be unchanged.")
    for key, input_key in (("original_authority", "authority"), ("original_recovery_receipt", "recovery_receipt")):
        require(invocation[key] == {k: contract[input_key][k] for k in ("bytes", "sha256")},
                "Invocation did not consume these exact original controls.")
    authority_raw = inputs.cache[("work", "authority.json")]
    recovery_raw = inputs.cache[("work", "direct-local-materialization.json")]
    require(inputs.read("audit", "authority-original.json", identity(authority_raw)) == authority_raw
            and inputs.read("audit", "local-recovery-receipt-original.json", identity(recovery_raw)) == recovery_raw,
            "Retained full control originals differ.")
    require(type(invocation["complete_outputs"]) is dict
            and set(invocation["complete_outputs"]) == set(AUDIT_OUTPUTS), "All four complete audit outputs required.")
    audit_reports = {}
    for name in AUDIT_OUTPUTS:
        row = invocation["complete_outputs"][name]
        require(type(row) is dict and set(row) == {"path", "bytes", "sha256", "git_identity"}
                and row["path"] == name, "Exact complete audit output identity required.")
        raw = inputs.read("audit", name, {"bytes": row["bytes"], "sha256": row["sha256"],
                                        "git_blob": row["git_identity"]})
        audit_reports[name] = parsed(raw)
    native, exports, runtime = (audit_reports[name] for name in
                               ("native-replay.json", "export-reconstruction.json", "runtime-ownership.json"))
    require(native["status"] == "PASS"
            and [native[k] for k in ("requests", "generic_wire_records", "generations", "candidates", "scoring_calls")] ==
                [93, 94, 328, 1312, 2624], "Full current native replay required.")
    require(exports["status"] == "PASS"
            and [exports[k] for k in ("all_parts", "formal_rows", "full_notes", "full_longs")] == [464, 64, 2, 2]
            and len(exports["exports"]) == 14, "Complete note/long/export reconstruction required.")
    require(runtime["status"] == "PASS" and runtime["held_payload_files"] == 1150 and runtime["site_files"] == 1140,
            "Complete current installed-runtime review required.")
    return audit_reports


def load_original(inputs, recovery, name):
    require(name in recovery["files"], "Required whole original is absent.")
    row = recovery["files"][name]
    require(type(row) is dict and set(row) == {"bytes", "sha256", "encoding"}, "Original receipt row changed.")
    raw = inputs.read("original", name, {k: row[k] for k in ("bytes", "sha256")})
    return raw


def admit_originals(inputs, recovery, authority, audits):
    names = {name for spec in ROLE_SPECS.values() for name in spec["originals"]}
    names.add("native/qualification.json")
    for name in sorted(names):
        load_original(inputs, recovery, name)
    native = parsed(inputs.cache[("original", "native/qualification.json")])
    require(native["schema"] == "res09-madlad7-v2-installed-owner64/2" and native["status"] == "PASS"
            and native["application_commit"] == APP and native["application_tree"] == APP_TREE
            and native["qualification_commit"] == authority["actual"]["qualifier"]
            and native["linguistic_quality"] == "NOT_REVIEWED",
            "Successful actual installed technical original required; no failed substitution.")
    require(native["translation_posts"] == 93 and native["quality_rows"] == 64
            and native["owned_family_stopped"] is True and native["complete_model_after_audit"] is True
            and native["complete_source_after_audit"] is True, "Complete successful installed lifetime required.")
    for left, right in (("source_before", "source_after"), ("installed_before", "installed_after"),
                        ("kit_before", "kit_after"), ("acquisition_inputs_before", "acquisition_inputs_after")):
        require(native[left] == native[right], "Actual complete installed before/after identities differ.")
    source = parsed(inputs.cache[("original", "source/source-contracts.json")])
    require(source["schema"] == "resonance-madlad7-v2-installed-owner-source-contracts/1"
            and source["status"] == "PASS" and type(source["tests"]) is int
            and source["tests"] == source["expected_tests"] == 154 and len(source["results"]) == 10
            and source["qualification_commit"] == authority["actual"]["qualifier"]
            and source["source_before"] == source["source_after"] and len(source["source_before"]) == 56
            and source["historical_source_gates"] == "RETAINED_ONLY_NOT_CURRENT_SOURCE_AUTHORITY",
            "Whole fresh current154 source report required.")
    require([x["module"] for x in source["results"]] ==
            ["worker", "runtime", "setup", "probe", "builder", "session", "witness", "controller", "exports", "bundle_profiles"],
            "All ten fresh suites required.")
    for result in source["results"]:
        require(result["status"] == "PASS" and result["returncode"] == 0
                and result["report"]["status"] == "PASS"
                and all(result["report"][k] == 0 for k in
                        ("errors", "failures", "skipped", "expected_failures", "unexpected_successes")),
                "A fresh source outcome was not completely successful.")
    exported = audits["export-reconstruction.json"]["exports"]
    require(sorted(exported, key=lambda x: x["path"]) == sorted(native["exports"], key=lambda x: x["path"]),
            "Both complete export maps differ.")
    expected = set(ROLE_SPECS["all14_exports"]["originals"])
    require({"native/run/matrix/" + row["path"] for row in exported} == expected and len(exported) == 14,
            "Exact fourteen complete exports required.")
    for row in exported:
        raw = inputs.cache[("original", "native/run/matrix/" + row["path"])]
        require({k: identity(raw)[k] for k in ("bytes", "sha256")} == {k: row[k] for k in ("bytes", "sha256")},
                "Full export bytes differ from both original and audit maps.")
    for direction in ("en-uk", "uk-en"):
        prefix = "native/run/matrix/" + direction + "/"
        provenance = parsed(inputs.cache[("original", prefix + "translation-provenance.json")])
        payloads = {row["path"].split("/", 1)[1]: row["sha256"] for row in exported
                    if row["path"].startswith(direction + "/") and row["role"] == "payload"}
        require(len(payloads) == 6 and provenance["files"] == payloads, "Six whole payload hashes differ.")
    return native


def admit_semantic_and_publication(inputs, contract, authority, recovery):
    pub = contract["publication"]
    value = lambda key: parsed(inputs.cache[("publication", pub[key]["path"])])
    inventory = parsed(inputs.cache[("publication", "inventory.json")])
    require(inventory["schema"] == "resonance-madlad7-v2-private-owner-evidence-inventory/1"
            and inventory["complete_original_evidence"] is True
            and inventory["binary_or_model_payload_included"] is False
            and inventory["source_or_native_reexecution"] is False
            and type(inventory["files"]) is dict and inventory["count"] == len(inventory["files"])
            and 1 <= inventory["count"] <= 40,
            "Complete actual private3 original inventory required.")
    require(pub["release"]["path"] not in inventory["files"]
            and pub["assets"]["path"] not in inventory["files"],
            "Preserve independent release and assets readbacks separately from producer originals.")
    require(all(pub[key]["path"] in inventory["files"] for key in
                ("receipt", "semantic", "ready", "manifest", "source_admission")),
            "Primary private3 controls must be genuine inventory members.")
    total = 0
    for name, row in inventory["files"].items():
        relative(name)
        require(type(row) is dict and set(row) == {"bytes", "sha256"}, "Exact original private3 row required.")
        raw = inputs.cache.get(("publication", name))
        require(raw is not None and {k: identity(raw)[k] for k in ("bytes", "sha256")} == row,
                "A complete private3 original was omitted or changed.")
        total += len(raw)
    require(total == inventory["bytes"] <= 32 * MIB, "Complete private3 original byte total differs.")
    accepted, ready, admission = (value(key) for key in ("semantic", "ready", "source_admission"))
    require(accepted["schema"] == "resonance-madlad7-v2-complete-installed-semantic-acceptance/1"
            and accepted["status"] == "ACCEPTED" and accepted["actual"] == authority["actual"]
            and accepted["original_artifact"] == authority["artifact"]
            and accepted["application_commit"] == APP and accepted["application_tree"] == APP_TREE
            and accepted["application_wheel_sha256"] == WHEEL_SHA256,
            "Existing complete current semantic authority required.")
    fixed = {"engine": "madlad7-ct2-cpu-v2", "protocol": "madlad7b-ct2-translation/2",
             "core_blob": "981f25b24890e91667d4529238a0a0dfc14e5276",
             "backend_blob": "49558d4678f3c14fbea9b944dd8f43453fed1e19",
             "recipe_sha256": "9b87f6a61af2d572090c4f58a5035e72f5c4b054aef8afbd7e39d8a216352efb",
             "model_revision": "3a41f00d28a9018ca7106a47c5bb789f1b237718",
             "model_sha256": "028675a47ec8a287161d24c01a62796595124d48e9972eacba4b08150ef09ba5",
             "geometry_sha256": "5c2ec4dc58b32badf31847969f356f09bd65febc6eb73ef38281db52b2e77e56"}
    require(all(accepted[k] == v for k, v in fixed.items()) and accepted["coverage"] == COVERAGE
            and accepted["semantic_review"] == "INDEPENDENT_COMPLETE_SOURCE_AND_OUTPUT_REVIEW_PASS"
            and accepted["output_repair"] is False and accepted["all_original_candidates_retained"] is True
            and accepted["prior_failed_results"] == "PRESERVED_SEPARATELY_NOT_RELABELLED",
            "Complete current semantic scope and unchanged model/recipe required.")
    require(set(accepted["reviews"]) == {"root", "product", "integrity"}, "All independent review identities required.")
    for key, row in contract["reviews"].items():
        require(identity(inputs.cache[("review", row["path"])]) == old_row_identity(accepted["reviews"][key]),
                "Complete independent review does not match accepted original identity.")
    accepted_id = identity(inputs.cache[("publication", pub["semantic"]["path"])])
    authority_id = identity(inputs.cache[("work", "authority.json")])
    old = lambda row: {"blob": row["git_blob"], "bytes": row["bytes"], "sha256": row["sha256"]}
    require(ready["schema"] == "resonance-madlad7-v2-accepted-owner-private-inputs/1"
            and ready["status"] == "READY_EXACT_ACCEPTED_ORIGINALS"
            and ready["actual"] == authority["actual"] and ready["original_artifact"] == authority["artifact"]
            and ready["semantic_acceptance"] == old(accepted_id)
            and ready["application_commit"] == APP and ready["application_tree"] == APP_TREE,
            "Actual private3 input authority does not match this installed result.")
    for key in ("output_repair", "kit_bytes_changed", "qualification_archive_bytes_changed", "guide_bytes_changed"):
        require(ready[key] is False, "Private3 input bytes were altered.")
    require(admission["schema"] == "resonance-madlad7-v2-private-owner-source-admission/1"
            and admission["status"] == "PASS" and admission["actual"] == authority["actual"]
            and admission["artifact"] == authority["artifact"]
            and admission["artifact_authority"] == old(authority_id)
            and admission["semantic_acceptance"] == old(accepted_id)
            and admission["qualification_commit"] == ready["qualification_commit"]
            and admission["application_commit"] == APP and admission["application_tree"] == APP_TREE
            and admission["source_worktree_unchanged"] is True,
            "Actual private3 source admission is not bound to these complete originals.")
    require(admission["sources"]["carr-library/scripts/publish_owner_draft.py"]["blob"] ==
                "7abbd74f15771e593894add35c5b6873ea5d23b0"
            and admission["sources"]["carr-library/scripts/qualification/madlad7_v2/installed_owner_artifact.py"]["blob"] ==
                SOURCE_PINS["helper"]["blob"], "Exact guarded publisher and current materializer required.")
    for name in ("source-before-publication.json", "source-after-publication.json"):
        require(name in inventory["files"], "Complete before/after private source proof required.")
        observed = parsed(inputs.cache[("publication", name)])
        require(observed["status"] == "PASS" and observed["source_before"] == observed["source_after"] == admission["sources"],
                "Current private publisher sources changed.")
    for key in ("native_execution", "source_contract_reexecution", "model_acquisition"):
        require(ready[key] == "NOT_RUN", "Private publication scope differs.")
    expected_assets = {
        "Resonance-MADLAD7-V2-Owner-Kit.zip": {k: recovery["kit"][k] for k in ("bytes", "sha256")},
        "Resonance-MADLAD7-V2-Qualification.zip": {k: authority["artifact"][k] for k in ("bytes", "sha256")},
        "MADLAD7_V2_OWNER_SETUP.txt": {k: recovery["guide"][k] for k in ("bytes", "sha256")},
    }
    require(accepted["kit"] == expected_assets["Resonance-MADLAD7-V2-Owner-Kit.zip"] | {"member_count": 45},
            "Accepted kit identity differs.")
    manifest = value("manifest")
    require(manifest["schema"] == 1 and manifest["application_commit"] == APP
            and manifest["files"] == ready["files"] and len(manifest["files"]) == 3,
            "Full private3 delivery manifest differs.")
    require({x["name"]: {k: x[k] for k in ("bytes", "sha256")} for x in ready["files"]} == expected_assets,
            "Private3 must contain exactly this original ZIP, kit and current guide.")
    published, release, assets = (value(key) for key in ("receipt", "release", "assets"))
    require(published["schema"] == 1 and published["status"] == "PASS" and published["repository"] == REPOSITORY
            and published["application_repository"] == REPOSITORY and published["application_commit"] == APP
            and published["probe_only"] is False and published["visibility_probe"] == "PASS_ANONYMOUS_404",
            "Complete genuine guarded stock private publisher receipt required.")
    require(type(published["id"]) is int and published["id"] > 0
            and re.fullmatch("resonance-owner-[0-9]+-1-[0-9a-f]{8}", published["tag"])
            and re.fullmatch("[0-9a-f]{40}", published["container_commit"])
            and re.fullmatch(r"https://github\.com/Oleksii-debug/AudioTacticalFPS/releases/tag/(?:untagged-[0-9a-f]+|resonance-owner-[0-9]+-1-[0-9a-f]{8})", published["owner_url"]),
            "Actual guarded private owner identity required.")
    require(int(published["tag"].split("-")[2]) != authority["actual"]["run_id"],
            "Distinguish the separate private publisher run from the native run.")
    require(type(published["assets"]) is list and len(published["assets"]) == 3
            and {x["name"]: {k: x[k] for k in ("bytes", "sha256")} for x in published["assets"]} == expected_assets,
            "Publisher retained a different or incomplete asset set.")
    require(release["id"] == published["id"] and release["draft"] is True
            and release["published_at"] is None and release["tag_name"] == published["tag"]
            and release["target_commitish"] == published["container_commit"]
            and release["html_url"] == published["owner_url"], "Genuine release readback differs.")
    expected_by_id = {x["id"]: x for x in published["assets"]}
    require(len(expected_by_id) == 3 and all(type(x) is int and x > 0 for x in expected_by_id),
            "Three distinct actual asset identities required.")
    for collection in (assets, release["assets"]):
        require(type(collection) is list and len(collection) == 3 and len({x["id"] for x in collection}) == 3
                and {x["id"] for x in collection} == set(expected_by_id),
                "Complete independent three-asset readback required.")
        for item in collection:
            expected = expected_by_id[item["id"]]
            require(item["state"] == "uploaded" and item["name"] == expected["name"]
                    and item["size"] == expected["bytes"] and item["digest"] == "sha256:" + expected["sha256"],
                    "Actual asset readback differs from full original bytes.")
    return published


def run(args):
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Invoke with -I -S -B -X utf8.")
    contract_path = Path(os.path.abspath(args.contract))
    contract_raw, contract_stamp = raw_file(contract_path, 256 * 1024)
    require(identity(contract_raw) == {"bytes": args.contract_bytes, "sha256": args.contract_sha256,
                                      "git_blob": args.contract_git_blob}, "Exact actual input contract differs.")
    contract = parsed(contract_raw)
    inputs = Inputs({"work": args.work, "original": Path(args.work) / "evidence",
                     "audit": args.audit, "review": args.reviews, "publication": args.publication, "source": args.sources})
    output = Path(os.path.abspath(args.output))
    ordinary(output.parent, True)
    require(not os.path.lexists(output), "Output must be a fresh exclusive directory.")
    for root in list(inputs.roots.values()) + [Path(__file__).resolve().parent]:
        require(output != root and not output.is_relative_to(root) and not root.is_relative_to(output),
                "New outputs must be separate from every retained input/source root.")
    require(not contract_path.is_relative_to(output), "Output must not contain its input authority.")
    program_raw, program_stamp = raw_file(Path(__file__).resolve(), MIB)
    for pin in SOURCE_PINS.values():
        inputs.read("source", pin["file"], short_identity(pin), MIB)
    authority, recovery, invocation, publication_rows = control_inputs(inputs, contract)
    audits = admit_recovery_and_audits(inputs, contract, authority, recovery, invocation)
    admit_originals(inputs, recovery, authority, audits)
    publication = admit_semantic_and_publication(inputs, contract, authority, recovery)
    expected_archive = {k: authority["artifact"][k] for k in ("bytes", "sha256")}
    require({k: recovery["original_archive"][k] for k in ("bytes", "sha256")} == expected_archive,
            "Recovery archive identity differs.")
    archive_path = inputs.roots["work"] / "Resonance-MADLAD7-V2-Qualification.zip"
    archive_identity, archive_stamp = hash_large(archive_path, expected_archive, 512 * MIB)
    prepared = {}
    for role, spec in ROLE_SPECS.items():
        members = [inputs.member("original", name) for name in spec["originals"]]
        members += [inputs.member("audit", name) for name in spec["audits"]]
        if role in ("review_en_to_uk", "review_uk_to_en"):
            members += [inputs.member("review", contract["reviews"][key]["path"]) for key in ("root", "product")]
        if role == "private_publication":
            members += [inputs.member("publication", row["path"]) for row in publication_rows]
        prepared[role] = serialized_role(role, authority, archive_identity, members)
    before, after = inputs.verify_after()
    require(hash_large(archive_path, expected_archive, 512 * MIB) == (archive_identity, archive_stamp),
            "Whole original archive changed during packaging.")
    require(raw_file(contract_path, 256 * 1024) == (contract_raw, contract_stamp)
            and raw_file(Path(__file__).resolve(), MIB) == (program_raw, program_stamp),
            "Packager or actual contract changed.")
    output.mkdir()
    written = {}
    for role, raw in prepared.items():
        relative_path = ROLE_SPECS[role]["final_path"]
        target = output / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            require(stream.write(raw) == len(raw), "Complete role write failed.")
            stream.flush()
            os.fsync(stream.fileno())
        require(raw_file(target, MAX_ROLE)[0] == raw, "Saved full role bytes changed.")
        written[role] = {"path": relative_path, **identity(raw)}
    final_before, final_after = inputs.verify_after()
    require(before == after == final_before == final_after, "Retained inputs changed after output writes.")
    require(hash_large(archive_path, expected_archive, 512 * MIB) == (archive_identity, archive_stamp)
            and raw_file(contract_path, 256 * 1024) == (contract_raw, contract_stamp)
            and raw_file(Path(__file__).resolve(), MIB) == (program_raw, program_stamp),
            "Exact original archive, contract or source changed after output writes.")
    report = {
        "schema": "resonance-installed-seven-role-packaging/1", "status": "PACKAGED_COMPLETE_DATA_NOT_ACCEPTANCE",
        "actual_authority": authority, "source_archive_identity": archive_identity,
        "closed_role_plan_blob": PLAN_BLOB, "unchanged_final_helper_blob": FINAL_HELPER_BLOB,
        "program_identity": identity(program_raw), "input_contract": identity(contract_raw),
        "inputs_before": before, "inputs_after": final_after, "complete_inputs_unchanged": True,
        "roles": written, "maximum_role_bytes": MAX_ROLE, "role_count": 7,
        "owner": {"release_id": publication["id"], "tag": publication["tag"],
                  "container_commit": publication["container_commit"], "url": publication["owner_url"],
                  "publication_evidence": written["private_publication"]},
        "scope": {"network_or_publication": False, "model_native_or_source_tests": False,
                  "acceptance_issued": False, "originals_rewritten": False,
                  "original_technical_review_labels_changed": False,
                  "raw_journal_scope": "Separately retained complete original ZIP; full audits are in the review role."},
        "git_role_creation": "NOT_PERFORMED_BY_PACKAGER; computed identities require separate exact blob create/readback",
        "local_data_runtime": {"python": sys.version, "executable": sys.executable, "platform": sys.platform},
    }
    report_raw = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    require(len(report_raw) <= 4 * MIB, "Complete packaging receipt exceeded its bound.")
    target = output / "role-packaging-receipt.json"
    with target.open("xb") as stream:
        require(stream.write(report_raw) == len(report_raw), "Complete packaging receipt write failed.")
    require(raw_file(target, 4 * MIB)[0] == report_raw, "Packaging receipt readback differs.")
    return {"status": report["status"], "roles": written, "receipt": {"path": str(target), **identity(report_raw)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("contract", "contract-sha256", "contract-git-blob", "work", "audit", "reviews", "publication", "sources", "output"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--contract-bytes", required=True, type=int)
    args = parser.parse_args()
    print(json.dumps(run(args), sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
