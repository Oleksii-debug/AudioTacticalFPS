# Received-core source boundaries

Both complete source suites passed: 25 cases on Windows CPython 3.11.9 and 25 on Linux CPython 3.11.18, with zero failures/skips and original pytest exit 0. The two reported unittest subtests are not added to the 25-case count.

Product: `5b56783f2dd51f487f63f9a2bc7a83c9eaa4a3ec`. Receiver source: `61ee13e23c405ba76195d42d2fd9bfe4e34e28ec`. [Actual workflow](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47277199515) ran exact carrier `2c033da6b06e2d780751cf18aca89002d0eec237`. The full source comparison preserves all 4,124 original files and every one of the 550 production/bootstrap files; only the reviewed diagnostic helpers and tests are added.

The suite exercises fixed producer/artifact admission, actual ordinary files and hard links, a real seekable ZIP and a real streaming ZIP with data descriptors, independent member hashes, unsafe/duplicate/link refusal, no overwrite of an existing destination, full held-file rereads after a same-size mutation with a primed read buffer and frozen metadata, original installed-entrypoint lease acquisition/release, and preservation of a primary failure when receipt publication fails. Original product archive verification remains unchanged; the separate outer parser admits the Actions transport format.

Both complete original job logs and all eight emitted source/dependency/test/qualification files are retained byte-for-byte, including their original BOM and newline choices. Each emitted file was independently checked against its original logged length and SHA-256. The actual run and jobs API responses are also retained. [index.json](index.json) records every original size and digest.

This is source acceptance only. No candidate archive was received, no product installation or NVDA session was executed by this gate, and no model was downloaded or run. The later receiver must bind an actual successfully retained candidate and run the original installation and native workflows against those received bytes.
