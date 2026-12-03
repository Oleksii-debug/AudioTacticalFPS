"""Store the exact qualified first-party installer as ordinary repository files.

This mode does not create a Release or tag and is never a fallback after a denied
Release request. The caller chooses it before any API operation. One fresh branch
contains an artifact-storage commit parented to a captured default-main snapshot;
the tested application source commit remains a separate, explicit identity.

GitHub Git Data API references:
https://docs.github.com/en/rest/git/blobs#create-a-blob
https://docs.github.com/en/rest/git/trees#create-a-tree
https://docs.github.com/en/rest/git/commits#create-a-commit
https://docs.github.com/en/rest/git/refs#create-a-reference
"""
from __future__ import annotations

import base64
import hashlib
import re
import urllib.parse
import uuid

import publish_resonance_release as publication

require = publication.require
REPOSITORY = publication.REPOSITORY
PREFIX = "/repos/" + REPOSITORY
MAX_GIT_BLOB = 95 * 1024 * 1024
MODES = {"100644": "blob", "100755": "blob", "120000": "blob",
         "040000": "tree", "160000": "commit"}


def identity(value):
    require(type(value) is str and re.fullmatch("[0-9a-f]{40}", value),
            "GitHub returned an invalid Git object identity.")
    return value


def object_hash(kind, raw):
    return hashlib.sha1(kind.encode("ascii") + b" " + str(len(raw)).encode("ascii")
                        + b"\0" + raw, usedforsecurity=False).hexdigest()


def tree_hash(entries):
    ordered = sorted(entries, key=lambda name: name.encode("utf-8")
                     + (b"/" if entries[name]["type"] == "tree" else b""))
    raw = b"".join(entries[name]["mode"].lstrip("0").encode("ascii") + b" "
                   + name.encode("utf-8") + b"\0" + bytes.fromhex(entries[name]["sha"])
                   for name in ordered)
    return object_hash("tree", raw)


def read_tree(client, sha):
    identity(sha)
    value = client.json("GET", PREFIX + "/git/trees/" + sha)
    require(type(value) is dict and value.get("sha") == sha and value.get("truncated") is False
            and type(value.get("tree")) is list, "The complete Git tree could not be verified.")
    entries = {}
    for entry in value["tree"]:
        name = entry.get("path")
        mode = entry.get("mode")
        require(type(name) is str and bool(name) and name not in (".", "..")
                and "/" not in name and "\0" not in name and name not in entries
                and mode in MODES and entry.get("type") == MODES[mode],
                "The Git tree contains an invalid or duplicate entry.")
        entries[name] = dict(mode=mode, type=entry["type"], sha=identity(entry.get("sha")))
    require(tree_hash(entries) == sha, "GitHub's tree differs from its Git object identity.")
    return entries


def plan_tree(client, base_tree, parts, leaves):
    """Prove preservation by reconstructing only the ancestors of one new folder."""
    planned = {}

    def add(base, remaining):
        original = read_tree(client, base) if base is not None else {}
        name = remaining[0]
        require(not any(key != name and key.casefold() == name.casefold() for key in original),
                "A case-conflicting publication path already exists.")
        existing = original.get(name)
        if len(remaining) == 1:
            require(existing is None, "The unique download folder already exists; it will not be overwritten.")
            child = tree_hash(leaves)
            planned[child] = leaves
        else:
            require(existing is None or existing["type"] == "tree",
                    "An existing file blocks the new download folder.")
            child = add(existing["sha"] if existing is not None else None, remaining[1:])
        updated = dict(original)
        updated[name] = dict(mode="040000", type="tree", sha=child)
        digest = tree_hash(updated)
        planned[digest] = updated
        return digest

    return add(base_tree, tuple(parts)), planned


def admit_assets(commit, assets):
    identity(commit)
    name = "Resonance-Windows-Online-Setup-" + commit[:12] + ".zip"
    require(type(assets) is dict and set(assets) ==
            {name, "SHA256SUMS.txt", "qualification.json", "START_HERE_UK.txt"},
            "Repository delivery accepts only the four qualified first-party assets.")
    for asset in assets.values():
        require(type(asset.get("data")) is bytes and type(asset.get("size")) is int
                and 0 < asset["size"] <= MAX_GIT_BLOB and len(asset["data"]) == asset["size"]
                and hashlib.sha256(asset["data"]).hexdigest() == asset.get("sha256"),
                "A repository asset differs from its admitted bytes or exceeds the Git blob limit.")


def ref_identity(value, name, commit):
    require(type(value) is dict and value.get("ref") == "refs/heads/" + name
            and value.get("object", {}).get("type") == "commit"
            and value["object"].get("sha") == commit, "The new artifact branch identity changed.")


def commit_identity(value, sha, tree, parent):
    require(type(value) is dict and value.get("sha") == sha
            and value.get("tree", {}).get("sha") == tree
            and type(value.get("parents")) is list and len(value["parents"]) == 1
            and value["parents"][0].get("sha") == parent,
            "The artifact commit does not preserve the captured main snapshot.")


