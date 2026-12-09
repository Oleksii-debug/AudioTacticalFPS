# Pinned original artifact transport (draft)

This is a read-only transport for already completed Actions artifacts. It is not
a quality evaluator and never reruns a failed case, product command, model, test,
or native probe. The first70-specific reader and its immutable originals remain
unchanged.

## Current state

The script is authored for review only. No workflow or branch trigger is added.
The accompanying manifest has state UNBOUND_DRAFT and an empty artifacts list;
the script rejects it before any network request. No live identity is invented.
The draft has not been executed in the unavailable local executor.

Before any authorized reader job, independently read completed-run and artifact
metadata and freeze a new manifest with state FROZEN. Each entry has exactly:

- key: unique lowercase letters/digits/underscore/hyphen identifier.
- run_id and run_attempt: positive integers from the completed original run.
- source_commit: exact forty-character lowercase Git commit.
- artifact_id, name, bytes and sha256: exact Actions metadata and original ZIP
  SHA-256; this is not a digest of extracted or reformatted JSON.
- extra_text_members: explicit additional archive paths to print, or [].

The top-level fields are schema, state, repository, purpose, artifacts. The
repository is fixed to Oleksii-debug/AudioTacticalFPS; manifests cannot supply
URLs, commands, imports, executable paths, or arbitrary network destinations.

A future reviewed workflow needs only contents: read and actions: read.
Pass its scoped token as RES11_ARTIFACT_READ_TOKEN to:
python -I -B carr-library/scripts/read_pinned_actions_artifacts.py
--manifest <frozen-manifest-path> --artifact <exact-key>.
The displayed command is one logical command; line breaks above are editorial.

## Identity and byte protection

Before downloading, the script checks the original run ID, attempt, source,
repository, head repository and completed status. Failed original runs are
allowed and their actual conclusion is retained. It then checks the artifact's
ID, name, run, source, size, digest and nonexpired state.

API paths are built internally from validated numeric IDs. Authorization is
attached only to api.github.com; automatic redirects and environment proxies
are disabled. The ZIP redirect is followed through new anonymous requests to
approved HTTPS GitHub/Azure/S3 storage host patterns, at most four requests.
No token, request headers, signed URL, environment, or external exception
detail is printed. No automatic retries occur.

The exact ZIP is checked against its frozen size and SHA-256 before use.
Archive data stays in memory: no member is extracted or executed. Every member
CRC is checked. Duplicate/colliding/noncanonical paths, traversal, symlinks,
special files, encryption and nonstandard compression are rejected.

Bounds are 4 MiB original ZIP, 32 MiB unpacked, 8 MiB per member and 4096 members.
All stdout payload lines together must fit within 8 MiB. The entire output is
prepared and checked before its first line is printed; an oversized artifact
does not produce a truncated success receipt. If actual completed metadata
exceeds these bounds, agree and freeze an explicit separate transport design.

## Output contract

Every record is one ASCII JSON line, prefixed with PLAN6_TRANSPORT_ and its kind:

- ARTIFACT: exact input identities, original run conclusion, manifest/script
  digests, full ZIP member inventory, CRC PASS and selected text-member paths.
- ZIP: original ZIP base64 in zero-based part/parts chunks of 4000 characters.
  Concatenate data by part, decode, and independently check bytes/SHA-256.
- FILE: every .json/.jsonl/.ndjson/.log/.txt/.out/.err member, stdout/stderr,
  and explicitly frozen extra text paths, with original byte count and digest.
  content is exact decoded UTF-8 when valid, otherwise base64; no parsing,
  reformatting, semantic repair or newline normalization is applied.
- END: ORIGINAL_BYTES_READ_COMPLETE with original conclusion, member counts,
  and explicit zero model calls/product imports. It does not mean quality PASS.
- ERROR: a fixed safe diagnostic and nonzero exit status. No END is emitted.

Check each FILE hash after decoding its declared encoding. Binary members
remain fully preserved in the original ZIP and its member inventory even when
not duplicated in FILE records. The transport has no arbitrary file selector
beyond the reviewed manifest, no artifact-provided instructions, no subprocess,
no product import, and no model endpoint.
