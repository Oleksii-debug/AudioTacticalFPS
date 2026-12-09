# Bounded reading-desk pytest identities

Local code commit: 2e7e87c6cd97459cb1aa20b931202f3a12d47a3d.
Sole parent: 0ae43ae18930fbde7f0fa8b6d743cbd332e36674.
Changed file: carr-library/tests/reader/test_res02_desk_admission.py.
Original blob: c4a752f5f98cb64c67e2177ab4b0d8cf11298a58.
Corrected blob: 687c2d1427cbeb4c86defb7d9dce0974521fc658.

The existing million-character digest fixture produced a 1,000,093-unit pytest ID. The unchanged ci_audio_check.py collection preflight rejected its 1,000,125-unit PYTEST_CURRENT_TEST assignment against the existing 32,767-unit Windows bound. This is a confirmed fixture identity defect; it does not establish the cause of the earlier long-running Windows reader gate.

The single decorator keyword assigns four short labels without changing the original bytes, overlong ASCII, non-ASCII, or million-character fixture values. Removing only the new ids keyword restores the entire original AST, including all 15 assertions. All 23 cases remain; all other 19 node IDs are identical. Digest-case ID lengths changed from 157/158/477/1,000,093 to 98/101/102/111 UTF-16 units.

## Executed evidence

- baseline/commands.json and baseline/preflight.log: unchanged existing collection preflight, exit 4; 23 collected, one over-limit ID.
- fixed/commands.json and fixed/preflight.log: same preflight, exit 0; 23 collected, zero over-limit IDs; maximum assignment 143 units.
- baseline/nodeids.json and fixed/nodeids.json: every case's ID length and SHA-256, with bounded diagnostic labels.
- fixed/required-modules.log: unchanged strict scripts/ci_check.py ran the complete 23-case desk admission module and complete one-case collection-import module; 24 PASS, 0 FAIL, 0 SKIP, exit 0.
- preservation-and-results.json: exact source blobs, file hashes, AST/input/assertion/case preservation and actual Linux/Python identity.
- change.patch and the two retained source copies: complete one-file change.
- dependencies.log: recreation of the shared pinned source-test environment after executor reconnect.

Environment: Linux, CPython 3.12.16, pytest 9.0.2. No native Windows execution, Windows workflow dispatch, product build, installation or production change was performed. Windows hang cause remains UNKNOWN. The existing CI deadlines, selectors, skip policy and runtime sources are unchanged.
