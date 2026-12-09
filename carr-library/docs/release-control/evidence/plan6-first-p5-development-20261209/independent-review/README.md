# Independent audit of the first P5 development observation

**Result: MECHANICAL_AUDIT_PASS.** This is a complete audit of the original
development observation, with quality acceptance explicitly **NOT_ASSESSED**.

The fixed source is `13ebb5f303ad571d7b6e1c285562437160563bf1`, tree
`1f1c282e8d1e299530d55b16870d88174e41e4d0`. The only examined model execution is
run `48429811763`, attempt 1. The reader did not import product code, call a
tokenizer or native runtime, load model weights, execute subprocesses, download
artifacts, change source files, or launch another model run.

## Independently reproduced development result

The sole inclusive cutoff is the minimum of the 36 original positive pair
scores: **-5.862664699554443**, exact hexadecimal
`-0x1.7735e60000000p+2`. The witness is original pair ordinal **188**.
Negative outcomes did not choose or adjust this cutoff.

| Original query language | Positive pairs retained | Negative pairs admitted |
|---|---:|---:|
| Ukrainian | 12 / 12 | 15 / 116 |
| English | 12 / 12 | 3 / 116 |
| Slovak | 12 / 12 | 11 / 116 |
| Total | 36 / 36 | 29 / 348 |

The selected projection contains 65 admitted and 319 rejected pairs. Negative
admissions comprise 13 original-negative pairs and 16 wrong-edition pairs.
Five original-negative queries return at least one source. Eight positive
queries admit at least one wrong-edition source.

Compared with historical P3, 25 negative admissions disappear and one appears;
compared with historical P4, 24 disappear and one appears. The introduced
admission is ordinal **127** in both comparisons. The complete directional
lists are in `change-directions.json`; the complete 384 predictions, counts,
cutoff witnesses and differences are in `independent-audit-final.json`.
These observations do not authorize threshold adjustment or a fixture-specific
rule. The original first scores and selected cutoff remain unchanged.

## Provenance and scope checked

The reader reconstructs both immutable Git Merkle trees from their full,
nontruncated API entries. It proves exactly 17 additions over base `9f0bdb…`,
zero changes to existing paths, the exact declared 17 blob identities, and the
525-file source/input inventory. Local source bytes are checked against those
Git blobs; no Python file is imported to obtain the expected policy.

All three original ZIP archives are checked against their API artifact names,
run/source bindings, byte sizes and SHA256 digests. Every member is read through
ZIP CRC verification and independently hashed. Duplicate, unsafe, encrypted or
symlink entries are rejected. Root's extracted copies and root arithmetic
report are not used as score authority.

| Original artifact | API artifact ID | ZIP bytes | ZIP SHA256 |
|---|---:|---:|---|
| Windows source | 16347511953 | 35,186 | `5b3e049f2caebecfaef2b82001f94a5441d1f517e01ac25f13b2cce059c65baf` |
| Ubuntu source | 16346611689 | 35,506 | `8ce54a6b877633c509b4175be8496c1791d038281db83cea6bd9543db84e9f33` |
| First development | 16346911712 | 135,477 | `577d03e38b4a25200de2dc13a5983fc0f7b0b908b2c772a19ba1599bd2a862b0` |

Both source-gate preflights, the primary preflight and acquisition preflight
match the independently reconstructed source/input authority. The acquisition
receipt binds all six sealed resources, one request per resource, exact sizes
and hashes, and the fixed publisher revision. The first process supervisors
bind attempt 1, declared deadlines, confirmed exits and exit code 0. Native
isolation before/after receipts match their owned rules and interpreter paths;
the cleanup receipt records restoration. Complete GitHub job metadata places
both source gates before acquisition and native isolation before collection.

Every one of the 384 records is checked against the old query-major/source-minor
projection: query and source hashes, language, labels, strict lexical decision,
historical bits, exact full window boundaries, whole-query cosine, eligible
maximum, finite score, token counts and duration. The token arithmetic is
`query_tokens + source_tokens + 4 == pair_tokens`, with the fixed 512-token bound.
No partial denominator or retained first error can become a complete result.

Every field in the original selection is compared with an independently
calculated value, including the feature hash, descriptor, all 384 bits, all
language/subgroup/query counts, cutoff hex/witness and P3/P4 differences.

## Reader validation and preserved preliminary audit attempts

`test_audit_first_p5.py` passed **12 inert tests**. They cover synthetic archive
digest/CRC corruption and unsafe names, altered Git trees, ambiguous/nonfinite
JSON, missing process exit confirmation, retries, the full denominator, the
inclusive positive minimum, lexical OR and negative-score independence.
`reader-validation.json` records the exact tested reader and test hashes.

The initial reader invocation stopped before reading feature scores because
the supplied `jobs.json` was a shortened connector projection. It omitted the
job-level source SHA, attempt and timestamps; its steps also omitted timestamps.
That result is preserved in `independent-audit-first.json`. A subsequent command
attempted an input manifest before its preparation completed, and its missing
manifest result is preserved in `independent-audit-complete-api.json`.

No reader source, product source, model call or original result changed to
resolve this. The reviewer fetched only the complete terminal REST job metadata
and stored it separately as `jobs-full-api.json`. Every shared substantive job
and step field matches the original projection, recorded in
`jobs-supplement-binding.json`. The same reader then completed using
`inputs-complete-api.json`, producing `independent-audit-final.json`.
The original projection, original ZIPs and both preliminary audit outputs were
not overwritten. These were audit-input preparation issues, not failures or
retries of the first P5 model observation.

## Reproduction and limits

Run the standard-library reader with the complete input manifest and a new
output path:

```sh
python audit_first_p5.py --manifest inputs-complete-api.json --output new-audit.json
```

The saved manifests identify local original files and an exact source snapshot
plus immutable overlays. When relocating the packet, update only filesystem
locations to those same bytes. The reader checks the frozen Git identities and
artifact digests before using them. The saved trees contain 7,177 source entries
and 7,158 base entries and are independently reconstructed by the reader.

The reader checks sealed-resource **receipts**; it does not independently
download or rehash the model weights. It checks reported token bounds without
retokenization and workflow native-isolation receipts without measuring native
traffic. The recorded 6.375-second collection, 1.0-second load, 4.141-second
acquisition and maximum 81-token pair are development observations. They do not
establish ordinary-search p95 latency, semantic answerability or UK/SK quality.

The resulting status remains `CANDIDATE_REQUIRES_ACTUAL_REPLAY`. The next
authorized qualification must use the separately frozen ordinary runtime,
all unchanged prerequisite regressions and subsequently frozen independent fresh
qualification. Neither this packet nor the first development projection marks
the product or the broader plan complete.
