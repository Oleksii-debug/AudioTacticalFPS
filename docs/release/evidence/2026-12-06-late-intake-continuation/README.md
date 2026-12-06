# Finite late-intake packet continuation

## Status

The helper is prepared for the single, root-elected continuation of source
`f8bbfd126940ae02a6b8c641ee86dc44bf97b3c6`. It does not collect or execute tests,
generate owner controls, run the binding proof, freeze the consumer, or write Git
objects or refs. Those remain separate operations by their assigned executors.
The next source, root tree, final collection size, and owner are unbound until
the actual qualified receiving commits and collection originals are supplied.

The accepted baseline is the original completed collection from run
`47602514164`, containing 371 product modules and 14,778 unique IDs, plus the
separate 33 external NVDA IDs. That run completed collection, joining, and
control generation, then failed while creating a Git ref. Its generated controls
are used only as the actual prior selector prefix. They are not an owner commit.

## Fixed scope

The four new ordinary modules are appended in this order to both existing
selector lists:

1. `tests/extract/test_res10_html_admission.py`
2. `tests/extract/test_res10_mime_admission.py`
3. `tests/ui/test_res13_query_locale.py`
4. `tests/test_res08_prepare_cancellation.py`

The fourth qualified blob is
`90f9980dc7b1ff891cd0c1ce11478c7cff144fdb`. The other three actual qualified
blobs are supplied by root's election manifest and checked against the final
source. Existing 302 source and 333 installed selectors remain exact prefixes;
the elected appends therefore produce 306 and 337 selectors. The product
collection request is the sorted union of the old 371 modules and these four.
The number of collected cases is derived from the new actual collection.

All 53 previous source-chain records, historical source controls, the `31dc0af`
driver, all 69 focused modules and their 3,566 exact IDs are retained. The source
tree still contains the original `bd91707` / `3c9d294` / `0ef786e` controls.

The elected bulk metadata correction is the sole bulk exception:
`d25827c51f633d9e68fc3654bd16bf343d731fd7` becomes
`714507bc0cd318c9030e553a3bf26dfe0aa4a5e6`. The helper checks A=7112,
B=121→126, total=7233→7238, then reverses only those two declarations and
requires the complete original Git blob. Every selector and every other byte
must be unchanged. This source pin is handled by the existing generator; no
generator algorithm changes are introduced for it.

## Required baseline layout

`--prior-evidence` points to the exact already recovered f8bb evidence, with:

```text
packet/source-inputs.json
packet/reviewed-source-manifest.json
product-collection/source-inventory.json
product-collection/pytest-collection.json
product-collection/collection-original.log
controls/.github/scripts/canonical_product_source_binding.ps1
controls/.github/scripts/run_canonical_focused_cohort.py
controls/.github/workflows/resonance-owner-install.yml
```

These are admitted by the exact file hashes and Git blobs in the helper. The
raw report is required because the new join retains the old raw report order,
as well as the sorted inventory order. An inventory-only substitute is rejected.

The untouched base generator is the accepted b116 file, SHA-256:

```text
b1168bea2b501406ac11bf3dfaae2e5ad2cde978020335ee915c139cb068b95e
```

## Root-frozen inputs

Each JSON input is supplied with its exact raw-file SHA-256. Paths are
repository-relative, use forward slashes, and cannot contain traversal or Git
directory components. All finite source entries are regular `100644` blobs.

### Election

Schema: `resonance.final-late-intake-election/1`.

Required fields:

- `previous_source`: the fixed f8bb SHA.
- `source`: the actual elected final source SHA.
- `root_election`: the root's explicit election provenance.
- `ordinary_appends`: exactly the four ordered rows above; each row contains
  only `module` and its actual qualified `blob`.
- `allowed_source_paths`: the sorted, unique, exact final changed/added path set.
- `changed_collection_modules`: the sorted, unique set of old-selected modules
  whose actual Git blob changes. The helper independently derives this set from
  the old inventory and new full source map and requires equality.

The known old-selected changes include chunk separators, Qwen receipt JSON,
Qwen control preflight, local and Qwen loopback adapters, schema convergence,
the workspace shell probe, and the media conversion service tests. No case
counts are supplied in the election: every old ID must survive, and additional
IDs are admitted only within the explicitly elected changed/new modules.

### Actual primary metadata

Schema: `resonance.final-late-intake-primary/1`.

Fields:

- `previous_source`, `source`, `root_tree`, `product_tree`.
- `metadata`: a dictionary keyed by actual commit SHA, each value containing
  exactly `commit`, `tree`, and ordered `parents`.
- `steps`: the actual new first-parent sequence after f8bb. Each step contains
  `commit`, `kind: "receiver"`, and `delta`.
