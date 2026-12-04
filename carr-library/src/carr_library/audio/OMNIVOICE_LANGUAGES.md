# Pinned OmniVoice backend language declarations

The generated Python inventory in omnivoice_avx2_languages.py is derived from the exact official backend source:

- Repository: https://github.com/ServeurpersoCom/omnivoice.cpp
- Commit: a5bd24f6b675335d1c9c0e945793d0de9fabe9a4
- Tree: 70180d528ffb2b8d2e6cdadf16faaa97dcd8eeaf
- Table: src/lang-map.h, Git blob adbd9974d6b41d0f7e114b569e5a99f61915f931, 51,510 bytes, SHA256 cc5f5d8aa55662c7788090d5554c31e06e196353a903723e769e18c9a6c9dac5.
- ABI implementation: src/omnivoice.cpp, Git blob 01b540925741b4864184822144deb3661366a7bc. ov_n_languages, ov_language_id and ov_language_name read this same table.
- Original 646 rows are retained in table order. Code/name rows SHA256 ab521765e5d24fc59e5abc550beb37c2c7cd3df9536d815c6e7582803cce6b07; code array SHA256 280e052618437df89b8646475e57a96b4c2e5d0026def8c538b45699dfdd9240. Both hashes cover compact UTF-8 JSON arrays with no trailing newline.

The worker matches every code and original UTF-8 label against the actual selected DLL before model initialization and request synthesis. The pinned DLL, model assets, ABI, two-CPU guard and generation parameters remain separate fixed identities.

These are engine declarations, not 646 successful model runs or quality approvals. The canonical 135 catalog remains in carr_library.language_qualification. Existing DeclaredLanguageBinding and RunEvidence records keep declared candidates, observed exact-source executions and quality decisions separate. No qualification list is inferred from this table. The whole application must pass its current required source/native/installed checks.

## Original upstream license

The following exact upstream LICENSE bytes have SHA256 cddbecd5db98ec5bd44af3e7221b6d44c3e9fed1c92940a3be5b0080c9b86475. The application's existing package-data pattern includes this Markdown notice with the generated module.

MIT License

Copyright (c) 2023-2026 The omnivoice.cpp authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
