# Native bridge artifact preparation: portable source gate

This receiver runs the two complete modules from exact source `e3f6d3b6db15f91f56c0da655410cfdde67f2624` (tree `097773064778778132b06b34eca90d56c44c7385`): 24 native input/runtime contracts and 15 artifact-preparer contracts. It parses all six involved Python files before importing the two test modules.

## Execution boundary

The Ubuntu job uses CPython 3.11.18 and the Windows job uses CPython 3.11.9. Both create a fresh virtual environment without pip or shared site-packages, run with `-I -B -X utf8`, and require the application distribution and both application import families to remain absent. The Windows source interpreter is explicitly supplemental; actual future operator/native execution still requires the fixed hash-verified CPython 3.11.18 archive.

The fixtures use synthetic archives, executable-shaped inert byte strings, source-proof JSON, private temporary paths and explicit process doubles. The small helper-routing case executes only an owned inert Python fixture in the current process. No compiler, installer, real application, operator host installation, model, database migration or native update is invoked. No package or model download is part of this gate. The only subprocesses are bounded read-only Git identity queries.

## Required outcome

The driver requires both original module inventories (24 and 15 unique methods), all 39 executed methods, no failure/error/skip/expected failure/unexpected success, and identical exact control/source identities before and after. Both checked source trees must remain clean, including ignored and untracked files. The original unittest log and source-file byte hashes are retained in each platform's artifact with the full qualification JSON.

A source pass is not installer admission or publisher qualification. The embedded A091/B457 delivery identity remains explicit, and any later B source change requires a deliberate source/proof rebind. Earlier 13-case portable evidence remains attributed to its original source.

## Publication boundary

The only new receiver is `verification/res11-native-artifact-contracts-20261203`. All 62 inherited workflow blobs were compared against the prior fully audited inventory and none matches this branch. No PR or application-build receiver is added. Job and test-step bounds are ten and five minutes respectively. Each matrix cell fails independently and always uploads its original evidence.

At source preparation, AST/YAML parsing and both actual jobs are **NOT_RUN**. The first source-only run must establish those results before any later build stage can be considered.

The adjacent private OmniVoice scope proof is documentation only. It records an already-completed separate AVX2 derivative candidate without reading its audio/archive members or changing any runtime identity.
