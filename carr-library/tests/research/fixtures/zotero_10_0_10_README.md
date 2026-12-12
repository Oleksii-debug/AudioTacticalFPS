# Actual Zotero CSL export fixtures

These two unmodified files were exported by the official Zotero 10.0.10 Linux
application on 2026-12-09, BuildID `20261204171223`. A fresh, synthetic-only
profile received Resonance typed book references through `/connector/import`
in RIS or CSL JSON; `/api/users/0/items?itemKey=…&format=csljson` produced these
bytes. The two editions have the same title and author and distinct edition
labels. No Zotero account, private user library or API key was used. The local
item URLs are identifiers in that disposable test library, not fetched sources.

Official runtime archive:
<https://download.zotero.org/client/release/10.0.10/Zotero-10.0.10_linux-x86_64.tar.xz>

Archive SHA-256:
`2b2fbf300b3264e62a8acb5d944696001c3ff6631934620ce5f0b9621e85354d`.

Both files contain the actual numeric-string date `[["2026"]]`. This is allowed
by the CSL 1.0.2 input schema:
<https://github.com/citation-style-language/schema/blob/v1.0.2/schemas/input/csl-data.json>.
Both failed Resonance's import preview before the date fix, with
`CSL reference 1: Invalid CSL date-parts.`. The regressions also exercise the
real pinned citation processor and durable import/reopen after the fix.

| Fixture | SHA-256 |
| --- | --- |
| zotero_10_0_10_books_from_csl.json | `93fd15aacf7103bf42f70d7c1aa363addabcc377d688c4f3d6185d178230b318` |
| zotero_10_0_10_books_from_ris.json | `8132ef6f3a607a9c79a4ee75b1b37e821798f8d53310a6149eac709046441c16` |
