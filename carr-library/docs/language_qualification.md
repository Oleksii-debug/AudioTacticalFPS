# Canonical 135-language catalog and qualification matrix

`carr_library.language_qualification` derives the user-approved **135 unique
entries** directly from the immutable pinned source. It does not maintain a
second editable list of languages or turn locale/voice counts into languages.

## Source identity

Both source documents are copied byte-for-byte from the approved public commit
[`a1c73a5747bc86eb11f0c037120442e0c2593e91`](https://github.com/Oleksii-debug/ChatGPT-Autopilot-ExtensionChatGPT-Autopilot-Extension/tree/a1c73a5747bc86eb11f0c037120442e0c2593e91/dordiai-voices).
They are inert source evidence, not downloaded runtime code or models. The
loader checks both SHA256 and the exact Git blob before parsing on every load.

| Source | Git blob | SHA256 |
| --- | --- | --- |
| `SELECTED_LANGUAGES_UK.md` | `caea8c5a8a5698971d75a565cba9a5a9c00b411f` | `bdfcdd8f03e52df649e74091f4481769a7e55479f76b9334b73788dd4fd83cbb` |
| `LANGUAGE_COVERAGE_DEV2_UK.md` | `8081b24c7c33eff578e7896052d4221cfff8c684` | `696dd21a89b30e3ef09c1b581aca4432386c2aea8e8073bc206e29bf41b01067` |

The first document is authoritative for selection and geography. The second is
an **upstream inventory report**, recording 125 entries with registered nonempty
resources, 10 missing, 124 full-entry resource mappings and one partial group
mapping. It establishes **zero Windows/NVDA acoustic tests**. None of these
numbers is evidence that those resources are installed or work in this CARR
installation. Extra upstream languages do not add selected entries.

Regional counts are 37 Europe; 4 North/Central America and Caribbean; 8 South
America; 54 Asia; 39 Africa; 9 Australia/Oceania. Their total is 151 memberships
because shared languages overlap. The unique selected count stays 135.

## Stable identities and ambiguities

Entries retain their full Ukrainian labels, original order, source row text,
source line and every regional/country association. IDs are
`selected-` plus the first 24 hex characters of SHA256 of the NFC-normalized
canonical label. They are independent of array position and geographic repeats.
An intentional future rename needs a reviewed identity migration; there is no
fuzzy name merge.

The parser uses the **last** em-dash separator in each selection row, preserving
the full names of standard Mandarin and the Filipino standard. Persian/Dari
remains one selected entry. Northern and Southern Ndebele remain separate.
Tamazight, Comorian, Quechua, Fula and Kurdish retain unresolved group-standard
caveats from the audit. A Kabyle resource can only be a partial candidate for the
chosen Tamazight group. Norwegian `nb` and optional `nn` are not extra selected
languages. National accents remain separate from language and voice identity.

The canonical source supplies **no canonical locale or voice ID**; both fields
remain `None`. This implementation does not invent 135 ISO/BCP47 mappings.

## Read-only API

```python
from carr_library.language_qualification import (
    load_catalog, build_capability_matrix, DeclaredLanguageBinding,
)

catalog = load_catalog()
assert len(catalog.entries) == 135
ukrainian = catalog.search("Українська")[0]
europe = catalog.search(region="europe")
matrix = build_capability_matrix(catalog=catalog)
print(matrix.summary())
```

`LanguageCatalog`, entries, regional associations and capability records are
frozen dataclasses. `to_dict()` returns an independent generated report, not a
source that the loader will accept back. There is no catalog editor, model
download, helper installation or acoustic execution in this package.

For already enumerated local voices, the caller may supply **explicit reviewed
tag associations**, retaining the review evidence. Use the existing voice
registry; the matrix does not perform discovery itself:

```python
english = catalog.search("Англійська")[0]
bindings = [DeclaredLanguageBinding(
    english.id, "en", "The selected installed adapter explicitly declares en; pronunciation remains untested."
)]
matrix = build_capability_matrix(
    catalog=catalog,
    voices=already_loaded_voice_registry.voices(),
    bindings=bindings,
)
```

Matching is exact after case normalization. A binding to `en` does not match
`en-US`; scripts, regions and variants are never dropped. Legacy underscores
are normalized only on an adapter's declaration. Similar voice names do not
establish language identity. One exact tag cannot silently map to two selected
entries. Group-standard matches remain partial. Unmatched voices are separate
inventory and do not increase coverage or selected-language count.

`canonical_language_tag()` validates BCP47 **structure**, not registration in
IANA, CLDR, ICU or a model's actual language list. Grandfathered and ambiguous
tags need a separately reviewed mapping. No semantic locale/voice equivalence
is inferred from structural validity.

## Qualification states

Every entry has 25 capability rows covering UI/menu/help translation, Unicode
text, RTL and vertical layout, OCR, TTS, voice cloning, speech transcription,
phonemization, stress, tone, punctuation, segmentation, indexing, lexical and semantic
retrieval, translation, accessible reading, keyboard input, number/date rules,
model availability and voice availability.

Initially TTS/voice availability have no confirmed local binding, and other
capabilities are untested. An exact declared local voice match becomes a
**candidate**, or **partial** for unresolved groups. A declared phoneme or
punctuation control is only a candidate for that control. It does not verify
pronunciation, stress, tone, symbols, latency, naturalness, model version,
licensing compatibility, code switching or native accessibility. `verified`
filters intentionally return no rows until a separately implemented evidence
workflow records actual independent acceptance.

The summary keeps selected entries, distinct matched voices, candidate entries,
upstream resource counts and qualified entries separate. Current qualification
count is **zero**. This is an honest foundation for the final expansion stage,
not acceptance of 135 working voices. No source-language substitution or silent
fallback is performed.

## Native view

`install_language_actions(frame)` from `ui.language_matrix` adds a read-only
native language matrix command. Search, region and capability/status filters
retain canonical order. A separate installed-voice inventory is refreshed only
on the user's explicit action, using the existing configured local registry and
the frame's background-job mechanism. Refresh does not assign voice tags to
selected languages or claim acoustic acceptance. Existing explicitly enabled
local voice adapters may run their normal bounded enumeration probes; no new
upstream runtime is fetched or executed and no text is synthesized.

**Open local execution evidence** accepts a bounded JSON report for this exact
catalog. It uses schema `carr.language-run-evidence/1`, the canonical snapshot
SHA-256 in `catalog_sha256` and an `observations` array. Each record has the
selected `language_id`, `capability`, precise `locale`, `engine`,
`runtime_identity`, exact `source_commit`, `proof_sha256`, execution
`result` (`passed` or `failed`) and concise `detail`.

The **Execution recorded** filter shows both outcomes under the tested
capability. The separate `indexing` capability records creation/recreation of
an index for identified language-specific material; lexical and semantic
retrieval record queries and their results. None implies another. Existing
version-1 execution reports retain their original capability IDs and remain
readable; no indexing evidence is inferred from older reports. Refreshing
installed voices preserves loaded observations.
Independent language qualification and distribution decisions remain separate.

Package `carr_library.language_qualification` with `data/*.md`. Repository
`.gitattributes` preserves exact bytes across Windows/Linux checkout. Tests
verify source hashes, all 135 identities, all geographic rows, overlap, group
ambiguity, immutable reports, search, exact tag matching and zero false
qualification. Native Windows/NVDA listening and language-reviewer acceptance
remain separate required evidence.

## Declaration versus execution

The generated capability report preserves `declaration_status` and
`declaration_detail` independently from the existing display/filter status
and the individual execution `observations`. Importing an observation does
not erase the previous declaration, establish an installed voice or confer
independent qualification. The native detail view explicitly reports both.
The metadata admission limit is 1024 tags per voice, matching the existing
KX-47 named-voice carrier limit; it is not a claim of 1024 working languages.
The canonical selected catalog remains exactly 135 entries.