def publish(client, commit, assets, progress, *, publication_id=None):
    """No mutation retry, ref update, tag, Release, or existing-path overwrite."""
    admit_assets(commit, assets)
    unique = publication_id if publication_id is not None else uuid.uuid4().hex
    require(type(unique) is str and re.fullmatch("[0-9a-f]{32}", unique),
            "Use a fresh 128-bit publication identifier.")
    branch = "resonance/downloads-" + commit[:12] + "-" + unique
    folder = "downloads/resonance-windows/" + commit + "/" + unique
    progress.update(publication_mode="repository-content", source_commit=commit,
                    artifact_branch=branch, artifact_prefix=folder)
    repository = client.json("GET", PREFIX)
    require(type(repository) is dict and repository.get("full_name", "").casefold() == REPOSITORY.casefold()
            and repository.get("private") is False and repository.get("archived") is False
            and repository.get("default_branch") == "main",
            "Artifact delivery requires the authorized public repository with default main.")
    require(client.json("GET", PREFIX + "/git/commits/" + commit).get("sha") == commit,
            "The exact tested source commit is absent.")
    reference = client.json("GET", PREFIX + "/git/ref/heads/main")
    require(reference.get("ref") == "refs/heads/main"
            and reference.get("object", {}).get("type") == "commit",
            "The default-main snapshot is invalid.")
    base_commit = identity(reference["object"].get("sha"))
    base = client.json("GET", PREFIX + "/git/commits/" + base_commit)
    require(base.get("sha") == base_commit, "The captured default-main commit changed.")
    base_tree = identity(base.get("tree", {}).get("sha"))
    ref_path = PREFIX + "/git/ref/heads/" + branch
    require(client.json("GET", ref_path, missing_ok=True) is None,
            "This artifact branch already exists; it will never be overwritten.")
    leaves = {name: dict(mode="100644", type="blob", sha=object_hash("blob", asset["data"]))
              for name, asset in assets.items()}
    new_tree, planned = plan_tree(client, base_tree, folder.split("/"), leaves)
    progress.update(artifact_base_commit=base_commit, artifact_base_tree=base_tree,
                    status="CONTENT_PREFLIGHT_VERIFIED")
    # These are new Git objects, not changes to any branch or existing file.
    for name, asset in assets.items():
        value = client.json("POST", PREFIX + "/git/blobs",
                            {"encoding": "base64", "content": base64.b64encode(asset["data"]).decode("ascii")})
        require(value.get("sha") == leaves[name]["sha"],
                "GitHub stored different blob bytes for " + name)
    created = client.json("POST", PREFIX + "/git/trees", {
        "base_tree": base_tree, "tree": [
            dict(path=folder + "/" + name, **entry) for name, entry in leaves.items()]})
    require(created.get("sha") == new_tree,
            "The new Git tree would change existing repository files.")
    # Each unchanged subtree retains its exact old SHA, including .github.
    for digest, expected in planned.items():
        require(read_tree(client, digest) == expected, "The new artifact tree inventory changed.")
    progress.update(status="CONTENT_TREE_VERIFIED", artifact_tree=new_tree,
                    existing_main_tree_preserved="PASS")
    message = ("Store qualified Resonance Windows online installer\n\n"
               "Artifact storage only; tested source commit: " + commit + "\n"
               "Default-main snapshot retained: " + base_commit + "\n"
               "Download prefix: " + folder + "\n")
    created = client.json("POST", PREFIX + "/git/commits",
                          {"message": message, "tree": new_tree, "parents": [base_commit]})
    artifact_commit = identity(created.get("sha"))
    require(artifact_commit != commit, "Artifact storage must remain separate from the tested code identity.")
    commit_identity(created, artifact_commit, new_tree, base_commit)
    commit_identity(client.json("GET", PREFIX + "/git/commits/" + artifact_commit),
                    artifact_commit, new_tree, base_commit)
    progress.update(status="ARTIFACT_COMMIT_CREATED_NOT_LINKED", artifact_commit=artifact_commit)
    # POST creates one new ref atomically. There is deliberately no PATCH/DELETE.
    ref_identity(client.json("POST", PREFIX + "/git/refs",
                             {"ref": "refs/heads/" + branch, "sha": artifact_commit}), branch, artifact_commit)
    progress["status"] = "PUBLISHED_AWAITING_PUBLIC_VERIFICATION"
    ref_identity(client.json("GET", ref_path, anonymous=True), branch, artifact_commit)
    commit_identity(client.json("GET", PREFIX + "/git/commits/" + artifact_commit, anonymous=True),
                    artifact_commit, new_tree, base_commit)
    urls = {}
    for name, asset in assets.items():
        url = ("https://raw.githubusercontent.com/" + REPOSITORY + "/" + artifact_commit
               + "/" + folder + "/" + urllib.parse.quote(name, safe=""))
        client.public_download(url, asset)
        urls[name] = url
    progress.update(status="PUBLISHED",
                    artifact_url="https://github.com/" + REPOSITORY + "/tree/" + artifact_commit + "/" + folder,
                    assets={name: dict(url=urls[name], size=asset["size"], sha256=asset["sha256"],
                                       git_blob=leaves[name]["sha"]) for name, asset in assets.items()})
    return progress