- `source_delta`: the exact aggregate f8bb→new-source delta.

Delta rows contain `path`, `old` (null only for a new file), `new`, and
`mode: "100644"`; optional `type` must equal `blob`. No deletions are admitted.

An actual receiving commit may have one or two parents. For two parents,
metadata for the second parent is mandatory. That candidate must itself be a
single-parent child of a source/candidate map already verified in this finite
continuation. `candidate_delta` may be supplied on the step if its preimages
differ from the receiving delta; otherwise the receiving delta is reused. Every
candidate and receiving Git tree is reconstructed from all leaves. No new
owner ancestry join is needed or accepted in this continuation.

### Qualified raw postimages

Schema: `resonance.final-late-intake-postimages/1`.

Fields: `previous_source`, `source`, and `files`.

Each file row contains `path`, `mode: "100644"`, `type: "blob"`,
`expected_blob`, and `content` containing the actual UTF-8 postimage. The rows
must cover the exact aggregate delta once. The helper recomputes every Git
blob and every production byte descriptor. Intermediate commit metadata is
provided separately by the root's primary records.

## Operations

All output directories must be new or, for join, the exact previously prepared
packet directory. Never point them at old originals.

First derive the new generator's two literal tables and four cardinality guards:

```bash
python -I -B prepare_late_intake.py extend-generator \
  --base-generator programs/prepare_successor_b116.py \
  --election election.json --election-sha256 ACTUAL_ELECTION_SHA256 \
  --output generator-extension
```

This writes `prepare_late_intake_successor.py` and
`generator-extension.json`. Its full-byte inverse must equal b116. Every
historical binder, runner, focused policy, driver, and workflow algorithm is
untouched. This operation does not generate controls.

Then prepare the actual source packet once from root's primary manifests:

```bash
python -I -B prepare_late_intake.py prepare \
  --base-generator programs/prepare_successor_b116.py \
  --generator generator-extension/prepare_late_intake_successor.py \
  --generator-sha256 ACTUAL_EXTENDED_GENERATOR_SHA256 \
  --election election.json --election-sha256 ACTUAL_ELECTION_SHA256 \
  --expected-source ACTUAL_SOURCE_SHA \
  --prior-evidence prior-evidence \
  --primary primary.json --primary-sha256 ACTUAL_PRIMARY_SHA256 \
  --postimages postimages.json --postimages-sha256 ACTUAL_POSTIMAGES_SHA256 \
  --output packet
```

Output files:

- `source-inputs-unbound.json`
- `reviewed-source-manifest-unbound.json`
- `primary-inputs.json`
- `qualified-postimages.json`
- `election.json`
- `requested-product-modules.json`
- `map-preparation.json`

`map-preparation.json` records the actual source object, derived full-map
identity, retained chain length, new depth, source/pin/production counts,
ordinary allocations, requested module list, root input hashes, bulk inverse,
and hashes of all six prepared packet files. It does not claim a new collection
or owner.

The assigned execution job copies this already reviewed unbound packet. It
does not repeat preparation. After its one unchanged actual collector runs
successfully for the product request and separate external33 request, join once:

```bash
python -I -B programs/assemble_successor_packet.py join \
  --base-generator programs/prepare_successor_b116.py \
  --generator programs/prepare_successor.py \
  --generator-sha256 ACTUAL_EXTENDED_GENERATOR_SHA256 \
  --election packet/election.json --election-sha256 ACTUAL_ELECTION_SHA256 \
  --expected-source ACTUAL_SOURCE_SHA \
  --prior-evidence prior-evidence \
  --collection product-collection --external-collection external-collection \
  --output packet
```

The two renamed program paths above refer to exact copies of this assembler
and the prepared extended generator. Names do not alter the hash checks.

Join validates the copied prepared-file hashes and the actual complete-source
before/after checks. It requires zero collection errors/skips/adverse outcomes,
the exact actual argv and interpreter record, and raw log IDs in actual report
order. It retains all 14,778 old IDs in both ordered inventories. Unchanged
modules retain exact bytes and counts; changed/new modules may add actual
collected IDs. The separate external33 and focused69/3566 identities remain
exact.

Join writes `source-inputs.json`, `reviewed-source-manifest.json`,
`collection-originals-manifest.json`, and `collection-join.json` once. The latter
contains actual new counts, changed-module counts, added IDs, original hashes,
and the canonical review digest. Only the assigned executor subsequently runs
the existing generator once and the separately authorized proof/freezer stages.

## Review boundary

This code preparation is not product execution, native acceptance, a completed
source collection, an owner publication, or a release. Retained prior failures
remain part of their original evidence; no outcome is silently relabeled.
